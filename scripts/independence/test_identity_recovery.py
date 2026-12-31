"""Exercise offline Identity reconciliation with synthetic tenants and local issuers."""

from dataclasses import replace
from pathlib import Path
import secrets
from time import time
import tomllib
from types import SimpleNamespace
from unittest.mock import patch


def exercise(product, fresh, pg):
    from sqlalchemy import select, text
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.login.storage import accounts, flows
    from ithute_shared.security import ProductSecurity, initialize as secure, record
    from ithute_shared.security.storage import devices
    from .identity_recovery import BindingV1, IdentityHistoryV1, reconcile
    from .test_customer_profile_seed import reject

    name = "links_" + product
    source = fresh(name)
    initialize(source, product)
    secure(source, product)
    issuer = "https://identity.example.invalid"
    login = ProductLogin(
        product,
        source,
        security=ProductSecurity(product, source),
        identity=SimpleNamespace(issuer=issuer),
    )
    password = secrets.token_urlsafe(32)
    for tenant in ("a", "b"):
        login.provision(
            tenant,
            "member",
            "member",
            [product + ".read"],
            external_id="external",
            password=password if tenant == "a" else None,
        )
    login.provision("b", "other", "other", [], password=secrets.token_urlsafe(32))
    with source.connect() as db:
        # Use only the generated fixture IDs to prepare the independent expectation.
        keys = {
            (r.tenant, r.subject): r.id
            for r in db.execute(
                select(accounts.c.tenant, accounts.c.subject, accounts.c.id)
            )
        }
    first = BindingV1(keys["a", "member"], "a", "member", True, "linked", "external")
    second = BindingV1(keys["b", "member"], "b", "member", True, "linked", "external")
    local = BindingV1(keys["b", "other"], "b", "other", True, "local", None)
    now = int(time())
    original = IdentityHistoryV1(product, issuer, now, (first, second, local), ())

    def copy(suffix):
        destination = fresh(name + suffix)
        # Restore schema and synthetic history, excluding all authentication material.
        pg(
            "pg_dump",
            "-Fc",
            "-f",
            suffix + ".dump",
            "--exclude-table-data=product_login.accounts",
            "--exclude-table-data=product_login.sessions",
            "--exclude-table-data=product_login.flows",
            "--exclude-table-data=product_login.security_factors",
            "--exclude-table-data=product_login.security_devices",
            name,
        )
        pg("pg_restore", "-e", "-1", "-d", name + suffix, suffix + ".dump")
        with source.connect() as src, destination.begin() as db:
            for row in src.execute(
                select(
                    accounts.c.id,
                    accounts.c.tenant,
                    accounts.c.subject,
                    accounts.c.active,
                    accounts.c.permissions,
                    accounts.c.issuer,
                    accounts.c.external_id,
                )
            ).mappings():
                db.execute(accounts.insert().values(**row, username=row["id"]))
            assert not db.scalar(
                text(
                    "SELECT EXISTS(SELECT FROM product_login.accounts WHERE digest IS NOT NULL OR salt IS NOT NULL)"
                )
            )
        return destination

    old = copy("old")
    assert reconcile(source, old, original) == dict(
        accounts=3, links=2, withdrawals=0, events=0
    )
    assert login.federated("a", issuer, "external", now + 300)
    reject(lambda: reconcile(source, old, original))
    with patch("ithute_shared.security.time", return_value=now):
        assert login.revoke_federated("a", issuer, "external")
        assert not login.revoke_federated("a", issuer, "external")
        assert login.unlink_identity("a", "member", issuer, "external")
        assert not login.unlink_identity("a", "member", issuer, "external")
    assert login.federated("a", issuer, "external", now + 300) is None
    expected = replace(
        original,
        bindings=(replace(first, state="withdrawn", external=None), second, local),
        events=(
            (4, "a", "member", "identity.logout", now),
            (5, "a", "member", "identity.unlinked", now),
        ),
    )
    reject(lambda: reconcile(source, old, expected))
    reject(lambda: reconcile(source, old, original))
    new = copy("new")
    counts = dict(accounts=3, links=1, withdrawals=1, events=2)
    assert reconcile(source, new, expected) == counts
    for changed in (
        dict(issuer="https://other.example.invalid"),
        dict(issuer=issuer + "/path"),
        dict(product="foreign"),
        dict(cutoff=now - 1),
        dict(events=expected.events[1:]),
        dict(events=expected.events[::-1]),
        dict(bindings=expected.bindings[:-1]),
        dict(bindings=expected.bindings + (first,)),
        dict(bindings=original.bindings),
    ):
        reject(lambda: reconcile(source, new, replace(expected, **changed)))
    reject(
        lambda: reconcile(
            source, new.execution_options(isolation_level="AUTOCOMMIT"), expected
        )
    )
    reject(lambda: reconcile(source, source.execution_options(), expected))
    # The same stale binding on both sides is still a mismatch.
    for engine in (source, new):
        with engine.begin() as db:
            db.execute(
                accounts.update()
                .where(accounts.c.id == first.account)
                .values(issuer=issuer, external_id="external")
            )
    reject(lambda: reconcile(source, new, expected))
    for engine in (source, new):
        with engine.begin() as db:
            db.execute(
                accounts.update()
                .where(accounts.c.id == first.account)
                .values(issuer=None, external_id=None)
            )
    for change, undo in (
        (
            devices.insert().values(
                id="fixture",
                fingerprint="fixture",
                account=first.account,
                issued=now,
                device="test",
                method="sso",
                verified=now,
            ),
            devices.delete().where(devices.c.id == "fixture"),
        ),
        (
            accounts.update()
            .where(accounts.c.id == second.account)
            .values(active=False),
            accounts.update()
            .where(accounts.c.id == second.account)
            .values(active=True),
        ),
        (
            accounts.update()
            .where(accounts.c.id == local.account)
            .values(issuer=issuer),
            accounts.update().where(accounts.c.id == local.account).values(issuer=None),
        ),
        (
            text("ALTER TABLE product_login.sessions ENABLE ROW LEVEL SECURITY"),
            text("ALTER TABLE product_login.sessions DISABLE ROW LEVEL SECURITY"),
        ),
        (
            flows.insert().values(
                state="fixture",
                binding="synthetic",
                tenant="a",
                nonce="fixture",
                verifier="fixture",
                expires=now,
                issuer=issuer,
                client="fixture",
            ),
            flows.delete().where(flows.c.state == "fixture"),
        ),
    ):
        with new.begin() as db:
            db.execute(change)
        reject(lambda: reconcile(source, new, expected))
        with new.begin() as db:
            db.execute(undo)
    assert reconcile(source, new, expected) == counts
    with new.begin() as db:
        record(db, "b", "identity.unlinked", target="member")
    reject(lambda: reconcile(source, new, expected))
    # A separate clean restoration must preserve the actual product decisions.
    recovered = copy("reopen")
    assert reconcile(source, recovered, expected) == counts
    from .test_logout_recovery import exercise_receipts

    exercise_receipts(source, copy, expected)
    reopened = ProductLogin(
        product,
        recovered,
        security=ProductSecurity(product, recovered),
        identity=SimpleNamespace(issuer=issuer),
    )
    assert reopened.federated("a", issuer, "external", now + 300) is None
    assert reopened.federated("b", issuer, "external", now + 300)
    assert (
        reopened.federated(
            "b", "https://foreign.example.invalid", "external", now + 300
        )
        is None
    )
    recovered.dispose()
    assert login.local("a", "member", password)
    assert login.federated("b", issuer, "external", now + 300)
    for engine in (source, old, new):
        engine.dispose()
    print(
        product,
        "Identity link, logout, withdrawal, stale restore and other tenant passed",
        flush=True,
    )


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    from .rehearse import disposable
    from .test_logout_events import exercise_events

    products = tomllib.loads(
        (Path(__file__).resolve().parents[2] / "products/catalog.toml").read_text()
    )["products"]
    assert len(products) == 14
    with disposable() as (fresh, pg):
        for product in products:
            exercise(product, fresh, pg)
        exercise_events(products, fresh)


if __name__ == "__main__":
    run()
