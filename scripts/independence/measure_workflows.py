"""Synthetic product read timings. Run explicitly, without accepting connection parameters."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
from importlib import import_module
import json
import secrets
from pathlib import Path
import tomllib
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .rehearse import disposable, elapsed


def unused(*_):
    raise AssertionError("Unexpected provider call")


def fixture(product, engine, tenant, other, subject):
    module = "ithute_" + product
    api = import_module(module)
    if product == "identity":
        return api.create_app, "security/sessions", {}, ["identity.read"]
    if product == "security":
        from ithute_security.overview import Signal, Snapshot

        at = datetime.now(timezone.utc)
        sources = {
            str(org): Snapshot(
                str(org),
                True,
                tuple(Signal(str(org), "medium", at) for _ in range(count)),
            )
            for org, count in ((tenant, 25), (other, 2))
        }
        return (
            api.create_app,
            "summary",
            {"monitor": lambda org, start: sources[org]},
            ["security.read"],
        )
    if product == "billing":
        from ithute_billing.database import initialize as schema
        from ithute_billing.models import BillingPlan, SubscriptionStatus
        from ithute_billing.service import Billing
        from ithute_billing.usage import Usage
        from sqlalchemy import select

        schema(engine)
        sessions = sessionmaker(engine)
        billing = Billing(unused)
        with sessions() as db:
            billing.ensure_default_plans(db)
            for org, code in ((tenant, "starter"), (other, "grow")):
                plan = db.scalar(select(BillingPlan).where(BillingPlan.code == code))
                billing.assign_subscription(db, org, plan, SubscriptionStatus.active)

        def meter(org):
            return Usage(org, 2 if org == tenant else 4, 1, 0, 0, 0, 0, 0, 0, 0)

        return (
            api.create_app,
            "summary",
            {"sessions": sessions, "meter": meter},
            ["billing.read"],
        )
    m = import_module(module + ".storage")
    logic = import_module(module + ".service")
    m.initialize(engine)
    sessions = sessionmaker(engine)
    if product == "business_documents":
        from cryptography.fernet import Fernet
        from hashlib import sha256
        from ithute_document_engine.archive import Save
        from ithute_document_engine.documents import Document

        cipher = Fernet(Fernet.generate_key())
        service = logic.BusinessDocuments(
            sessions=sessions,
            encrypt=lambda value: cipher.encrypt(value.encode()).decode(),
            decrypt=lambda value: cipher.decrypt(value.encode()).decode(),
            digest=lambda value: sha256(value.encode()).hexdigest(),
            worker_url="http://unused.invalid",
        )
        with sessions.begin() as db:
            for org in (tenant, other):
                owner = uuid4()
                db.add(
                    m.Owner(
                        id=owner,
                        tenant_id=org,
                        subject=subject,
                        address=f"{org}@example.invalid",
                        status="active",
                    )
                )
                db.flush()
                for n in range(25):
                    document = Document(
                        kind="delivery",
                        company="Synthetic",
                        party=str(org),
                        reference=f"NOTE-{n}",
                        issued="2026-12-01",
                        detail="Fixture",
                        items=[dict(description="Synthetic", quantity=1)],
                    )
                    service.store.save(db, owner, Save(data=document), commit=False)
        return api.create_app, "documents", {"service": service}, ["documents.read"]
    with sessions.begin() as db:
        db.add_all(m.Account(tenant_id=t) for t in (tenant, other))
        db.flush()
        if product == "customer_operations":
            path = "application/review"
            service = logic.Customers(
                sessions, lambda t, c: logic.Plan(t, c, True, False, 21), unused, unused
            )
            permissions = ["platform.owner", "customer.read"]
            for org in (tenant, other):
                applicant = uuid4()
                db.add(
                    m.Application(
                        tenant_id=org,
                        applicant=applicant,
                        company_name=str(org),
                        plan_code="test",
                    )
                )
                db.add(
                    m.AuditLog(
                        tenant_id=org,
                        actor_user_id=applicant,
                        action="customer.application.create",
                        resource_type="application",
                        resource_id=str(org),
                    )
                )
        elif product == "hardware":
            path = "equipment"
            service = logic.Hardware(sessions, unused, unused)
            permissions = ["platform.owner", "hardware.read"]
            for org in (tenant, other):
                for n in range(25):
                    db.add(
                        m.Equipment(
                            tenant_id=org,
                            name=str(org),
                            tag=f"TEST-{n:02d}",
                            server_id=uuid4(),
                        )
                    )
        elif product == "operations":
            path = "thresholds?hostname=test-0.example.invalid"
            permissions = ["operations.read"]
            service = logic.Operations(
                sessions,
                unused,
                logic.Policy(
                    backup_max_age_seconds=3600,
                    backup_offsite_max_age_seconds=3600,
                    backup_require_offsite=True,
                    operations_slo_target=0.99,
                ),
            )
            for org in (tenant, other):
                for n in range(25):
                    db.add(
                        m.Server(
                            tenant_id=org,
                            name="Synthetic",
                            hostname=f"test-{n}.example.invalid",
                            roles_json='["application"]',
                            region="test",
                            disk_alert_percent=71 if org == tenant else 87,
                        )
                    )
        elif product == "hosting":
            path = "usage"
            permissions = ["hosting.read"]
            service = logic.Hosting(sessions, unused, unused, unused, unused)
            for org, count in ((tenant, 25), (other, 9)):
                for n in range(count):
                    db.add(
                        m.HostingDatabase(
                            tenant_id=org,
                            database_name=f"fixture{n}",
                            engine="postgresql",
                            node_id=uuid4(),
                            username=uuid4().hex,
                            internal_port=5432,
                            encrypted_password="fixture-only",
                            created_by_user_id=uuid4(),
                            status="queued" if n else "cancelled",
                            storage_mb=256,
                            completed_at=None if n else datetime.now(timezone.utc),
                        )
                    )
        elif product == "domains":
            path = "draft-ttl"
            permissions = ["dns.read"]
            service = logic.Domains(sessions, unused, unused, "mail.example.invalid")
            for org in (tenant, other):
                key = uuid4()
                name = f"{org}.invalid"
                db.add(
                    m.Domain(
                        id=key,
                        tenant_id=org,
                        ascii_name=name,
                        unicode_name=name,
                        status=m.DomainStatus.verified,
                        ownership_verified_at=datetime.now(timezone.utc),
                        dns_mode=m.DomainDnsMode.platform,
                        verification_token_hash="disabled",
                        verification_token_hint="fixture",
                        verification_record_name="_test." + name,
                        created_by_user_id=uuid4(),
                        zone_revision=25,
                    )
                )
                db.flush()
                for n in range(25):
                    db.add(
                        m.Record(
                            domain_id=key,
                            name=f"www{n:02d}.{name}",
                            rtype="A",
                            ttl=300,
                            contents=["192.0.2.1"],
                        )
                    )
        elif product == "mail_operations":
            path = "queue"
            permissions = ["mail.queue.read"]
            snapshots = {
                org: logic.QueueSnapshot(
                    org, org, tuple(f"{n:05X}" for n in range(count))
                )
                for org, count in ((tenant, 25), (other, 2))
            }
            service = logic.Operations(
                sessions,
                unused,
                unused,
                unused,
                "gateway.invalid",
                "mail.example.invalid",
                queue=snapshots.get,
            )
        elif product == "developer":
            path = "reviews/pending"
            service = logic.Developer(sessions, unused, unused)
            permissions = ["platform.owner", "developer.step_up", "developer.review"]
            for org in (tenant, other):
                for n in range(25):
                    db.add(
                        m.Request(
                            tenant_id=org,
                            owner_user_id=uuid4(),
                            product="billing",
                            justification=f"Synthetic integration {n}",
                        )
                    )
        else:
            raise ValueError("Unknown product")
    return api.create_app, path, {"service": service}, permissions


def office_fixture(login, engine, tenant, other, subject):
    """Same address and document ID in two tenant-local encrypted libraries."""
    from cryptography.fernet import Fernet
    from sqlalchemy import MetaData
    from ithute_office import create_app
    from ithute_office.cloud import endpoints
    from ithute_office.cloud.models import Snapshot
    from ithute_office.cloud.store import VersionStore, register_versions

    cipher = Fernet(Fernet.generate_key())
    table = register_versions(MetaData())
    table.create(engine)
    store = VersionStore(
        table,
        lambda value: cipher.encrypt(value.encode()).decode(),
        lambda value: cipher.decrypt(value.encode()).decode(),
    )
    sessions = sessionmaker(engine)
    bindings = {}
    bodies = []
    document = uuid4().hex
    address = "fixture@example.invalid"
    for org in (tenant, other):
        owner = secrets.token_hex(32)
        bindings[str(org), subject] = (address, owner)
        fields = dict(address=address, scope=owner, document=document, kind="docx")
        with sessions() as db:
            for revision in (1, 2):
                store.write(
                    db,
                    owner,
                    Snapshot(
                        **fields,
                        previous=revision - 1,
                        title=f"Revision {revision}",
                        pages=[
                            dict(title="Fixture", text=f"{org}-{revision}", cells={})
                        ],
                    ),
                )
        bodies.append(dict(fields, revision=2))

    def session():
        with sessions() as db:
            yield db

    class LocalStorage:
        def routes(self, prefix, resolve):
            return endpoints(prefix, resolve, get_db=session, store=store)

    app = create_app(
        login=login, cloud=LocalStorage(), owner=lambda t, s: bindings.get((t, s))
    )
    return app, bodies


def sample(read, *, sustained=False):
    per_client = 100 if sustained else 10
    for lane in range(4):
        read(lane)
    serial = [read(0) for _ in range(30)]

    def group(lane):
        return [read(lane) for _ in range(per_client)]

    with ThreadPoolExecutor(max_workers=4) as pool:
        parallel = [
            duration for batch in pool.map(group, range(4)) for duration in batch
        ]
    assert len(parallel) == 4 * per_client
    return serial, parallel


def mail_repository(engine, *, sustained=False):
    """Time a mailbox-scoped persistence read separately from HTTP workflows."""
    from ithute_imail.persistence import models as m
    from ithute_imail.persistence.repositories import MailboxRepository

    sessions = sessionmaker(engine)
    tenant, other, owner, peer, job, foreign = (uuid4() for _ in range(6))
    m.Base.metadata.create_all(engine)
    with sessions.begin() as db:
        for org, mailbox, key in ((tenant, owner, job), (other, peer, foreign)):
            db.add(
                m.Mailbox(
                    id=mailbox,
                    tenant_id=org,
                    domain_id=uuid4(),
                    local_part="sample",
                    address=f"sample@{org}.invalid",
                    created_by_user_id=uuid4(),
                    password_hash="disabled",
                )
            )
            db.flush()
            db.add(
                m.ScheduledMail(
                    id=key,
                    mailbox_id=mailbox,
                    scheduled_at=datetime.now(timezone.utc),
                    status="cancelled",
                    body_text=str(org),
                    attachments_json=[
                        {"filename": "sample.txt", "content_b64": "YWJj"}
                    ],
                )
            )

    def read(_):
        start = perf_counter()
        with sessions() as db:
            row = MailboxRepository(db, tenant, owner).scheduled(job)
            duration = elapsed(start)
            assert row.id == job and row.body_text == str(tenant)
            assert row.attachments_json == [
                {"filename": "sample.txt", "content_b64": "YWJj"}
            ]
            assert row.status == "cancelled"
            return duration

    serial, parallel = sample(read, sustained=sustained)
    with sessions() as db:
        assert MailboxRepository(db, tenant, owner).scheduled(foreign) is None
        try:
            MailboxRepository(db, other, owner)
        except PermissionError:
            pass
        else:
            raise AssertionError("Foreign mailbox available")
    return dict(
        product="imail",
        resource="repository.scheduled",
        serial=summarize(serial),
        parallel=summarize(parallel),
    )


def accounting_fixture(login, tenant, other, subject, *, account_lifecycle=None):
    """Read the product's configured company directory, without loading runtime settings."""
    from ithute_accounting.main import create_app
    from ithute_accounting.configuration.settings import Settings

    settings = Settings(
        catalog=dict(
            companies=[
                dict(
                    id=org,
                    slug=str(org),
                    name=str(org),
                    currency="LSL",
                    timezone="Africa/Maseru",
                )
                for org in (tenant, other)
            ]
        ),
        access=dict(
            members=[
                dict(
                    subject=subject,
                    token_sha256=secrets.token_hex(32),
                    grants=[
                        dict(company_id=org, role="viewer") for org in (tenant, other)
                    ],
                )
            ]
        ),
    )
    return create_app(settings=settings, login=login, account_lifecycle=account_lifecycle)


