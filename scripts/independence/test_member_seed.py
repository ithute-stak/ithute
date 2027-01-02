"""Run explicitly with python -m scripts.independence.test_member_seed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Barrier
from time import time
from types import SimpleNamespace
import tomllib
from uuid import uuid4


def fixture(source):
    from sqlalchemy import text
    from .member_seed import MemberV1, RosterV1

    tenant, other = uuid4(), uuid4()
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    rows = tuple(
        MemberV1(k, uuid4(), role, now, now)
        for k, role in zip(sorted([uuid4(), uuid4()]), ("tenant_admin", "member"))
    )
    review = RosterV1(
        "identity", tenant, "Synthetic", now, now + timedelta(days=1), uuid4(), rows
    )
    with source.begin() as db:
        db.execute(text("""CREATE TABLE public.tenants(id uuid primary key, name text,
            status text, approved_at timestamptz, rejected_at timestamptz)"""))
        db.execute(
            text(
                """CREATE TABLE public.users(id uuid primary key, created_at timestamptz,
            is_active boolean, is_platform_owner boolean)"""
            )
        )
        db.execute(
            text(
                """CREATE TABLE public.tenant_memberships(id uuid primary key,
            tenant_id uuid references public.tenants(id), user_id uuid references public.users(id),
            role text, status text, created_at timestamptz, UNIQUE(tenant_id,user_id))"""
            )
        )
        for key in (tenant, other):
            db.execute(
                text(
                    "INSERT INTO public.tenants VALUES (:k,'Synthetic','active',:at,NULL)"
                ),
                {"k": key, "at": now},
            )
        for row in rows:
            db.execute(
                text("INSERT INTO public.users VALUES (:u,:at,true,false)"),
                {"u": row.user, "at": now},
            )
            db.execute(
                text(
                    "INSERT INTO public.tenant_memberships VALUES (:m,:t,:u,:r,'active',:at)"
                ),
                dict(m=row.membership, t=tenant, u=row.user, r=row.role, at=now),
            )
        db.execute(
            text(
                "INSERT INTO public.tenant_memberships VALUES (:m,:t,:u,'auditor','active',:at)"
            ),
            dict(m=uuid4(), t=other, u=rows[0].user, at=now),
        )
    return review


def negatives(source, target, review):
    from sqlalchemy import text, select
    from sqlalchemy.exc import IntegrityError
    from ithute_shared.login.storage import accounts
    from .member_seed import stage
    from .test_organisation_seed import reject

    first, last = review.rows
    with target.begin() as db:
        for change in (
            dict(product="billing"),
            dict(operator=last.user),
            dict(tenant=uuid4()),
            dict(rows=review.rows[::-1]),
            dict(rows=(first, first)),
            dict(rows=(first,)),
            dict(rows=(replace(first, role="mail_admin"), last)),
            dict(
                rows=(
                    replace(first, joined=review.captured + timedelta(seconds=1)),
                    last,
                )
            ),
            dict(captured=review.captured.replace(tzinfo=None)),
        ):
            reject(lambda: stage(db, source, replace(review, **change)))
        reject(lambda: stage(db, source, review, apply=True, operator=first.user))
        reject(lambda: stage(db, source, review, apply=1, operator=review.operator))
        reject(
            lambda: stage(
                db, source.execution_options(isolation_level="AUTOCOMMIT"), review
            )
        )
        db.execute(text("ALTER TABLE product_login.accounts ENABLE ROW LEVEL SECURITY"))
        reject(lambda: stage(db, source, review))
        db.rollback()
    for mode in ("AUTOCOMMIT", "REPEATABLE READ"):
        with target.execution_options(isolation_level=mode).begin() as db:
            reject(lambda: stage(db, source, review))
    with source.begin() as s:
        s.execute(text("ALTER TABLE public.users ENABLE ROW LEVEL SECURITY"))
    with target.begin() as db:
        reject(lambda: stage(db, source, review))
    with source.begin() as s:
        s.execute(text("ALTER TABLE public.users DISABLE ROW LEVEL SECURITY"))
        s.execute(text("UPDATE public.users SET is_platform_owner=true"))
    with target.begin() as db:
        reject(lambda: stage(db, source, review))
    with source.begin() as s:
        s.execute(text("UPDATE public.users SET is_platform_owner=false"))
        s.execute(
            text("UPDATE public.tenant_memberships SET status='suspended' WHERE id=:m"),
            dict(m=last.membership),
        )
    with target.begin() as db:
        reject(lambda: stage(db, source, review, apply=True, operator=review.operator))
    with source.begin() as s:
        s.execute(text("UPDATE public.tenant_memberships SET status='active'"))
    with target.begin() as db:
        db.execute(text("UPDATE product_login.organisations SET active=true"))
        reject(lambda: stage(db, source, review, apply=True, operator=review.operator))
        db.rollback()
    with target.begin() as db:
        db.execute(
            text(
                "ALTER TABLE product_login.security_events DISABLE TRIGGER protect_events"
            )
        )
        reject(lambda: stage(db, source, review, apply=True, operator=review.operator))
        db.rollback()
    with target.begin() as db:
        # Fail only on the second audit insert. Both account writes must roll back.
        db.execute(
            text(
                "ALTER TABLE product_login.security_events ADD CONSTRAINT fail_second CHECK(action <> 'member.staged.v1' OR id < 3)"
            )
        )
        try:
            stage(db, source, review, apply=True, operator=review.operator)
        except IntegrityError as exc:
            assert exc.orig.sqlstate == "23514"
        else:
            raise AssertionError("Expected second receipt failure")
        assert db.scalar(select(accounts.c.id)) is None
        assert stage(db, source, review)["missing"] == 2
        db.rollback()


def exercise(source, review, fresh, pg):
    from sqlalchemy import select
    from ithute_shared.login import ProductLogin, initialize, lifecycle, organisations
    from ithute_shared.login.storage import accounts, sessions
    from ithute_shared.security import ProductSecurity, initialize as secure, record
    from .member_seed import stage
    from .organisation_seed import stage as seed, snapshot
    from .test_organisation_seed import reject, check_product_pin

    product = review.product
    name = "roster_" + product
    target = fresh(name)
    initialize(target, product)
    organisations.initialize(target, product)
    lifecycle.initialize(target, product)
    secure(target, product)
    with target.begin() as db:
        reject(lambda: stage(db, source, review))
        seed(db, snapshot(source, product, [review.tenant]), apply=True)
    if product == "identity":
        negatives(source, target, review)

    def apply(db):
        return stage(db, source, review, apply=True, operator=review.operator)

    with target.begin() as db:
        assert stage(db, source, review) == dict(
            source=2, missing=2, matching=0, inserted=0
        )
        assert apply(db)["inserted"] == 2
        check_product_pin(target)
        db.rollback()
    ready = Barrier(2, timeout=15)

    def race(_):
        with target.begin() as db:
            ready.wait()
            return apply(db)["inserted"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(race, range(2))) == [0, 2]
    tenant = str(review.tenant)
    first = review.rows[0]
    with target.begin() as db:
        assert apply(db)["matching"] == 2
        for change in (
            dict(operator=uuid4()),
            dict(captured=review.captured + timedelta(seconds=1)),
        ):
            reject(lambda: stage(db, source, replace(review, **change)))
        for values in (
            dict(active=True),
            dict(permissions=[product + ".read"]),
            dict(external_id="synthetic"),
            dict(username="changed"),
        ):
            with db.begin_nested() as undo:
                db.execute(
                    accounts.update()
                    .where(accounts.c.id == first.membership.hex)
                    .values(**values)
                )
                reject(lambda: apply(db))
                undo.rollback()
        with db.begin_nested() as undo:
            from ithute_shared.security.storage import members

            db.execute(
                members.insert().values(
                    account=first.membership.hex,
                    role="reviewer",
                    permissions=[product + ".review"],
                    version=1,
                )
            )
            reject(lambda: apply(db))
            undo.rollback()
        db.execute(accounts.delete().where(accounts.c.id == first.membership.hex))
        reject(lambda: apply(db))
        db.rollback()
    with target.begin() as db:
        record(db, tenant, "member.staged.v1", target=str(first.user))
        reject(lambda: apply(db))
        db.rollback()
    pg("pg_dump", "-Fc", "-f", "roster.dump", name)
    restored = fresh("copy_" + product)
    pg("pg_restore", "--exit-on-error", "-d", "copy_" + product, "roster.dump")
    with restored.begin() as db:
        assert apply(db) == dict(source=2, missing=0, matching=2, inserted=0)
        assert db.execute(
            select(accounts.c.id, accounts.c.subject).order_by(accounts.c.id)
        ).all() == [(row.membership.hex, str(row.user)) for row in review.rows]
    issuer = "https://identity.example.invalid"
    login = ProductLogin(
        product,
        restored,
        security=ProductSecurity(product, restored),
        identity=SimpleNamespace(issuer=issuer),
        organisations=organisations.Organisations(restored, product),
    )
    for row in review.rows:
        assert (
            login.local(tenant, "staged-" + row.membership.hex, "synthetic-only")
            is None
        )
        assert login.federated(tenant, issuer, str(row.user), int(time()) + 90) is None
    with restored.begin() as db:
        assert db.scalar(select(sessions.c.account)) is None
        reject(lambda: apply(db))  # Login attempts are new history, never erase them.
    restored.dispose()
    target.dispose()


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from .rehearse import disposable
    from .test_organisation_seed import ROOT

    products = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
    assert len(products) == 14 and "identity" in products
    with disposable() as (fresh, pg):
        source = fresh("roster_source")
        review = fixture(source)
        for product in products:
            exercise(source, replace(review, product=product), fresh, pg)
        source.dispose()
    print(
        "14 inactive rosters, 28 owner mappings, rollback, competing replay, restore and denied password/SSO access passed"
    )


if __name__ == "__main__":
    run()
