"""PostgreSQL recovery and timing drill. No connection arguments or existing databases."""

from contextlib import contextmanager
import json
import os
import socket
import secrets
from pathlib import Path
import statistics
import sys
import subprocess
import tempfile
from time import perf_counter
import tomllib
from uuid import uuid4

from sqlalchemy import create_engine, select, URL

from ithute_shared import documents, workers
from ithute_shared.health import database, worker_health
from ithute_shared.integrations import Event, Integrations
from ithute_shared.login import initialize, ProductLogin
from ithute_shared.login.notices import notices, ProductInbox
from ithute_shared.login.storage import accounts, deployment, sessions
from ithute_shared.login.upgrades import apply
from ithute_shared.reports import document_summary, inbox_summary


@contextmanager
def disposable():
    with tempfile.TemporaryDirectory(prefix="ithute-drill-", dir="/tmp") as path:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        password = secrets.token_hex(32)
        env = {
            "PATH": os.environ["PATH"],
            "HOME": path,
            "PGHOST": "127.0.0.1",
            "PGPASSWORD": password,
            "PGUSER": "postgres",
            "PGPORT": str(port),
            "LC_ALL": "C",
        }

        def run(*args, stdin=None):
            subprocess.run(
                args,
                cwd=path,
                input=stdin,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=90,
            )

        run(
            "initdb",
            "-U",
            "postgres",
            "-D",
            "data",
            "--auth-local=trust",
            "--auth-host=scram-sha-256",
            "--pwfile=/dev/stdin",
            "-E",
            "UTF8",
            stdin=(password + "\n").encode(),
        )
        run(
            "pg_ctl",
            "-D",
            "data",
            "-l",
            "server.log",
            "-o",
            f"-h 127.0.0.1 -k '' -p {port}",
            "-w",
            "start",
        )
        try:

            def fresh(name):
                run("createdb", name)
                return create_engine(
                    URL.create(
                        "postgresql+psycopg",
                        username="postgres",
                        database=name,
                        host="127.0.0.1",
                        port=port,
                        password=password,
                    ),
                    hide_parameters=True,
                )

            yield fresh, run
        finally:
            run("pg_ctl", "-D", "data", "-m", "fast", "-w", "stop")


def elapsed(start):
    return round(1000 * (perf_counter() - start), 2)


def drill(product, fresh, run):
    original = fresh("source_" + product)
    restored = fresh("restore_" + product)
    tenant = "synthetic"
    account = "fixture@example.org"
    secret = uuid4().hex
    rights = [product + ".files.read", product + ".reports.read"]
    routes = Integrations(product, timeout=1)
    event = Event(product, tenant, "fixture", "created", uuid4())
    try:
        initialize(original, product)
        documents.initialize(original, product)
        workers.initialize(original, product)
        with original.begin() as db:
            apply(db, product, ["notice_preferences", "notices"])
        login = ProductLogin(product, original)
        login.provision(tenant, "subject", account, rights, password=secret)
        token = login.local(tenant, account, secret)["token"]
        grant = login.resolve(token)
        ProductInbox(login).post(tenant, "subject", "created", "Fixture", "Local only")
        queue = workers.Worker(original, routes, attempts=2, lease_seconds=5)
        assert queue.enqueue(event)
        # Synthetic handle only. Never put credentials or real content in the fixture.
        handle = uuid4().bytes
        document = str(uuid4())

        def files(engine):
            return documents.ProductDocuments(
                engine,
                product,
                seal=lambda *_: handle,
                unseal=lambda *_: None,
                max_bytes=100,
                quota_bytes=100,
            )

        files(original)._append(grant, document, 0, b"fixture")
        login.logout(token)
        original.dispose()
        start = perf_counter()
        run("pg_dump", "-Fc", "-f", "fixture.dump", "source_" + product)
        dump_ms = elapsed(start)
        start = perf_counter()
        run(
            "pg_restore",
            "--exit-on-error",
            "--single-transaction",
            "-d",
            "restore_" + product,
            "fixture.dump",
        )
        restore_ms = elapsed(start)
        assert database(restored, deployment, accounts, sessions, notices)(product)
        assert worker_health(restored, max_delay=300)(product)
        recovered = ProductLogin(product, restored)
        assert recovered.resolve(token) is None
        start = perf_counter()
        current = recovered.local(tenant, account, secret)["token"]
        login_ms = elapsed(start)
        durations = []
        for _ in range(30):
            start = perf_counter()
            principal = recovered.resolve(current)
            durations.append(elapsed(start))
            assert principal.tenant == tenant and set(principal.permissions) == set(
                rights
            )
        assert inbox_summary(ProductInbox(recovered))(principal).metrics["unread"] == 1
        assert document_summary(files(restored))(principal).metrics["stored_bytes"] == 7
        with restored.connect() as db:
            assert (
                db.execute(select(documents.versions.c.protected_data)).scalar_one()
                == handle
            )
        worker = workers.Worker(restored, routes, attempts=2, lease_seconds=5)
        assert not worker.enqueue(event)
        assert worker.claim().event == event
        assert worker.cancel(event)
        recovered.logout(current)
        assert recovered.resolve(current) is None
        return dict(
            product=product,
            dump_ms=dump_ms,
            restore_ms=restore_ms,
            login_ms=login_ms,
            session_median_ms=round(statistics.median(durations), 2),
            session_p95_ms=sorted(durations)[28],
        )
    finally:
        original.dispose()
        restored.dispose()


