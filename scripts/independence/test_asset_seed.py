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
        # Reuse only the synthetic source. The v1 targets stay independent.
        from .asset_seed import RetiredInventoryV2, stage_inventory
        from .test_customer_profile_seed import check_visibility
        from .rehearse import snapshot as contents

        second = replace(
            approved,
            server=uuid4(),
            allocation=uuid4(),
            creator=uuid4(),
            review=uuid4(),
            hostname="second.invalid",
            name="Second",
        )
        with source.begin() as db:
            fields = dict(
                s=second.server,
                a=second.allocation,
                u=second.creator,
                t=tenant,
                now=now,
            )
            db.execute(text("INSERT INTO users VALUES (:u,true,:now)"), fields)
            db.execute(
                text("""INSERT INTO infrastructure_servers VALUES
                (:s,'Second','second.invalid','test','["application"]','disabled',
                 NULL,NULL,NULL,NULL,NULL,75,80,70,15,:u,:now,:now)"""),
                fields,
            )
            db.execute(
                text("""INSERT INTO tenant_infrastructure_allocations VALUES
                (:a,:t,:s,false,'manual',NULL,:u,:u,:now,:now)"""),
                fields,
            )
        original = contents(source)
        for first, sibling, m, record in (
            (approved, second, ops, ops.Server),
            (
                retired,
                replace(
                    second,
                    product="hardware",
                    equipment=uuid4(),
                    review=uuid4(),
                    tag="TEST-2",
                ),
                hw,
                hw.Equipment,
            ),
        ):
            batch = RetiredInventoryV2((first, sibling), operator)
            reverse = replace(batch, units=(sibling, first))
            name = "inventory_" + first.product
            target = fresh(name)
            backup = fresh(name + "_copy")
            initialize(target, first.product)
            registry(target, first.product)
            m.initialize(target)
            with target.begin() as db:
                db.execute(
                    organisations.insert().values(
                        tenant=str(tenant), name=first.company, active=False
                    )
                )
                db.execute(m.Account.__table__.insert().values(tenant_id=tenant))
            empty = contents(target)

            def save(db, selected=batch):
                return stage_inventory(
                    db, source, selected, apply=True, operator=operator
                )

            def capture(candidate):
                with target.begin() as db:
                    return stage_inventory(db, candidate, batch)

            check_visibility(
                source,
                target,
                capture,
                lambda db: stage_inventory(db, source, batch),
                save,
            )
            assert contents(target) == empty
            with target.begin() as db:
                assert stage_inventory(db, source, batch) == dict(
                    source=2, matching=0, inserted=0
                )
                for bad in (
                    (first,),
                    (first, first),
                    (first, replace(sibling, tenant=other)),
                    (first, replace(sibling, review=first.review)),
                    (first, replace(sibling, reviewer=first.creator)),
                    (first, replace(sibling, creator=operator)),
                    (first, replace(sibling, name="Changed")),
                    (first, replace(sibling, product="billing")),
                ):
                    reject(lambda: save(db, replace(batch, units=bad)))
                if first.product == "hardware":
                    reject(
                        lambda: save(
                            db,
                            replace(
                                batch, units=(first, replace(sibling, tag=first.tag))
                            ),
                        )
                    )
                reject(
                    lambda: stage_inventory(
                        db, source, batch, apply=True, operator=other
                    )
                )
                assert save(db)["inserted"] == 2
                db.rollback()
            assert contents(target) == empty

            # Reject a late audit insert and retain neither inventory item.
            with target.begin() as db:
                db.execute(
                    text(
                        f"ALTER TABLE {first.product}.audit ADD CHECK (reference <> "
                        f"'{batch.ordered()[-1].review}'::uuid)"
                    )
                )
                try:
                    save(db)
                except IntegrityError:
                    assert not db.execute(select(record.id)).all()
                    assert not db.execute(select(m.Audit.id)).all()
                else:
                    raise AssertionError("Accepted incomplete inventory audit")
                db.rollback()
            assert contents(target) == empty

            barrier = Barrier(2)

            def race(selected):
                with target.begin() as db:
                    barrier.wait(timeout=10)
                    return save(db, selected)["inserted"]

            with ThreadPoolExecutor(2) as pool:
                assert sorted(pool.map(race, (batch, reverse))) == [0, 2]
            state = contents(target)
            pg("pg_dump", "-Fc", "-f", name + ".dump", name)
            pg("pg_restore", "-e", "-1", "-d", name + "_copy", name + ".dump")
            for engine in (target, backup):
                assert contents(engine) == state
                with engine.begin() as db:
                    assert save(db, reverse) == dict(source=2, matching=2, inserted=0)
                    assert stage_inventory(db, source, batch)["matching"] == 2
                    reject(
                        lambda: stage_inventory(
                            db, source, replace(batch, operator=other)
                        )
                    )
                    reject(lambda: stage(db, source, first))
                    reject(
                        lambda: save(
                            db,
                            replace(
                                batch, units=(first, replace(sibling, review=uuid4()))
                            ),
                        )
                    )
                    with db.begin_nested() as extra:
                        table = record.__table__
                        copy = dict(db.execute(select(table).limit(1)).mappings().one())
                        copy["id"] = uuid4()
                        if first.product == "hardware":
                            copy.update(server_id=uuid4(), tag="OUTSIDE")
                        else:
                            copy["hostname"] = "outside.invalid"
                        db.execute(table.insert().values(**copy))
                        reject(lambda: stage_inventory(db, source, batch))
                        reject(lambda: save(db))
                        extra.rollback()
                    with db.begin_nested() as partial:
                        fk = (
                            m.Audit.server_id
                            if first.product == "operations"
                            else m.Audit.equipment_id
                        )
                        key = sibling.equipment or sibling.server
                        db.execute(m.Audit.__table__.delete().where(fk == key))
                        db.execute(record.__table__.delete().where(record.id == key))
                        reject(lambda: stage_inventory(db, source, batch))
                        reject(lambda: save(db))
                        assert db.execute(select(record.id)).all() == [
                            (first.equipment or first.server,)
                        ]
                        partial.rollback()
                assert contents(engine) == state
                engine.dispose()
            assert contents(source) == original
        print(
            "Two-creator retired inventories passed completeness, rollback, concurrent replay and restore for Operations and Hardware"
        )
        source.dispose()
    print(
        "Disabled Operations and retired Hardware passed 18 dependency vetoes, tenant checks, concurrent replay, audit rollback and restored comparison"
    )


if __name__ == "__main__":
    run()
