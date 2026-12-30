"""Run from the repository root with python -m scripts.independence.test_organisation_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import tomllib
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Unsafe seed accepted")


def check_product_pin(target):
    """Run while the original transaction is still open, before rollback."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    with target.begin() as other:
        other.execute(text("SET LOCAL lock_timeout = '150ms'"))
        try:
            other.execute(
                text("INSERT INTO product_login.deployment (product) VALUES ('other')")
            )
        except OperationalError as error:
            assert error.orig.sqlstate == "55P03"
            other.rollback()
        else:
            raise AssertionError("Concurrent product insertion was possible")


def run():
    # Packaging discovery runs before the database dependencies are installed.
    from sqlalchemy import text, select
    from ithute_shared.login import initialize
    from ithute_shared.login.organisations import initialize as registry, organisations
    from ithute_shared.security import initialize as controls
    from ithute_shared.security.storage import events
    from .organisation_seed import stage, snapshot
    from .rehearse import disposable

    if not __debug__:
        raise RuntimeError("Assertions required")
    products = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
    company = tomllib.loads(
        (
            ROOT
            / "products/accounting/backend/src/ithute_accounting/configuration/companies.toml"
        ).read_text()
    )["companies"][0]
    assert len(products) == 14
    with disposable() as (fresh, _):
        source = fresh("seed_source")
        keys = [UUID(company["id"]), uuid4(), uuid4(), uuid4()]
        with source.begin() as db:
            db.execute(
                text(
                    """CREATE TABLE public.tenants(id uuid primary key,name varchar(150),
                status text,approved_at timestamptz,rejected_at timestamptz)"""
                )
            )
            for i, key in enumerate(keys + [uuid4()]):
                db.execute(
                    text(
                        """INSERT INTO public.tenants VALUES (:key,:name,:status,
                    CASE WHEN :pending THEN NULL ELSE now() END,CASE WHEN :rejected THEN now() END)"""
                    ),
                    dict(
                        key=key,
                        name=company["name"] if i == 0 else f"Fixture {i}",
                        status="suspended" if i == 1 else "active",
                        pending=i == 2,
                        rejected=i == 3,
                    ),
                )
        reject(lambda: snapshot(source, "billing", keys + [uuid4()]))
        reject(lambda: snapshot(source, "billing", keys + keys))
        unlocked = source.execution_options(isolation_level="AUTOCOMMIT")
        reject(lambda: snapshot(unlocked, "billing", keys))
        for product in products:
            target = fresh("seed_" + product)
            try:
                initialize(target, product)
                registry(target, product)
                controls(target, product)
                batch = snapshot(source, product, keys)
                for mode in ("REPEATABLE READ", "AUTOCOMMIT"):
                    with target.execution_options(isolation_level=mode).begin() as db:
                        reject(lambda: stage(db, batch))
                        reject(lambda: stage(db, batch, apply=True))
                with target.connect() as db:
                    tx = db.begin()
                    reject(
                        lambda: stage(db, replace(batch, product="wrong"), apply=True)
                    )
                    for change in (
                        "ALTER TABLE product_login.deployment ENABLE ROW LEVEL SECURITY",
                        "ALTER TABLE product_login.organisations DROP CONSTRAINT organisations_pkey",
                        "INSERT INTO product_login.deployment VALUES ('extra')",
                    ):
                        with db.begin_nested() as fault:
                            db.execute(text(change))
                            reject(lambda: stage(db, batch))
                            reject(lambda: stage(db, batch, apply=True))
                            assert not db.execute(select(organisations)).all()
                            assert not db.execute(select(events)).all()
                            fault.rollback()
                    plan = stage(db, batch)
                    assert plan["states"] == dict(
                        active=1, suspended=1, pending=1, rejected=1
                    )
                    assert plan["missing"] == 4 and not plan["inserted"]
                    assert stage(db, batch, apply=True)["inserted"] == 4
                    check_product_pin(target)
                    tx.rollback()
                    assert not db.execute(select(events)).all()
                    assert not db.execute(select(organisations)).all()

                def attempt(_):
                    with target.begin() as db:
                        return stage(db, batch, apply=True)["inserted"]

                with ThreadPoolExecutor(2) as pool:
                    assert sorted(pool.map(attempt, range(2))) == [0, 4]
                with target.begin() as db:
                    assert stage(db, batch, apply=True)["matching"] == 4
                    conflict = replace(
                        batch,
                        rows=(
                            replace(batch.rows[0], key=uuid4()),
                            replace(batch.rows[1], name="Conflict"),
                        ),
                    )
                    reject(lambda: stage(db, conflict, apply=True))
                    rows = db.execute(select(organisations)).all()
                    assert {UUID(x.tenant) for x in rows} == set(keys) and not any(
                        x.active for x in rows
                    )
                    assert len(db.execute(select(events)).all()) == 4
                    assert (
                        db.scalar(
                            select(organisations.c.name).filter_by(tenant=str(keys[0]))
                        )
                        == company["name"]
                    )
                    # A later run must never deactivate an already approved target.
                    db.execute(
                        organisations.update()
                        .where(organisations.c.tenant == str(keys[0]))
                        .values(active=True)
                    )
                    reject(lambda: stage(db, batch, apply=True))
                    assert db.scalar(
                        select(organisations.c.active).filter_by(tenant=str(keys[0]))
                    )
                    assert len(db.execute(select(events)).all()) == 4
                assert snapshot(source, product, keys) == batch
            finally:
                target.dispose()
        source.dispose()
    print(
        "14 product databases passed organisation seed scope, rollback, concurrency, retry and conflict checks"
    )


if __name__ == "__main__":
    run()
