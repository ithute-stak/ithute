"""Complete disposable Office owner, login and encrypted-version recovery.

Runs only with its own ephemeral database cluster and loopback application.
All reviewed owner mappings, document content and credentials are synthetic.
No existing URL, external identity, real provider or key export is accepted.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from secrets import token_hex, token_urlsafe
from threading import Barrier
from time import time
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from httpx import Client
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from ithute_office import create_app
from ithute_office.cloud import KEEP, OwnerBindingV1, OwnerDirectory, initialize_owner_directory, stage_reviewed_bindings
from ithute_office.cloud.database import initialize as init_versions
from ithute_office.configuration import OfficeStorageSettings
from ithute_office.cloud.recovery import LibraryV1, SealedLibraryV1, frozen_library, history_digest, verify_restore
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as init_login
from ithute_shared.security import ProductSecurity, initialize as init_security

from scripts.independence.measure_tenant_sessions import _loopback
from scripts.independence.fixture_login import configured_fixture_login
from scripts.independence.office_revision_delta import verify_revision_delta
from scripts.independence.rehearse import disposable, snapshot
from scripts.independence.workload_archive import validate_partial_snapshot
from . import office_native_workload as workload

PRODUCT = "office"
AS, AR, AP = "office_auth_source", "office_auth_restore", "office_auth_partial"
DS, DR, DP = "office_versions_source", "office_versions_restore", "office_versions_partial"
KINDS = ("docx", "xlsx", "pptx")


def raw_rows(engine):
    with engine.connect() as db:
        return tuple(tuple(row) for row in db.execute(text("""
            SELECT owner, document, revision, kind, created, title, payload
            FROM public.imail_office_versions
            ORDER BY owner, document, revision
        """)))


def rejected(call, exception=ValueError):
    try:
        call()
    except exception:
        return
    raise AssertionError("Unapproved Office operation succeeded")


def role_engines(auth, versions, *, secured):
    """Separate read-only owner lookup, local login and document runtime."""
    rules = {
        "office_directory_fixture": (auth, [
            "GRANT USAGE ON SCHEMA office_ownership TO {role}",
            "GRANT SELECT ON ALL TABLES IN SCHEMA office_ownership TO {role}",
        ]),
        "office_login_fixture": (auth, [
            "GRANT USAGE ON SCHEMA product_login TO {role}",
            "GRANT SELECT ON ALL TABLES IN SCHEMA product_login TO {role}",
            "GRANT UPDATE (failures,retry) ON product_login.accounts TO {role}",
            "GRANT INSERT, DELETE ON product_login.sessions TO {role}",
            "GRANT UPDATE (expires) ON product_login.sessions TO {role}",
        ]),
        "office_documents_fixture": (versions, [
            "GRANT USAGE ON SCHEMA public TO {role}",
            "GRANT SELECT, INSERT, DELETE ON public.imail_office_versions TO {role}",
            # SELECT FOR UPDATE requires UPDATE of at least one column.
            "GRANT UPDATE (created) ON public.imail_office_versions TO {role}",
        ]),
    }
    if secured:
        rules["office_login_fixture"][1].extend([
            "GRANT INSERT ON product_login.security_events TO {role}",
            "GRANT USAGE ON SEQUENCE product_login.security_events_id_seq TO {role}",
            "GRANT INSERT, DELETE ON product_login.security_devices TO {role}",
            "GRANT UPDATE (last_step,failures,retry) ON product_login.security_factors TO {role}",
        ])
    with auth.begin() as db:
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {AS},{AR},{AP},{DS},{DR},{DP} FROM PUBLIC")
    engines = {}
    for role, (target, grants) in rules.items():
        secret = token_hex(32)
        with target.begin() as db:
            db.exec_driver_sql(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{secret}'")
            db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {target.url.database} TO {role}")
            for statement in grants:
                db.exec_driver_sql(statement.format(role=role))
        engine = create_engine(target.url.set(username=role, password=secret), hide_parameters=True)
        engines[role] = engine
        with engine.connect() as db:
            assert db.scalar(text("SELECT current_user")) == role
            assert not db.scalar(text("SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname=current_user"))
            for other in {AS, AR, AP, DS, DR, DP} - {target.url.database}:
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"), {"name": other})
    directory = engines["office_directory_fixture"]
    login = engines["office_login_fixture"]
    documents = engines["office_documents_fixture"]
    with directory.connect() as db:
        for operation in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            assert not db.scalar(text("SELECT has_table_privilege(current_user,'office_ownership.bindings',:op)"), {"op": operation})
        assert not db.scalar(text("SELECT has_schema_privilege(current_user,'product_login','USAGE')"))
        assert not db.scalar(text("SELECT has_schema_privilege(current_user,'office_ownership','CREATE')"))
    with login.connect() as db:
        assert not db.scalar(text("SELECT has_schema_privilege(current_user,'office_ownership','USAGE')"))
        for column in ("id", "tenant", "subject", "permissions", "digest", "salt", "active"):
            assert not db.scalar(text("SELECT has_column_privilege(current_user,'product_login.accounts',:c,'UPDATE')"), {"c": column})
    with documents.connect() as db:
        for column in ("owner", "document", "revision", "kind", "title", "payload"):
            assert not db.scalar(text("SELECT has_column_privilege(current_user,'public.imail_office_versions',:c,'UPDATE')"), {"c": column})
        assert not db.scalar(text("SELECT has_table_privilege(current_user,'public.imail_office_versions','TRUNCATE')"))
    return directory, login, documents


@contextmanager
def unavailable_insert(engine):
    # This trigger is installed only in the disposable restored fixture.
    # Failure occurs after the insert but before a successful transaction.
    with engine.begin() as db:
        db.exec_driver_sql("CREATE FUNCTION public.office_fixture_stop() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic version unavailable'; END $$")
        db.exec_driver_sql("CREATE TRIGGER office_fixture_stop AFTER INSERT ON public.imail_office_versions FOR EACH STATEMENT EXECUTE FUNCTION public.office_fixture_stop()")
    try:
        yield
    finally:
        with engine.begin() as db:
            db.exec_driver_sql("DROP TRIGGER office_fixture_stop ON public.imail_office_versions")
            db.exec_driver_sql("DROP FUNCTION public.office_fixture_stop()")


def exercise(secured, *, native_workload=False):
    # All original owner/storage recovery assertions still execute on the
    # same fully populated fixture, now after a verified native V1/V2 cycle.
    from .native_schema_rehearsal import apply, history, permissions as native_schema_permissions, role_before_upgrade
    from .office_native_schema import exercise as migrate_versions, runtime_history_denied

    with disposable() as (fresh, pg), ExitStack() as stack:
        auth, auth_restore, auth_partial, versions, version_restore, version_partial, reference_db = [
            fresh(name) for name in (AS, AR, AP, DS, DR, DP, "office_versions_reference")
        ]
        for engine in (auth, auth_restore, auth_partial, versions, version_restore, version_partial, reference_db):
            stack.callback(engine.dispose)
        cipher = Fernet(Fernet.generate_key())
        def cloud(engine, login_engine=auth):
            settings = OfficeStorageSettings.from_mapping({
                "OFFICE_DATABASE_URL": engine.url.render_as_string(hide_password=False),
                "OFFICE_LOGIN_DATABASE_URL": login_engine.url.render_as_string(hide_password=False),
            })
            instance = settings.open(
                encrypt=lambda value: cipher.encrypt(value.encode()).decode(),
                decrypt=lambda value: cipher.decrypt(value.encode()).decode())
            stack.callback(instance.close)
            return instance
        init_login(auth, PRODUCT)
        initialize_owner_directory(auth)
        init_versions(versions.url.render_as_string(hide_password=False))
        # Refuse an empty or mixed store before exposing any runtime. These
        # independent fresh fixtures prove the check does not provision or
        # change their contents, including a valid-looking Office table.
        mixed = fresh("office_config_mixed")
        blank = fresh("office_config_empty")
        for engine in (mixed, blank):
            stack.callback(engine.dispose)
        init_versions(mixed.url.render_as_string(hide_password=False))
        with mixed.begin() as db:
            db.exec_driver_sql("CREATE SCHEMA accounting")
            db.exec_driver_sql("CREATE TABLE accounting.fixture_record(id integer PRIMARY KEY)")
            db.exec_driver_sql("INSERT INTO accounting.fixture_record VALUES (1)")
        for engine in (mixed, blank, auth):
            before_config = snapshot(engine)
            rejected(lambda: cloud(engine))
            assert snapshot(engine) == before_config
        with mixed.begin() as db:
            db.exec_driver_sql("DROP TABLE accounting.fixture_record")
            db.exec_driver_sql("DROP SCHEMA accounting")
            db.exec_driver_sql("CREATE TABLE public.unrelated_fixture(id integer PRIMARY KEY)")
            db.exec_driver_sql("INSERT INTO public.unrelated_fixture VALUES (1)")
        mixed_before = snapshot(mixed)
        rejected(lambda: cloud(mixed))
        assert snapshot(mixed) == mixed_before
        factors, passwords = {}, {}
        if secured:
            import pyotp
            init_security(auth, PRODUCT)
        def security(engine):
            return ProductSecurity(PRODUCT, engine, secret=lambda tenant, actor, ref:
                factors.get((tenant, actor)) if ref == "office-fixture-factor" else None) if secured else None
        initial = configured_fixture_login(PRODUCT, auth, security=security(auth))
        tenants = sorted(str(uuid4()) for _ in range(2))
        subject = str(uuid4())  # deliberately the same local subject in both tenants
        participants = [(tenant, subject, "owner", ["office.documents"]) for tenant in tenants]
        participants += [(tenants[0], str(uuid4()), "unbound", ["office.documents"]),
                         (tenants[1], str(uuid4()), "reader", [])]
        records = {}
        for tenant, actor, name, permissions in participants:
            key = (tenant, actor)
            passwords[key] = token_urlsafe(24)
            initial.provision(tenant, actor, name, permissions, password=passwords[key])
            with auth.connect() as db:
                account_id = db.scalar(text("SELECT id FROM product_login.accounts WHERE tenant=:t AND subject=:s"), {"t": tenant, "s": actor})
            records[name, tenant] = OwnerBindingV1(tenant, actor, account_id, "shared@example.invalid", token_hex(32))
            if secured:
                factors[key] = pyotp.random_base32()
                initial.security.enroll(tenant, actor, "office-fixture-factor")
        owners = tuple(records["owner", tenant] for tenant in tenants)
        unbound = records["unbound", tenants[0]]
        wrong_role = records["reader", tenants[1]]
        directory = OwnerDirectory(auth)
        directory.ready()
        assert directory.resolve(unbound.tenant, unbound.subject) is None
        original_auth = snapshot(auth)
        # Initialization is deliberately one-time, not a startup seed.
        from sqlalchemy.exc import SQLAlchemyError
        rejected(lambda: initialize_owner_directory(auth), SQLAlchemyError)
        assert snapshot(auth) == original_auth
        with auth.begin() as db:
            assert stage_reviewed_bindings(db, owners) == dict(matched=0, inserted=0, would_insert=2)
            rejected(lambda: stage_reviewed_bindings(db, (wrong_role,), apply=True))
            rejected(lambda: stage_reviewed_bindings(db, (replace(owners[0], account_id=uuid4().hex),), apply=True))
        assert snapshot(auth) == original_auth
        with auth.begin() as db:
            def invalid_raw_mapping():
                with db.begin_nested():
                    db.execute(text("""
                        INSERT INTO office_ownership.bindings(tenant, subject, account_id, address, scope)
                        VALUES (:tenant, :subject, :account, :address, :scope)
                    """), dict(tenant=owners[0].tenant, subject=owners[0].subject,
                               account=owners[1].account_id, address=owners[0].address,
                               scope=owners[0].scope))
            rejected(invalid_raw_mapping, IntegrityError)
        assert snapshot(auth) == original_auth
        with auth.connect() as db:
            tx = db.begin()
            assert stage_reviewed_bindings(db, owners, apply=True)["inserted"] == 2
            tx.rollback()
        assert snapshot(auth) == original_auth

        barrier = Barrier(2)
        def same_binding(_):
            with auth.begin() as db:
                barrier.wait(timeout=10)
                return stage_reviewed_bindings(db, (owners[0],), apply=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(same_binding, range(2)))
        assert sum(r["inserted"] for r in results) == sum(r["matched"] for r in results) == 1
        with auth.begin() as db:
            assert stage_reviewed_bindings(db, owners, apply=True) == dict(matched=1, inserted=1, would_insert=0)
        bound = snapshot(auth)
        with auth.begin() as db:
            assert stage_reviewed_bindings(db, owners, apply=True) == dict(matched=2, inserted=0, would_insert=0)
            # A valid first insert, followed by a later conflicting reviewed
            # address, must roll back even if the outer transaction commits.
            rejected(lambda: stage_reviewed_bindings(db, (
                unbound, replace(owners[1], address="conflict@example.invalid")
            ), apply=True))
            rejected(lambda: stage_reviewed_bindings(db, (
                replace(unbound, scope=owners[1].scope),
            ), apply=True))
        assert snapshot(auth) == bound
        for owner in owners:
            assert directory.resolve(owner.tenant, owner.subject) == (owner.address, owner.scope)

        def issue(login, *, instant):
            grants = {}
            for tenant, actor, name, permissions in participants:
                key = (tenant, actor)
                code = pyotp.TOTP(factors[key]).at(instant) if secured else None
                with patch("ithute_shared.security.time", return_value=instant):
                    response = login.local(tenant, name, passwords[key], code=code)
                assert response is not None
                token = response["token"]
                grant = login.resolve(token)
                assert grant and grant.product == PRODUCT and grant.tenant == tenant and grant.subject == actor
                assert grant.permissions == frozenset(permissions)
                grants[key] = token
            return grants

        def root(owner):
            return f"/api/v1/office/tenants/{owner.tenant}/documents"
        def client(origin, token):
            return Client(base_url=origin, trust_env=False, timeout=10, headers={"Authorization": "Bearer " + token})
        def check(response, expected=200):
            assert response.status_code == expected, (response.request.method, response.status_code)
            if expected == 200:
                assert "no-store" in response.headers["cache-control"]
                assert "gAAAA" not in response.text
                return response.json()
        lost = []
        def app(login, documents, directory, *, lose=False, deny_license=False):
            result = create_app(login=login, cloud=documents, owner=directory.resolve, standalone_documents=True)
            ProductLicenses(PRODUCT, {"fixture": {PRODUCT: ["documents"]}},
                [Subscription(t, "fixture", "active", 0, int(time())+1800)
                 for t in tenants if not deny_license or t != tenants[0]],
                required={"office.documents": "documents"}).install(result)
            if lose:
                @result.middleware("http")
                async def unavailable_reply(request, call_next):
                    reply = await call_next(request)
                    if request.method == "POST" and reply.status_code == 200 and request.headers.get("x-office-lost-reply") == "1":
                        lost.append(request.url.path)
                        return JSONResponse({"detail": "Synthetic unavailable reply"}, status_code=503)
                    return reply
            return result
        ids = {kind: uuid4().hex for kind in KINDS}  # same opaque document ID, different owner
        def fields(owner, kind):
            return dict(kind=kind, scope=owner.scope, document=ids[kind])
        def body(owner, kind, revision, variant=""):
            marker = f"Synthetic {owner.tenant[-8:]} {kind} revision {revision}{variant}"
            page = dict(title=marker, text=marker + " content" * 90, cells={})
            if kind == "xlsx":
                page["cells"] = {"A1": marker, "B1": "=1+2"}
                page["fx"] = {"B1": True}
            return dict(**fields(owner, kind), previous=revision-1, title=marker, pages=[page])
        def opened(operator, owner, kind, revision, *, variant=""):
            result = check(operator.get(root(owner), params=dict(action="open", **fields(owner, kind), revision=revision)))
            expected = body(owner, kind, revision, variant)
            assert result["pages"] == expected["pages"] and result["title"] == expected["title"]
            assert result["scope"] == owner.scope and result["kind"] == kind and result["document"] == ids[kind]
            assert result["revision"] == revision and result["tenant"] == owner.tenant and result["product"] == PRODUCT
            return result

        old_tokens = issue(initial, instant=1_800_000_000)
        with _loopback(app(initial, cloud(versions), directory)) as origin:
            for owner in owners:
                with client(origin, old_tokens[owner.tenant, owner.subject]) as operator:
                    for kind in KINDS:
                        for revision in range(1, KEEP+1):
                            receipt = check(operator.post(root(owner), json=body(owner, kind, revision)))
                            assert receipt["revision"] == revision
                            opened(operator, owner, kind, revision)
        # A separate restricted source role may read the actual encrypted
        # version store but has no authority over the migration history,
        # document rows, owner directory or the other disposable databases.
        with versions.begin() as db:
            db.exec_driver_sql(
                f"REVOKE CONNECT ON DATABASE {AS},{AR},{AP},{DR},{DP},office_versions_reference FROM PUBLIC")
        role, password = role_before_upgrade(versions, "public")
        migration_runtime = create_engine(versions.url.set(username=role, password=password),
                                          hide_parameters=True)
        stack.callback(migration_runtime.dispose)
        with migration_runtime.connect() as db:
            assert not db.scalar(text("SELECT has_schema_privilege(current_user,'public','CREATE')"))
            for name in (AS, AR, AP, DR, DP, "office_versions_reference"):
                assert not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"), {"name":name})
            for wanted in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user,'public.imail_office_versions',:op)"), {"op":wanted})

        def reopened_library(runtime):
            results = []
            with _loopback(app(initial, cloud(runtime), directory)) as origin:
                for lane, owner in enumerate(owners):
                    peer = owners[1-lane]
                    with client(origin, old_tokens[owner.tenant, owner.subject]) as operator:
                        for kind in KINDS:
                            library = check(operator.get(root(owner), params=dict(action="list", kind=kind)))
                            assert [row["document"] for row in library["items"]] == [ids[kind]]
                            results.append(library)
                            for revision in range(1, KEEP+1):
                                results.append(opened(operator, owner, kind, revision))
                        check(operator.get(root(peer), params=dict(action="list", kind="docx")), 403)
                        check(operator.get(root(owner), params=dict(action="open", **fields(peer, "docx"), revision=KEEP)), 403)
            return results

        plan, migration_reference, migration_history, migration_acl = migrate_versions(
            versions, reference_db, migration_runtime, reopened_library)
        workload_docs, workload_receipts = (), {}
        if native_workload:
            workload_docs = workload.document_plan(ids.values())
            with _loopback(app(initial, cloud(versions), directory)) as origin:
                workload_receipts = workload.populate(
                    origin, owners, workload_docs, old_tokens, client=client, root=root,
                    check=check, keep=KEEP)
        for token in old_tokens.values():
            initial.logout(token)
            assert initial.resolve(token) is None
        auth_before, version_before = snapshot(auth), snapshot(versions)
        assert len(auth_before["office_ownership", "bindings"]) == 2
        assert not auth_before["product_login", "sessions"] and not auth_before["product_login", "flows"]
        if secured:
            assert not auth_before["product_login", "security_devices"]
        before = raw_rows(versions)
        assert len(before) == len(owners)*(len(KINDS)+len(workload_docs))*KEEP
        assert all(row[-1].startswith("gAAAA") and row[-2].startswith("gAAAA") for row in before)
        original_heads = tuple((owner.scope, ids[kind], kind, KEEP) for owner in owners for kind in KINDS)
        extra_heads = workload.manifest_heads(owners, workload_docs, KEEP) if native_workload else ()
        library = LibraryV1(original_heads + extra_heads)
        with frozen_library(versions) as (_, rows):
            sealed = SealedLibraryV1(library, history_digest(library, rows))
        for source_name, target_name, partial_name, omit, source_baseline, target, partial in (
            (AS, AR, AP, "office_ownership.bindings", auth_before, auth_restore, auth_partial),
            (DS, DR, DP, "public.imail_office_versions", version_before, version_restore, version_partial),
        ):
            pg("pg_dump", "-Fc", "--exclude-table-data="+omit, "-f", "office-incomplete.dump", source_name)
            pg("pg_restore", "-e", "-1", "-d", partial_name, "office-incomplete.dump")
            validate_partial_snapshot(source_baseline, snapshot(partial), tuple(omit.split(".")))
            pg("pg_dump", "-Fc", "-f", "office-fixture.dump", source_name)
            pg("pg_restore", "-e", "-1", "-d", target_name, "office-fixture.dump")
            assert snapshot(target) == source_baseline
        rejected(lambda: verify_restore(versions, version_partial, sealed))
        assert verify_restore(versions, version_restore, sealed) == dict(
            owners=2, documents=6 + len(extra_heads), revisions=30 + len(extra_heads)*KEEP)
        # The independently validated history survives the exact archive.
        # Do not infer the record just from restored indexes, or update it on replay.
        assert not apply(version_restore, plan, migration_reference, 2)
        assert history(version_restore, plan) == migration_history
        assert native_schema_permissions(version_restore, "public") == migration_acl
        assert snapshot(version_restore) == version_before
        assert snapshot(auth) == auth_before and snapshot(versions) == version_before

        directory_db, login_db, documents_db = role_engines(auth_restore, version_restore, secured=secured)
        runtime_history_denied(documents_db, plan)
        for engine in directory_db, login_db, documents_db:
            stack.callback(engine.dispose)
        recovered_directory = OwnerDirectory(directory_db)
        recovered_directory.ready()
        recovered = configured_fixture_login(PRODUCT, login_db, security=security(login_db))
        for token in old_tokens.values():
            assert recovered.resolve(token) is None
        new_tokens = issue(recovered, instant=1_800_000_030)
        restored_cloud = cloud(documents_db, login_db)
        assert snapshot(auth_restore)["office_ownership", "bindings"] == auth_before["office_ownership", "bindings"]
        assert recovered_directory.resolve(unbound.tenant, unbound.subject) is None
        other_db = fresh("office_other_product")
        stack.callback(other_db.dispose)
        init_login(other_db, "identity")
        wrong_product_snapshot = snapshot(other_db)
        rejected(lambda: initialize_owner_directory(other_db))
        assert snapshot(other_db) == wrong_product_snapshot
        other = ProductLogin("identity", other_db)
        other_password = token_urlsafe(24)
        other.provision(tenants[0], subject, "other", ["office.documents"], password=other_password)
        other_token = other.local(tenants[0], "other", other_password)["token"]
        with _loopback(app(recovered, restored_cloud, recovered_directory, lose=True)) as origin:
            for lane, owner in enumerate(owners):
                peer = owners[1-lane]
                with client(origin, new_tokens[owner.tenant, owner.subject]) as operator:
                    for kind in KINDS:
                        for revision in range(1, KEEP+1):
                            opened(operator, owner, kind, revision)
                    if lane == 0:
                        before_outage = raw_rows(version_restore)
                        with auth_restore.begin() as db:
                            db.exec_driver_sql("REVOKE SELECT ON office_ownership.bindings FROM office_directory_fixture")
                        try:
                            unavailable = operator.get(root(owner), params=dict(action="list", kind="docx"))
                            check(unavailable, 503)
                            assert unavailable.json() == {"detail":"Office owner directory unavailable"}
                            assert "no-store" in unavailable.headers["cache-control"]
                        finally:
                            with auth_restore.begin() as db:
                                db.exec_driver_sql("GRANT SELECT ON office_ownership.bindings TO office_directory_fixture")
                        assert raw_rows(version_restore) == before_outage
                        opened(operator, owner, "docx", KEEP)
                    check(operator.get(root(peer), params=dict(action="list", kind="docx")), 403)
                    check(operator.get(root(owner), params=dict(action="open", **fields(peer, "docx"), revision=KEEP)), 403)
                    check(operator.post(root(owner), json=dict(body(owner, "docx", KEEP+1), address=peer.address)), 422)
                    stable = raw_rows(version_restore)
                    # Lost reply only after a committed genuine save; no resend.
                    proposal = body(owner, "docx", KEEP+1)
                    with unavailable_insert(version_restore):
                        check(operator.post(root(owner), json=proposal), 500)
                        assert raw_rows(version_restore) == stable
                    check(operator.post(root(owner), json=proposal, headers={"x-office-lost-reply": "1"}), 503)
                    receipt = opened(operator, owner, "docx", KEEP+1)
                    after = raw_rows(version_restore)
                    assert len(verify_revision_delta(stable, after, {(owner.scope, ids["docx"]): "docx"}, keep=KEEP)) == 1
                    assert opened(operator, owner, "docx", KEEP+1) == receipt
                    assert raw_rows(version_restore) == after
                    check(operator.get(root(owner), params=dict(action="open", **fields(owner, "docx"), revision=1)), 404)
                    check(operator.post(root(owner), json=body(owner, "docx", KEEP+1, " conflict")), 409)
                    assert raw_rows(version_restore) == after
                    # Two different reviewed edits for the same next revision:
                    # exactly one is committed and retained without replacing peers.
                    gate = Barrier(2)
                    def contend(variant):
                        with client(origin, new_tokens[owner.tenant, owner.subject]) as contender:
                            gate.wait(timeout=10)
                            response = contender.post(root(owner), json=body(owner, "xlsx", KEEP+1, variant))
                            if response.status_code == 200:
                                assert check(response)["revision"] == KEEP+1
                            return response.status_code, variant
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        contenders = list(pool.map(contend, (" A", " B")))
                    assert sorted(status for status, _ in contenders) == [200, 409]
                    winning = next(variant for status, variant in contenders if status == 200)
                    opened(operator, owner, "xlsx", KEEP+1, variant=winning)
                    assert len(verify_revision_delta(after, raw_rows(version_restore),
                        {(owner.scope, ids["xlsx"]): "xlsx"}, keep=KEEP)) == 1
            stable = raw_rows(version_restore)
            for denied in unbound, wrong_role:
                with client(origin, new_tokens[denied.tenant, denied.subject]) as operator:
                    check(operator.get(root(denied), params=dict(action="list", kind="docx")), 403)
                    check(operator.post(root(denied), json=body(denied, "docx", 1)), 403)
            with client(origin, other_token) as operator:
                check(operator.get(root(owners[0]), params=dict(action="list", kind="docx")), 401)
            assert raw_rows(version_restore) == stable
        other.logout(other_token)
        with _loopback(app(recovered, restored_cloud, recovered_directory, deny_license=True)) as origin:
            with client(origin, new_tokens[owners[0].tenant, subject]) as operator:
                check(operator.get(root(owners[0]), params=dict(action="list", kind="docx")), 403)
                check(operator.post(root(owners[0]), json=body(owners[0], "pptx", KEEP+1)), 403)
        assert raw_rows(version_restore) == stable
        # The original composite tests still check their six documents,
        # permission failures and two lost replies independently.
        assert len(lost) == 2
        if native_workload:
            with _loopback(app(recovered, restored_cloud, recovered_directory, lose=True)) as origin:
                workload.exercise(
                    origin, owners, workload_docs, new_tokens, workload_receipts,
                    client=client, root=root, check=check, keep=KEEP, cipher=cipher,
                    raw_snapshot=lambda: raw_rows(version_restore),
                    source_snapshot=lambda: raw_rows(versions), source_before=before,
                    secured=secured, lost=lost, original_ids=ids)
            assert len(lost) == 2 + 4 * workload.ROUNDS
        for token in new_tokens.values():
            recovered.logout(token)
            assert recovered.resolve(token) is None
        final_auth = snapshot(auth_restore)
        assert final_auth["office_ownership", "bindings"] == auth_before["office_ownership", "bindings"]
        assert final_auth["product_login", "accounts"] == auth_before["product_login", "accounts"]
        assert not final_auth["product_login", "sessions"] and not final_auth["product_login", "flows"]
        if secured:
            assert not final_auth["product_login", "security_devices"]
        assert snapshot(auth) == auth_before and snapshot(versions) == version_before
        assert history(version_restore, plan) == migration_history
        runtime_history_denied(documents_db, plan)
        assert len(lost) == (2 + 4 * workload.ROUNDS if native_workload else 2)
        print(f"Office complete encrypted owner/login and version recovery passed: Security={secured}; owners=2; documents=6; retained revisions=30; lost replies=2; conflicting races=2; source unchanged; no live actions", flush=True)
        print(f"Office native migration history: Security={secured}; V1→V2, exact concurrent replay, rollback/reapply, 2 indexes, 4 events, ciphertext and ACLs preserved, restricted restored API passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-workload", action="store_true",
                        help="Also run both native mixed workload orders on the restricted disposable restore")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    for mode in False, True:
        exercise(mode, native_workload=args.native_workload)
