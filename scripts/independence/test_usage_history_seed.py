"""Run explicitly against synthetic PostgreSQL only."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4


def check_inactive_lock(target):
    """A second writer must not activate the tenant before the caller finishes."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    from ithute_shared.login.organisations import organisations

    with target.begin() as other:
        other.execute(text("SET LOCAL lock_timeout = '150ms'"))
        try:
            other.execute(organisations.update().values(active=True))
        except OperationalError as error:
            assert error.orig.sqlstate == "55P03"
            other.rollback()
        else:
            raise AssertionError("Billing tenant could be activated during staging")


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import func, select, text
    from ithute_billing.database import initialize as billing
    from ithute_billing.usage import Usage
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from . import organisation_seed as directory, usage_history_seed as seed
    from .rehearse import disposable
    from .test_customer_profile_seed import reject

    tenant, other = uuid4(), uuid4()
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    day = timedelta(days=1)
    history = seed.HistoryV1(
        tenant,
        "Usage fixture",
        start + 4 * day,
        tuple(
            seed.PeriodV1(
                uuid4(),
                Usage(tenant, 1 + i, 2, 2**35 + i, 3, 4, 5, 6, 7, 8),
                start + i * day,
                start + (i + 1) * day,
                start + (i + 1) * day,
            )
            for i in range(3)
        ),
    )
    a, b, c = history.periods
    assert history.name not in repr(history)
    count = select(func.count()).select_from(seed.TABLE)
    with disposable() as (fresh, pg):
        source, target, copy = [
            fresh("usage_" + key) for key in ("source", "target", "copy")
        ]
        with source.begin() as db:
            db.execute(text("""
                CREATE TABLE tenants(id uuid PRIMARY KEY, name text NOT NULL, status text NOT NULL,
                                     approved_at timestamptz,rejected_at timestamptz);
                CREATE TABLE usage_snapshots(
                    id uuid PRIMARY KEY,tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
                    mailboxes int NOT NULL,domains int NOT NULL,storage_bytes bigint NOT NULL,
                    api_keys int NOT NULL, hosted_projects int NOT NULL,hosting_storage_bytes bigint NOT NULL,
                    hosting_database_count int NOT NULL,hosting_database_storage_bytes bigint NOT NULL,
                    hosting_source_storage_bytes bigint NOT NULL,period_start timestamptz,
                    period_end timestamptz,captured_at timestamptz NOT NULL);
                CREATE TABLE billing_invoices(id uuid PRIMARY KEY,tenant_id uuid NOT NULL REFERENCES tenants,
                    usage_snapshot_id uuid REFERENCES usage_snapshots ON DELETE SET NULL);
                CREATE TABLE tenant_subscriptions(id uuid PRIMARY KEY,tenant_id uuid NOT NULL UNIQUE REFERENCES tenants);
                CREATE TABLE billing_payment_events(id uuid PRIMARY KEY,tenant_id uuid REFERENCES tenants);
            """))
            db.execute(
                text(
                    """INSERT INTO tenants VALUES (:tenant,:name,'suspended',:start,NULL),
                       (:other,'Other','active',:start,NULL)"""
                ),
                dict(tenant=tenant, name=history.name, start=start, other=other),
            )
            for i, part in enumerate(history.periods):
                db.execute(
                    text(
                        """INSERT INTO usage_snapshots VALUES
                    (:id,:tenant,:mailboxes,2,:allocated,3,4,5,6,7,8,:first,:last,:last)"""
                    ),
                    dict(
                        id=part.id,
                        tenant=tenant,
                        mailboxes=i + 1,
                        allocated=2**35 + i,
                        first=start + i * day,
                        last=start + (i + 1) * day,
                    ),
                )
        initialize(target, "billing")
        registry(target, "billing")
        billing(target)

        def reject_both(db, batch=history):
            for apply in (False, True):
                reject(lambda: seed.stage(db, source, batch, apply=apply))

        org = directory.snapshot(source, "billing", [tenant])
        with target.begin() as db:
            reject_both(db)
            directory.stage(db, org, apply=True)
            assert seed.stage(db, source, history) == dict(
                source=3, matched=0, inserted=0
            )
            assert db.scalar(count) == 0
        with target.execution_options(isolation_level="AUTOCOMMIT").begin() as db:
            reject_both(db)
        with target.begin() as db:
            reject(
                lambda: seed.stage(
                    db,
                    source.execution_options(isolation_level="AUTOCOMMIT"),
                    history,
                    apply=True,
                )
            )
            assert db.scalar(count) == 0
            for periods in (
                (),
                (a, a, c),
                (a, c),
                (a, b),
                (b, a, c),
                (a, replace(b, id=a.id), c),
                (replace(a, usage=replace(a.usage, domains=True)), b, c),
                (replace(a, usage=replace(a.usage, mailboxes=2**31)), b, c),
                (replace(a, usage=replace(a.usage, api_keys=-1)), b, c),
                (replace(a, usage=replace(a.usage, tenant=other)), b, c),
                (replace(a, captured=start), b, c),
                (replace(a, start=start.replace(tzinfo=None)), b, c),
                (a, b, replace(c, usage=replace(c.usage, hosting_storage_bytes=0))),
            ):
                reject_both(db, replace(history, periods=periods))
            reject_both(db, replace(history, cutoff=start))
            reject_both(db, replace(history, tenant=other))
            assert seed.stage(db, source, history, apply=True)["inserted"] == 3
            check_inactive_lock(target)
            db.rollback()
        with target.begin() as db:
            db.execute(text("ALTER TABLE product_login.organisations DROP CONSTRAINT organisations_pkey"))
            reject_both(db)
            assert db.scalar(count) == 0
            db.rollback()
        with target.begin() as db:
            assert db.scalar(count) == 0
            original = seed._match

            def interrupted(connection, batch, rows, *, source):
                found = original(connection, batch, rows, source=source)
                if found and not source:
                    raise ValueError("Synthetic failure after insertion")
                return found

            with patch.object(seed, "_match", interrupted):
                reject(lambda: seed.stage(db, source, history, apply=True))
            assert db.scalar(count) == 0
            assert db.scalar(select(organisations.c.name)) == history.name

        def challenge_source():
            for change, undo in (
                (
                    "INSERT INTO billing_invoices VALUES(gen_random_uuid(),:other,:id)",
                    "DELETE FROM billing_invoices",
                ),
                (
                    "INSERT INTO billing_payment_events VALUES(gen_random_uuid(),NULL)",
                    "DELETE FROM billing_payment_events",
                ),
                (
                    "INSERT INTO tenant_subscriptions VALUES(gen_random_uuid(),:tenant)",
                    "DELETE FROM tenant_subscriptions",
                ),
                (
                    "UPDATE tenants SET status='active' WHERE id=:tenant",
                    "UPDATE tenants SET status='suspended' WHERE id=:tenant",
                ),
                (
                    "ALTER TABLE usage_snapshots ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE usage_snapshots DISABLE ROW LEVEL SECURITY",
                ),
                (
                    "CREATE TABLE unreviewed(link uuid REFERENCES usage_snapshots)",
                    "DROP TABLE unreviewed",
                ),
            ):
                data = dict(tenant=tenant, id=a.id, other=other)
                with source.begin() as db:
                    db.execute(text(change), data)
                with target.begin() as db:
                    reject_both(db)
                with source.begin() as db:
                    db.execute(text(undo), data)

        challenge_source()
        # A snapshot taken before a concurrent activation cannot validate current ownership.
        stale = target.execution_options(isolation_level="REPEATABLE READ")
        with stale.begin() as db:
            assert db.scalar(select(organisations.c.active)) is False
            with target.begin() as other_db:
                other_db.execute(organisations.update().values(active=True))
            reject_both(db)
        with target.begin() as db:
            assert db.scalar(count) == 0
            db.execute(organisations.update().values(active=False))
        gate = Barrier(2)

        def race(_):
            with target.begin() as db:
                gate.wait(timeout=10)
                return seed.stage(db, source, history, apply=True)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(race, range(2))) == [0, 3]
        challenge_source()
        pg("pg_dump", "-Fc", "-f", "usage.dump", "usage_target")
        pg("pg_restore", "-e", "-1", "-d", "usage_copy", "usage.dump")
        for store in (target, copy):
            with store.begin() as db:
                assert seed.stage(db, source, history, apply=True) == dict(
                    source=3, matched=3, inserted=0
                )
                assert db.scalar(count) == 3
                assert (
                    db.scalar(select(func.sum(seed.TABLE.c.storage_bytes)))
                    == 3 * 2**35 + 3
                )
                assert db.scalar(select(organisations.c.active)) is False
                for table in (
                    "billing_invoices",
                    "billing_payment_events",
                    "tenant_subscriptions",
                ):
                    assert db.scalar(text(f"SELECT count(*) FROM billing.{table}")) == 0
            for fault in (
                "UPDATE billing.usage_snapshots SET tenant_id=:other WHERE id=:id",
                "DELETE FROM billing.usage_snapshots WHERE id=:id",
                "UPDATE billing.usage_snapshots SET domains=domains+1",
                "ALTER TABLE billing.billing_invoices ENABLE ROW LEVEL SECURITY",
                "UPDATE product_login.organisations SET active=true",
                "ALTER TABLE product_login.deployment DROP CONSTRAINT deployment_pkey",
                "ALTER TABLE billing.usage_snapshots ADD COLUMN extra int",
                "CREATE TABLE unreviewed(link uuid REFERENCES billing.usage_snapshots)",
            ):
                with store.begin() as db:
                    db.execute(text(fault), dict(id=a.id, other=other))
                    reject_both(db)
                    db.rollback()
        for engine in (source, target, copy):
            engine.dispose()
    print(
        "Usage v1 preserved three periods, rejected wrong owners and financial links, passed race, rollback and restore"
    )


if __name__ == "__main__":
    run()