def measure(product, engine, *, sustained=False):
    if product == "imail":
        return mail_repository(engine, sustained=sustained)
    tenant, other = uuid4(), uuid4()
    initialize(engine, product)
    security = None
    if product == "identity":
        from ithute_shared.security import ProductSecurity, initialize as controls

        controls(engine, product)
        security = ProductSecurity(product, engine)
    login = ProductLogin(product, engine, security=security)
    subject = str(uuid4())
    if product == "accounting":
        app = accounting_fixture(login, tenant, other, subject)
        resource = "companies"
        permissions = ["accounting.read"]
    elif product == "office":
        app, bodies = office_fixture(login, engine, tenant, other, subject)
        resource = "documents/open"
        permissions = ["office.documents"]
    else:
        create, resource, options, permissions = fixture(
            product, engine, tenant, other, subject
        )
        app = create(verify=login, **options)
    password = secrets.token_urlsafe(28)
    name = "reviewer@example.invalid"
    login.provision(str(tenant), subject, name, permissions, password=password)
    if product == "identity":
        login.provision(str(other), str(uuid4()), name, permissions, password=password)
        login.local(str(other), name, password)
        login.local(str(tenant), name, password)
    root = "/api/v1/" + product
    path = f"{root}/tenants/{tenant}/{resource}"
    if product == "office":
        path = f"{root}/{resource}"
    elif product == "accounting":
        path = f"{root}/{resource}/{tenant}"
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app)) for _ in range(4)]
        result = clients[0].post(
            root + "/auth/login",
            json=dict(username=name, tenant=str(tenant), password=password),
        )
        assert result.status_code == 200
        token = result.json()["token"]
        headers = {"Authorization": "Bearer " + token}

        def fetch(lane, foreign=False):
            if product == "office":
                return clients[lane].post(
                    path, headers=headers, json=bodies[int(foreign)]
                )
            url = path.replace(str(tenant), str(other)) if foreign else path
            return clients[lane].get(url, headers=headers)

        def read(lane):
            started = perf_counter()
            response = fetch(lane)
            duration = elapsed(started)
            assert (
                response.status_code == 200
                and "no-store" in response.headers["cache-control"]
            )
            data = response.json()
            if product == "accounting":
                assert data["id"] == data["name"] == str(tenant)
                assert data["currency"] == "LSL"
            elif product == "office":
                assert data["scope"] == bodies[0]["scope"] and data["kind"] == "docx"
                assert (
                    data["revision"] == 2 and data["pages"][0]["text"] == f"{tenant}-2"
                )
            elif product == "identity":
                assert len(data) == 2 and sum(x["current"] for x in data) == 1
                assert all(
                    x["method"] == "password" and "fingerprint" not in x for x in data
                )
            elif product == "security":
                assert data["events_total"] == data["unresolved_actionable"] == 25
                assert data["posture"] == "attention"
            elif product == "billing":
                assert data["subscription"]["plan_code"] == "starter"
                assert data["usage"]["mailboxes"] == 2 and data["within_plan"]
            elif product == "hosting":
                assert data["hosting_database_count"] == 24
                assert data["hosting_database_storage_bytes"] == 24 * 256 * 1024**2
            elif product == "operations":
                assert data["tenant_id"] == str(tenant) and data["revision"] == 0
                assert data["limits"]["disk_alert_percent"] == 71
            elif product == "hardware":
                assert len(data) == 25 and all(
                    item["name"] == str(tenant) for item in data
                )
            elif product == "domains":
                assert not data["more"] and len(data["items"]) == 25
                assert all(
                    item["domain"] == f"{tenant}.invalid"
                    and item["revision"] == 25
                    and item["name"] == f"www{n:02d}.{tenant}.invalid"
                    and item["ttl"] == 300
                    and "contents" not in item
                    for n, item in enumerate(data["items"])
                )
            elif product == "business_documents":
                assert not data["more"] and len(data["items"]) == 25
                assert len({item["id"] for item in data["items"]}) == 25
                assert all(
                    item["caption"].endswith(str(tenant)) and item["revision"] == 1
                    for item in data["items"]
                )
            elif product == "mail_operations":
                assert data == {
                    "snapshot_id": str(tenant),
                    "deferred": [f"{n:05X}" for n in range(25)],
                }
            elif product == "developer":
                assert len(data["items"]) == 25 and not data["more"]
                assert all(item["tenant_id"] == str(tenant) for item in data["items"])
            else:
                assert data["tenant_id"] == data["company_name"] == str(tenant)
                assert data["status"] == "pending" and data["trial_days"] == 21
            return duration

        serial, parallel = sample(read, sustained=sustained)
        expected_denial = 404 if product == "accounting" else 403
        assert fetch(0, foreign=True).status_code == expected_denial
        login.logout(token)
        assert fetch(0).status_code == 401
        return dict(
            product=product,
            resource=resource,
            serial=summarize(serial),
            parallel=summarize(parallel),
        )


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reverse", action="store_true", help="Read the same fixtures in reverse order"
    )
    parser.add_argument(
        "--sustained",
        action="store_true",
        help="Run 100 reads on each of four clients per product instead of 10",
    )
    options = parser.parse_args()
    products = (
        "customer_operations",
        "developer",
        "hardware",
        "identity",
        "security",
        "billing",
        "operations",
        "hosting",
        "domains",
        "business_documents",
        "mail_operations",
        "office",
        "accounting",
        "imail",
    )
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    assert len(products) == 14 and set(products) == set(
        tomllib.loads(catalog.read_text())["products"]
    )
    with disposable() as (fresh, _):
        for product in reversed(products) if options.reverse else products:
            engine = fresh("workflow_" + product)
            try:
                result = measure(product, engine, sustained=options.sustained)
                print(json.dumps(result), flush=True)
            finally:
                engine.dispose()


if __name__ == "__main__":
    run()
