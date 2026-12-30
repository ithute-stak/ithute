"""Disposable inventory tests. No infrastructure connections, agents or mail."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from threading import Barrier
from uuid import uuid4


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from sqlalchemy import select, text
    from sqlalchemy.exc import IntegrityError
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_operations import storage as ops
    from ithute_hardware import storage as hw
    from .asset_seed import RetirementV1, snapshot, stage, DEPENDENCIES
    from .test_customer_profile_seed import reject
    from .test_organisation_seed import check_product_pin
    from .rehearse import disposable

    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    server, tenant, allocation, creator, operator, reviewer, other = [
        uuid4() for _ in range(7)
    ]
    approved = RetirementV1(
        "operations",
        uuid4(),
        reviewer,
        tenant,
        "Synthetic",
        server,
        allocation,
        creator,
        "Fixture",
        "unused.invalid",
        "test",
        ("application",),
        (75, 80, 70, 15),
        now,
        now,
        now + timedelta(hours=1),
    )
    retired = replace(
        approved, product="hardware", review=uuid4(), equipment=uuid4(), tag="TEST-1"
    )
    params = dict(s=server, t=tenant, a=allocation, u=creator, now=now, other=other)
    with disposable() as (fresh, pg):
        source = fresh("assets_source")
        assert len(DEPENDENCIES) == 18 and len(set(DEPENDENCIES)) == 18
        with source.begin() as db:
            db.execute(text("""
                CREATE TABLE users(id uuid PRIMARY KEY,is_active boolean,created_at timestamptz);
                CREATE TABLE tenants(id uuid PRIMARY KEY,name text,status text,approved_at timestamptz,
                                     rejected_at timestamptz);
                CREATE TABLE infrastructure_servers(id uuid PRIMARY KEY,name text,hostname text UNIQUE,
                  region text,roles_json text,status text,public_ip text,provider text,notes text,
                  mail_node_id uuid,hosting_node_id uuid,cpu_alert_percent integer,memory_alert_percent integer,
                  disk_alert_percent integer,offline_alert_minutes integer,created_by_user_id uuid REFERENCES users,
                  created_at timestamptz,updated_at timestamptz);
                CREATE TABLE tenant_infrastructure_allocations(id uuid PRIMARY KEY,tenant_id uuid REFERENCES tenants,
                  server_id uuid REFERENCES infrastructure_servers ON DELETE CASCADE,active boolean,
                  source text,notes text,created_by_user_id uuid REFERENCES users,updated_by_user_id uuid REFERENCES users,
                  created_at timestamptz,updated_at timestamptz,UNIQUE(tenant_id,server_id));
            """))
            for table in sorted({t for t, _ in DEPENDENCIES}):
                cols = ", ".join(
                    f"{column} uuid REFERENCES infrastructure_servers ON DELETE CASCADE"
                    for name, column in DEPENDENCIES
                    if name == table
                )
                db.execute(text(f"CREATE TABLE {table}(id uuid primary key,{cols})"))
            db.execute(text("INSERT INTO users VALUES (:u,true,:now)"), params)
            db.execute(
                text(
                    "INSERT INTO tenants VALUES (:t,'Synthetic','active',:now,NULL),(:other,'Other','active',:now,NULL)"
                ),
                params,
            )
            db.execute(
                text("""INSERT INTO infrastructure_servers VALUES
               (:s,'Fixture','unused.invalid','test','["application"]','disabled',NULL,NULL,NULL,
                NULL,NULL,75,80,70,15,:u,:now,:now)"""),
                params,
            )
            db.execute(
                text("""INSERT INTO tenant_infrastructure_allocations VALUES
                (:a,:t,:s,false,'manual',NULL,:u,:u,:now,:now)"""),
                params,
            )
        for unit in (approved, retired):
            assert snapshot(source, unit) == unit
            for drift in (
                dict(tenant=other),
                dict(creator=reviewer),
                dict(reviewer=creator),
                dict(allocation=uuid4()),
                dict(hostname="different.invalid"),
                dict(reviewed=now - timedelta(seconds=1)),
                dict(thresholds=(75, 80, 70, 20)),
            ):
                reject(lambda: snapshot(source, replace(unit, **drift)))
        reject(
            lambda: snapshot(
                source.execution_options(isolation_level="AUTOCOMMIT"), approved
            )
        )
        reject(lambda: snapshot(source, replace(retired, equipment=None)))
        reject(lambda: snapshot(source, replace(approved, tag="TEST")))

        def change(statement):
            with source.begin() as db:
                db.execute(text(statement), params)

        for table, column in DEPENDENCIES:
            change(f"INSERT INTO {table}(id,{column}) VALUES (:other,:s)")
            reject(lambda: snapshot(source, approved))
            reject(lambda: snapshot(source, retired))
            change(f"DELETE FROM {table} WHERE id=:other")
        for fault, undo in (
            (
                "UPDATE infrastructure_servers SET status='active'",
                "UPDATE infrastructure_servers SET status='disabled'",
            ),
            (
                "UPDATE infrastructure_servers SET hosting_node_id=:other",
                "UPDATE infrastructure_servers SET hosting_node_id=NULL",
            ),
            (
                "UPDATE tenant_infrastructure_allocations SET active=true",
                "UPDATE tenant_infrastructure_allocations SET active=false",
            ),
            (
                "INSERT INTO tenant_infrastructure_allocations VALUES (:other,:other,:s,false,'manual',NULL,:u,:u,:now,:now)",
                "DELETE FROM tenant_infrastructure_allocations WHERE id=:other",
            ),
            (
                "ALTER TABLE hardware_incidents ENABLE ROW LEVEL SECURITY",
                "ALTER TABLE hardware_incidents DISABLE ROW LEVEL SECURITY",
            ),
            (
                "CREATE TABLE unseen(server_id uuid REFERENCES infrastructure_servers)",
                "DROP TABLE unseen",
            ),
        ):
            change(fault)
            reject(lambda: snapshot(source, approved))
            change(undo)
            assert snapshot(source, approved) == approved

        for unit, m, record, wrong in (
            (approved, ops, ops.Server, retired),
            (retired, hw, hw.Equipment, approved),
        ):
            name = "asset_" + unit.product
            target = fresh(name)
            restored = fresh(name + "_restore")
            initialize(target, unit.product)
            registry(target, unit.product)
            m.initialize(target)

            def apply(db):
                return stage(db, source, unit, apply=True, operator=operator)

            with target.begin() as db:
                reject(lambda: apply(db))
                db.execute(
                    organisations.insert().values(
                        tenant=str(tenant), name=unit.company, active=False
                    )
                )
                db.execute(m.Account.__table__.insert().values(tenant_id=tenant))
            with target.begin() as db:
                reject(lambda: stage(db, source, wrong, apply=True, operator=operator))
                for actor in (None, reviewer, creator):
                    reject(lambda: stage(db, source, unit, apply=True, operator=actor))
                assert stage(db, source, unit) == dict(source=1, matching=0, inserted=0)
                assert apply(db)["inserted"] == 1
                check_product_pin(target)
                db.rollback()
            with target.begin() as db:
                assert not db.execute(select(record.id)).all()
                assert not db.execute(select(m.Audit.id)).all()
                db.execute(organisations.update().values(active=True))
                reject(lambda: apply(db))
                db.rollback()
            with target.begin() as db:
                db.execute(text(f"ALTER TABLE {unit.product}.audit ADD CHECK (false)"))
                try:
                    apply(db)
                except IntegrityError:
                    assert not db.execute(select(record.id)).all()
                else:
                    raise AssertionError("Audit failure accepted")
                db.rollback()
            gate = Barrier(2)

            def attempt(_):
                with target.begin() as db:
                    gate.wait(timeout=10)
                    return apply(db)["inserted"]

            with ThreadPoolExecutor(2) as pool:
                assert sorted(pool.map(attempt, range(2))) == [0, 1]

            # A second operator must not get an exact-replay result while
            # an authorised retry of the same record succeeds.
            def retry(actor):
                with target.begin() as db:
                    gate.wait(timeout=10)
                    if actor == operator:
                        return apply(db)["matching"]
                    reject(lambda: stage(db, source, unit, apply=True, operator=actor))
                    return 0

            with ThreadPoolExecutor(2) as pool:
                assert list(pool.map(retry, (operator, other))) == [1, 0]
            pg("pg_dump", "-Fc", "-f", name + ".dump", name)
            pg("pg_restore", "-e", "-1", "-d", name + "_restore", name + ".dump")
            for engine in (target, restored):
                with engine.begin() as db:
                    reject(
                        lambda: stage(db, source, unit, apply=True, operator=uuid4())
                    )
                    assert apply(db) == dict(source=1, matching=1, inserted=0)
                    row = db.execute(select(record.__table__)).mappings().one()
                    assert row["tenant_id"] == tenant
                    if unit.product == "operations":
                        assert row["id"] == server and row["status"] == "disabled"
                        assert not row["public_ip"] and not row["notes"]
                    else:
                        assert (
                            row["id"] == unit.equipment
                            and row["server_id"] == server
                            and row["retired"]
                        )
                    assert db.execute(
                        select(m.Audit.actor, m.Audit.reference)
                    ).one() == (operator, unit.review)
                    reject(
                        lambda: stage(
                            db,
                            source,
                            replace(unit, review=uuid4()),
                            apply=True,
                            operator=operator,
                        )
                    )
                    reject(lambda: stage(db, source, replace(unit, reviewer=other)))
                    with db.begin_nested() as drift:
                        db.execute(m.Audit.__table__.update().values(actor=other))
                        reject(lambda: apply(db))
                        drift.rollback()
                    if unit.product == "operations":
                        with db.begin_nested() as drift:
                            db.execute(
                                text(
                                    "ALTER TABLE operations.reviews DROP CONSTRAINT reviews_pkey, ADD PRIMARY KEY (request_id,server_id)"
                                )
                            )
                            reject(lambda: apply(db))
                            drift.rollback()
                    with db.begin_nested() as drift:
                        db.execute(m.Account.__table__.insert().values(tenant_id=other))
                        db.execute(record.__table__.update().values(tenant_id=other))
                        reject(lambda: apply(db))
                        drift.rollback()
                    with db.begin_nested() as drift:
                        db.execute(m.Audit.__table__.delete())
                        reject(lambda: apply(db))
                        drift.rollback()
                    assert db.scalar(select(organisations.c.active)) is False
                engine.dispose()
        source.dispose()
    print(
        "Disabled Operations and retired Hardware passed 18 dependency vetoes, tenant checks, concurrent replay, audit rollback and restored comparison"
    )


if __name__ == "__main__":
    run()
