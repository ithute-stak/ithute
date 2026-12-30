"""Run explicitly with disposable PostgreSQL, local security and the Hardware API."""

from dataclasses import replace
from time import time
from unittest.mock import patch
import secrets


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    import pyotp
    from fastapi.testclient import TestClient
    from sqlalchemy import select, text
    from ithute_hardware import create_app
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.login.storage import accounts
    from ithute_shared.security import ProductSecurity, initialize as setup, record
    from ithute_shared.security.storage import requests, members
    from .rehearse import disposable
    from .role_recovery import review, reconcile
    from .test_customer_profile_seed import reject

    with disposable() as (fresh, pg):
        source, old, granted, new = [
            fresh("roles_" + suffix) for suffix in ("source", "old", "granted", "new")
        ]
        initialize(source, "hardware")
        setup(source, "hardware")
        factors = {n: pyotp.random_base32() for n in ("maker", "reviewer")}
        policy = ProductSecurity(
            "hardware",
            source,
            roles={"operator": ["hardware.collect"]},
            secret=lambda tenant, user, ref: factors[user],
        )
        login = ProductLogin("hardware", source, security=policy)
        password = secrets.token_urlsafe(32)
        for tenant in ("a", "b"):
            login.provision(
                tenant, "member", "member", ["hardware.read"], password=password
            )
        for user in factors:
            login.provision(
                "a",
                user,
                user,
                ["guard.audit", "guard.request", "guard.review"],
                password=password,
            )
            policy.enroll("a", user, user)
        url = "/api/v1/hardware"
        queue = url + "/tenants/a/security/requests"
        with TestClient(create_app(verify=login)) as client:
            now = int(time())

            def headers(user):
                with patch("ithute_shared.security.time", return_value=now):
                    result = client.post(
                        url + "/auth/login",
                        json=dict(
                            tenant="a",
                            username=user,
                            password=password,
                            code=pyotp.TOTP(factors[user]).at(now),
                        ),
                    )
                assert result.status_code == 200
                return {"Authorization": "Bearer " + result.json()["token"]}

            maker = headers("maker")
            reviewer = headers("reviewer")

            def propose(role):
                response = client.post(
                    queue, json=dict(subject="member", role=role), headers=maker
                )
                assert response.status_code == 201
                return response.json()["id"]

            def decide(key, value):
                path = queue + "/" + key + "/decision"
                assert (
                    client.post(
                        path, json={"approve": value}, headers=maker
                    ).status_code
                    == 403
                )
                assert (
                    client.post(
                        path, json={"approve": value}, headers=reviewer
                    ).status_code
                    == 200
                )
                assert (
                    client.post(
                        path, json={"approve": value}, headers=reviewer
                    ).status_code
                    == 409
                )

            def copy(name):
                # Only the dedicated synthetic decision store is under test.
                # Restore its schema without credentials or session material.
                destination = {"old": old, "granted": granted, "new": new}[name]
                pg(
                    "pg_dump",
                    "-Fc",
                    "-f",
                    name + ".dump",
                    "--exclude-table-data=product_login.accounts",
                    "--exclude-table-data=product_login.sessions",
                    "--exclude-table-data=product_login.flows",
                    "--exclude-table-data=product_login.security_factors",
                    "--exclude-table-data=product_login.security_devices",
                    "roles_source",
                )
                pg("pg_restore", "-e", "-1", "-d", "roles_" + name, name + ".dump")
                with source.connect() as src, destination.begin() as dst:
                    for row in src.execute(
                        select(
                            accounts.c.id,
                            accounts.c.tenant,
                            accounts.c.subject,
                            accounts.c.active,
                            accounts.c.permissions,
                        )
                    ).mappings():
                        dst.execute(accounts.insert().values(**row, username=row["id"]))
                    assert not dst.scalar(text("""
                        SELECT EXISTS(SELECT FROM product_login.sessions)
                            OR EXISTS(SELECT FROM product_login.flows)
                            OR EXISTS(SELECT FROM product_login.security_factors)
                            OR EXISTS(SELECT FROM product_login.security_devices)
                            OR EXISTS(SELECT FROM product_login.accounts
                                      WHERE digest IS NOT NULL OR salt IS NOT NULL)
                    """))

            key = propose("operator")
            obsolete = propose("operator")
            first = review(source, "hardware")
            copy("old")
            assert reconcile(source, old, first) == dict(
                accounts=4, requests=2, decisions=0
            )
            decide(key, True)
            with source.connect() as db:
                assert (
                    db.scalar(select(requests.c.status).filter_by(id=obsolete))
                    == "cancelled"
                )
            decide(propose(""), False)
            before_withdrawal = review(source, "hardware")
            copy("granted")
            assert reconcile(source, granted, before_withdrawal)["decisions"] == 2
            decide(propose(""), True)
            latest = review(source, "hardware")
            assert latest.requests == 4 and latest.decisions == 3
            reject(lambda: reconcile(source, old, latest))
            reject(lambda: reconcile(source, old, first))
            reject(lambda: reconcile(source, granted, latest))
            reject(lambda: reconcile(source, granted, before_withdrawal))
            assert review(granted, "hardware") == before_withdrawal
            assert review(old, "hardware") == first
            copy("new")
        assert reconcile(source, new, latest) == dict(
            accounts=4, requests=4, decisions=3
        )
        for engine, expected in ((granted, {"hardware.collect"}), (new, set())):
            restored = ProductSecurity("hardware", engine, roles=policy.roles)
            with engine.connect() as db:
                for tenant in ("a", "b"):
                    member = db.execute(
                        select(accounts.c.id).filter_by(tenant=tenant, subject="member")
                    ).scalar_one()
                    assert restored.role_permissions(db, member) == (
                        expected if tenant == "a" else set()
                    )
        reject(lambda: reconcile(source, source, latest))
        reject(lambda: reconcile(source, new, replace(latest, decisions=True)))
        assert latest.digest not in repr(latest)
        with new.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE product_login.security_events DISABLE TRIGGER protect_events"
                )
            )
        reject(lambda: review(new, "hardware"))
        with new.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE product_login.security_events ENABLE TRIGGER protect_events"
                )
            )
        reject(lambda: reconcile(source, source.execution_options(), latest))
        reject(lambda: review(new, "security"))
        reject(
            lambda: review(
                new.execution_options(isolation_level="AUTOCOMMIT"), "hardware"
            )
        )
        reject(lambda: reconcile(source, new, replace(latest, digest="0" * 64)))

        def modify(query):
            with new.begin() as db:
                db.execute(query)

        modify(
            text("ALTER TABLE product_login.security_events ENABLE ROW LEVEL SECURITY")
        )
        reject(lambda: review(new, "hardware"))
        modify(
            text("ALTER TABLE product_login.security_events DISABLE ROW LEVEL SECURITY")
        )
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=["hardware.collect"])
        )
        reject(lambda: reconcile(source, new, latest))
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=["hardware.read"])
        )
        assert review(new, "hardware") == latest
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=["hardware.read", "hardware.read"])
        )
        reject(lambda: review(new, "hardware"))
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=["hardware.read"])
        )
        modify(members.update().values(version=1))
        reject(lambda: review(new, "hardware"))
        modify(members.update().values(version=2))
        modify(
            requests.update()
            .where(requests.c.id == key)
            .values(permissions=["security.read"])
        )
        reject(lambda: review(new, "hardware"))
        modify(
            requests.update()
            .where(requests.c.id == key)
            .values(permissions=["hardware.collect"])
        )
        assert review(new, "hardware") == latest
        with new.begin() as db:
            record(db, "b", "role.approved", "reviewer", "member", key)
        reject(lambda: review(new, "hardware"))
        assert review(source, "hardware") == latest
        with old.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE product_login.security_requests DROP CONSTRAINT security_requests_pkey, ADD PRIMARY KEY (tenant, id)"
                )
            )
        reject(lambda: review(old, "hardware"))
        for engine in (source, old, granted, new):
            engine.dispose()
    print(
        "Role recovery passed MFA, independent approval, rejection, cancellation, withdrawal, stale and cross-tenant checks"
    )


if __name__ == "__main__":
    run()