def snapshot(engine):
    """Compare the complete synthetic table contents without writing them to logs."""
    from sqlalchemy import inspect, text

    contents = {}
    with engine.connect() as db:
        inspector = inspect(db)
        quote = engine.dialect.identifier_preparer.quote_identifier
        for schema in inspector.get_schema_names():
            if schema.startswith("pg_") or schema == "information_schema":
                continue
            for table in inspector.get_table_names(schema=schema):
                qualified = quote(schema) + "." + quote(table)
                rows = db.scalars(
                    text(f"SELECT to_jsonb(t)::text FROM {qualified} AS t ORDER BY 1")
                )
                contents[(schema, table)] = list(rows)
    return contents


def seed_delivery(engine):
    """Exercise the native archive without a totals worker or a delivery relay."""
    from base64 import b64decode
    from hashlib import sha256
    from unittest.mock import patch

    from cryptography.fernet import Fernet, InvalidToken
    from fastapi import HTTPException
    from sqlalchemy.orm import sessionmaker

    from ithute_business_documents.service import BusinessDocuments
    from ithute_business_documents.storage import Owner
    from ithute_document_engine.archive import Save
    from ithute_document_engine.documents import Document

    owner = uuid4()
    address = "restore@example.invalid"
    key = Fernet.generate_key()

    def service(database, material):
        cipher = Fernet(material)
        return BusinessDocuments(
            sessions=sessionmaker(database),
            encrypt=lambda value: cipher.encrypt(value.encode()).decode(),
            decrypt=lambda value: cipher.decrypt(value.encode()).decode(),
            digest=lambda value: sha256(value.encode()).hexdigest(),
            worker_url="http://unused.invalid",
        )

    original = service(engine, key)
    document = Document(
        kind="delivery",
        company="Fixture",
        party="Synthetic",
        issued="2026-12-01",
        detail="Isolated restore",
        items=[dict(description="Synthetic parcel", quantity=3)],
    )
    with original.sessions.begin() as db:
        db.add(
            Owner(
                id=owner,
                subject="restore",
                tenant_id=uuid4(),
                address=address,
                status="active",
            )
        )
        db.flush()
        document.reference = original.store.next_reference(db, owner, document)
        original.store.save(db, owner, Save(data=document), commit=False)
        table = original.store.archive.c
        entry = db.execute(
            select(table.id, table.payload).where(table.mailbox_id == owner)
        ).one()
        assert "Synthetic parcel" not in entry.payload
    with patch("httpx.post", side_effect=AssertionError("Unexpected provider call")):
        expected = original.render(document, address)

    def reopen(restored):
        recovered = service(restored, key)
        with recovered.sessions() as db:
            row = recovered.store.read(db, owner, entry.id)
            assert row["revision"] == 1 and row["data"] == document
            with patch(
                "httpx.post", side_effect=AssertionError("Unexpected provider call")
            ):
                actual = recovered.render(row["data"], address)
            for field in ("filename", "summary"):
                assert actual[field] == expected[field]
            pdf = b64decode(actual["pdf_base64"], validate=True)
            assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
            try:
                recovered.store.read(db, uuid4(), entry.id)
            except HTTPException as exc:
                assert exc.status_code == 404
            else:
                raise AssertionError("Another owner could read the restored document")
            try:
                service(restored, Fernet.generate_key()).store.read(db, owner, entry.id)
            except InvalidToken:
                pass
            else:
                raise AssertionError("An unrelated key opened the restored document")

    return reopen


