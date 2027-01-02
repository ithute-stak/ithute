"""Bounded actual Hosting and Domains review/write/receipt workloads.

Requires the independently accepted local-control-plane workflows. Loops over
disposable PostgreSQL fixtures, local auth and loopback HTTP only. No external
provider, production data, infra operation, payment, certificate or deployment.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from secrets import token_urlsafe
from time import perf_counter, time
from uuid import UUID, uuid4

from httpx import Client
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize as initialize_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices
from .reviewed_control_plane_delta import reconcile_batch
from .composite_fixture_login import CompositeFixtureLogin
from .workload_archive import rehearse_partial

SIZE = 512
STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)


def prohibit(*args, **kwargs):
    raise AssertionError("Only local reviewed metadata operations are allowed")


def fixture(product, source, tenants, actors):
    """Install only repository schema and deterministic synthetic rows."""
    if product == "hosting":
        from ithute_hosting import storage as m

        def fields(lane, i, key):
            org, actor = tenants[lane], actors[lane]
            status = "suspended" if i % 2 else "configured"
            return dict(id=key, tenant_id=org, node_id=nodes[lane],
                        domain_id=None, name=f"Fixture project {lane}-{i}", slug=f"fixture-{lane}-{i}",
                        hostname=None, runtime="static", storage_mb=512, memory_mb=256,
                        cpu_millicores=300, pid_limit=64, status=status,
                        rules_version=m.HOSTING_RULES_VERSION, rules_accepted_at=STAMP,
                        rules_accepted_by_user_id=actor, created_by_user_id=actor,
                        created_at=STAMP, updated_at=STAMP)

        nodes = [uuid4(), uuid4()]
        model = m.HostingProject
    else:
        from ithute_domains import storage as m

        def fields(lane, i, key):
            name = f"fixture-{lane}-{i}.invalid"
            return dict(id=key, tenant_id=tenants[lane], ascii_name=name, unicode_name=name,
                        status=m.DomainStatus.verified, dns_mode=m.DomainDnsMode.external,
                        verification_token_hash=hashlib.sha256(str(key).encode()).hexdigest(),
                        verification_token_hint=str(key)[:8],
                        verification_record_name="_ithute-fixture." + name,
                        ownership_verified_at=STAMP, created_by_user_id=actors[lane],
                        zone_revision=i % 3, created_at=STAMP, updated_at=STAMP)
        model = m.Domain
    keys = [[uuid4() for _ in range(SIZE)] for _ in tenants]
    ancillary = []
    values = [fields(lane, i, key) for lane, row in enumerate(keys) for i, key in enumerate(row)]
    m.initialize(source)
    with source.begin() as connection:
        connection.execute(m.Account.__table__.insert(), [{"tenant_id": org} for org in tenants])
        connection.execute(model.__table__.insert(), values)
        if product == "hosting":
            # Exactly the local creation audit fields required by the workflow.
            connection.execute(m.Audit.__table__.insert(), [
                dict(id=uuid4(), tenant_id=row["tenant_id"], actor=row["created_by_user_id"],
                     action="hosting.project.create", resource="hosting_project", resource_id=row["id"],
                     recorded_at=STAMP,
                     details=json.dumps({k: str(row[k]) if k == "node_id" else row[k]
                         for k in ("node_id", "runtime", "storage_mb", "memory_mb",
                                   "cpu_millicores", "rules_version")}, sort_keys=True))
                for row in values
            ])
            # Imported suspended fixture rows retain their prior legitimate
            # local update metadata. No placement or infrastructure is called.
            connection.execute(m.Audit.__table__.insert(), [
                dict(id=uuid4(), tenant_id=row["tenant_id"], actor=row["created_by_user_id"],
                     action="hosting.project.update", resource="hosting_project", resource_id=row["id"],
                     details=json.dumps({"changed_fields": ["status"]}, sort_keys=True),
                     recorded_at=STAMP)
                for row in values if row["status"] == "suspended"
            ])
            # Complete modeled control-plane inventory, not a live database
            # provision. One independently encrypted synthetic credential per
            # tenant; cipher key and expected bytes remain in memory.
            from cryptography.fernet import Fernet
            for lane, tenant in enumerate(tenants):
                cipher, credential = Fernet(Fernet.generate_key()), token_urlsafe(24).encode()
                ident = uuid4()
                connection.execute(m.HostingDatabase.__table__.insert(), dict(id=ident,
                    tenant_id=tenant, project_id=keys[lane][-1], node_id=nodes[lane], engine="postgresql",
                    database_name=f"fixture_{lane}", username=f"fixture_user_{lane}",
                    encrypted_password=cipher.encrypt(credential).decode(), internal_port=5432,
                    storage_mb=128, status="queued", operation="provision", created_by_user_id=actors[lane],
                    created_at=STAMP, updated_at=STAMP))
                connection.execute(m.Audit.__table__.insert(), dict(
                    id=uuid4(), tenant_id=tenant, actor=actors[lane], action="hosting.database.create",
                    resource="hosting_database", resource_id=ident, recorded_at=STAMP,
                    details=json.dumps(dict(engine="postgresql", database_name=f"fixture_{lane}",
                        project_id=str(keys[lane][-1]), node_id=str(nodes[lane]), storage_mb=128,
                        placement_mode="project_colocation", placement_score=0,
                        placement_server_id=None), sort_keys=True)))
                connection.execute(m.Source.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                    source_type="zip", size_bytes=128+lane, status="ready"))
                ancillary.append(dict(id=ident, cipher=cipher, credential=credential))
        else:
            # Existing verified claims carry synthetic successful ownership
            # histories. They must be present before the deliberate audit-only
            # omission can be distinguished from an already empty archive.
            connection.execute(m.DomainVerificationAttempt.__table__.insert(), [
                dict(id=uuid4(), domain_id=row["id"], actor_user_id=row["created_by_user_id"],
                     success=True, created_at=STAMP)
                for row in values
            ])
            connection.execute(m.Audit.__table__.insert(), [
                dict(id=uuid4(), tenant_id=row["tenant_id"], actor=row["created_by_user_id"],
                     resource=row["id"], action="domain.verify", details={"success": True},
                     created_at=STAMP)
                for row in values
            ])
            # Keep additional prior claims out of the measured write set, so
            # the existing 1,024 reviewed fixture domains are unchanged.
            for lane, tenant in enumerate(tenants):
                row = fields(lane, SIZE, uuid4())
                row.update(dns_mode=m.DomainDnsMode.platform, zone_revision=0)
                connection.execute(m.Domain.__table__.insert(), row)
                connection.execute(m.DomainVerificationAttempt.__table__.insert(), dict(
                    id=uuid4(), domain_id=row["id"], actor_user_id=actors[lane], success=True, created_at=STAMP))
                connection.execute(m.DomainEvent.__table__.insert(), dict(id=uuid4(), domain_id=row["id"],
                    tenant_id=tenant, actor_user_id=actors[lane], event_type="domain.verify",
                    metadata_json=json.dumps({"success": True}), created_at=STAMP))
                connection.execute(m.Audit.__table__.insert(), dict(id=uuid4(), tenant_id=tenant,
                    actor=actors[lane], resource=row["id"], action="domain.verify",
                    details={"success": True}, created_at=STAMP))
                ancillary.append(dict(id=row["id"], name=row["ascii_name"]))
    return keys, ancillary


def configuration(product, login, runtime, tenants, *, licensed=True, disconnected=False, routing_disconnected=False):
    """Use actual product app and local licenses, with strictly simulated package reads."""
    if product == "hosting":
        from ithute_hosting import create_app
        from ithute_hosting.service import Hosting, Package
        from .hosting_project_status_delta import exact_delta

        def package(tenant):
            assert tenant in tenants
            return Package(tenant, plan_ids[tenant], "fixture", "Fixture", True,
                           1024, 1000, 512, SIZE*2, SIZE*1024, 1, 1024, 1024)

        plan_ids = {org: uuid4() for org in tenants}
        app = create_app(verify=login, service=Hosting(
            sessionmaker(runtime), None if disconnected else package,
            None if disconnected or routing_disconnected else prohibit,
            None if disconnected or routing_disconnected else prohibit, prohibit))
        rights, capability = ["hosting.read", "hosting.manage"], "manage"
        changed = {("hosting", "hosting_projects"): ("id", "project_id")}
        added = {("hosting", "hosting_audit"): ("id", "request_id")}
        subject = "project_id"
    else:
        if disconnected or routing_disconnected:
            raise ValueError("Disconnected assembly in this fixture is specific to Hosting")
        from ithute_domains import create_app
        from ithute_domains.service import Domains, Package
        from .domain_certificate_delta import delta as exact_delta

        def package(tenant):
            assert tenant in tenants
            return Package(tenant, True, SIZE*2, 8)

        app = create_app(verify=login, service=Domains(
            sessionmaker(runtime), package, prohibit, "mail.fixture.invalid", certificate=prohibit))
        rights, capability = ["dns.read", "dns.manage"], "orders"
        changed = {}
        added = {("domains", "audit"): ("id", "request_id"),
                 ("domains", "renewal_reviews"): ("domain_id", "domain_id")}
        subject = "domain_id"
    ProductLicenses(product, {"fixture": {product: [capability]}}, [
        Subscription(str(tenant), "fixture", "active", 0, int(time())+1800 if licensed else 1)
        for tenant in tenants], required={right: capability for right in rights}).install(app)
    return app, changed, added, subject, exact_delta


def require(response, status=200):
    assert response.status_code == status, response.status_code
    if status == 200:
        assert "no-store" in response.headers["cache-control"]
    return response.json()


def exercise(product, *, secured, reverse, native_http_login=False):
    if product == "hosting":
        from .hosting_project_status_browser import restricted
        prefix, cross_name, cross_product = "project_status", "cross", "domains"
        permissions = ["hosting.read", "hosting.manage"]
    else:
        from .domains_certificate_browser import restricted
        prefix, cross_name, cross_product = "cert", "cross_auth", "hosting"
        permissions = ["dns.read", "dns.manage"]
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restored, auth, cross = [fresh(prefix+"_"+n) for n in
                                          ("source", "restore", "auth", cross_name)]
        for engine in (source, restored, auth, cross):
            stack.callback(engine.dispose)
        tenants = [uuid4(), uuid4()]
        authors = [uuid4(), uuid4()]
        readers = [uuid4(), uuid4()]
        fixture_login = CompositeFixtureLogin(product, auth, secured=secured)
        initialize_login(cross, cross_product)
        cross_login = ProductLogin(cross_product, cross)
        login = fixture_login.login
        identity = authors + readers
        tokens = [fixture_login.provision_and_sign_in(tenant, actor, "writer", permissions)
                  for tenant, actor in zip(tenants, authors)]
        if secured:
            for tenant in tenants:
                fixture_login.provision_and_sign_in(tenant, uuid4(), "policy-maker", ["guard.request"])
                fixture_login.provision_and_sign_in(tenant, uuid4(), "policy-approver", ["guard.review"])
        # Domains routes use dns.*. Its separate local product-role policy
        # exercises only a synthetic domains.review grant, never DNS authority.
        reader_rights = sorted(set(permissions) | ({fixture_login.policy_right} if secured else set()))
        tokens.extend(fixture_login.provision_and_sign_in(tenant, actor, "reviewer", reader_rights)
                      for tenant, actor in zip(tenants, readers))
        limited = fixture_login.provision_and_sign_in(
            tenants[0], uuid4(), "fixture-read-only", permissions[:1])
        # Independent cross-product token with the same subject/tenant and rights.
        password = token_urlsafe(24)
        cross_login.provision(str(tenants[0]), str(authors[0]), "fixture-cross",
                              permissions, password=password)
        cross_token = cross_login.local(str(tenants[0]), "fixture-cross", password)["token"]
        def close_tokens():
            for actor in fixture_login.actors:
                fixture_login.login.logout(actor.token)
                assert fixture_login.login.resolve(actor.token) is None
            cross_login.logout(cross_token)
            assert cross_login.resolve(cross_token) is None
        stack.callback(close_tokens)
        keys, ancillary = fixture(product, source, tenants, authors)
        prior_aux = []
        source_app, *_ = configuration(product, login, source, tenants)
        with _loopback(source_app) as source_origin:
            for lane, tenant in enumerate(tenants):
                path = f"/api/v1/{product}/tenants/{tenant}"
                with Client(base_url=source_origin, trust_env=False, timeout=10,
                            headers={"Authorization": "Bearer "+tokens[lane]}) as prior:
                    if product == "hosting":
                        listing = require(prior.get(path+"/databases"))
                        assert len(listing["items"]) == 1
                        row = listing["items"][0]
                        assert row["id"] == str(ancillary[lane]["id"]) and row["project_id"] == str(keys[lane][-1])
                        assert row["tenant_id"] == str(tenant) and row["status"] == "queued"
                        assert "encrypted_password" not in row and "password" not in row
                        usage = require(prior.get(path+"/usage"))
                        assert usage["hosting_database_count"] == 1
                        assert usage["hosting_source_storage_bytes"] == 128+lane
                        prior_aux.append((listing, usage))
                    else:
                        claim = path+"/claims/"+str(ancillary[lane]["id"])
                        name = ancillary[lane]["name"]
                        zone = require(prior.put(claim+"/zone", json={"expected_revision": 0,
                            "name": "www."+name, "type": "A", "ttl": 300, "contents": ["192.0.2.1"]}))
                        assert zone["revision"] == 1 and zone["published"] is False
                        assert zone["rrsets"] == [{"name": "www."+name, "type": "A", "ttl": 300,
                            "records": [{"content": "192.0.2.1", "disabled": False}]}]
                        intent = dict(order_id=str(uuid4()), domain_name=name, operation="renew", years=1)
                        order = require(prior.post(path+"/order-requests", json=intent))
                        assert order == dict(intent, tenant_id=str(tenant), status="pending", dispatch_attempted=False)
                        assert require(prior.get(path+"/order-requests/receipt", params=intent)) == order
                        preview = require(prior.get(path+"/certificate-review", params={"name": name}))
                        review = require(prior.post(path+"/certificate-review", json=preview))
                        assert review["status"] == "pending" and review["issued"] is False
                        assert require(prior.get(path+"/certificate-review/receipt", params={"request_id": preview["request_id"]})) == review
                        prior_aux.append((zone, intent, order, preview, review))
        baseline = snapshot(source)
        audit = (product, "hosting_audit" if product == "hosting" else "audit")
        assert len(baseline[audit]) == (3*SIZE+2 if product == "hosting" else 2*SIZE+8)
        expected_tables = ({"hosting_projects", "hosting_databases", "hosting_sources", "hosting_audit",
            "hosting_accounts"} if product == "hosting" else {"domains", "domain_verification_attempts",
            "domain_events", "accounts", "draft_records", "orders", "renewal_reviews", "audit"})
        assert {name for schema, name in baseline if schema == product} == expected_tables
        assert all(baseline[product, name] for name in expected_tables)
        partial = rehearse_partial(fresh, pg, source, prefix, product,
                                   "hosting_audit" if product == "hosting" else "audit", baseline)
        pg("pg_dump", "-Fc", "--schema="+product, "-f", "workload.dump", prefix+"_source")
        pg("pg_restore", "-e", "-1", "-d", prefix+"_restore", "workload.dump")
        assert snapshot(restored) == baseline
        old_writer = tokens[0]
        login, renewed, auth_databases = fixture_login.recover(fresh, pg, stack, service_partial=partial)
        tokens = [renewed[token] for token in tokens]
        limited = renewed[limited]
        runtime = stack.enter_context(restricted(restored))
        with runtime.connect() as db:
            for name in (partial, *auth_databases):
                assert db.scalar(text("SELECT has_database_privilege(current_user, :name, 'CONNECT')"),
                                 {"name": name}) is False
        if product == "hosting":
            # Verify the independently retained synthetic credential bytes
            # against ciphertext from the restored database, not an API secret.
            with restored.connect() as db:
                for item in ancillary:
                    sealed = db.scalar(text("SELECT encrypted_password FROM hosting.hosting_databases WHERE id=:id"),
                        {"id": item["id"]})
                    assert item["cipher"].decrypt(sealed.encode()) == item["credential"]
        app, changed, added, subject, single_delta = configuration(product, login, runtime, tenants)
        origin = stack.enter_context(_loopback(app))
        if native_http_login:
            native = fixture_login.rotate_native(origin)
            tokens = [native[token] for token in tokens]
            limited = native[limited]
        clients = [stack.enter_context(Client(base_url=origin, trust_env=False, timeout=10,
                   headers={"Authorization": "Bearer "+token})) for token in tokens]
        def path(lane):
            return f"/api/v1/{product}/tenants/{tenants[lane]}"
        for lane in range(2):
            current = clients[lane]
            base = path(lane)
            if product == "hosting":
                listing, usage = prior_aux[lane]
                assert require(current.get(base+"/databases")) == listing
                assert require(current.get(base+"/usage")) == usage
                require(clients[1-lane].get(base+"/databases"), 403)
            else:
                zone, intent, order, preview, review = prior_aux[lane]
                zone_path = base+"/claims/"+str(ancillary[lane]["id"])+"/zone"
                assert require(current.get(zone_path)) == zone
                assert require(current.get(base+"/order-requests/receipt", params=intent)) == order
                assert require(current.get(base+"/certificate-review/receipt",
                    params={"request_id": preview["request_id"]})) == review
                require(clients[1-lane].get(zone_path), 403)
                require(clients[2+lane].get(base+"/order-requests/receipt", params=intent), 404)
        assert snapshot(restored) == baseline

        def review_path(lane):
            return path(lane) + ("/projects/status-review" if product == "hosting" else "/certificate-review")
        def params(lane, index):
            if product == "hosting":
                return {"project_id": str(keys[lane][index]),
                        "target_status": "configured" if index % 2 else "suspended"}
            return {"name": f"fixture-{lane}-{index}.invalid"}
        def verify_review(data, lane, i, actor):
            assert data[subject] == str(keys[lane][i])
            assert data["tenant_id"] == str(tenants[lane]) and data["actor_id"] == str(actor)
            assert UUID(data["request_id"]).version == 4
            if product == "hosting":
                assert data["node_id"] and data["domain_id"] is None
                assert data["slug"] == f"fixture-{lane}-{i}"
                assert data["target_status"] == params(lane, i)["target_status"]
                assert data["status"] == ("suspended" if i % 2 else "configured")
                assert data["history_count"] == 1 + (i % 2)
                assert [data[k] for k in ("storage_mb", "memory_mb", "cpu_millicores", "pid_limit")] == [512,256,300,64]
            else:
                assert data["name"] == params(lane, i)["name"] and data["zone_revision"] == i % 3
                assert data["dns_mode"] == "external"
        def prepare(client, lane, i, actor):
            data = require(client.get(review_path(lane), params=params(lane, i)))
            verify_review(data, lane, i, actor)
            return data
        def change_path(lane):
            return path(lane)+("/projects/status-change" if product == "hosting" else "/certificate-review")
        def receipt_path(lane):
            return path(lane)+("/projects/status-receipt" if product == "hosting" else "/certificate-review/receipt")
        # Prove unauthenticated, cross-product, cross-tenant and unknown foreign
        # subject reads do not alter any fixture rows; do not include these in timings.
        with Client(base_url=origin, trust_env=False) as other:
            require(other.get(review_path(0), params=params(0,0)), 401)
            require(other.get(review_path(0), params=params(0,0),
                              headers={"Authorization": "Bearer "+old_writer}), 401)
            require(other.get(review_path(0), params=params(0,0),
                              headers={"Authorization": "Bearer "+cross_token}), 401)
        with Client(base_url=origin, trust_env=False,
                    headers={"Authorization": "Bearer "+limited}) as reader_only:
            require(reader_only.get(review_path(0), params=params(0,0)), 403)
        # Same authenticated tenant and permissions with an expired fixture
        # license: denial must precede access to a reviewed resource.
        unlicensed, *_ = configuration(product, login, runtime, tenants, licensed=False)
        with _loopback(unlicensed) as without_license:
            with Client(base_url=without_license, trust_env=False,
                        headers={"Authorization": "Bearer "+tokens[0]}) as client:
                require(client.get(review_path(0), params=params(0,0)), 403)
        require(clients[0].get(review_path(1), params=params(1,0)), 403)
        require(clients[0].get(review_path(0), params=params(1,0)), 404)
        assert snapshot(restored) == baseline
        results = [[None]*ROUNDS for _ in tenants]
        def write(lane, index):
            client = clients[lane]
            started = perf_counter()
            reviewed = prepare(client, lane, index, authors[lane])
            saved = require(client.post(change_path(lane), json=reviewed))
            assert saved["review"] == reviewed
            if product == "hosting":
                assert saved["status"] == reviewed["target_status"]
            else:
                assert saved["status"] == "pending" and saved["issued"] is False
            actual = require(client.get(receipt_path(lane),
                                        params={"request_id": reviewed["request_id"]}))
            assert actual == saved
            results[lane][index] = actual
            return (perf_counter()-started)*1000
        def read(lane, index):
            for i in reader_indices(index, lane, SIZE):
                started = perf_counter()
                prepare(clients[2+lane], lane, i, readers[lane])
                yield (perf_counter()-started)*1000
        writes, reads = measure_batches(write, read, reverse=reverse)
        saved = [row for lane in results for row in lane]
        assert all(row is not None for row in saved)
        final = snapshot(restored)
        reconcile_batch(baseline, final, saved, changed=changed, added=added,
                        subject_key=subject, single_delta=single_delta)
        # All receipts preserve scope and replay is insert-free.
        for lane, rows in enumerate(results):
            for row in rows:
                intent = row["review"]
                require(clients[2+lane].get(receipt_path(lane),
                    params={"request_id": intent["request_id"]}),404)
                require(clients[lane].post(change_path(lane), json=intent),409)
        assert snapshot(source) == baseline and snapshot(restored) == final
        if product == "hosting":
            # Separate explicit no-provider assembly, installed packages only,
            # retaining the same restored authority. Keep these extra steps
            # outside the timed sample and reconcile each full-table delta.
            disconnected, *_ = configuration(product, login, runtime, tenants, disconnected=True)
            with _loopback(disconnected) as local_origin:
                local_clients = [stack.enter_context(Client(base_url=local_origin, trust_env=False, timeout=10,
                    headers={"Authorization":"Bearer "+token})) for token in tokens]
                for lane in range(2):
                    local = local_clients[lane]
                    connected = clients[lane]
                    base = path(lane)
                    for route in ("/projects", "/databases"):
                        left, right = require(local.get(base+route)), require(connected.get(base+route))
                        assert sorted(left["items"], key=lambda row: row["id"]) == sorted(right["items"], key=lambda row: row["id"])
                    assert require(local.get(base+"/usage")) == require(connected.get(base+"/usage"))
                    # A previously committed receipt remains readable without
                    # the plan, placement, or domain callback installed.
                    prior = results[lane][0]
                    receipt_query = {"request_id":prior["review"]["request_id"]}
                    assert require(local.get(receipt_path(lane), params=receipt_query)) == prior
                    require(local_clients[2+lane].get(receipt_path(lane), params=receipt_query),404)
                    require(local_clients[1-lane].get(receipt_path(lane), params=receipt_query),403)
                    # Deliberate reviewed suspension under a disconnected
                    # service; use a project outside the measured write set.
                    key = keys[lane][SIZE-2]
                    intent = {"project_id":str(key), "target_status":"suspended"}
                    reviewed = require(local.get(review_path(lane), params=intent))
                    assert reviewed["project_id"] == str(key) and reviewed["status"] == "configured"
                    assert reviewed["actor_id"] == str(authors[lane])
                    saved_local = require(local.post(change_path(lane), json=reviewed))
                    assert saved_local["review"] == reviewed and saved_local["status"] == "suspended"
                    changed_local = snapshot(restored)
                    single_delta(final, changed_local, saved_local)
                    query_receipt = {"request_id":reviewed["request_id"]}
                    assert require(local.get(receipt_path(lane), params=query_receipt)) == saved_local
                    require(local.post(change_path(lane), json=reviewed),409)
                    assert snapshot(restored) == changed_local
                    resume = dict(intent, target_status="configured")
                    denied = local.get(review_path(lane), params=resume)
                    require(denied,503)
                    assert "no-store" in denied.headers["cache-control"]
                    # A current, connected review cannot bypass the missing
                    # plan at submission time. No new reservation either.
                    resumed_review = require(connected.get(review_path(lane), params=resume))
                    denied = local.post(change_path(lane), json=resumed_review)
                    require(denied,503)
                    assert "no-store" in denied.headers["cache-control"]
                    denied = local.post(base+"/databases/reservations",
                        json={"name":"fixture_offline_denied","engine":"postgresql","storage_mb":128})
                    require(denied,503)
                    assert "no-store" in denied.headers["cache-control"]
                    assert snapshot(restored) == changed_local
                    # Reconnect the simulated package adapter and deliberately
                    # resume the reviewed local status, not external hosting.
                    resumed = require(connected.post(change_path(lane), json=resumed_review))
                    assert resumed["review"] == resumed_review and resumed["status"] == "configured"
                    final = snapshot(restored)
                    single_delta(changed_local, final, resumed)
                    assert require(local.get(receipt_path(lane), params={"request_id":resumed_review["request_id"]})) == resumed
                    # The previous suspension is no longer the exact current
                    # persisted state, so its old receipt requires review.
                    require(local.get(receipt_path(lane), params=query_receipt),409)
                    assert snapshot(restored) == final and snapshot(source) == baseline
            # Package available but either required routing/placement proof
            # absent: exercise both guards through the actual create API.
            partial_routes, *_ = configuration(product, login, runtime, tenants, routing_disconnected=True)
            with _loopback(partial_routes) as partial_origin:
                for lane in range(2):
                    with Client(base_url=partial_origin, trust_env=False, timeout=10,
                                headers={"Authorization":"Bearer "+tokens[lane]}) as local:
                        intent = dict(name="Fixture denied local project", runtime="static",
                                      storage_mb=128, accept_hosting_rules=True)
                        for payload, detail in (
                            (dict(intent, domain_id=str(uuid4())), "Hosting domain unavailable"),
                            (intent, "Hosting placement unavailable"),
                        ):
                            reply = local.post(path(lane)+"/projects", json=payload)
                            assert require(reply,503) == {"detail":detail}
                            assert "no-store" in reply.headers["cache-control"]
                        assert snapshot(restored) == final
            print(f"Hosting explicitly absent package/domain/placement: exact local suspension, denied resumption/reservation and recovered local status; security={secured}; reverse={reverse}; native_http={native_http_login}", flush=True)
        auth_events = fixture_login.retire()
        require(clients[0].get(review_path(0), params=params(0,0)), 401)
        assert snapshot(restored) == final
        report = evidence(writes, reads, reverse=reverse, secured=secured)
        report.update(product=product, seeded_per_tenant=SIZE, tenants=2, verified_receipts=len(saved), enrolled_actors=len(identity)+1 if secured else 0,
                      incomplete_archive_rejected=True,
                      complete_auth_restore=True, incomplete_auth_quarantined=True,
                      retired_source_sessions=True, auth_source_unchanged=True,
                      native_http_login=native_http_login,
                      native_http_actor_count=len(fixture_login.actors) if native_http_login else 0,
                      restored_actor_count=len(fixture_login.actors),
                      reconciled_security_events=auth_events, service_tables=len(expected_tables),
                      ancillary_history_receipts=len(prior_aux))
        print(json.dumps(report, sort_keys=True), flush=True)
        assert report["within_bounds"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("hosting", "domains"))
    parser.add_argument("--native-http-login", action="store_true")
    args = parser.parse_args()
    # Never short-circuit a failed mode or hide it under a successful mode.
    for secured in (False, True):
        for reverse in (False, True):
            exercise(args.product, secured=secured, reverse=reverse,
                     native_http_login=args.native_http_login)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main()
