"""Exact reviewed local desired state on the disposable restored Mail Operations app."""
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .browser_controls import (
    enter_field, reply, require_visible_review, run_local, sign_in, sign_out,
    track_compiled_fonts, verify_compiled_fonts,
)
from .mailbox_state_delta import reconcile
from .rehearse import snapshot

ROOT = "/api/v1/mail_operations"
BUILD = Path(__file__).resolve().parents[2] / "products/mail_operations/frontend/build/web"


def exercise_browser(origin, scope, tenant, actor, password, login, restored, address):
    verify_compiled_fonts(BUILD)
    before = snapshot(restored)
    path = scope + "/mailboxes/desired-state"

    def exercise(page, origin):
        page.set_viewport_size({"width": 360, "height": 1500})
        fonts_loaded = track_compiled_fonts(page, origin)
        button = lambda label: page.get_by_role("button", name=label, exact=True)
        fields = page.locator("flt-semantics input, flt-semantics textarea")

        def writer_login():
            token = sign_in(page, origin, ROOT, str(tenant), password, login, username="writer")
            fonts_loaded()
            return token

        token = writer_login()
        button("Review mailbox state").wait_for()
        enter_field(page, fields.first, address, obscured=False)

        def is_preview(response):
            parsed = urlsplit(response.url)
            return (response.url.startswith(origin+"/") and parsed.path == path+"/preview"
                    and parse_qs(parsed.query) == {"address": [address]}
                    and response.request.method == "GET")

        with page.expect_response(is_preview) as reviewed:
            button("Review mailbox state").click()
        preview = reviewed.value.json()
        assert reviewed.value.status == 200 and "no-store" in reviewed.value.headers["cache-control"]
        assert preview["address"] == address and preview["status"] == "active"
        assert preview["tenant_id"] == str(tenant) and not preview["dispatched"]
        revision = preview["revision"]
        box, ref = preview["mailbox_id"], preview["request_id"]
        payload = dict(mailbox_id=box, request_id=ref, expected_revision=revision, status="suspended")
        expected = dict(payload, tenant_id=str(tenant), revision=revision+1, sync="pending", dispatched=False)
        receipt = scope+"/mailboxes/"+box+"/desired-state/receipt/"+ref
        require_visible_review(page, button("Confirm local mailbox change"), (
            f"Mailbox state review: {address} · active to suspended · revision {revision}",
        ))
        with reply(page, origin, path, "POST") as changed:
            button("Confirm local mailbox change").click()
        assert changed.value.status == 503
        assert changed.value.request.post_data_json == payload
        button("Check saved mailbox review").wait_for()
        assert not button("Confirm local mailbox change").count()
        with reply(page, origin, receipt, "GET") as recovered:
            button("Check saved mailbox review").click()
        assert recovered.value.status == 200 and recovered.value.json() == expected
        assert "no-store" in recovered.value.headers["cache-control"]
        label = f"Recorded mailbox desired state: suspended · revision {revision+1}. No synchronization sent."
        require_visible_review(page, button("Recover mailbox review by reference"), (label,))
        stored = snapshot(restored)
        assert reconcile(before, stored, mailbox_id=box, tenant_id=str(tenant), actor_id=str(actor),
                         action=f"mailbox.desired-state.v1.suspended.{revision}",
                         changes={"status": "suspended"}, request_id=ref) == revision+1
        sign_out(page, origin, ROOT, token, login)

        token = writer_login()
        button("Recover mailbox review by reference").click()
        button("Find saved mailbox review").wait_for()
        enter_field(page, fields.nth(1), box, obscured=False)
        enter_field(page, fields.nth(2), ref, obscured=False)
        with reply(page, origin, receipt, "GET") as historical:
            button("Find saved mailbox review").click()
        assert historical.value.status == 200 and historical.value.json() == expected
        assert "no-store" in historical.value.headers["cache-control"]
        require_visible_review(page, button("Recover mailbox review by reference"), (label,))
        assert not button("Confirm local mailbox change").count()
        sign_out(page, origin, ROOT, token, login)
        assert reconcile(before, snapshot(restored), mailbox_id=box, tenant_id=str(tenant),
                         actor_id=str(actor), action=f"mailbox.desired-state.v1.suspended.{revision}",
                         changes={"status": "suspended"}, request_id=ref) == revision+1
        fonts_loaded()

    run_local(ROOT, (origin,), exercise, [200, 503, 200, 200, 200])
    print("Compiled Mail Operations reviewed exact local state, unavailable reply and fresh read-only receipt, no transport", flush=True)
