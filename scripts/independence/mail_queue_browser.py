"""Check a pending review from a successful request without dispatching mail."""

import argparse
from contextlib import ExitStack
from pathlib import Path
from secrets import token_urlsafe
from threading import Event
from time import time
from uuid import uuid4

from fastapi.staticfiles import StaticFiles
from httpx import Client
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ithute_mail_operations import create_app, storage
from ithute_mail_operations.service import Operations, QueueSnapshot
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .browser_controls import enter_field, reply, run_local, sign_in, sign_out
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot

PRODUCT = "mail_operations"
ROOT = "/api/v1/" + PRODUCT
BUILD = Path(__file__).resolve().parents[2] / "products/mail_operations/frontend/build/web"


def run(browser=True):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, _), ExitStack() as stack:
        data, auth = fresh("queue_browser_data"), fresh("queue_browser_auth")
        stack.callback(data.dispose)
        stack.callback(auth.dispose)
        tenant, key, requester, reviewer = (uuid4() for _ in range(4))
        unavailable = Event()
        queue_reads = []
        fields = dict(snapshot_id=str(key), queue_id="AB123", action="retry")
        path = f"{ROOT}/tenants/{tenant}/queue/reviews"
        receipt = f"{path}/{key}/AB123/retry/receipt"

        def queue(org):
            assert org == tenant
            assert not unavailable.is_set(), "Saved request consulted the queue"
            queue_reads.append(org)
            return QueueSnapshot(org, key, ("AB123",))

        def unused(*_):
            raise AssertionError("Unexpected external operation")

        storage.initialize(data)
        initialize(auth, PRODUCT)
        sessions = sessionmaker(data)
        with sessions.begin() as db:
            db.add(storage.Account(tenant_id=tenant))
        login = ProductLogin(PRODUCT, auth)
        password, alternate = token_urlsafe(24), token_urlsafe(24)
        login.provision(str(tenant), str(requester), "operator",
                        ["mail.queue.read", "mail.queue.review"], password=password)
        login.provision(str(tenant), str(reviewer), "reviewer",
                        ["mail.queue.read", "mail.queue.approve"], password=alternate)
        service = Operations(sessions, unused, unused, unused,
                             "unused.invalid", "unused.invalid", queue=queue)
        app = create_app(verify=login, service=service)
        ProductLicenses(PRODUCT, {"local": {PRODUCT: ["view", "request", "decide"]}},
                        [Subscription(str(tenant), "local", "active", 0, int(time()) + 900)],
                        required={"mail.queue.read": "view", "mail.queue.review": "request",
                                  "mail.queue.approve": "decide"}).install(app)
        if browser:
            app.mount("/", StaticFiles(directory=BUILD, html=True))
        origin = stack.enter_context(_loopback(app))

        def approve():
            token = login.local(str(tenant), "reviewer", alternate)["token"]
            try:
                with Client(base_url=origin, trust_env=False, follow_redirects=False,
                            headers={"Authorization": "Bearer " + token}) as client:
                    assert client.get(receipt).status_code == 403
                    assert client.post(path + "/decision", json={**fields, "decision": "approved"}).status_code == 200
            finally:
                login.logout(token)
                assert login.resolve(token) is None
            unavailable.set()
            return snapshot(data), len(queue_reads)

        def verify(saved):
            before, calls = saved
            assert snapshot(data) == before and len(queue_reads) == calls
            with sessions() as db:
                events = db.scalars(select(storage.Audit)).all()
                assert {(e.action, e.actor) for e in events} == {
                    ("queue.review.retry", requester), ("queue.approved", reviewer),
                }
                assert len(events) == 2
                assert len(db.scalars(select(storage.QueueReview)).all()) == 1

        def expected(status):
            return dict(fields, status=status, dispatched=False, tenant_id=str(tenant))

        def exercise(page, *_):
            page.set_viewport_size({"width": 360, "height": 1050})
            token = sign_in(page, origin, ROOT, str(tenant), password, login)
            button = lambda label: page.get_by_role("button", name=label, exact=True)
            button("Check queue ID").wait_for()
            enter_field(page, page.locator("flt-semantics input, flt-semantics textarea").first,
                        "AB123", obscured=False)
            with reply(page, origin, f"{ROOT}/tenants/{tenant}/queue", "GET") as checked:
                button("Check queue ID").click()
            assert checked.value.status == 200
            button("Request retry review").click()
            with reply(page, origin, path + "/request", "POST") as requested:
                button("Confirm request").click()
            assert requested.value.status == 200 and requested.value.json() == expected("pending")
            button("Check saved request").wait_for()
            assert not button("Check queue ID").count()
            with reply(page, origin, receipt, "GET") as pending:
                button("Check saved request").click()
            assert pending.value.status == 200 and pending.value.json() == expected("pending")
            assert "no-store" in pending.value.headers["cache-control"]
            saved = approve()
            with reply(page, origin, receipt, "GET") as approved:
                button("Check saved request").click()
            assert approved.value.status == 200 and approved.value.json() == expected("approved")
            assert "no-store" in approved.value.headers["cache-control"]
            button("Check queue ID").wait_for()
            assert not button("Check saved request").count()
            sign_out(page, origin, ROOT, token, login)
            verify(saved)

        if browser:
            run_local(ROOT, (origin,), exercise, [200, 200, 200])
        else:
            token = login.local(str(tenant), "operator", password)["token"]
            with Client(base_url=origin, trust_env=False, follow_redirects=False,
                        headers={"Authorization": "Bearer " + token}) as client:
                assert client.get(f"{ROOT}/tenants/{tenant}/queue").status_code == 200
                requested = client.post(path + "/request", json=fields)
                assert requested.status_code == 200 and requested.json() == expected("pending")
                assert client.get(receipt).json() == expected("pending")
                saved = approve()
                assert client.get(receipt).json() == expected("approved")
                assert client.post(ROOT + "/auth/logout").status_code == 200
                assert login.resolve(token) is None
                verify(saved)
    print("Confirmed pending request and separate offline decision verified",
          "in compiled Chromium" if browser else "over local HTTP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http-only", action="store_true")
    run(browser=not parser.parse_args().http_only)
