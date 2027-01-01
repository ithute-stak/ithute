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
from .workload_fixture_login import FixtureLogin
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
    return keys


def configuration(product, login, runtime, tenants, *, licensed=True):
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
            sessionmaker(runtime), package, prohibit, prohibit, prohibit))
        rights, capability = ["hosting.read", "hosting.manage"], "manage"
        changed = {("hosting", "hosting_projects"): ("id", "project_id")}
        added = {("hosting", "hosting_audit"): ("id", "request_id")}
        subject = "project_id"
    else:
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


def exercise(product, *, secured, reverse):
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
        fixture_login = FixtureLogin(product, auth, secured=secured)
        initialize_login(cross, cross_product)
        cross_login = ProductLogin(cross_product, cross)
        login = fixture_login.login
        identity = authors + readers
        tokens = []
        for slot, actor in enumerate(identity):
            tenant = tenants[slot % 2]
            tokens.append(fixture_login.provision_and_sign_in(
                tenant, actor, f"fixture-{slot}", permissions))
        limited = fixture_login.provision_and_sign_in(
            tenants[0], uuid4(), "fixture-read-only", permissions[:1])
        # Independent cross-product token with the same subject/tenant and rights.
        password = token_urlsafe(24)
        cross_login.provision(str(tenants[0]), str(authors[0]), "fixture-cross",
                              permissions, password=password)
        cross_token = cross_login.local(str(tenants[0]), "fixture-cross", password)["token"]
        def close_tokens():
            for token in [*tokens, limited]:
                login.logout(token)
                assert login.resolve(token) is None
            cross_login.logout(cross_token)
            assert cross_login.resolve(cross_token) is None
        stack.callback(close_tokens)
        keys = fixture(product, source, tenants, authors)
        baseline = snapshot(source)
        audit = (product, "hosting_audit" if product == "hosting" else "audit")
        assert len(baseline[audit]) == (3 if product == "hosting" else 2) * SIZE
        partial = rehearse_partial(fresh, pg, source, prefix, product,
                                   "hosting_audit" if product == "hosting" else "audit", baseline)
        pg("pg_dump", "-Fc", "--schema="+product, "-f", "workload.dump", prefix+"_source")
        pg("pg_restore", "-e", "-1", "-d", prefix+"_restore", "workload.dump")
        assert snapshot(restored) == baseline
        runtime = stack.enter_context(restricted(restored))
        with runtime.connect() as db:
            assert db.scalar(text("SELECT has_database_privilege(current_user, :name, 'CONNECT')"),
                             {"name": partial}) is False
        app, changed, added, subject, single_delta = configuration(product, login, runtime, tenants)
        origin = stack.enter_context(_loopback(app))
        clients = [stack.enter_context(Client(base_url=origin, trust_env=False, timeout=10,
                   headers={"Authorization": "Bearer "+token})) for token in tokens]
        def path(lane):
            return f"/api/v1/{product}/tenants/{tenants[lane]}"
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
        report = evidence(writes, reads, reverse=reverse, secured=secured)
        report.update(product=product, seeded_per_tenant=SIZE, tenants=2, verified_receipts=len(saved), enrolled_actors=len(identity)+1 if secured else 0,
                      incomplete_archive_rejected=True)
        print(json.dumps(report, sort_keys=True), flush=True)
        assert report["within_bounds"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("hosting", "domains"))
    args = parser.parse_args()
    # Never short-circuit a failed mode or hide it under a successful mode.
    for secured in (False, True):
        for reverse in (False, True):
            exercise(args.product, secured=secured, reverse=reverse)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main()
