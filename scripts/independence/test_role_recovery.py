"""Run explicitly with disposable PostgreSQL, local security and product APIs."""

from dataclasses import replace
from time import time
from unittest.mock import patch
import secrets


def exercise(product):
    if not __debug__:
        raise RuntimeError("Assertions required")
    import pyotp
    from fastapi.testclient import TestClient
    from sqlalchemy import select, text
    from importlib import import_module
    from ithute_shared.login import ProductLogin, initialize
    from ithute_shared.login.storage import accounts
    from ithute_shared.security import ProductSecurity, initialize as setup, record
    from ithute_shared.security.storage import requests, members, events
    from .rehearse import disposable
    from . import role_recovery
    from .role_recovery import review, reconcile, review_policy, reconcile_policy
    from .test_customer_profile_seed import reject

    foreign = "security" if product != "security" else "hardware"
    with disposable() as (fresh, pg):
        source, old, granted, new, evolved = [
            fresh("roles_" + suffix)
            for suffix in ("source", "old", "granted", "new", "evolved")
        ]
        initialize(source, product)
        setup(source, product)
        factors = {n: pyotp.random_base32() for n in ("maker", "reviewer")}
        policy = ProductSecurity(
            product,
            source,
            roles={"operator": [product + ".collect"]},
            secret=lambda tenant, user, ref: factors[user],
        )
        login = ProductLogin(product, source, security=policy)
        password = secrets.token_urlsafe(32)
        for tenant in ("a", "b"):
            login.provision(
                tenant, "member", "member", [product + ".read"], password=password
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
        url = "/api/v1/" + product
        queue = url + "/tenants/a/security/requests"
        if product in {"accounting", "office", "imail"}:
            # Use the existing isolated native adapters, including simulated
            # mailbox and document providers. No external provider is contacted.
            from scripts.regression.product_login import native

            app = native(product, login)
        else:
            app = import_module("ithute_" + product).create_app(verify=login)
        with TestClient(app) as client:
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
                destination = {
                    "old": old,
                    "granted": granted,
                    "new": new,
                    "evolved": evolved,
                }[name]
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
            first = review(source, product)
            revision = "fixture.1"
            pending_policy = review_policy(policy, revision)
            assert pending_policy.history == first
            copy("old")

            def check_snapshot(engine, evidence):
                frozen = ProductSecurity(product, engine, roles=policy.roles)
                assert reconcile_policy(
                    policy,
                    frozen,
                    evidence,
                    source_revision=revision,
                    restored_revision=revision,
                ) == dict(
                    accounts=4,
                    requests=evidence.history.requests,
                    decisions=evidence.history.decisions,
                )

            check_snapshot(old, pending_policy)
            assert reconcile(source, old, first) == dict(
                accounts=4, requests=2, decisions=0
            )
            baseline = login.local("a", "member", password)["token"]
            other = login.local("b", "member", password)["token"]
            decide(key, True)
            assert login.resolve(baseline) is None
            elevated = login.local("a", "member", password)["token"]
            assert login.resolve(elevated).permissions == {
                product + ".read",
                product + ".collect",
            }
            with source.connect() as db:
                assert (
                    db.scalar(select(requests.c.status).filter_by(id=obsolete))
                    == "cancelled"
                )
            decide(propose(""), False)
            before_withdrawal = review(source, product)
            granted_policy = review_policy(policy, revision)
            assert granted_policy.history == before_withdrawal
            copy("granted")
            check_snapshot(granted, granted_policy)
            assert reconcile(source, granted, before_withdrawal)["decisions"] == 2
            assert login.resolve(elevated) is not None
            decide(propose(""), True)
            assert login.resolve(elevated) is None
            assert login.resolve(other).permissions == {product + ".read"}
            current = login.local("a", "member", password)["token"]
            assert login.resolve(current).permissions == {product + ".read"}
            latest = review(source, product)
            assert latest.requests == 4 and latest.decisions == 3
            reject(lambda: reconcile(source, old, latest))
            reject(lambda: reconcile(source, old, first))
            reject(lambda: reconcile(source, granted, latest))
            reject(lambda: reconcile(source, granted, before_withdrawal))
            assert review(granted, product) == before_withdrawal
            assert review(old, product) == first
            copy("new")
        assert reconcile(source, new, latest) == dict(
            accounts=4, requests=4, decisions=3
        )
        approved = review_policy(policy, revision)
        assert approved.history == latest
        assert approved.catalog_digest not in repr(approved)
        frozen = ProductSecurity(product, new, roles=policy.roles)

        def check(
            backup=frozen,
            evidence=approved,
            primary=policy,
            left=revision,
            right=revision,
        ):
            return reconcile_policy(
                primary, backup, evidence, source_revision=left, restored_revision=right
            )

        assert check() == dict(accounts=4, requests=4, decisions=3)
        check_snapshot(new, approved)
        # Exercise a configuration reload between history scan and readback.
        moving = ProductSecurity(product, new, roles=policy.roles)
        capture = role_recovery._capture

        def reload_policy(*args, **kwargs):
            snapshot = capture(*args, **kwargs)
            moving.roles["late"] = [product + ".read"]
            return snapshot

        with patch.object(role_recovery, "_capture", side_effect=reload_policy):
            reject(lambda: review_policy(moving, revision))
        reject(lambda: check(policy))
        reject(
            lambda: check(
                ProductSecurity(product, source.execution_options(), roles=policy.roles)
            )
        )
        reject(lambda: check(evidence=latest))
        reject(lambda: check(evidence=granted_policy))
        reject(lambda: check(evidence=pending_policy))
        reject(lambda: check(evidence=replace(approved, catalog_digest="0" * 64)))
        reject(
            lambda: check(
                evidence=replace(approved, history=replace(latest, decisions=True))
            )
        )
        reject(lambda: check(left="fixture.2"))
        reject(lambda: check(right="fixture.2"))
        reject(lambda: check(right=""))
        reject(lambda: check(right=" fixture.1"))
        reject(lambda: check(ProductSecurity(product, granted, roles=policy.roles)))
        # Even after withdrawal, the complete historical grant must be explained.
        for roles in ({}, {"operator": [product + ".read"]}):
            divergent = ProductSecurity(product, new, roles=roles)
            reject(lambda: review_policy(divergent, revision))
            reject(lambda: check(divergent))
        # Both copies can agree with one another and still violate the approved policy.
        expanded = dict(policy.roles, extra=[product + ".read"])
        expanded_source = ProductSecurity(product, source, roles=expanded)
        expanded_copy = ProductSecurity(product, new, roles=expanded)
        reject(lambda: check(expanded_copy))
        reject(lambda: check(expanded_copy, primary=expanded_source))
        bad = ProductSecurity(product, new, roles=policy.roles)
        for rights in (
            [foreign + ".read"],
            [product + ".step_up"],
            [],
            [product + ".read"] * 2,
        ):
            bad.roles["extra"] = rights
            reject(lambda: check(bad))
        assert review_policy(policy, revision) == approved
        assert review_policy(frozen, revision) == approved
        for engine, expected in ((granted, {product + ".collect"}), (new, set())):
            restored = ProductSecurity(product, engine, roles=policy.roles)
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
        reject(lambda: review(new, product))
        with new.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE product_login.security_events ENABLE TRIGGER protect_events"
                )
            )
        reject(lambda: reconcile(source, source.execution_options(), latest))
        reject(lambda: review(new, foreign))
        reject(
            lambda: review(new.execution_options(isolation_level="AUTOCOMMIT"), product)
        )
        reject(lambda: reconcile(source, new, replace(latest, digest="0" * 64)))

        def modify(query):
            with new.begin() as db:
                db.execute(query)

        modify(
            text("ALTER TABLE product_login.security_events ENABLE ROW LEVEL SECURITY")
        )
        reject(lambda: review(new, product))
        modify(
            text("ALTER TABLE product_login.security_events DISABLE ROW LEVEL SECURITY")
        )
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=[product + ".collect"])
        )
        reject(lambda: reconcile(source, new, latest))
        reject(lambda: check())
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=[product + ".read"])
        )
        assert review(new, product) == latest
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=[product + ".read", product + ".read"])
        )
        reject(lambda: review(new, product))
        modify(
            accounts.update()
            .where(accounts.c.tenant == "b")
            .values(permissions=[product + ".read"])
        )
        modify(members.update().values(version=1))
        reject(lambda: review(new, product))
        modify(members.update().values(version=2))
        modify(
            requests.update()
            .where(requests.c.id == key)
            .values(permissions=[foreign + ".read"])
        )
        reject(lambda: review(new, product))
        modify(
            requests.update()
            .where(requests.c.id == key)
            .values(permissions=[product + ".collect"])
        )
        assert review(new, product) == latest
        with new.begin() as db:
            record(db, "b", "role.approved", "reviewer", "member", key)
        reject(lambda: review(new, product))
        assert review(source, product) == latest
        with old.begin() as db:
            db.execute(
                text(
                    "ALTER TABLE product_login.security_requests DROP CONSTRAINT security_requests_pkey, ADD PRIMARY KEY (tenant, id)"
                )
            )
        reject(lambda: review(old, product))

        # The first catalog has no outstanding grant. Change its operator role,
        # then request a fresh grant through the product's own signed-in adapter.
        def role_ids():
            with source.connect() as db:
                return db.scalars(
                    select(events.c.id)
                    .where(events.c.action.like("role.%"))
                    .order_by(events.c.id)
                ).all()

        ids = role_ids()
        assert len(ids) == 7
        prior = role_recovery.RolePeriodV3(
            product,
            revision,
            ids[0],
            ids[-1],
            (("operator", (product + ".collect",)),),
            (("a", "maker"),),
            (("a", "reviewer"),),
        )
        policy.roles = {"operator": [product + ".inspect"]}
        next_revision = "fixture.2"
        with TestClient(app) as client:
            with source.connect() as db:
                account = db.scalar(
                    select(accounts.c.id).filter_by(tenant="a", subject="member")
                )
                assert not policy.role_permissions(db, account)
            endpoint = url + "/tenants/a/security/role-proposals"
            view = client.post(
                endpoint, json={"subject": "member"}, headers=maker
            ).json()
            assert view.pop("catalog") == {"operator": [product + ".inspect"]}
            fields = dict(view, role="operator", permissions=[product + ".inspect"])
            check_body = {"check_pending": fields}
            assert (
                client.post(endpoint, json=check_body, headers=maker).status_code == 409
            )
            receipt = client.post(endpoint, json=fields, headers=maker)
            assert receipt.status_code == 200
            next_request = receipt.json()["id"]
            before = review(source, product)
            for _ in range(2):
                observed = client.post(endpoint, json=check_body, headers=maker)
                assert observed.status_code == 200 and observed.json() == receipt.json()
            assert (
                client.post(endpoint, json=check_body, headers=reviewer).status_code
                == 409
            )
            assert review(source, product) == before
            decide(next_request, True)
            assert (
                client.post(endpoint, json=check_body, headers=maker).status_code == 409
            )
            assert login.resolve(current) is None
            assert login.resolve(other).permissions == {product + ".read"}
            assert login.resolve(
                login.local("a", "member", password)["token"]
            ).permissions == {
                product + ".read",
                product + ".inspect",
            }
            copy("evolved")
        ids = role_ids()
        assert len(ids) == 9
        present = replace(
            prior,
            revision=next_revision,
            first_event=ids[-2],
            last_event=ids[-1],
            roles=(("operator", (product + ".inspect",)),),
        )
        timeline = (prior, present)
        backup = ProductSecurity(
            product, evolved, roles={"operator": [product + ".inspect"]}
        )
        reject(lambda: review_policy(policy, next_revision))
        reject(lambda: review_policy(backup, next_revision))
        evidence = role_recovery.review_timeline(policy, next_revision, timeline)
        assert evidence.timeline_digest not in repr(evidence)

        def verify_periods(
            left=timeline, right=timeline, copy_policy=backup, proof=evidence
        ):
            return role_recovery.reconcile_timeline(
                policy,
                copy_policy,
                proof,
                source_revision=next_revision,
                restored_revision=next_revision,
                source_periods=left,
                restored_periods=right,
            )

        for _ in range(2):
            assert verify_periods() == dict(
                accounts=4, requests=5, decisions=4, periods=2
            )
        assert review(source, product) == review(evolved, product) == evidence.history
        with evolved.connect() as db:
            assert backup.role_permissions(db, account) == {product + ".inspect"}
        reject(lambda: verify_periods(copy_policy=policy))
        reject(
            lambda: verify_periods(
                copy_policy=ProductSecurity(
                    product, source.execution_options(), roles=policy.roles
                )
            )
        )

        # A reload of the source while the restored policy is being checked
        # must invalidate the combined review too.
        def change_during_second_capture(engine, *args, **kwargs):
            result = capture(engine, *args, **kwargs)
            if engine is evolved:
                policy.roles["late"] = [product + ".read"]
            return result

        with patch.object(
            role_recovery, "_capture", side_effect=change_during_second_capture
        ):
            reject(verify_periods)
        del policy.roles["late"]
        reject(
            lambda: verify_periods(
                copy_policy=ProductSecurity(product, granted, roles=policy.roles)
            )
        )
        reject(lambda: verify_periods(proof=approved))
        reject(lambda: verify_periods(proof=replace(evidence, periods=True)))
        reject(
            lambda: verify_periods(proof=replace(evidence, timeline_digest="0" * 64))
        )
        reject(lambda: role_recovery.review_timeline(policy, revision, timeline))
        reject(
            lambda: role_recovery.review_timeline(
                ProductSecurity(product, source, roles=expanded),
                next_revision,
                timeline,
            )
        )
        reject(lambda: role_recovery.review_timeline(policy, next_revision, (present,)))
        for bad_prior in (
            replace(prior, product=foreign),
            replace(prior, revision=next_revision),
            replace(prior, first_event=True),
            replace(prior, first_event=ids[1]),
            replace(prior, last_event=ids[-2]),
            replace(prior, roles=present.roles),
            replace(prior, roles=prior.roles * 2),
            replace(prior, roles=(("operator", (foreign + ".collect",)),)),
            replace(prior, requesters=(("b", "member"),)),
            replace(prior, reviewers=(("a", "maker"),)),
            replace(prior, reviewers=(("b", "reviewer"),)),
            replace(prior, reviewers=prior.reviewers * 2),
        ):
            reject(
                lambda: role_recovery.review_timeline(
                    policy, next_revision, (bad_prior, present)
                )
            )
        # Refuse an in-flight approval or an outstanding grant at the boundary.
        for split in (1, 3):
            moved = (
                replace(prior, last_event=ids[split - 1]),
                replace(present, first_event=ids[split]),
            )
            reject(lambda: role_recovery.review_timeline(policy, next_revision, moved))
        reject(
            lambda: verify_periods(
                right=(prior, replace(present, last_event=ids[-1] + 1))
            )
        )
        reject(
            lambda: verify_periods(right=(prior, replace(present, first_event=ids[-1])))
        )
        reject(
            lambda: verify_periods(right=(prior, replace(present, last_event=ids[-2])))
        )
        # Equally altered histories on both sides are insufficient, even for unused roles.
        for altered in (
            replace(prior, revision="fixture.0"),
            replace(prior, roles=prior.roles + (("unused", (product + ".read",)),)),
            replace(prior, reviewers=prior.reviewers + (("b", "member"),)),
        ):
            changed = (altered, present)
            assert (
                role_recovery.review_timeline(policy, next_revision, changed)
                != evidence
            )
            reject(lambda: verify_periods(right=changed))
            reject(lambda: verify_periods(left=changed, right=changed))
        assert verify_periods()["periods"] == 2
        # Reuse the original decisions and both stores. The new reviewed
        # boundary changes an unrelated definition while the member is active.
        stable = (
            replace(prior, last_event=ids[2]),
            replace(
                prior,
                revision="fixture.1a",
                first_event=ids[3],
                roles=(("observer", (product + ".read",)),) + prior.roles,
            ),
            present,
        )
        grant = role_recovery.RetainedGrantV4(
            revision,
            "fixture.1a",
            "a",
            "member",
            account,
            ids[2],
            1,
            "operator",
            (product + ".collect",),
        )
        held = (grant,)
        reject(lambda: role_recovery.review_timeline(policy, next_revision, stable))
        confirmed = role_recovery.review_continuity(policy, next_revision, stable, held)
        assert confirmed.history == evidence.history and confirmed.periods == 3
        assert confirmed.timeline_digest not in repr(confirmed)
        assert account not in repr(grant)

        def compare(
            left=held,
            right=held,
            proof=confirmed,
            changes=stable,
            restored_policy=backup,
        ):
            return role_recovery.reconcile_continuity(
                policy,
                restored_policy,
                proof,
                source_revision=next_revision,
                restored_revision=next_revision,
                source_periods=changes,
                restored_periods=changes,
                source_grants=left,
                restored_grants=right,
            )

        for _ in range(2):
            assert compare() == dict(accounts=4, requests=5, decisions=4, periods=3)
        for malformed in (
            None,
            (),
            (grant, grant),
            [grant],
            (replace(grant, tenant="b"),),
            (replace(grant, account="unrelated"),),
            (replace(grant, role="observer"),),
            (replace(grant, permissions=(product + ".read",)),),
            (replace(grant, approval_event=ids[0]),),
            (replace(grant, version=True),),
            (replace(grant, version=2),),
            (replace(grant, following=next_revision),),
        ):
            reject(lambda: compare(right=malformed))
            reject(lambda: compare(left=malformed, right=malformed))
        reject(lambda: compare(proof=evidence))
        reject(lambda: verify_periods(proof=confirmed))
        reject(lambda: compare(restored_policy=policy))
        reject(
            lambda: compare(
                restored_policy=ProductSecurity(product, granted, roles=policy.roles)
            )
        )
        reject(lambda: compare(changes=timeline))
        for wrong_roles in ((), present.roles):
            changed = (stable[0], replace(stable[1], roles=wrong_roles), present)
            reject(
                lambda: role_recovery.review_continuity(
                    policy, next_revision, changed, held
                )
            )
        # A pending request cannot cross a boundary even with grant evidence.
        split = (
            replace(stable[0], last_event=ids[3]),
            replace(stable[1], first_event=ids[4]),
            present,
        )
        reject(
            lambda: role_recovery.review_continuity(policy, next_revision, split, held)
        )
        # An identically altered intermediate catalog still fails the outside proof.
        altered = (stable[0], replace(stable[1], roles=prior.roles), present)
        assert (
            role_recovery.review_continuity(policy, next_revision, altered, held)
            != confirmed
        )
        reject(lambda: compare(changes=altered))
        assert review(source, product) == review(evolved, product) == evidence.history
        for engine in (source, old, granted, new, evolved):
            engine.dispose()
    print(
        f"{product} role recovery passed MFA, independent approval, rejection, cancellation, withdrawal, stale and cross-tenant checks, policy v2 and catalog drift, two policy periods and authority drift (v3), retained grant review (v4), pending receipt isolation",
        flush=True,
    )


def run(*, catalog=False):
    if not catalog:
        exercise("hardware")
        return
    import tomllib
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    names = tomllib.loads(path.read_text())["products"]
    if len(names) != 14:
        raise ValueError("Check the complete product catalog")
    for product in names:
        exercise(product)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog", action="store_true", help="Exercise all product adapters"
    )
    run(catalog=parser.parse_args().catalog)