def seed_office(engine):
    """Check the restored native store with a synthetic key kept outside the dump."""
    from cryptography.fernet import Fernet, InvalidToken
    from fastapi import HTTPException
    from sqlalchemy import MetaData
    from sqlalchemy.orm import Session
    from ithute_office.cloud.models import Revision, Snapshot
    from ithute_office.cloud.store import VersionStore, register_versions

    versions = register_versions(MetaData())
    versions.create(engine)
    key = Fernet.generate_key()
    owner = secrets.token_hex(32)
    documents_to_check = []

    def service(material):
        codec = Fernet(material)
        return VersionStore(
            versions,
            lambda value: codec.encrypt(value.encode()).decode(),
            lambda value: codec.decrypt(value.encode()).decode(),
        )

    with Session(engine) as db:
        store = service(key)
        for kind in ("docx", "xlsx", "pptx"):
            item = dict(
                address="fixture@example.invalid",
                scope=owner,
                kind=kind,
                document=uuid4().hex,
            )
            for revision in (1, 2):
                text = f"sample {kind} revision {revision}"
                page = dict(
                    title="Example",
                    text="" if kind == "xlsx" else text,
                    cells={"A1": text} if kind == "xlsx" else {},
                )
                request = Snapshot(
                    **item, title=text, pages=[page], previous=revision - 1
                )
                assert store.write(db, owner, request)["revision"] == revision
                documents_to_check.append(
                    (Revision(**item, revision=revision), text, page)
                )
        for row in db.execute(select(versions)):
            assert "sample " not in row.title and "sample " not in row.payload

    def reopen(target):
        restored = service(key)
        with Session(target) as db:
            for request, title, page in documents_to_check:
                value = restored.read(db, owner, request)
                assert value["title"] == title and value["pages"] == [page]
                try:
                    restored.read(db, secrets.token_hex(32), request)
                except HTTPException as exc:
                    assert exc.status_code == 403
                else:
                    raise AssertionError("Wrong Office owner accepted")
            try:
                service(Fernet.generate_key()).read(db, owner, request)
            except InvalidToken:
                pass
            else:
                raise AssertionError("Unexpected Office codec accepted")

    return reopen


def seed_other(product, engine):
    """Only called against the new databases created in disposable()."""
    if product == "office":
        return seed_office(engine)
    elif product == "imail":
        from ithute_imail.persistence.models import Base, Mailbox

        with engine.begin() as db:
            Base.metadata.create_all(db)
            db.execute(
                Mailbox.__table__.insert().values(
                    tenant_id=uuid4(),
                    domain_id=uuid4(),
                    created_by_user_id=uuid4(),
                    address="synthetic@example.invalid",
                    local_part="synthetic",
                    password_hash="disabled",
                )
            )
    elif product == "accounting":
        from psycopg import sql
        from ithute_accounting.configuration.settings import load
        from ithute_accounting.persistence.migrate import migrate, bootstrap

        secret = secrets.token_hex(32)
        with engine.begin() as db:
            with db.connection.driver_connection.cursor() as cursor:
                cursor.execute(
                    sql.SQL("CREATE ROLE fixture_owner LOGIN PASSWORD {}").format(
                        sql.Literal(secret)
                    )
                )
                cursor.execute("CREATE ROLE fixture_runtime LOGIN")
                cursor.execute("ALTER DATABASE accounting_tmp OWNER TO fixture_owner")
        url = engine.url.set(username="fixture_owner", password=secret)
        settings = load(
            {"ACCOUNTING_DATABASE_URL": url.render_as_string(hide_password=False)}
        )
        company = settings.catalog.companies[0].model_copy(
            update={"id": uuid4(), "slug": "fixture", "name": "Fixture"}
        )
        settings = settings.model_copy(
            update={
                "catalog": settings.catalog.model_copy(update={"companies": (company,)})
            }
        )
        migrate(settings, "fixture_runtime")
        bootstrap(settings)
    elif product in ("identity", "security"):
        from importlib import import_module
        from fastapi.testclient import TestClient
        from ithute_shared.security import initialize as setup, ProductSecurity, record

        initialize(engine, product)
        setup(engine, product)
        with engine.begin() as db:
            for _ in range(102):
                record(db, "synthetic", "fixture.activity", "subject")
        login = ProductLogin(product, engine, security=ProductSecurity(product, engine))
        secret = uuid4().hex
        login.provision(
            "synthetic",
            "subject",
            "fixture@example.org",
            [product + ".read"],
            password=secret,
        )
        app = import_module("ithute_" + product).create_app(verify=login)
        with TestClient(app) as client:
            token = login.local("synthetic", "fixture@example.org", secret)["token"]
            response = client.get(
                "/api/v1/" + product + "/session",
                headers={"Authorization": "Bearer " + token},
            )
            assert response.status_code == 200 and response.json()["product"] == product
            login.logout(token)
        import pyotp

        seed = pyotp.random_base32()

        def policy(database):
            def lookup(tenant, subject, reference):
                if (tenant, subject, reference) == ("synthetic", "auditor", "fixture"):
                    return seed
                return None

            return ProductSecurity(product, database, secret=lookup)

        operator = ProductLogin(product, engine, security=policy(engine))
        password = uuid4().hex
        operator.provision(
            "synthetic",
            "auditor",
            "audit@example.org",
            ["guard.audit"],
            password=password,
        )
        operator.security.enroll("synthetic", "auditor", "fixture")
        operator.provision(
            "synthetic",
            "unverified",
            "unverified@example.org",
            ["guard.audit"],
            password=secret,
        )
        operator.provision(
            "second",
            "unrelated",
            "second@example.org",
            [product + ".read"],
            password=secret,
        )
        operator.logout(operator.local("second", "second@example.org", secret)["token"])

        def reopen(restored):
            from unittest.mock import patch
            import time

            recovered = ProductLogin(product, restored, security=policy(restored))
            assert recovered.resolve(token) is None
            assert recovered.security.enrolled("synthetic", "auditor")
            application = import_module("ithute_" + product).create_app(
                verify=recovered
            )
            root = f"/api/v1/{product}/tenants"
            path = root + "/synthetic/security/audit"

            def headers(value):
                return {"Authorization": "Bearer " + value}

            with TestClient(application) as client:
                ordinary = recovered.local("synthetic", "fixture@example.org", secret)[
                    "token"
                ]
                assert client.get(path, headers=headers(ordinary)).status_code == 403
                unverified = recovered.local(
                    "synthetic", "unverified@example.org", secret
                )["token"]
                assert client.get(path, headers=headers(unverified)).status_code == 403
                recovered.logout(unverified)
                now = int(time.time())
                with patch("ithute_shared.security.time", return_value=now):
                    auditor = recovered.local(
                        "synthetic",
                        "audit@example.org",
                        password,
                        code=pyotp.TOTP(seed).at(now),
                    )["token"]
                grant = headers(auditor)
                assert (
                    client.get(
                        root + "/second/security/audit", headers=grant
                    ).status_code
                    == 403
                )
                response = client.get(path, headers=grant)
                assert response.status_code == 200
                history = response.json()
                assert len(history) == 100
                older = client.get(
                    path, headers=grant, params={"before": history[-1]["id"]}
                )
                assert older.status_code == 200 and older.json()
                history += older.json()
                ids = [row["id"] for row in history]
                assert ids == sorted(set(ids), reverse=True)
                assert (
                    sum(row["action"] == "fixture.activity" for row in history) == 102
                )
                assert all(row["tenant"] == "synthetic" for row in history)
                assert any(
                    row["action"] == "session.logout" and row["actor"] == "subject"
                    for row in history
                )
                assert seed not in response.text and auditor not in response.text
                recovered.logout(auditor)
                assert client.get(path, headers=grant).status_code == 401
                recovered.logout(ordinary)

        return reopen
    else:
        raise ValueError("Unknown product fixture")


