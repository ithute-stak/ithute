"""Versioned native schema upgrades on populated, disposable PostgreSQL only.

No database URL argument, production access, external adapters or startup
migration. Source rows are synthetic and dumps stay in disposable temporary
directories. Query results, ACLs, exact table contents and version history are
checked, not printed.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from importlib import import_module
import json
from secrets import token_hex
from threading import Barrier
from time import time
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login
from ithute_shared.schema_migrations import JOURNAL, MigrationConflict, ident, _catalog
from .rehearse import disposable, snapshot
from .fixture_login import fixture_login
from . import native_portfolio_schema as portfolio
from . import native_billing_schema as billing

PRODUCTS = ("developer", "customer_operations", "hardware", "operations") + portfolio.PRODUCTS + ("billing",)
COUNT = 256
STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)


def require(condition, description):
    if not condition:
        raise AssertionError(description)


def forbidden(*args, **kwargs):
    raise AssertionError("Unexpected provider call")


def populate(engine, product, m, tenants, actors):
    """Both tenants own realistic historical rows; IDs and FKs remain intact."""
    if product == "billing":
        return billing.populate(engine, tenants, actors)
    if product in portfolio.PRODUCTS:
        return portfolio.populate(engine, product, m, tenants, actors, COUNT, STAMP)
    m.initialize(engine)
    records, resources = [[], []], [uuid4(), uuid4()]
    with engine.begin() as db:
        db.execute(m.Account.__table__.insert(), [{"tenant_id": tenant} for tenant in tenants])
        for lane, (tenant, actor, resource) in enumerate(zip(tenants, actors, resources)):
            if product == "hardware":
                db.execute(m.Equipment.__table__.insert(), dict(
                    id=resource, tenant_id=tenant, tag=f"FIXTURE-{lane}",
                    name=f"Fixture equipment {lane}", server_id=uuid4(), retired=False,
                    maintenance_until=None, last_seen=None))
                db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), equipment_id=resource,
                    actor=actor, action="register", reference=resource, created_at=STAMP))
            elif product == "operations":
                db.execute(m.Server.__table__.insert(), dict(
                    id=resource, tenant_id=tenant, name=f"Fixture server {lane}",
                    hostname=f"fixture-{lane}.invalid", region="isolated",
                    roles_json="[]", status="active"))
                db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), server_id=resource,
                    actor=actor, action="server.register", reference=resource, created_at=STAMP))
            for i in range(COUNT):
                key, instant = uuid4(), STAMP+timedelta(seconds=i)
                records[lane].append(key)
                if product == "developer":
                    db.execute(m.Request.__table__.insert(), dict(id=key, tenant_id=tenant,
                        owner_user_id=uuid4(), product="email", justification=f"Fixture request {lane}-{i}",
                        status="pending", reviewer=None, decided_at=None, created_at=instant))
                    db.execute(m.AuditLog.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                        actor_user_id=actor, action="access.request", resource_type="access_requests",
                        resource_id=str(key), created_at=instant))
                elif product == "customer_operations":
                    db.execute(m.SupportTicket.__table__.insert(), dict(id=key, tenant_id=tenant,
                        ticket_number=f"MD-20260101-{lane*COUNT+i:08X}", created_by_user_id=actor,
                        subject=f"Fixture ticket {lane}-{i}", description="Synthetic support request",
                        category="general", status=m.SupportTicketStatus.open,
                        priority=m.SupportTicketPriority.normal, created_at=instant, updated_at=instant))
                    db.execute(m.AuditLog.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                        actor_user_id=actor, action="support.ticket.create",
                        resource_type="support_ticket", resource_id=str(key), created_at=instant))
                    for private in (False, True):
                        db.execute(m.SupportTicketMessage.__table__.insert(), dict(
                            id=uuid4(), ticket_id=key, author_user_id=actor,
                            author_role="platform" if private else "customer",
                            body="Synthetic internal" if private else "Synthetic public",
                            is_internal=private, created_at=instant+timedelta(seconds=int(private))))
                elif product == "hardware":
                    db.execute(m.Incident.__table__.insert(), dict(id=key, equipment_id=resource,
                        opened=1700000000+i, severity="high", summary=f"Fixture alert {lane}-{i}",
                        suppressed=False, acknowledged_by=actor, resolved=None))
                    db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), equipment_id=resource,
                        actor=actor, action="acknowledge", reference=key, created_at=instant))
                else:
                    db.execute(m.Incident.__table__.insert(), dict(id=key, server_id=resource,
                        code="fixture_alert", severity="warning", message=f"Synthetic alert {lane}-{i}",
                        status="open", opened_at=instant, resolved_at=None))
                    db.execute(m.Audit.__table__.insert(), dict(id=uuid4(), server_id=resource,
                        actor=actor, action="incident.open", reference=key, created_at=instant))
    return records, resources


def business_rows(engine, product):
    return {key: value for key, value in snapshot(engine).items()
            if key != (product, JOURNAL)}


def permissions(engine, product):
    """Compare owner and explicit table/column/schema ACLs, not database OIDs."""
    with engine.connect() as db:
        rows = db.execute(text("""
            SELECT c.relname,pg_get_userbyid(c.relowner),ARRAY(SELECT acl::text FROM unnest(c.relacl) AS acl ORDER BY 1)
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=:schema AND c.relkind='r' AND c.relname<>:journal
            ORDER BY c.relname
        """), {"schema": product, "journal": JOURNAL}).all()
        columns = db.execute(text("""
            SELECT c.relname,a.attname,ARRAY(SELECT acl::text FROM unnest(a.attacl) AS acl ORDER BY 1)
            FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=:schema AND c.relkind='r' AND c.relname<>:journal
            AND a.attnum>0 AND NOT a.attisdropped ORDER BY c.relname,a.attname
        """), {"schema": product, "journal": JOURNAL}).all()
        schema = db.execute(text("""
            SELECT pg_get_userbyid(nspowner),ARRAY(SELECT acl::text FROM unnest(nspacl) AS acl ORDER BY 1)
            FROM pg_namespace WHERE nspname=:schema
        """), {"schema": product}).one()
    return ([(*row[:-1], sorted(row[-1] or [])) for row in rows],
            [(*row[:-1], sorted(row[-1] or [])) for row in columns],
            (schema[0], sorted(schema[1] or [])))


def role_before_upgrade(engine, product):
    role, password = "native_schema_fixture", token_hex(32)
    with engine.begin() as db:
        db.exec_driver_sql(
            f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{password}'")
        db.exec_driver_sql(f"GRANT USAGE ON SCHEMA {ident(product)} TO {role}")
        db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA {ident(product)} TO {role}")
        db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {ident(engine.url.database)} FROM PUBLIC")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {ident(engine.url.database)} TO {role}")
    return role, password


def connect_runtime(engine, role, password):
    return create_engine(engine.url.set(username=role, password=password), hide_parameters=True)


def verify_runtime_permissions(runtime, product, plan, *, journal_exists):
    with runtime.connect() as db:
        require(not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"),
                              {"schema": product}), "Runtime unexpectedly owns schema")
        for database in ("native_reference", "native_auth", "native_auth_secured", "native_cross"):
            require(not db.scalar(text("SELECT has_database_privilege(current_user,:name,'CONNECT')"),
                                  {"name": database}), "Runtime can connect to separate authority store")
        if journal_exists:
            for privilege in ("SELECT","INSERT","UPDATE","DELETE","TRUNCATE"):
                require(not db.scalar(text("SELECT has_table_privilege(current_user,:table,:priv)"),
                    {"table": plan.journal, "priv": privilege}), "Runtime can access migration journal")
    if journal_exists:
        try:
            with runtime.begin() as db:
                db.exec_driver_sql(f"SELECT step FROM {plan.journal}")
        except DBAPIError as error:
            require(getattr(error.orig, "sqlstate", None) == "42501", "Journal read failed for unexpected reason")
        else:
            raise AssertionError("Runtime read the migration history")


def history(engine, plan):
    with engine.connect() as db:
        if not db.scalar(text("""
            SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n
                ON n.oid=c.relnamespace WHERE n.nspname=:schema AND c.relname=:name)
        """), {"schema": plan.journal_schema or plan.schema, "name": JOURNAL}):
            return ()
        return tuple(db.execute(text(f"SELECT * FROM {plan.journal} ORDER BY step")).all())


def apply(engine, plan, reference, version):
    with engine.begin() as db:
        return plan.transition(db, reference, version)


def reject(engine, plan, reference, mutation):
    """The inconsistent state is injected in a disposable transaction only."""
    before = snapshot(engine)
    try:
        with engine.begin() as db:
            mutation(db)
            plan.transition(db, reference, 2)
    except MigrationConflict:
        pass
    else:
        raise AssertionError("Drift was accepted")
    require(snapshot(engine) == before, "Conflict transaction changed fixture")


def verify_billing_checks(engine, plan, reference, tenant):
    """Review the exact observed catalog spellings and exercise enforcement.

    Both the source and restored disposable fixture must reject a wider
    allowed-value set at migration replay and reject an invalid row at the
    database. All mutations below roll back; no fixture business row changes.
    """
    require(plan.schema == "billing" and engine.url.host == "127.0.0.1"
            and engine.url.database in {"native_source", "native_restore"},
            "Billing CHECK proof requires the disposable fixture")
    before = snapshot(engine)
    with engine.begin() as db:
        db.exec_driver_sql("SET LOCAL search_path TO pg_catalog")
        rows = _catalog(db, "billing")["constraints"]
    for check in plan.varchar_checks:
        actual = [row for row in rows if row[:2] == [check.table, check.name]]
        require(len(actual) == 1 and actual[0] in check.rows(),
                "Billing CHECK is not either reviewed catalog definition")
        table = ident("billing")+"."+ident(check.table)
        # A widened domain is not a formatting alias. No new value is
        # committed: reject() executes the DDL in a rollback-only transaction.
        def widen(db, c=check, t=table):
            values = ", ".join("'"+value+"'" for value in (*c.values, "other"))
            db.exec_driver_sql(f"ALTER TABLE {t} DROP CONSTRAINT {ident(c.name)}")
            db.exec_driver_sql(f"ALTER TABLE {t} ADD CONSTRAINT {ident(c.name)} CHECK ({ident(c.column)} IN ({values}))")
        reject(engine, plan, reference, widen)
    cases = (
        ("catalog_proposal_outcome",
         "UPDATE billing.catalog_proposal_decisions_v1 SET outcome='other' WHERE tenant_id=:tenant"),
        ("local_trial_operation",
         "INSERT INTO billing.local_trial_history_v1 (tenant_id,operation,snapshot) VALUES (:tenant,'other','{}'::jsonb)"),
    )
    for constraint, statement in cases:
        try:
            with engine.begin() as db:
                db.execute(text(statement), {"tenant": tenant})
                # If enforcement is missing, still roll back the invalid row.
                raise AssertionError("Invalid Billing CHECK value was accepted")
        except DBAPIError as error:
            require(getattr(error.orig, "sqlstate", None) == "23514"
                    and getattr(error.orig.diag, "constraint_name", None) == constraint,
                    "Unexpected reason for Billing CHECK rejection")
    require(snapshot(engine) == before, "Billing CHECK proof changed rows or history")


def local_fixture_sessions(engine, product, tenants, actors, rights, *, secured):
    """Actual local auth route, including missing/expired/replayed MFA in secured mode."""
    initialize_login(engine, product)
    factors = {}
    security = None
    if secured:
        import pyotp
        from ithute_shared.security import ProductSecurity, initialize as controls
        controls(engine, product)
        security = ProductSecurity(product, engine,
            secret=lambda tenant, subject, ref: factors.get((tenant, subject, ref)))
    login = ProductLogin(product, engine, security=security)
    app = FastAPI()
    login.install(app, product)
    path = f"/api/v1/{product}/auth/login"
    tokens = []
    with TestClient(app) as client:
        def provision(tenant, actor, account, permissions):
            tenant, actor = str(tenant), str(actor)
            secret, seed = token_hex(24), None
            login.provision(tenant, actor, account, permissions, password=secret)
            if secured:
                seed = pyotp.random_base32()
                factors[tenant, actor, "native-fixture-factor"] = seed
                security.enroll(tenant, actor, "native-fixture-factor")
            token = fixture_login(client, path,
                dict(tenant=tenant, username=account, password=secret), seed=seed).json()["token"]
            grant = login.resolve(token)
            require(grant and (grant.product, grant.subject, grant.tenant, grant.permissions)
                    == (product, actor, tenant, frozenset(permissions)), "Local grant changed")
            return token
        for lane, (tenant, actor) in enumerate(zip(tenants, actors)):
            tokens.append(provision(tenant, actor, f"fixture-{lane}", rights))
        limited = provision(tenants[0], uuid4(), "limited", [])
    return login, tokens, limited


def api_service(product, runtime):
    service = import_module("ithute_"+product+".service")
    sessions = sessionmaker(runtime)
    if product == "developer":
        return service.Developer(sessions, forbidden, forbidden)
    if product == "customer_operations":
        return service.Customers(sessions, forbidden, forbidden, forbidden)
    if product == "hardware":
        return service.Hardware(sessions, forbidden, forbidden)
    return service.Operations(sessions, forbidden, service.Policy(
        backup_max_age_seconds=3600, backup_offsite_max_age_seconds=3600,
        backup_require_offsite=False, operations_slo_target=0.99))


def read_workflow(product, runtime, login, tenants, tokens, rows, resources, foreign,
                  limited, *, expired=False):
    """Use real mounted native endpoints with persisted local product sessions."""
    if product == "billing":
        return billing.read_workflow(runtime, login, tenants, tokens, rows, resources, foreign, limited, expired=expired)
    if product in portfolio.PRODUCTS:
        return portfolio.read_workflow(product, runtime, login, tenants, tokens, rows, resources,
                                       foreign, limited, expired=expired)
    app = import_module("ithute_"+product).create_app(verify=login,
                                                     service=api_service(product, runtime))
    right = {"developer":"developer.review", "customer_operations":"customer.read",
             "hardware":"hardware.read", "operations":"operations.read"}[product]
    ProductLicenses(product, {"fixture": {product: ["read"]}}, [
        Subscription(str(tenant), "fixture", "active", 0, 1 if expired else int(time())+1800)
        for tenant in tenants], required={right:"read"}).install(app)
    roots = [f"/api/v1/{product}/tenants/{tenant}" for tenant in tenants]
    paths = []
    for lane, root in enumerate(roots):
        if product == "developer":
            paths.append(root+"/reviews/pending")
        elif product == "customer_operations":
            paths.append(root+"/tickets")
        elif product == "hardware":
            paths.append(root+f"/equipment/{resources[lane]}")
        else:
            paths.append(root+f"/servers/{resources[lane]}/incidents")
    def header(token):
        return {"Authorization": "Bearer "+token}
    output = []
    with TestClient(app) as client:
        for lane, path in enumerate(paths):
            response = client.get(path, headers=header(tokens[lane]))
            if expired:
                require(response.status_code == 403, "Expired product license accepted")
                continue
            require(response.status_code == 200, f"Native fixture read failed: {response.status_code}")
            require("no-store" in response.headers["cache-control"], "Private cache policy lost")
            value = response.json()
            if product == "developer":
                entries, expected = value["items"], rows[lane][:50]
                require(value["more"] is True, "Pending request pagination lost")
            elif product == "customer_operations":
                entries, expected = value["items"], list(reversed(rows[lane][-200:]))
            elif product == "hardware":
                entries, expected = value["incidents"], list(reversed(rows[lane][-96:]))
            else:
                entries, expected = value, list(reversed(rows[lane]))
            require([row["id"] for row in entries] == list(map(str, expected)),
                    "Native indexed read lost IDs, ownership or ordering")
            output.append(value)
            for token in (tokens[1-lane], foreign, limited):
                require(client.get(path, headers=header(token)).status_code in (401,403),
                        "Foreign or unprivileged token accepted")
            if product == "customer_operations":
                detail = client.get(roots[lane]+f"/tickets/{rows[lane][-1]}", headers=header(tokens[lane]))
                require(detail.status_code == 200, "Ticket detail unavailable")
                require([row["body"] for row in detail.json()["messages"]] == ["Synthetic public"],
                        "Private ticket note exposed")
                require(client.get(roots[lane]+f"/tickets/{rows[1-lane][-1]}",
                                   headers=header(tokens[lane])).status_code == 404,
                        "Foreign ticket exposed")
                output.append(detail.json())
            elif product == "hardware":
                require(client.get(roots[lane]+f"/equipment/{resources[1-lane]}",
                                   headers=header(tokens[lane])).status_code == 404,
                        "Foreign equipment exposed")
                receipt = client.get(path+f"/incidents/{rows[lane][-1]}/status",
                                     headers=header(tokens[lane]))
                require(receipt.status_code == 200 and receipt.json()["status"] == "acknowledged"
                        and receipt.json()["incident_id"] == str(rows[lane][-1]),
                        "Acknowledgement receipt lost")
                output.append(receipt.json())
            elif product == "operations":
                require(client.get(roots[lane]+f"/servers/{resources[1-lane]}/incidents",
                                   headers=header(tokens[lane])).status_code == 404,
                        "Foreign server exposed")
                receipt = client.get(path+f"/{rows[lane][-1]}/status", headers=header(tokens[lane]))
                require(receipt.status_code == 200 and receipt.json()["status"] == "open"
                        and receipt.json()["incident_id"] == str(rows[lane][-1]),
                        "Incident receipt lost")
                output.append(receipt.json())
        require(client.get(paths[0]).status_code in (401,403), "Anonymous read accepted")
    return output


def explain_indexes(runtime, plan, tenant, resource, row, actor):
    """Check native index definitions and representative scoped query planning.

    EXPLAIN is diagnostic only, not a claim of a chosen index or latency gain.
    """
    schema = ident(plan.schema)
    query_params = {
        "tenant_id": ("tenant_id=:tenant", tenant), "equipment_id": ("equipment_id=:resource", resource),
        "server_id": ("server_id=:resource", resource), "resource_type": ("resource_type=:kind", "support_ticket" if plan.schema == "customer_operations" else "access_requests"),
        "resource_id": ("resource_id=:keytext", str(row)), "reference": ("reference=:key", row),
        "action": ("action=:action", "acknowledge" if plan.schema == "hardware" else
                   "incident.open" if plan.schema == "operations" else
                   "support.ticket.create" if plan.schema == "customer_operations" else "access.request"),
        "actor": ("actor=:actor", actor), "status": ("status=:status", "pending" if plan.schema == "developer" else "open"),
    }
    if plan.schema in portfolio.PRODUCTS:
        query_params.update(portfolio.explain_parameters(plan.schema, row, STAMP, COUNT))
    with runtime.connect() as db:
        for index in plan.indexes:
            clauses, params, orders = [], {}, []
            for col in index.columns:
                if col in query_params:
                    clause, val = query_params[col]
                    clauses.append(clause)
                    params[clause.split(":")[1]] = val
                else:
                    orders.append(ident(col))
            # Only verify the actual catalog definition and usable index shape,
            # not that PostgreSQL chooses this one over another valid index.
            where = " AND ".join(clauses)
            order = " ORDER BY "+", ".join(orders) if orders else ""
            statement = f"SELECT * FROM {schema}.{ident(index.table)} WHERE {where}{order} LIMIT 50"
            explanation = db.scalar(text("EXPLAIN (FORMAT JSON) "+statement), params)
            require(bool(explanation), "Native scoped query could not be planned")
            found = db.execute(text("""
                SELECT i.indisvalid,i.indisready,ARRAY(
                    SELECT a.attname::text FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum,ord)
                    JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.attnum
                    ORDER BY k.ord)
                FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname=:schema AND c.relname=:index
            """), {"schema": plan.schema, "index": index.name}).one()
            require(found[0] and found[1] and tuple(found[2]) == index.columns,
                    "Native index columns or validity changed")


class IntentionalRollback(Exception):
    pass


def compare_restored_catalog(source, restored, product):
    """Bounded diagnostics from schema metadata of this disposable fixture.

    Keep the migration reference verification mandatory. Never print rows,
    credentials, connection strings, or metadata from an external database.
    """
    for engine in (source, restored):
        require(engine.url.host == "127.0.0.1" and
                engine.url.database in {"native_source", "native_restore"},
                "Catalog comparison requires the disposable native fixture")
    for schema in (product, "public"):
        catalogs = []
        for engine in (source, restored):
            with engine.begin() as db:
                db.exec_driver_sql("SET LOCAL search_path TO pg_catalog")
                catalogs.append(_catalog(db, schema))
        expected, found = catalogs
        for category in expected:
            if expected[category] == found[category]:
                continue
            # Schema definition metadata only. Bound both row count and size;
            # the unchanged versioned fingerprint remains the acceptance gate.
            encode = lambda values: [json.dumps(row, sort_keys=True, default=str) for row in values]
            before, after = encode(expected[category]), encode(found[category])
            missing = sorted(set(before)-set(after))
            added = sorted(set(after)-set(before))
            print(json.dumps(dict(native_catalog_difference=schema+"."+category,
                expected_count=len(before), restored_count=len(after),
                missing=[row[:500] for row in missing[:8]],
                added=[row[:500] for row in added[:8]]),sort_keys=True),flush=True)


def exercise(product):
    migrations = import_module("ithute_"+product+".migrations")
    m, plan = migrations.storage, migrations.PLAN
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, reference_db, restored, auth, auth_secured, cross = (
            fresh("native_"+name) for name in ("source","reference","restore","auth","auth_secured","cross"))
        for engine in (source, reference_db, restored, auth, auth_secured, cross):
            stack.callback(engine.dispose)
        reference = migrations.prepare_reference(reference_db)
        tenants, actors = [uuid4(),uuid4()], [uuid4(),uuid4()]
        records, resources = populate(source, product, m, tenants, actors)
        role, password = role_before_upgrade(source, product)
        with source.begin() as db:
            for database in ("native_reference","native_auth","native_auth_secured","native_cross","native_restore"):
                db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {ident(database)} FROM PUBLIC")
        # Billing establishes real local draft receipts before migration baseline capture.
        runtime = connect_runtime(source, role, password)
        stack.callback(runtime.dispose)
        verify_runtime_permissions(runtime, product, plan, journal_exists=False)
        rights = {
            "developer":["developer.review","developer.read","platform.owner","developer.step_up"],
            "customer_operations":["customer.read"],
            "hardware":["hardware.read","platform.owner"],
            "operations":["operations.read"],
            "billing":billing.RIGHTS,
            **{key:list(value) for key,value in portfolio.RIGHTS.items()},
        }[product]
        sessions = [local_fixture_sessions(engine, product, tenants, actors, rights, secured=secured)
                    for engine, secured in ((auth, False), (auth_secured, True))]
        if product == "billing":
            billing.seed_drafts(source, sessions[0][0], tenants, sessions[0][1], resources)
        original, acl = business_rows(source, product), permissions(source, product)
        initialize_login(cross, "identity")
        other = ProductLogin("identity", cross)
        secret = token_hex(24)
        other.provision(str(tenants[0]), str(actors[0]), "foreign@example.invalid", rights, password=secret)
        foreign = other.local(str(tenants[0]), "foreign@example.invalid", secret)["token"]
        auth_cases = [(login, tenants, tokens, records, resources, foreign, limited)
                      for login, tokens, limited in sessions]
        def reads(engine):
            return [read_workflow(product, engine, *args) for args in auth_cases]
        before_read = reads(runtime)
        require(before_read[0] == before_read[1], "Security modes returned different native state")
        require(business_rows(source, product) == original, "Baseline read changed state")

        # A populated source cannot initialize itself as the approved reference.
        try:
            migrations.prepare_reference(source)
        except MigrationConflict:
            pass
        else:
            raise AssertionError("Populated source accepted as its own reference")
        require(snapshot(source) == original, "Reference rejection changed source")
        # SQLAlchemy may report a transaction even for DBAPI autocommit.
        # Reject this mode before attempting even a savepoint.
        with source.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            with db.begin():
                try:
                    plan.transition(db, reference, 2)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Autocommit migration unexpectedly accepted")
        require(snapshot(source) == original, "Autocommit rejection changed source")
        # Independently supplied V1, wrong reference, and incompatible shape.
        reject(source, plan, replace(reference, v1="0"*64), lambda db: None)
        table = ident(plan.indexes[0].table)
        qualified = ident(product)+"."+table
        reject(source, plan, reference, lambda db: db.exec_driver_sql(
            f"ALTER TABLE {qualified} ADD COLUMN fixture_drift text"))
        # A wrong V2 reference fails *after* creating the journal and indexes.
        # Even if the caller catches that error and commits the outer
        # transaction, the migration savepoint must leave no partial state.
        with source.begin() as db:
            try:
                plan.transition(db, replace(reference, v2="0"*64), 2)
            except MigrationConflict:
                pass
            else:
                raise AssertionError("Wrong V2 reference was accepted")
        require(history(source, plan) == () and snapshot(source) == original,
                "Failed nested migration left history or rows")
        # Real PostgreSQL transactional DDL must leave no journal or index
        # when the surrounding owner-controlled transaction fails.
        try:
            with source.begin() as db:
                require(plan.transition(db, reference, 2), "First upgrade didn't apply")
                raise IntentionalRollback()
        except IntentionalRollback:
            pass
        require(history(source, plan) == () and snapshot(source) == original,
                "Failed migration left history or data")
        barrier = Barrier(2)
        def worker():
            barrier.wait(timeout=10)
            return apply(source, plan, reference, 2)
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(worker) for _ in range(2)]
            require(sorted(f.result(timeout=45) for f in futures) == [False, True],
                    "Concurrent migration did not converge once")
        first = history(source, plan)
        require([row[2] for row in first] == ["adopt","apply"], "Invalid first history")
        require(not apply(source, plan, reference, 2) and history(source, plan) == first,
                "Replay changed history")
        verify_runtime_permissions(runtime, product, plan, journal_exists=True)
        require(reads(runtime) == before_read, "Upgrade changed native reads")
        explain_indexes(runtime, plan, tenants[0], resources[0], records[0][-1], actors[0])
        require(business_rows(source, product) == original and permissions(source, product) == acl,
                "Upgrade changed business data or grants")
        reject(source, plan, reference, lambda db: db.exec_driver_sql(
            f"UPDATE {plan.journal} SET receipt='invalid' WHERE step=1"))
        reject(source, plan, reference, lambda db: db.exec_driver_sql(
            f"DROP INDEX {ident(product)}.{ident(plan.indexes[0].name)}"))
        reject(source, plan, reference, lambda db: db.exec_driver_sql(
            f"GRANT SELECT ON {plan.journal} TO {role}"))
        reject(source, plan, reference, lambda db: db.exec_driver_sql(
            f"GRANT SELECT (step) ON {plan.journal} TO {role}"))
        reject(source, plan, reference, lambda db: db.exec_driver_sql(
            f"DROP TABLE {plan.journal}"))
        # A failed owner-controlled downgrade must also preserve V2 and its
        # exact history. Only the explicitly owned synthetic store is used.
        try:
            with source.begin() as db:
                require(plan.transition(db, reference, 1), "Failed downgrade didn't execute")
                raise IntentionalRollback()
        except IntentionalRollback:
            pass
        require(history(source, plan) == first and not apply(source, plan, reference, 2),
                "Rolled-back downgrade changed the applied version")
        # Explicit downgrade removes ONLY V2-owned indexes and appends evidence;
        # it never drops any business objects or history.
        require(apply(source, plan, reference, 1), "Rollback didn't apply")
        require(not apply(source, plan, reference, 1), "Rollback replay changed state")
        require(reads(runtime) == before_read, "Rollback changed native reads")
        require(apply(source, plan, reference, 2), "Reapply didn't apply")
        journal = history(source, plan)
        require([row[2] for row in journal] == ["adopt","apply","revert","apply"], "Invalid rollback chain")
        require(business_rows(source, product) == original and permissions(source, product) == acl,
                "Rollback/reapply changed rows or grants")
        if product == "billing":
            verify_billing_checks(source, plan, reference, tenants[0])
        source.dispose()
        runtime.dispose()
        pg("pg_dump","-Fc","-f","native-fixture.dump","native_source")
        pg("pg_restore","--exit-on-error","--single-transaction","-d","native_restore","native-fixture.dump")
        with restored.begin() as db:
            db.exec_driver_sql(f"GRANT CONNECT ON DATABASE native_restore TO {role}")
        recovered = connect_runtime(restored, role, password)
        stack.callback(recovered.dispose)
        verify_runtime_permissions(recovered, product, plan, journal_exists=True)
        # Compare native definition metadata before replay. On a mismatch
        # the pre-existing exact replay still fails; do not normalize away
        # inconsistent catalog entries merely to make recovery green.
        try:
            require(not apply(restored, plan, reference, 2) and history(restored, plan) == journal,
                    "Restored history failed exact replay")
        except MigrationConflict:
            compare_restored_catalog(source, restored, product)
            raise
        if product == "billing":
            verify_billing_checks(restored, plan, reference, tenants[0])
        require(reads(recovered) == before_read, "Restored native reads changed")
        for args in auth_cases:
            read_workflow(product, recovered, *args, expired=True)
        require(business_rows(restored, product) == original and permissions(restored, product) == acl,
                "Restored rows or ACLs differ")
        require(business_rows(source, product) == original and permissions(source, product) == acl
                and history(source, plan) == journal, "Restore modified source data or history")
        for login, tokens, limited in sessions:
            for token in [*tokens, limited]:
                login.logout(token)
                require(login.resolve(token) is None, "Local session not revoked")
        other.logout(foreign)
        require(other.resolve(foreign) is None, "Foreign local session not revoked")
        evidence = dict(product=product, native_migration_version=2, history_events=len(journal),
                    unchanged_tables=len(original), fixture_rows=sum(map(len, original.values())),
                    tenants=2, security_modes=2, indexed_queries=len(plan.indexes), concurrent_apply_once=True,
                    rollback_reapply=True, exact_restore=True, runtime_acl_unchanged=True)
        if product == "billing":
            evidence.update(reviewed_varchar_checks=2, widened_check_rejected_source_and_restore=True,
                            invalid_value_rejected_source_and_restore=True)
        return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=PRODUCTS)
    args = parser.parse_args()
    print(json.dumps(exercise(args.product), sort_keys=True))


if __name__ == "__main__":
    main()
