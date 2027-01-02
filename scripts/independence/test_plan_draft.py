"""Exercise draft planning through isolated Billing logins. No payment provider."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from secrets import token_urlsafe
from threading import Barrier
from time import time
from uuid import UUID, uuid4


def run(secured):
    import pyotp
    from fastapi.testclient import TestClient
    from sqlalchemy import select, text
    from sqlalchemy.orm import sessionmaker

    from ithute_billing import create_app
    from ithute_billing.catalog import DEFAULT_PLANS
    from ithute_billing.database import initialize
    from ithute_billing.models import BillingPlan, SubscriptionStatus
    from ithute_billing.database import draft_history as history
    from ithute_billing.plan_drafts import provision
    from ithute_billing.service import Billing
    from ithute_billing.usage import Usage
    from ithute_shared.login import ProductLogin, initialize as init_login
    from ithute_shared.licensing import ProductLicenses, Subscription
    from ithute_shared.security import ProductSecurity, initialize as init_security
    from .fixture_login import fixture_login
    from .rehearse import disposable, snapshot

    tenant, other = uuid4(), uuid4()
    root = "/api/v1/billing"
    path = f"{root}/tenants/{tenant}/plan-draft"
    password, factor = token_urlsafe(25), pyotp.random_base32()
    read, manage = "billing.read", "billing.manage"
    status = path + "/status"
    meter_calls = []
    count = 1
    online = True
    gate = None

    def meter(scope):
        meter_calls.append(scope)
        if gate:
            gate.wait(timeout=15)
        if not online:
            raise TimeoutError("synthetic meter fault")
        return Usage(scope, count, 1, 0, 0, 0, 0, 0, 0, 0)

    with disposable() as (fresh, pg):
        db, backup, auth = (fresh("draft_" + k) for k in ("source", "copy", "login"))
        initialize(db)
        init_login(auth, "billing")
        security = None
        if secured:
            init_security(auth, "billing")
            security = ProductSecurity("billing", auth, secret=lambda *_: factor)
        login = ProductLogin("billing", auth, security=security)
        for role, rights in (
            ("manager", [read, manage]),
            ("peer", [read, manage]),
            ("reader", [read]),
            ("limited", [manage]),
        ):
            for scope in (tenant, other):
                login.provision(str(scope), role, role, rights, password=password)
                if secured:
                    security.enroll(str(scope), role, "fixture")

        def client(engine, enabled=True, features=("read", "manage")):
            app = create_app(
                verify=login,
                sessions=sessionmaker(engine),
                meter=meter,
                plan_drafts=enabled,
            )
            ProductLicenses(
                "billing",
                {"local": {"billing": list(features)}},
                [
                    Subscription(str(t), "local", "active", 0, int(time()) + 1800)
                    for t in (tenant, other)
                ],
                required={read: "read", manage: "manage"},
            ).install(app)
            return TestClient(app, follow_redirects=False)

        def sign_in(c, role="manager", scope=tenant):
            data = dict(tenant=str(scope), username=role, password=password)
            result = fixture_login(
                c, root + "/auth/login", data,
                seed=factor if secured else None,
            )
            return {"Authorization": "Bearer " + result.json()["token"]}

        service = Billing(lambda *_: None)
        with sessionmaker(db)() as store:
            service.ensure_default_plans(store)
            base = store.scalar(
                select(BillingPlan).where(BillingPlan.code == "starter")
            )
            service.assign_subscription(
                store, tenant, base, SubscriptionStatus.trialing
            )
            for key in ("first", "second", "hidden", "retired", "effective-internal"):
                values = dict(
                    DEFAULT_PLANS[0],
                    code=key,
                    name=key.title(),
                    customer_visible=key != "hidden",
                    lifecycle_state="sellable",
                    is_active=True,
                    retired_at=datetime.now(timezone.utc) if key == "retired" else None,
                )
                store.add(BillingPlan(**values))
            store.commit()
        with client(db, enabled=False) as c:
            headers = sign_in(c)
            assert c.get(path, headers=headers).status_code == 404
            assert c.get(status, headers=headers).status_code == 404
        with client(db) as c:
            assert c.get(path, headers=headers).status_code == 503
            assert c.get(status, headers=headers).status_code == 503
        before = snapshot(db)
        provision(db)
        assert snapshot(db) == {**before, ("billing", history.name): []}

        def readback(c):
            result = c.get(path, headers=headers)
            assert (
                result.status_code == 200
                and "no-store" in result.headers["cache-control"]
            )
            data = result.json()
            assert data["product"] == "billing" and data["tenant_id"] == str(tenant)
            return data

        def selection(view, code=None):
            if code is None:
                return dict(
                    revision=view["revision"], plan_id=None, review=view["withdraw"]
                )
            item = next(row for row in view["items"] if row["code"] == code)
            return dict(
                revision=view["revision"],
                plan_id=item["plan_id"],
                review=item["review"],
            )

        def post(c, payload, who=headers):
            return c.post(path, headers=who, json=payload)

        with client(db) as c:
            assert c.get(path).status_code == 401
            assert c.get(status).status_code == 401
            assert c.get(status, headers=headers).status_code == 409
            view = readback(c)
            assert (
                view["revision"] == 0
                and view["saved"] is None
                and view["withdraw"] is None
            )
            assert {x["code"] for x in view["items"]} == {"first", "second"}
            assert all(x["coverage"] == "included" for x in view["items"])
            payload = selection(view, "first")
            for actor in ("reader", "limited"):
                denied = sign_in(c, actor)
                assert c.get(path, headers=denied).status_code == 403
                assert c.get(status, headers=denied).status_code == 403
                assert post(c, payload, denied).status_code == 403
            for features in (("read",), ("manage",)):
                with client(db, features=features) as blocked:
                    assert blocked.get(path, headers=headers).status_code == 403
                    assert post(blocked, payload).status_code == 403
                    assert blocked.get(status, headers=headers).status_code == 403
            peer = sign_in(c, "peer")
            assert post(c, payload, peer).status_code == 409
            assert post(c, dict(payload, plan_id=str(uuid4()))).status_code == 409
            assert post(c, dict(payload, plan_id=None)).status_code == 409
            foreign = sign_in(c, scope=other)
            foreign_path = path.replace(str(tenant), str(other))
            assert post(c, payload, foreign).status_code == 403
            assert (
                c.post(foreign_path, headers=foreign, json=payload).status_code == 409
            )
            assert c.get(foreign_path, headers=foreign).json()["revision"] == 0
            for bad in (
                dict(payload, revision=False),
                dict(payload, activate=True),
                dict(payload, review=None),
            ):
                assert post(c, bad).status_code == 422
            count += 1
            assert post(c, payload).status_code == 409
            count -= 1
            with sessionmaker(db).begin() as store:
                plan = store.scalar(
                    select(BillingPlan).where(BillingPlan.code == "first")
                )
                plan.monthly_price_minor += 1
            assert post(c, payload).status_code == 409
            original = snapshot(db)
            view = readback(c)
            candidates = [selection(view, k) for k in ("first", "second")]
            gate = Barrier(2)
            try:
                with ThreadPoolExecutor(2) as pool:
                    replies = list(pool.map(lambda v: post(c, v), candidates))
            finally:
                gate = None
            assert sorted(r.status_code for r in replies) == [200, 409]
            winner = next(i for i, r in enumerate(replies) if r.status_code == 200)
            accepted = candidates[winner]
            receipt = replies[winner].json()
            assert receipt == dict(
                accepted, product="billing", tenant_id=str(tenant), revision=1
            )
            assert "no-store" in replies[winner].headers["cache-control"]
            calls = len(meter_calls)
            checked = c.get(status, headers=headers)
            assert checked.status_code == 200 and checked.json() == receipt
            assert "no-store" in checked.headers["cache-control"]
            unavailable = c.get(status, headers=peer)
            assert unavailable.status_code == 409
            assert receipt["review"] not in unavailable.text
            assert accepted["plan_id"] not in unavailable.text
            assert c.get(status, headers=foreign).status_code == 403
            assert c.get(foreign_path + "/status", headers=foreign).status_code == 409
            assert len(meter_calls) == calls
            assert post(c, accepted).json() == receipt
            assert post(c, accepted, peer).status_code == 409
            assert readback(c)["saved"]["code"] == ("first", "second")[winner]
            assert c.get(foreign_path, headers=foreign).json()["saved"] is None
            remaining = readback(c)
            assert (
                len(remaining["items"]) == 1
                and remaining["items"][0]["plan_id"] != accepted["plan_id"]
            )
            replace = selection(remaining, ("first", "second")[1 - winner])
            online = False
            assert post(c, replace).status_code == 503
            offline = readback(c)
            assert (
                not offline["meter_available"]
                and offline["items"] == []
                and offline["saved"]
            )
            online = True
            with db.begin() as txn:
                txn.execute(
                    text(
                        "ALTER TABLE billing.plan_draft_history_v1 ADD CONSTRAINT fixture_reject CHECK (revision < 2)"
                    )
                )
            assert post(c, replace).status_code == 503
            assert readback(c)["revision"] == 1
            with db.begin() as txn:
                txn.execute(
                    text(
                        "ALTER TABLE billing.plan_draft_history_v1 DROP CONSTRAINT fixture_reject"
                    )
                )
            assert c.get(status, headers=headers).json() == receipt
            changed = post(c, replace).json()
            assert changed["revision"] == 2 and changed["review"] == replace["review"]
            assert c.get(status, headers=headers).json() == changed
            assert post(c, accepted).status_code == 409
            saved = readback(c)
        state = snapshot(db)
        events = state[("billing", history.name)]
        assert len(events) == 2 and state == {
            **original,
            ("billing", history.name): events,
        }
        pg("pg_dump", "-Fc", "--schema=billing", "-f", "draft.dump", "draft_source")
        pg("pg_restore", "-e", "-1", "-d", "draft_copy", "draft.dump")
        assert snapshot(backup) == state
        with client(backup) as c:
            assert readback(c) == saved and post(c, replace).json()["revision"] == 2
            online = False
            calls = len(meter_calls)
            for _ in range(2):
                assert c.get(status, headers=headers).json() == changed
                assert post(c, replace).json() == changed
            assert len(meter_calls) == calls and snapshot(backup) == state
            with sessionmaker(backup).begin() as store:
                row = store.scalar(
                    select(BillingPlan).where(
                        BillingPlan.code == saved["saved"]["code"]
                    )
                )
                row.monthly_price_minor += 1

            def reject_outdated_replay():
                before = snapshot(backup)
                count = len(meter_calls)
                denied = post(c, replace)
                assert denied.status_code == 409, "Outdated replay returned a receipt"
                assert "no-store" in denied.headers["cache-control"]
                assert changed["plan_id"] not in denied.text
                assert changed["review"] not in denied.text
                assert len(meter_calls) == count and snapshot(backup) == before

            reject_outdated_replay()
            altered = c.get(status, headers=headers)
            assert altered.status_code == 409 and changed["review"] not in altered.text
            with sessionmaker(backup).begin() as store:
                row = store.get(BillingPlan, UUID(changed["plan_id"]))
                row.monthly_price_minor -= 1
                row.retired_at = datetime.now(timezone.utc)
            reject_outdated_replay()
            assert c.get(status, headers=headers).status_code == 409
            with sessionmaker(backup).begin() as store:
                row = store.get(BillingPlan, UUID(changed["plan_id"]))
                row.retired_at = None
                row.customer_visible = False
            reject_outdated_replay()
            hidden = c.get(status, headers=headers)
            assert hidden.status_code == 409
            assert changed["review"] not in hidden.text and changed["plan_id"] not in hidden.text
            stale = readback(c)
            assert stale["saved"] == {"state": "outdated"} and not stale["items"]
            clear = selection(stale)
            reply = post(c, clear)
            assert reply.json()["revision"] == 3 and reply.json()["plan_id"] is None
            assert post(c, clear).json() == reply.json()
            calls = len(meter_calls)
            assert c.get(status, headers=headers).json() == reply.json()
            assert c.get(status, headers=peer).status_code == 409
            assert len(meter_calls) == calls
            assert readback(c)["saved"] is None
            assert c.post(root + "/auth/logout", headers=headers).status_code == 200
            assert post(c, clear).status_code == 401
            assert c.get(status, headers=headers).status_code == 401
        with backup.connect() as conn:
            rows = conn.execute(select(history).order_by(history.c.revision)).all()
            assert [r.revision for r in rows] == [1, 2, 3] and rows[-1].plan_id is None
            assert all(r.tenant_id == tenant and r.actor == "manager" for r in rows)
        assert snapshot(db) == state
        for engine in (db, backup, auth):
            engine.dispose()
    print(
        f"Billing drafts passed scope, race, rollback, replay, outage, private receipt and restore (MFA={secured})"
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for mode in (False, True):
        run(mode)