def native(product, fresh, run):
    """Run the existing synthetic regression in a separate product process."""
    root = Path(__file__).resolve().parents[2]
    name = "documents_tmp" if product == "business_documents" else product + "_tmp"
    original = fresh(name)
    target = "recovered_" + product
    restored = fresh(target)
    try:
        src = root / "products" / product / "backend/src"
        script = root / "scripts/regression" / (product + ".py")
        paths = [str(src)]
        if product == "business_documents":
            paths.append(str(root / "products/business_documents/engine/src"))
        reopen = None
        if product in ("identity", "security", "office", "imail", "accounting"):
            if product == "imail":
                paths.append(str(root / "products/business_documents/engine/src"))
            previous = sys.path[:]
            try:
                sys.path[:0] = paths
                reopen = seed_other(product, original)
            finally:
                sys.path[:] = previous
        else:
            run(
                sys.executable,
                "-I",
                "-c",
                "import sys,runpy; sys.path[:0]=sys.argv[2:]; runpy.run_path(sys.argv[1],run_name='__main__')",
                str(script),
                *paths,
            )
        if product == "business_documents":
            previous = sys.path[:]
            try:
                sys.path[:0] = paths
                reopen = seed_delivery(original)
            finally:
                sys.path[:] = previous
        before = snapshot(original)
        assert before and any(before.values())
        run("pg_dump", "-Fc", "-f", "native.dump", name)
        run(
            "pg_restore",
            "--exit-on-error",
            "--single-transaction",
            "-d",
            target,
            "native.dump",
        )
        assert before == snapshot(restored)
        if reopen is not None:
            reopen(restored)
        return dict(
            product=product, tables=len(before), rows=sum(map(len, before.values()))
        )
    finally:
        original.dispose()
        restored.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = tomllib.loads(catalog.read_text())["products"]
    assert len(products) == 14
    with disposable() as (fresh, run):
        if sys.argv[1:2] == ["--native"]:
            selection = sys.argv[2:] or list(products)
            if len(set(selection)) != len(selection) or not set(selection) <= set(
                products
            ):
                raise ValueError("Expected distinct catalog products")
            for product in selection:
                print(json.dumps(native(product, fresh, run)), flush=True)
        elif len(sys.argv) == 1:
            for product in products:
                print(json.dumps(drill(product, fresh, run)), flush=True)
        else:
            raise ValueError("Use --native or no arguments")
