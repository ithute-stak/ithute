"""Run against a disposable local, empty billing_tmp database with synthetic data."""

import os
from datetime import datetime, timedelta, timezone
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker

from ithute_shared import ProductSession
from ithute_billing import create_app
from ithute_billing.database import connect, initialize
from ithute_billing.models import BillingPlan, SubscriptionStatus, UsageSnapshot
from ithute_billing.service import Billing
from ithute_billing.usage import Usage


def race(operation):
    start = Barrier(2)

    def work():
        start.wait(timeout=10)
        return operation()

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(work) for _ in range(2)]
        return [job.result(timeout=30) for job in futures]


def run():
    port = int(os.environ["PGPORT"])
    user = os.environ["PGUSER"]
    if user not in {"postgres", "regression"}:
        raise ValueError("Expected disposable test role")
    engine = connect(f"postgresql://{user}@127.0.0.1:{port}/billing_tmp")
    initialize(engine)
    sessions = sessionmaker(engine)
    tenant, other = uuid4(), uuid4()

    failure = None

    def meter(scope):
        if failure == "timeout":
            raise TimeoutError("private fixture")
        if failure == "missing":
            return None
        if failure == "wrong":
            scope = other
        if failure == "negative":
            return Usage(scope, -1, 1, 0, 0, 0, 0, 0, 0, 0)
        if failure == "partial":
            from types import SimpleNamespace

            return SimpleNamespace(tenant=scope, metrics=lambda: {"mailboxes": 1})
        return Usage(scope, 12 if scope == tenant else 1, 1, 0, 0, 0, 0, 0, 0, 0)

    service = Billing(lambda db, tid: meter(tid).metrics())
    with sessions() as db:
        service.ensure_default_plans(db)
        plan = db.scalar(select(BillingPlan).where(BillingPlan.code == "starter"))
        service.assign_subscription(db, tenant, plan, SubscriptionStatus.active)

    def bill():
        with sessions() as db:
            return service.generate_invoice(db, tenant).id

    first, second = race(bill)
    assert first == second
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(UsageSnapshot)) == 1

    def pay():
        with sessions() as db:
            return service.process_payment_event(
                db,
                "fake",
                "synthetic",
                "invoice.paid",
                {"tenant_id": str(tenant), "invoice_id": str(first)},
                b"fixture",
                True,
            )[1]

    assert sorted(race(pay)) == [False, True]

    async def verify(token):
        scope = other if token == "other" else tenant
        permissions = frozenset() if token == "viewer" else frozenset({"billing.read"})
        return ProductSession(
            "billing", token, str(scope), permissions, int(time.time()) + 120
        )

    with TestClient(
        create_app(verify=verify, sessions=sessions, meter=meter)
    ) as client:

        def get(path, token="reader", scope=tenant):
            return client.get(
                f"/api/v1/billing/tenants/{scope}/{path}",
                headers={"Authorization": "Bearer " + token},
            )

        for route in (
            "summary",
            "invoices",
            "payments",
            "entitlements/mailbox",
            "plan-comparison",
            "trial-review",
        ):
            assert get(route, "viewer").status_code == 403
            assert get(route, "other").status_code == 403
            response = get(route)
            assert response.status_code == 200, response.text
            assert "no-store" in response.headers["cache-control"]
        assert get("plan-comparison").json() == dict(tenant_id=str(tenant), items=[])
        with sessions.begin() as db:
            for code, options in (
                ("within", dict(included_mailboxes=12)),
                ("hard", {}),
                ("metered", dict(allow_metered_overages=True, overage_mailbox_minor=1)),
                ("unpriced", dict(allow_metered_overages=True)),
                ("hidden", dict(customer_visible=False)),
                ("old", dict(lifecycle_state="legacy")),
                ("retired", dict(retired_at=datetime.now(timezone.utc))),
                ("effective-tenant", {}),
                ("Effective-tenant-2", {}),
                ("inactive", dict(is_active=False)),
            ):
                values = dict(
                    code=code,
                    name=code,
                    monthly_price_minor=0,
                    included_mailboxes=11,
                    included_domains=1,
                    included_storage_mb=1,
                    max_api_keys=1,
                )
                db.add(BillingPlan(**(values | options)))
        baseline = get("summary").json()
        first, repeat = race(lambda: get("plan-comparison").json())
        assert first == repeat and first["tenant_id"] == str(tenant)
        assert {item["code"]: item["coverage"] for item in first["items"]} == {
            "within": "included",
            "hard": "over_limit",
            "metered": "metered",
            "unpriced": "over_limit",
        }
        for item in first["items"]:
            assert set(item) == {"name", "code", "coverage", "exceeded"}
            assert item["exceeded"] == (
                [] if item["code"] == "within" else ["mailboxes"]
            )
        with sessions() as db:
            assert db.scalar(select(func.count()).select_from(UsageSnapshot)) == 1
        peer = get("plan-comparison", "other", other).json()
        assert peer["tenant_id"] == str(other) and len(peer["items"]) == 4
        assert all(
            row["coverage"] == "included" and not row["exceeded"]
            for row in peer["items"]
        )
        with sessions.begin() as db:
            db.scalar(
                select(BillingPlan).where(BillingPlan.code == "hard")
            ).included_mailboxes = -1
        failed = get("plan-comparison")
        assert (
            failed.status_code == 503 and "no-store" in failed.headers["cache-control"]
        )
        assert failed.json() == {"detail": "Plan comparison unavailable"}
        with sessions.begin() as db:
            db.scalar(
                select(BillingPlan).where(BillingPlan.code == "hard")
            ).included_mailboxes = 11
        assert get("plan-comparison").json() == first
        print(
            "Plan comparison passed scope, visibility, metering and concurrent read checks"
        )
        for failure in ("timeout", "missing", "wrong", "negative", "partial"):
            for path in ("summary", "entitlements/mailbox", "plan-comparison"):
                assert get(path, "viewer").status_code == 403
                assert get(path, "other").status_code == 403
                result = get(path)
                assert result.status_code == 503
                assert "no-store" in result.headers["cache-control"]
                assert result.json() == {"detail": "Billing usage unavailable"}
            assert len(get("invoices").json()["items"]) == 1
            assert len(get("payments").json()["items"]) == 1
        failure = None
        assert get("summary").json() == baseline
        print("Billing meter failures contained and historical reads preserved")
        resources = (
            "domain",
            "mailbox",
            "storage",
            "api_key",
            "hosting_project",
            "hosting_storage",
            "hosting_database",
            "hosting_database_storage",
            "hosting_source_storage",
        )
        for resource in resources:
            path = f"entitlements/{resource}?requested_storage_bytes=2097152"
            assert get(path, "viewer").status_code == 403
            assert get(path, "other").status_code == 403
            result = get(path)
            assert result.status_code == 200, result.text
            status = result.json()
            assert type(status["allowed"]) is bool
            if status["allowed"]:
                assert type(status["metered_overage"]) is bool
            assert get(path, "other", other).json()["allowed"] is False
        assert get("entitlements/storage?requested_storage_bytes=-1").status_code == 422
        assert get("entitlements/unknown").status_code == 422
        assert get("summary").json() == baseline
        for route in ("invoices", "payments"):
            assert len(get(route).json()["items"]) == 1
            assert get(route, "other", other).json()["items"] == []
        assert get("summary", "other", other).json()["subscription"] is None
        assert get("trial-review", "other", other).json()["state"] == "missing"
        assert get("trial-review").json()["state"] == "not_trial"
        assert get("summary").json()["subscription"]["status"] == "active"
        with sessions() as db:
            trial_plan = db.scalar(select(BillingPlan).where(BillingPlan.code == "starter"))
            service.assign_subscription(db, other, trial_plan, SubscriptionStatus.trialing)
        assert get("entitlements/storage", "other", other).json()["allowed"] is True
        assert get("trial-review", "other", other).json()["state"] == "open"
        clock = datetime.now(timezone.utc)
        with sessions.begin() as db:
            trial = service.get_subscription(db, other)
            trial.current_period_start = clock - timedelta(days=2)
            trial.current_period_end = clock - timedelta(days=1)
            trial.grace_ends_at = clock + timedelta(days=1)
        saved = get("summary", "other", other).json()

        def check_expired():
            for resource in resources:
                reply = get("entitlements/" + resource, "other", other)
                assert reply.status_code == 200 and "no-store" in reply.headers["cache-control"]
                result = reply.json()
                assert result["allowed"] is False
                assert result["reason"] == "Trial is outside its subscription period"
            return get("summary", "other", other).json()

        assert race(check_expired) == [saved, saved]
        failure = "timeout"
        assert get("summary", "other", other).status_code == 503

        def read_trial():
            reply = get("trial-review", "other", other)
            assert reply.status_code == 200 and "no-store" in reply.headers["cache-control"]
            data = reply.json()
            assert datetime.fromisoformat(data.pop("checked")) >= clock
            return data

        expected = dict(
            tenant_id=str(other), state="expired",
            start=(clock - timedelta(days=2)).isoformat(timespec="microseconds"),
            end=(clock - timedelta(days=1)).isoformat(timespec="microseconds"),
        )
        assert race(read_trial) == [expected, expected]
        assert get("trial-review", "reader", other).status_code == 403
        failure = None
        assert get("summary", "other", other).json() == saved
        print("Tenant trial review survived meter outage without granting access")
        assert get("summary").json() == baseline
        assert get("entitlements/storage", "reader", other).status_code == 403
        for route in ("invoices", "payments"):
            assert get(route, "other", other).json()["items"] == []
        print("Concurrent expired trial checks denied all nine resources without changing history")
    engine.dispose()
    print("Billing concurrency, replay and tenant access passed")


if __name__ == "__main__":
    run()
