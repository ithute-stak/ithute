"""Read trial evidence through real local password sessions, including an offline restore."""

from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from time import time
from uuid import uuid4


def exercise(secured):
    import pyotp
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker
    from ithute_billing import create_app
    from ithute_billing.database import initialize
    from ithute_billing.models import BillingPlan, SubscriptionStatus
    from ithute_billing.service import Billing
    from ithute_shared.licensing import ProductLicenses, Subscription
    from ithute_shared.login import ProductLogin, initialize as init_login
    from ithute_shared.security import ProductSecurity, initialize as init_security
    from .rehearse import disposable, snapshot

    tenant, other, subject = [uuid4() for _ in range(3)]
    root = "/api/v1/billing"
    path = f"{root}/tenants/{tenant}/trial-review"
    readings = []

    def offline(*_):
        readings.append(True)
        raise TimeoutError("fixture meter offline")

    def connect(database, login, active=True):
        api = create_app(verify=login, sessions=sessionmaker(database), meter=offline)
        ProductLicenses(
            "billing", {"local": {"billing": ["history"]}},
            [Subscription(str(tenant), "local", "active" if active else "canceled", 0, int(time()) + 900)],
            required={"billing.read": "history"},
        ).install(api)
        return TestClient(api, follow_redirects=False)

    with disposable() as (fresh, pg):
        source, restored, auth = (fresh("trial_" + name) for name in ("source", "restore", "auth"))
        try:
            initialize(source)
            init_login(auth, "billing")
            service = Billing(offline)
            end = datetime.now(timezone.utc) - timedelta(days=1)
            start = end - timedelta(days=7)
            with sessionmaker(source).begin() as db:
                service.ensure_default_plans(db)
            with sessionmaker(source)() as db:
                plan = db.scalar(select(BillingPlan).where(BillingPlan.code == "starter"))
                trial = service.assign_subscription(db, tenant, plan, SubscriptionStatus.trialing)
                trial.current_period_start, trial.current_period_end = start, end
                trial.provider_customer_id = "private-fixture"
                db.commit()
            seed = pyotp.random_base32()
            security = None
            if secured:
                init_security(auth, "billing")
                security = ProductSecurity("billing", auth, secret=lambda *_: seed)
            login = ProductLogin("billing", auth, security=security)
            password = token_urlsafe(24)
            login.provision(str(tenant), str(subject), "reviewer", ["billing.read"], password=password)
            if secured:
                security.enroll(str(tenant), str(subject), "fixture")
            data = dict(tenant=str(tenant), username="reviewer", password=password)
            expected = dict(
                tenant_id=str(tenant), state="expired",
                start=start.isoformat(timespec="microseconds"), end=end.isoformat(timespec="microseconds"),
            )
            before = snapshot(source)
            assert before and all(schema == "billing" for schema, _ in before)

            def review(client):
                result = client.get(path, headers=headers)
                assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
                row = result.json()
                assert datetime.fromisoformat(row.pop("checked")) >= end
                assert row == expected

            with connect(source, login) as client:
                assert client.get(path).status_code == 401
                if secured:
                    assert client.post(root + "/auth/login", json=data).status_code == 401
                    data["code"] = pyotp.TOTP(seed).now()
                result = client.post(root + "/auth/login", json=data)
                assert result.status_code == 200
                headers = {"Authorization": "Bearer " + result.json()["token"]}
                session = client.get(root + "/session", headers=headers).json()
                assert session["tenant"] == str(tenant) and session["product"] == "billing"
                assert client.get(path.replace(str(tenant), str(other)), headers=headers).status_code == 403
                assert client.get(path.replace("trial-review", "summary"), headers=headers).status_code == 503
                review(client)
            assert readings == [True] and snapshot(source) == before
            pg("pg_dump", "-Fc", "--schema=billing", "-f", "billing.dump", "trial_source")
            pg("pg_restore", "-e", "-1", "-d", "trial_restore", "billing.dump")
            assert snapshot(restored) == before
            with connect(restored, login, active=False) as denied:
                assert denied.get(path, headers=headers).status_code == 403
            with connect(restored, login) as client:
                review(client)
                assert client.post(root + "/auth/logout", headers=headers).status_code == 200
                assert client.get(path, headers=headers).status_code == 401
            assert snapshot(restored) == before and readings == [True]
        finally:
            source.dispose()
            restored.dispose()
            auth.dispose()
    print(f"Billing trial review passed local login, meter outage, restore and logout (MFA={secured})")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for enabled in (False, True):
        exercise(enabled)
