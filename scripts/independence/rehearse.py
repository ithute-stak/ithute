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
from uuid import UUID, uuid4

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


def reviewed_customer_decisions(engine):
    """Compare both synthetic approval routes with the plan provider unavailable."""
    from datetime import datetime
    import re
    from time import time
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from ithute_customer_operations import create_app
    from ithute_customer_operations.service import Customers
    from ithute_customer_operations.storage import Application
    from ithute_shared import ProductSession

    with sessionmaker(engine)() as db:
        rows = db.scalars(select(Application)).all()
        assert len(rows) == 2 and {r.company_name for r in rows} == {"Synthetic", "Another"}
        assert all(r.status == "approved" and r.plan_code == "test" for r in rows)

    def unavailable(*args):
        raise AssertionError("Decision reads must not contact a provider")

    def receipts(database):
        before = snapshot(database)
        observed = {}
        service = Customers(sessionmaker(database), unavailable, unavailable, unavailable)
        for row, other in zip(rows, reversed(rows), strict=True):
            async def verify(token):
                if token not in {"reviewer", "applicant"}:
                    return None
                subject = row.reviewer if token == "reviewer" else row.applicant
                return ProductSession(
                    "customer_operations", str(subject), str(row.tenant_id),
                    frozenset({"customer.read", "platform.owner"}), int(time()) + 120,
                )

            path = f"/api/v1/customer_operations/tenants/{row.tenant_id}/application/review/status"
            with TestClient(create_app(verify=verify, service=service)) as client:
                client.headers["Authorization"] = "Bearer reviewer"
                for _ in range(2):
                    response = client.get(path)
                    assert response.status_code == 200
                    assert "no-store" in response.headers["cache-control"]
                    # Compare the complete API response on both copies. Independently
                    # verify its instant and offset without assuming a UTC suffix.
                    body = response.json()
                    assert type(body) is dict
                    stamp = body.get("created_at")
                    assert type(stamp) is str and re.fullmatch(
                        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                        r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", stamp,
                    ), "Expected an explicit offset on the application timestamp"
                    instant = datetime.fromisoformat(stamp)
                    assert instant.utcoffset() == row.created_at.utcoffset()
                    assert instant == row.created_at, "Application creation instant changed"
                    expected = dict(
                        tenant_id=str(row.tenant_id), applicant=str(row.applicant),
                        plan_code=row.plan_code, company_name=row.company_name,
                        created_at=stamp, status="approved", trial_days=14, reviewed_by_me=True,
                    )
                    assert set(body) == set(expected)
                    for key, value in expected.items():
                        assert type(body[key]) is type(value) and body[key] == value, key
                    assert observed.setdefault(row.tenant_id, body) == body
                assert client.get(path.replace(str(row.tenant_id), str(other.tenant_id))).status_code == 403
                client.headers["Authorization"] = "Bearer applicant"
                assert client.get(path).status_code == 403
        assert snapshot(database) == before
        assert len(observed) == 2
        return observed

    original = receipts(engine)

    def reopen(restored):
        assert receipts(restored) == original
        print("Two restored Customer decisions matched without a provider, trial replay or notification")

    return reopen


def seed_delivery(engine):
    """Exercise five encrypted formats with simulated totals and no delivery relay."""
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

    from time import time
    from fastapi.testclient import TestClient
    from ithute_business_documents import create_app
    from ithute_shared import ProductSession

    tenant = uuid4()

    async def verify(token):
        rights = {"documents.read"}
        if token == "writer":
            rights.add("documents.write")
        subject = "other" if token == "other" else "restore"
        return ProductSession("business_documents", subject, str(tenant),
                              frozenset(rights), int(time()) + 120)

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
                tenant_id=tenant,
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
        extra = []
        totals = dict(gross="25.00", deductions="0.00", tax="0.00", total="25.00")
        with patch("httpx.post") as worker:
            worker.return_value.json.return_value = totals
            for kind in ("quotation", "invoice", "receipt", "payslip"):
                record = Document(
                    kind=kind,
                    company="Fixture",
                    party="Synthetic",
                    issued="2026-12-01",
                    detail=(
                        "2026-12-20" if kind in ("quotation", "invoice") else "Sample"
                    ),
                    items=[
                        dict(description="Synthetic item", price="12.50", quantity=2)
                    ],
                )
                record.reference = original.store.next_reference(db, owner, record)
                saved = original.store.save(db, owner, Save(data=record), commit=False)
                key_id = UUID(str(saved["id"]))
                ciphertext = db.execute(
                    select(table.payload).where(table.id == key_id)
                ).scalar_one()
                assert "Synthetic item" not in ciphertext
                extra.append((key_id, record, original.render(record, address)))
    with patch("httpx.post", side_effect=AssertionError("Unexpected provider call")):
        expected = original.render(document, address)

    path = f"/api/v1/business_documents/tenants/{tenant}/delivery-notes"
    with TestClient(create_app(verify=verify, service=original)) as client:
        client.headers["Authorization"] = "Bearer writer"
        request = client.get(path).json() | dict(
            company="Fixture", party="Synthetic", issued="2026-12-01",
            detail="Storage", items=[dict(description="Synthetic crate", quantity=2)],
        )
        response = client.post(path, json=request)
        assert response.status_code == 200
        receipt = response.json()

    # Use separate encrypted documents so the original five PDF checks still
    # compare revision one. Keep only the intended values, not the save replies.
    root = path.rsplit("/", 1)[0]
    corrections = []
    with original.sessions.begin() as db, patch("httpx.post") as worker:
        worker.return_value.json.return_value = totals
        db.add(Owner(id=uuid4(), subject="other", tenant_id=tenant,
                     address="other@example.invalid", status="active"))
        for template, detail in [(document, "Second entrance"), (extra[0][1], "2027-01-09")]:
            draft = template.model_copy(deep=True)
            draft.reference = original.store.next_reference(db, owner, draft)
            original_row = original.store.save(db, owner, Save(data=draft), commit=False)
            change = dict(id=str(original_row["id"]), revision=1, detail=detail)
            if draft.kind == "quotation":
                change.update(kind=draft.kind, reference=draft.reference, previous=draft.detail)
            corrections.append((change, draft))
    with TestClient(create_app(verify=verify, service=original)) as client, patch("httpx.post") as worker:
        worker.return_value.json.return_value = totals
        client.headers["Authorization"] = "Bearer writer"
        for change, _ in corrections:
            assert client.post(root + "/document-detail", json=change).status_code == 200

    def reopen(restored):
        recovered = service(restored, key)
        before = snapshot(restored)
        with TestClient(create_app(verify=verify, service=recovered)) as client:
            client.headers["Authorization"] = "Bearer reader"
            assert client.post(path, json=request).status_code == 403
            client.headers["Authorization"] = "Bearer writer"
            result = client.post(path, json=request)
            assert result.status_code == 200 and result.json() == receipt
            assert client.post(path, json=request | dict(detail="Other")).status_code == 409
            assert client.post(path.replace(str(tenant), str(uuid4())), json=request).status_code == 403
            with patch("httpx.post", side_effect=AssertionError("Unexpected provider call")):
                for change, draft in corrections:
                    url = root + "/documents/" + change["id"]
                    client.headers["Authorization"] = "Bearer reader"
                    for _ in range(2):
                        response = client.get(url)
                        assert response.status_code == 200
                        assert "no-store" in response.headers["cache-control"]
                        current = response.json()
                        assert current["id"] == change["id"] and current["revision"] == 2
                        assert current["tracked"] is False
                        assert current["data"] == draft.model_dump(mode="json") | {"detail": change["detail"]}
                    assert client.post(root + "/document-detail", json=change).status_code == 403
                    assert client.get(url.replace(str(tenant), str(uuid4()))).status_code == 403
                    client.headers["Authorization"] = "Bearer other"
                    assert client.get(url).status_code == 404
                    client.headers["Authorization"] = "Bearer writer"
                    assert client.post(root + "/document-detail", json=change).status_code == 409
        assert snapshot(restored) == before
        print("Restored delivery and quotation corrections matched without replay, owner leakage or renumbering")
        with recovered.sessions() as db:
            for archive_id, source, preview in [(entry.id, document, expected), *extra]:
                row = recovered.store.read(db, owner, archive_id)
                assert row["revision"] == 1 and row["data"] == source
                if source.kind == "delivery":
                    with patch(
                        "httpx.post",
                        side_effect=AssertionError("Unexpected provider call"),
                    ):
                        actual = recovered.render(row["data"], address)
                else:
                    with patch("httpx.post") as worker:
                        worker.return_value.json.return_value = {
                            **totals,
                            "total": "25.01",
                        }
                        try:
                            recovered.render(row["data"], address)
                        except RuntimeError as exc:
                            assert "did not reconcile" in str(exc)
                        else:
                            raise AssertionError("Inconsistent total accepted")
                        worker.return_value.json.return_value = totals
                        actual = recovered.render(row["data"], address)
                for field in ("filename", "summary"):
                    assert actual[field] == preview[field]
                pdf = b64decode(actual["pdf_base64"], validate=True)
                assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
                try:
                    recovered.store.read(db, uuid4(), archive_id)
                except HTTPException as exc:
                    assert exc.status_code == 404
                else:
                    raise AssertionError(
                        "Another owner could read the restored document"
                    )
                try:
                    service(restored, Fernet.generate_key()).store.read(
                        db, owner, archive_id
                    )
                except InvalidToken:
                    pass
                else:
                    raise AssertionError(
                        "An unrelated key opened the restored document"
                    )

    return reopen


def verify_office_save_race(engine, store, stale, page):
    """Hold a real update open until a second connection queues a stale removal."""
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from queue import Queue
    from time import sleep
    from fastapi import HTTPException
    from sqlalchemy import text
    from sqlalchemy.orm import Session
    from ithute_office.cloud.models import Document, Snapshot
    from ithute_office.cloud.store import KEEP

    owner = stale.scope
    update = Snapshot(
        **stale.model_dump(exclude={"revision"}),
        previous=stale.revision,
        title="Saved after restore",
        pages=[page]
    )
    pids = Queue()

    def remove_old():
        with Session(engine) as other:
            other.execute(text("SET LOCAL lock_timeout = '12s'"))
            pids.put(other.scalar(text("SELECT pg_backend_pid()")))
            try:
                store.remove(other, owner, stale)
            except HTTPException as exc:
                return exc.status_code
            return 200

    with ThreadPoolExecutor(max_workers=1) as pool, Session(engine) as db:
        removal = None

        def pause_first_encryption(value):
            nonlocal removal
            if removal is None:
                removal = pool.submit(remove_old)
                pid = pids.get(timeout=5)
                deadline = perf_counter() + 6
                while not db.scalar(
                    text("SELECT pg_backend_pid() = ANY(pg_blocking_pids(:pid))"),
                    {"pid": pid},
                ):
                    if removal.done() or perf_counter() >= deadline:
                        raise AssertionError(
                            "Removal did not wait for the in-flight save"
                        )
                    sleep(0.01)
            return store.encrypt_secret(value)

        writer = replace(store, encrypt_secret=pause_first_encryption)
        result = writer.write(db, owner, update)
        assert removal.result(timeout=10) == 409, "Stale deletion accepted after save"
        current = stale.model_copy(update={"revision": stale.revision + 1})
        assert result["revision"] == current.revision
        assert store.read(db, owner, current)["title"] == update.title
        assert store.read(db, owner, stale)["pages"] == [page]
        assert store.write(db, owner, update)["revision"] == current.revision

        # Force revision one out of the retained window. A new-format save
        # must never reuse the same identity, even with the first slot vacant.
        for previous in range(current.revision, KEEP + 1):
            saved = store.write(db, owner, update.model_copy(update={"previous": previous}))
            assert saved["revision"] == previous + 1
        document = Document(**stale.model_dump(exclude={"revision"}))
        head = stale.model_copy(update={"revision": KEEP + 1})
        expected = store.history(db, owner, document)["items"]
        assert [row["revision"] for row in expected] == list(range(KEEP + 1, 1, -1))
        duplicate = Snapshot(
            **dict(document.model_dump(), kind="xlsx"),
            previous=0, title="Another format",
            pages=[dict(title="", text="", cells={})],
        )
        try:
            store.write(db, owner, duplicate)
        except HTTPException as exc:
            assert exc.status_code == 409
            db.rollback()
        else:
            raise AssertionError("Retained Office identity was reused")
        assert store.history(db, owner, document)["items"] == expected

        # Rehearse a pre-existing mixed history inside a rollback-only fixture.
        table = store.versions
        db.execute(
            table.update()
            .where(table.c.owner == owner, table.c.document == document.document,
                   table.c.revision == 2)
            .values(kind="xlsx")
        )
        try:
            store.remove(db, owner, head)
        except HTTPException as exc:
            assert exc.status_code == 409
            db.rollback()
        else:
            raise AssertionError("Removal accepted a mixed Office history")
        assert store.history(db, owner, document)["items"] == expected


def seed_office(engine):
    """Check the restored native store with a synthetic key kept outside the dump."""
    from cryptography.fernet import Fernet, InvalidToken
    from datetime import datetime, timezone
    from fastapi import HTTPException
    from sqlalchemy import MetaData, text as sql_text
    from sqlalchemy.orm import Session
    from ithute_office.cloud.models import Document, Library, Revision, Snapshot
    from ithute_office.cloud.store import VersionStore, register_versions
    from ithute_office.cloud.recovery import (
        LibraryV1, SealedLibraryV1, frozen_library, history_digest, verify_restore,
    )

    versions = register_versions(MetaData())
    versions.create(engine)
    key = Fernet.generate_key()
    # Model an independent recovery secret and a separately held wrapped key.
    recovery = Fernet.generate_key()
    wrapped = Fernet(recovery).encrypt(key)
    owner = secrets.token_hex(32)
    second = secrets.token_hex(32)
    documents_to_check = []
    other_copies = []
    approved_heads = []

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
            approved_heads.extend([
                (owner, item["document"], kind, 2),
                (second, item["document"], kind, 1),
            ])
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
            # Deliberately reuse a document ID under another owner.
            alternate = dict(item, scope=second, address="other@example.invalid")
            private = Snapshot(
                **alternate, previous=0, title="sample other",
                pages=[dict(title="Private", text="", cells={})],
            )
            assert store.write(db, second, private)["revision"] == 1
            other_copies.append(Revision(**alternate, revision=1))
        # Synthetic historical timestamps simulate a clock correction before
        # the second save. Seal the fixture only after setting these dates.
        for revision, year in ((1, 2025), (2, 2024)):
            db.execute(
                versions.update()
                .where(versions.c.owner == owner, versions.c.revision == revision)
                .values(created=datetime(year, 12, 31, 23, tzinfo=timezone.utc))
            )
        db.commit()
        for row in db.execute(select(versions)):
            assert "sample " not in row.title and "sample " not in row.payload

    del store, key
    manifest = LibraryV1(tuple(approved_heads))
    with frozen_library(engine) as (_, rows):
        seal = SealedLibraryV1(manifest, history_digest(manifest, rows))

    def reopen(target):
        counts = dict(owners=2, documents=6, revisions=9)
        assert verify_restore(engine, target, manifest) == counts
        assert verify_restore(engine, target, seal) == counts

        def refuse(approval):
            try:
                verify_restore(engine, target, approval)
            except ValueError:
                return
            raise AssertionError("Unverified Office recovery accepted")

        refuse(LibraryV1(manifest.heads[1:]))
        _, document, kind, _ = manifest.heads[0]
        for change in ((secrets.token_hex(32), document, kind, 2),
                       (owner, document, kind, 1)):
            refuse(LibraryV1((change, *manifest.heads[1:])))
        assert verify_restore(engine, target, manifest) == counts
        try:
            Fernet(Fernet.generate_key()).decrypt(wrapped)
        except InvalidToken:
            pass
        else:
            raise AssertionError("Unrelated recovery key accepted")
        restored = service(Fernet(recovery).decrypt(wrapped))
        with Session(target) as db:
            db.execute(sql_text("SET LOCAL TIME ZONE 'Africa/Maseru'"))
            for request, title, page in documents_to_check:
                value = restored.read(db, owner, request)
                assert value["title"] == title and value["pages"] == [page]
                try:
                    restored.read(db, secrets.token_hex(32), request)
                except HTTPException as exc:
                    assert exc.status_code == 403
                else:
                    raise AssertionError("Wrong Office owner accepted")
            for other in other_copies:
                assert restored.read(db, second, other)["title"] == "sample other"
                listing = restored.listing(
                    db, owner, Library(address="fixture@example.invalid", kind=other.kind)
                )
                assert len(listing["items"]) == 1
                assert listing["items"][0]["revision"] == 2
                assert listing["items"][0]["title"] != "sample other"
                assert listing["items"][0]["title"] == f"sample {other.kind} revision 2"
                assert listing["items"][0]["updated"] == "2024-12-31T23:00:00+00:00"
                own = Document(
                    address="fixture@example.invalid", scope=owner,
                    kind=other.kind, document=other.document,
                )
                head = restored.history(db, owner, own)["items"][0]
                assert head == listing["items"][0]
                item = Document(**other.model_dump(exclude={"revision"}))
                assert len(restored.history(db, second, item)["items"]) == 1
                try:
                    restored.history(db, owner, item)
                except HTTPException as exc:
                    assert exc.status_code == 403
                else:
                    raise AssertionError("Cross-owner history returned")
            try:
                service(Fernet.generate_key()).read(db, owner, request)
            except InvalidToken:
                pass
            else:
                raise AssertionError("Unexpected Office codec accepted")
        stale, _, page = documents_to_check[1]
        verify_office_save_race(target, restored, stale, page)
        # The original manifest cannot certify a library after a new save.
        refuse(manifest)
        refuse(seal)

    return reopen


def seed_mail(engine, *, check_approval=None, accepted_recipients=None):
    """Recover scheduled mail through scoped repositories and in-memory transports."""
    from base64 import b64encode
    from datetime import datetime, timedelta, timezone
    from cryptography.fernet import Fernet, InvalidToken
    from sqlalchemy.orm import sessionmaker
    from ithute_imail.persistence import models as m
    from ithute_imail.persistence.repositories import MailboxRepository
    from ithute_imail.productivity.scheduler import bind
    from ithute_imail.workers.delivery import Authority
    from ithute_imail.workers.recovery import (
        AcceptanceV1, DeliveryReviewV1, RelayV1, SenderV1,
        QueueReviewV1, JobReviewV1, verify_queue_reviews,
        reconcile_acceptance, reconcile_approved_delivery, reconcile_reviewed_acceptance,
    )
    from ithute_imail.workers.content import measure_content
    from ithute_imail.workers.inventory import (
        MailScopeV1, checked_queue_inventory, queue_inventory, reviewed_queue_inventory,
    )

    key = Fernet.generate_key()
    hosted_secret, provider_secret = secrets.token_hex(20), secrets.token_hex(20)

    def authority(material):
        codec = Fernet(material)
        return Authority(
            lambda value: codec.encrypt(value.encode()).decode(),
            lambda value: codec.decrypt(value.encode()).decode(),
        )

    original = authority(key)
    tenant, owner, other, account = (uuid4() for _ in range(4))
    ownership = {box: (uuid4(), uuid4()) for box in (owner, other)}
    address = "synthetic@example.invalid"
    payload = {
        "to_json": ["recipient@example.invalid"],
        "subject": "Synthetic delivery",
        "body_text": "Recovery fixture",
        "body_html": "<p>Recovery fixture</p>",
        "attachments_json": [
            {
                "filename": "fixture.bin",
                "content_type": "application/octet-stream",
                "content_b64": b64encode(bytes(range(256))).decode(),
            }
        ],
    }

    ids = {label: uuid4() for label in ("hosted", "connected", "uncertain", "copy")}
    accepted_ids = {None: uuid4(), account: uuid4()}

    def recipients(job):
        if accepted_recipients is not None and job in accepted_ids.values():
            fields = ("to_json", "cc_json", "bcc_json")
            return dict(zip(fields, accepted_recipients, strict=True))
        return dict(to_json=payload["to_json"], cc_json=[], bcc_json=[])

    past = datetime.now(timezone.utc) - timedelta(hours=1)
    m.Base.metadata.create_all(engine)
    with sessionmaker(engine).begin() as db:
        for ident, local in [(owner, "synthetic"), (other, "other")]:
            db.add(
                m.Mailbox(
                    id=ident,
                    tenant_id=tenant,
                    domain_id=ownership[ident][0],
                    created_by_user_id=ownership[ident][1],
                    address=local + "@example.invalid",
                    local_part=local,
                    password_hash="disabled", created_at=past, password_changed_at=past,
                )
            )
        db.flush()
        db.add(
            m.ConnectedMailAccount(
                id=account,
                tenant_id=tenant,
                mailbox_id=owner,
                address="remote@example.invalid", created_at=past,
                imap_host="imap.example.invalid",
                smtp_host="smtp.example.invalid",
                sync_enabled=False,
                credential_encrypted=original.encrypt(provider_secret),
            )
        )
        db.flush()
        box = db.get(m.Mailbox, owner)
        rows = {}
        for name, ident in ids.items():
            job = m.ScheduledMail(
                source_key=str(account) if name == "connected" else "hosted",
                id=ident,
                mailbox_id=other if name == "copy" else owner,
                connected_account_id=account if name == "connected" else None,
                scheduled_at=past,
                updated_at=past, created_at=past,
                status="sending" if name == "uncertain" else "queued",
                **payload,
            )
            original.seal(job, box, hosted_secret)
            rows[name] = job
            db.add(job)
        rows["copy"].auth_secret_encrypted = rows["hosted"].auth_secret_encrypted
        for linked_id, ident in accepted_ids.items():
            item = m.ScheduledMail(
                id=ident, mailbox_id=owner, connected_account_id=linked_id,
                source_key=str(linked_id) if linked_id else "hosted",
                created_at=past, scheduled_at=past, status="sending" if linked_id else "queued",
                **(payload | recipients(ident)),
            )
            original.seal(item, box, hosted_secret)
            db.add(item)

    def reopen(restored):
        sessions = sessionmaker(restored)
        policy = authority(key)
        with sessions() as db:
            scoped = MailboxRepository(db, tenant, owner)
            linked = MailboxRepository(db, tenant, owner, account)
            assert scoped.scheduled(ids["connected"]) is None
            assert linked.scheduled(ids["hosted"]) is None
            assert (
                MailboxRepository(db, tenant, other).connected_account(account) is None
            )
            try:
                MailboxRepository(db, uuid4(), owner)
            except PermissionError:
                pass
            else:
                raise AssertionError("Mailbox visible outside its tenant")
            job = scoped.scheduled(ids["hosted"])
            assert hosted_secret not in job.auth_secret_encrypted
            assert (
                provider_secret
                not in scoped.connected_account(account).credential_encrypted
            )
            try:
                authority(Fernet.generate_key()).verify(
                    db, job, db.get(m.Mailbox, owner)
                )
            except InvalidToken:
                pass
            else:
                raise AssertionError("Unrelated key accepted")

        # Simulate two independently confirmed acceptances AFTER the backup.
        # Only the synthetic newer store is advanced. No transport is contacted.
        from dataclasses import replace
        from threading import Barrier
        from concurrent.futures import ThreadPoolExecutor

        sent_at = datetime.now(timezone.utc)
        receipts = [AcceptanceV1(tenant, owner, linked_id, ident, sent_at)
                    for linked_id, ident in accepted_ids.items()]

        def reject(receipt):
            with sessions.begin() as db:
                try:
                    reconcile_acceptance(db, engine, receipt, policy, apply=True)
                except ValueError:
                    return
                raise AssertionError("Unmatched receipt accepted")

        reject(receipts[0])
        with sessionmaker(engine).begin() as db:
            for receipt in receipts:
                source = db.get(m.ScheduledMail, receipt.job)
                source.status, source.sent_at, source.auth_secret_encrypted = "sent", sent_at, None
        # Presence of an encrypted field alone cannot verify delivery authority.
        scope = MailScopeV1(
            tenant,
            tuple((box, *refs) for box, refs in ownership.items()),
            ((account, owner),),
            (
                (ids["hosted"], owner, None),
                (ids["connected"], owner, account),
                (ids["copy"], other, None),
                (ids["uncertain"], owner, None),
                *((item, owner, link) for link, item in accepted_ids.items()),
            ),
        )
        unresolved = dict(unresolved_queued=3, unresolved_sending=1)
        assert checked_queue_inventory(
            restored, engine, tenant, before=scope, after=scope
        ) == dict(unresolved, needs_receipt=2)
        evidence = tuple(
            measure_content(tenant, dict(
                payload, id=job_id, mailbox_id=mailbox, connected_account_id=link,
                scheduled_at=past, request_read_receipt=False, **recipients(job_id),
            ))
            for job_id, mailbox, link in scope.jobs
        )
        assert all(item.lengths == (256,) for item in evidence)
        assert reviewed_queue_inventory(
            restored, engine, tenant, before=scope, after=scope,
            prior_content=evidence, later_content=evidence,
        ) == dict(unresolved, needs_receipt=2)
        def manifest(later):
            entries = []
            for ident, mailbox, link in scope.jobs:
                proof = next(item for item in evidence if item.job == ident)
                route = RelayV1("remote@example.invalid", "custom", past, "password",
                                "smtp.example.invalid", 587, "starttls") if link else None
                sender = SenderV1(*ownership[mailbox], address if mailbox == owner else "other@example.invalid",
                                  past, past, past, route)
                accepted = later and ident in accepted_ids.values()
                sending = ident in (ids["uncertain"], accepted_ids[account])
                state = "sent" if accepted else ("sending" if sending else "queued")
                entries.append(JobReviewV1(proof, sender, state, sent_at if accepted else None))
            return QueueReviewV1(scope, sent_at if later else past, tuple(entries))

        prior, latest = manifest(False), manifest(True)
        assert verify_queue_reviews(restored, engine, tenant, prior, latest) == dict(
            unresolved, needs_receipt=2)
        for first, second in (
            (restored.execution_options(isolation_level="AUTOCOMMIT"), engine),
            (restored, engine.execution_options(isolation_level="AUTOCOMMIT")),
        ):
            try:
                verify_queue_reviews(first, second, tenant, prior, latest)
            except ValueError as exc:
                assert str(exc) == "Explicit mail recovery transaction required"
            else:
                raise AssertionError("Queue accepted autocommit snapshot")
        # An identical edit to both stores must not silently turn a sending job
        # into a queued job. No receipt is available for this unresolved item.
        for store in (engine, restored):
            with sessionmaker(store).begin() as db:
                db.get(m.ScheduledMail, ids["uncertain"]).status = "queued"
        try:
            verify_queue_reviews(restored, engine, tenant, prior, latest)
        except ValueError as error:
            assert str(error) == "Queue state differs from review"
        else:
            raise AssertionError("Mirrored queue drift accepted")
        for store in (engine, restored):
            with sessionmaker(store).begin() as db:
                db.get(m.ScheduledMail, ids["uncertain"]).status = "sending"

        for jobs in (scope.jobs[:-1], scope.jobs + scope.jobs[:1]):
            try:
                checked_queue_inventory(
                    restored, engine, tenant, before=replace(scope, jobs=jobs), after=scope
                )
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid job coverage accepted")
        assert queue_inventory(restored, engine, tenant) == dict(unresolved, needs_receipt=2)
        for receipt in receipts:
            proof = next(item for item in evidence if item.job == receipt.job)
            relay = RelayV1("remote@example.invalid", "custom", past, "password",
                            "smtp.example.invalid", 587, "starttls") if receipt.account else None
            sender = SenderV1(*ownership[owner], address, past, past, past, relay)
            approval = DeliveryReviewV1(receipt, sender, proof)
            for mode in ("AUTOCOMMIT", "REPEATABLE READ"):
                with sessionmaker(restored.execution_options(isolation_level=mode)).begin() as db:
                    try:
                        reconcile_approved_delivery(db, engine, approval, policy, apply=True)
                    except ValueError as exc:
                        assert str(exc) == "Explicit mail recovery transaction required"
                    else:
                        raise AssertionError("Unsafe target isolation accepted")
            with sessions.begin() as db:
                try:
                    reconcile_approved_delivery(db, engine.execution_options(isolation_level="AUTOCOMMIT"),
                                                approval, policy, apply=True)
                except ValueError as exc:
                    assert str(exc) == "Explicit mail recovery transaction required"
                else:
                    raise AssertionError("Autocommit receipt source accepted")
            if relay is not None:
                # Change both copies of the route, leaving content and job IDs intact.
                for store in (engine, restored):
                    with sessionmaker(store).begin() as db:
                        db.get(m.ConnectedMailAccount, account).smtp_host = "different.example.invalid"
                with sessions.begin() as db:
                    try:
                        reconcile_approved_delivery(db, engine, approval, policy, apply=True)
                    except ValueError as error:
                        assert str(error) == "Sender differs from independent evidence"
                    else:
                        raise AssertionError("Unapproved relay accepted")
                    held = db.get(m.ScheduledMail, receipt.job)
                    assert held.status == "sending" and held.auth_secret_encrypted and held.sent_at is None
                for store in (engine, restored):
                    with sessionmaker(store).begin() as db:
                        db.get(m.ConnectedMailAccount, account).smtp_host = relay.smtp_host
            for wrong in (
                dict(tenant=uuid4()), dict(mailbox=other), dict(account=uuid4()),
                dict(job=uuid4()), dict(sent_at=sent_at + timedelta(seconds=1)),
            ):
                reject(replace(receipt, **wrong))
            for field, changed in (
                ("attachments_json", []), ("body_html", "<p>Changed</p>"),
                ("to_json", ["outsider@example.invalid"]), ("status", "cancelled"),
            ):
                with sessions.begin() as db:
                    setattr(db.get(m.ScheduledMail, receipt.job), field, changed)
                    db.flush()
                    try:
                        reconcile_acceptance(db, engine, receipt, policy, apply=True)
                    except ValueError:
                        db.rollback()
                    else:
                        raise AssertionError("Receipt overwrote a changed message")
            with sessions.begin() as db:
                assert reconcile_acceptance(db, engine, receipt, policy) == "would_reconcile"
                assert reconcile_reviewed_acceptance(
                    db, engine, receipt, policy, evidence=proof,
                ) == "would_reconcile"
                assert reconcile_acceptance(db, engine, receipt, policy, apply=True) == "reconciled"
                db.rollback()
            if check_approval is not None:
                check_approval(sessions, engine, approval, policy)
            ready = Barrier(2)

            def reconcile(_):
                with sessions.begin() as db:
                    ready.wait(timeout=15)
                    return reconcile_approved_delivery(db, engine, approval, policy, apply=True)

            with ThreadPoolExecutor(2) as pool:
                assert sorted(pool.map(reconcile, range(2))) == ["matched", "reconciled"]
            with sessions.begin() as db:
                assert reconcile_approved_delivery(db, engine, approval, policy, apply=True) == "matched"
                assert reconcile_acceptance(db, engine, receipt, policy, apply=True) == "matched"
                job = db.get(m.ScheduledMail, receipt.job)
                assert job.status == "sent" and job.sent_at == sent_at
                assert job.auth_secret_encrypted is None
                assert job.attachments_json == payload["attachments_json"]
        assert verify_queue_reviews(restored, engine, tenant, latest, latest) == dict(
            unresolved, matching_sent=2)
        assert queue_inventory(restored, engine, tenant) == dict(unresolved, matching_sent=2)
        assert checked_queue_inventory(
            restored, engine, tenant, before=scope, after=scope
        ) == dict(unresolved, matching_sent=2)

        attempts = []

        def hosted(
            sender,
            password,
            to,
            cc,
            bcc,
            subject,
            body,
            markup,
            *,
            attachments,
            request_read_receipt,
        ):
            attempts.append("hosted")
            assert sender == address and password == hosted_secret
            assert not cc and not bcc and not request_read_receipt
            assert to == payload["to_json"] and subject == payload["subject"]
            assert body == payload["body_text"] and markup == payload["body_html"]
            assert attachments == payload["attachments_json"]
            return {"sent": True}

        def connected(config, **message):
            attempts.append("connected")
            assert config == provider_secret
            assert message["to"] == payload["to_json"]
            assert message["subject"] == payload["subject"]
            assert message["attachments"] == payload["attachments_json"]
            assert message["body_text"] == payload["body_text"]
            assert message["body_html"] == payload["body_html"]

        def forbidden(*args, **kwargs):
            raise AssertionError("Unexpected external operation")

        def worker(transport):
            return bind(
                ConnectedMailAccount=m.ConnectedMailAccount,
                ConnectedMailError=RuntimeError,
                Mailbox=m.Mailbox,
                MailboxStatus=m.MailboxStatus,
                ScheduledMail=m.ScheduledMail,
                SessionLocal=sessionmaker(restored),
                authority=authority(key),
                decrypt_secret=policy.decrypt,
                config_for_account=lambda row, db: policy.decrypt(
                    row.credential_encrypted
                ),
                send_connected=connected,
                send_rich_message=transport,
                stage_invoices=lambda *args: None,
                retire_sent_draft=forbidden,
                start_worker=forbidden,
            )

        scheduler = worker(hosted)
        assert scheduler.process_due_scheduled_mail() == 3
        assert scheduler.process_due_scheduled_mail() == 0
        assert sorted(attempts) == ["connected", "hosted"]
        with sessions() as db:
            for label, ident in ids.items():
                row = db.get(m.ScheduledMail, ident)
                if label == "uncertain":
                    assert row.status == "sending" and row.sent_at is None
                else:
                    assert row.status == ("failed" if label == "copy" else "sent")
                    assert row.auth_secret_encrypted is None
                    assert (row.sent_at is None) == (label == "copy")

        # Simulate a process exiting after transport acceptance, before the
        # sender can record a receipt. The same job must never be auto-replayed.
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        class InterruptedAfterAcceptance(BaseException):
            pass

        accepted, release = Event(), Event()
        interrupted = uuid4()
        with sessions.begin() as db:
            job = m.ScheduledMail(
                id=interrupted,
                mailbox_id=owner,
                source_key="hosted",
                scheduled_at=past,
                status="queued",
                **payload,
            )
            policy.seal(job, db.get(m.Mailbox, owner), hosted_secret)
            db.add(job)

        def lose_receipt(*args, **kwargs):
            assert hosted(*args, **kwargs) == {"sent": True}
            accepted.set()
            if not release.wait(timeout=10):
                raise AssertionError("Competing worker did not finish")
            raise InterruptedAfterAcceptance()

        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(worker(lose_receipt).process_due_scheduled_mail)
            try:
                assert accepted.wait(timeout=10)
                assert worker(hosted).process_due_scheduled_mail() == 0
            finally:
                release.set()
            try:
                first.result(timeout=10)
            except InterruptedAfterAcceptance:
                pass
            else:
                raise AssertionError("Expected interruption at the receipt boundary")

        # Age only this disposable fixture past the legacy reclaim window.
        with sessions.begin() as db:
            job = db.get(m.ScheduledMail, interrupted)
            assert job.status == "sending" and job.sent_at is None
            job.updated_at = past
        restored.dispose()
        assert worker(hosted).process_due_scheduled_mail() == 0
        assert sorted(attempts) == ["connected", "hosted", "hosted"]
        with sessions() as db:
            job = db.get(m.ScheduledMail, interrupted)
            assert job.status == "sending" and job.sent_at is None
            assert job.attachments_json == payload["attachments_json"]
            assert db.get(m.ScheduledMail, ids["hosted"]).status == "sent"
            assert db.get(m.ScheduledMail, ids["connected"]).status == "sent"

    return reopen


def seed_other(product, engine):
    """Only called against the new databases created in disposable()."""
    if product == "office":
        return seed_office(engine)
    elif product == "imail":
        return seed_mail(engine)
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
        maker_seed = pyotp.random_base32()
        reviewer_seed = pyotp.random_base32()

        def policy(database):
            def lookup(tenant, subject, reference):
                if (tenant, subject, reference) == ("synthetic", "auditor", "fixture"):
                    return seed
                if product == "security" and (tenant, subject, reference) == (
                    "synthetic",
                    "maker",
                    "maker-factor",
                ):
                    return maker_seed
                if product == "security" and (tenant, subject, reference) == (
                    "synthetic",
                    "reviewer",
                    "review-factor",
                ):
                    return reviewer_seed
                return None

            roles = {"observer": ["security.inspect"]} if product == "security" else {}
            return ProductSecurity(product, database, secret=lookup, roles=roles)

        operator = ProductLogin(product, engine, security=policy(engine))
        password = uuid4().hex
        operator.provision(
            "synthetic",
            "auditor",
            "audit@example.org",
            (
                ["guard.audit", "guard.review"]
                if product == "security"
                else ["guard.audit"]
            ),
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
        if product == "security":
            reviewer_password = uuid4().hex
            operator.provision(
                "synthetic",
                "reviewer",
                "reviewer@example.org",
                ["guard.review"],
                password=reviewer_password,
            )
            operator.security.enroll("synthetic", "reviewer", "review-factor")
            maker_password = uuid4().hex
            operator.provision(
                "synthetic",
                "maker",
                "maker@example.org",
                ["guard.request", "guard.review"],
                password=maker_password,
            )
            operator.security.enroll("synthetic", "maker", "maker-factor")
            source_app = import_module("ithute_security").create_app(verify=operator)
            endpoint = "/api/v1/security/tenants/synthetic/security"
            from time import time as current_time
            from unittest.mock import patch as fixed

            issued = int(current_time())
            with fixed("ithute_shared.security.time", return_value=issued):
                maker_token = operator.local(
                    "synthetic",
                    "maker@example.org",
                    maker_password,
                    code=pyotp.TOTP(maker_seed).at(issued),
                )["token"]
            maker = {"Authorization": "Bearer " + maker_token}
            with TestClient(source_app) as source_client:
                proposal_url = endpoint + "/role-proposals"
                view = source_client.post(
                    proposal_url, headers=maker, json={"subject": "subject"}
                ).json()
                catalog = view.pop("catalog")
                proposal = dict(view, role="observer", permissions=catalog["observer"])
                saved = source_client.post(proposal_url, headers=maker, json=proposal)
                assert saved.status_code == 200 and saved.json()["status"] == "pending"
                request_id = saved.json()["id"]
                assert operator.resolve(maker_token).tenant == "synthetic"
                operator.logout(maker_token)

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
                if product == "security":
                    from concurrent.futures import ThreadPoolExecutor
                    from threading import Barrier
                    from ithute_shared.security.storage import events

                    queue = "/api/v1/security/tenants/synthetic/security/requests"
                    pending = client.get(queue, headers=grant).json()
                    assert [row["id"] for row in pending] == [request_id]
                    assert pending[0]["permissions"] == ["security.inspect"]
                    assert recovered.resolve(ordinary).permissions == {"security.read"}
                    decision = queue + "/" + request_id + "/decision"

                    def review(who):
                        return client.post(
                            decision, json={"approve": True}, headers=who
                        )

                    assert review(maker).status_code == 401
                    step = max(now, issued + 30)
                    with patch("ithute_shared.security.time", return_value=step):
                        fresh_maker = recovered.local(
                            "synthetic",
                            "maker@example.org",
                            maker_password,
                            code=pyotp.TOTP(maker_seed).at(step),
                        )["token"]
                    assert review(headers(fresh_maker)).status_code == 403
                    with patch(
                        "ithute_shared.security.routes.time",
                        return_value=pending[0]["expires"],
                    ):
                        assert client.get(queue, headers=grant).json() == []
                        assert review(grant).status_code == 409
                    assert review(headers(ordinary)).status_code == 403
                    assert (
                        client.get(
                            queue.replace("/synthetic/", "/second/"), headers=grant
                        ).status_code
                        == 403
                    )
                    barrier = Barrier(2)

                    with patch("ithute_shared.security.time", return_value=now):
                        reviewer = recovered.local(
                            "synthetic",
                            "reviewer@example.org",
                            reviewer_password,
                            code=pyotp.TOTP(reviewer_seed).at(now),
                        )["token"]
                    assert (
                        client.post(
                            queue.replace("/requests", "/role-proposals"),
                            json={"subject": "subject"},
                            headers=headers(reviewer),
                        ).status_code
                        == 403
                    )

                    def confirm_role(who):
                        barrier.wait(timeout=15)
                        return review(who).status_code

                    with ThreadPoolExecutor(2) as pool:
                        decisions = list(
                            pool.map(confirm_role, [grant, headers(reviewer)])
                        )
                        assert sorted(decisions) == [200, 409]
                        winner = ("auditor", "reviewer")[decisions.index(200)]
                    assert review(grant).status_code == 409
                    assert client.get(queue, headers=grant).json() == []
                    assert recovered.resolve(ordinary) is None
                    ordinary = recovered.local(
                        "synthetic", "fixture@example.org", secret
                    )["token"]
                    assert recovered.resolve(ordinary).permissions == {
                        "security.read",
                        "security.inspect",
                    }
                    with restored.connect() as db:
                        actions = db.execute(
                            select(events.c.action, events.c.actor)
                            .where(
                                events.c.tenant == "synthetic",
                                events.c.reference == request_id,
                            )
                            .order_by(events.c.id)
                        ).all()
                        assert actions == [
                            ("role.requested", "maker"),
                            ("role.approved", winner),
                        ]
                    recovered.logout(fresh_maker)
                    recovered.logout(reviewer)
                recovered.logout(auditor)
                assert client.get(path, headers=grant).status_code == 401
                if product == "identity":
                    from concurrent.futures import ThreadPoolExecutor
                    from threading import Barrier

                    endpoint = root + "/synthetic/security/"
                    active = headers(ordinary)
                    others = [
                        recovered.local("synthetic", "fixture@example.org", secret)[
                            "token"
                        ]
                        for _ in range(2)
                    ]
                    second = recovered.local("second", "second@example.org", secret)[
                        "token"
                    ]
                    rows = client.get(endpoint + "sessions", headers=active).json()
                    reviewed = sorted(x["id"] for x in rows if not x["current"])
                    assert len(rows) == 3 and len(reviewed) == 2
                    barrier = Barrier(2)

                    def confirm(_):
                        barrier.wait(timeout=15)
                        return client.post(
                            endpoint + "sign-out-others",
                            headers=active,
                            json={"sessions": reviewed},
                        )

                    with ThreadPoolExecutor(max_workers=2) as pool:
                        replies = list(pool.map(confirm, range(2)))
                    assert sorted(x.status_code for x in replies) == [200, 409]
                    receipt = next(x.json() for x in replies if x.status_code == 200)
                    assert receipt == {
                        "product": product,
                        "tenant": "synthetic",
                        "revoked": reviewed,
                    }
                    assert all(recovered.resolve(value) is None for value in others)
                    assert recovered.resolve(ordinary).tenant == "synthetic"
                    assert recovered.resolve(second).tenant == "second"
                    from ithute_shared.security.storage import events

                    def revoked_ids():
                        with restored.connect() as db:
                            refs = db.scalars(
                                select(events.c.reference).where(
                                    events.c.tenant == "synthetic",
                                    events.c.actor == "subject",
                                    events.c.action == "session.revoked",
                                )
                            )
                            return sorted(refs)

                    assert revoked_ids() == reviewed

                    # Two different device choices from the same snapshot must
                    # never combine into an unreviewed sign-out of both devices.
                    targets = {}
                    for _ in range(2):
                        chosen_token = recovered.local("synthetic", "fixture@example.org", secret)["token"]
                        own = client.get(endpoint + "sessions", headers=headers(chosen_token)).json()
                        (device_id,) = (row["id"] for row in own if row["current"])
                        targets[device_id] = chosen_token
                    rows = client.get(endpoint + "sessions", headers=active).json()
                    inventory = sorted(row["id"] for row in rows if not row["current"])
                    assert len(inventory) == 2 and inventory == sorted(targets)
                    barrier = Barrier(2)

                    def select_one(device):
                        barrier.wait(timeout=15)
                        return client.post(
                            endpoint + "sign-out-others",
                            headers=active,
                            json={"sessions": inventory, "selected": [device]},
                        )

                    with ThreadPoolExecutor(max_workers=2) as pool:
                        replies = list(pool.map(select_one, inventory))
                    assert sorted(x.status_code for x in replies) == [200, 409]
                    index = next(i for i, x in enumerate(replies) if x.status_code == 200)
                    revoked, kept = inventory[index], inventory[1 - index]
                    assert replies[index].json() == {
                        "product": product, "tenant": "synthetic", "revoked": [revoked],
                    }
                    assert recovered.resolve(targets[revoked]) is None
                    assert recovered.resolve(targets[kept]).tenant == "synthetic"
                    assert recovered.resolve(ordinary).tenant == "synthetic"
                    assert recovered.resolve(second).tenant == "second"
                    current_id = next(row["id"] for row in rows if row["current"])
                    for _ in range(2):
                        status = client.get(endpoint + "session-status", headers=active)
                        assert status.status_code == 200 and "no-store" in status.headers["cache-control"]
                        assert status.json() == dict(
                            product="identity", tenant="synthetic", current=current_id, others=[kept]
                        )
                    assert client.get(
                        endpoint + "session-status", headers=headers(targets[revoked])
                    ).status_code == 401
                    assert client.get(
                        endpoint + "session-status", headers=headers(second)
                    ).status_code == 403
                    recovered.logout(second)
                    assert revoked_ids() == sorted([*reviewed, revoked])
                    print("Identity restored session status matched a selective revocation without retry")
                    recovered.logout(targets[kept])
                recovered.logout(ordinary)

        return reopen
    else:
        raise ValueError("Unknown product fixture")


def reviewed_incident(original):
    """Retain only synthetic review keys and verify replay after restore."""
    from time import time
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from ithute_shared import ProductSession
    from ithute_operations import create_app
    from ithute_operations.service import Operations, Policy
    from ithute_operations.storage import Audit, Incident, Server

    with sessionmaker(original)() as db:
        row, incident, event = db.execute(
            select(Server, Incident, Audit)
            .join_from(Server, Incident, Server.id == Incident.server_id)
            .join_from(Incident, Audit, Audit.reference == Incident.id)
            .where(
                Incident.status == "acknowledged",
                Audit.action == "incident.acknowledge",
                Audit.server_id == Server.id,
            )
        ).one()
        actor = str(event.actor)
        tenant = str(row.tenant_id)
        reviewed = dict(
            tenant_id=tenant, server_id=str(row.id), hostname=row.hostname,
            incident_id=str(incident.id), severity=incident.severity, code=incident.code,
            message=incident.message, revision=1,
        )

    def reopen(restored):
        def unavailable(*_):
            raise AssertionError("Review must not contact a server")

        async def verify(token):
            rights = {"operations.read"}
            if token == "manager":
                rights.add("operations.manage")
            return ProductSession(
                "operations", actor, tenant, frozenset(rights), int(time()) + 120
            )

        policy = Policy(
            backup_max_age_seconds=3600, backup_offsite_max_age_seconds=3600,
            backup_require_offsite=False, operations_slo_target=0.99,
        )
        service = Operations(sessionmaker(restored), unavailable, policy)
        prefix = "/api/v1/operations/tenants/" + tenant
        path = prefix + "/incident-review"
        before = snapshot(restored)
        with TestClient(create_app(verify=verify, service=service)) as client:
            client.headers["Authorization"] = "Bearer reader"
            response = client.get(path, params={"hostname": reviewed["hostname"]})
            assert response.status_code == 200 and response.json() == []
            status_path = prefix + "/servers/" + reviewed["server_id"] + "/incidents/" + reviewed["incident_id"] + "/status"
            current = client.get(status_path)
            expected = {k: reviewed[k] for k in ("tenant_id", "server_id", "incident_id", "code", "hostname")}
            assert current.status_code == 200 and "no-store" in current.headers["cache-control"]
            assert current.json() == dict(expected, status="acknowledged", revision=2)
            assert client.get(status_path.replace(tenant, str(uuid4()))).status_code == 403
            assert client.post(path, json=reviewed).status_code == 403
            client.headers["Authorization"] = "Bearer manager"
            assert client.post(path, json=reviewed).status_code == 409
            assert client.post(path.replace(tenant, str(uuid4())), json=reviewed).status_code == 403
            history = client.get(prefix + "/servers/" + reviewed["server_id"] + "/incidents")
            assert history.status_code == 200
            assert [item["status"] for item in history.json()
                    if item["id"] == reviewed["incident_id"]] == ["acknowledged"]
        assert before == snapshot(restored)

    return reopen


def reviewed_retirement(original):
    """Reopen a retired asset without contacting the equipment directory."""
    from time import time
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from ithute_shared import ProductSession
    from ithute_hardware import create_app
    from ithute_hardware.service import Hardware
    from ithute_hardware.storage import Audit, Equipment, Incident

    with sessionmaker(original)() as db:
        row = db.scalars(select(Equipment).filter_by(retired=True)).one()
        events = db.scalars(select(Audit).filter_by(equipment_id=row.id)).all()
        ack, = [entry for entry in events if entry.action == "acknowledge"]
        alert = db.get(Incident, ack.reference)
        assert alert.equipment_id == row.id and alert.acknowledged_by == ack.actor
        event, = [entry for entry in events if entry.action == "retire"]
        assert event.reference == row.id
        tenant, actor = str(row.tenant_id), str(event.actor)
        reviewed = dict(
            equipment_id=str(row.id), server_id=str(row.server_id), tenant_id=tenant,
            name=row.name, tag=row.tag, revision=len(events) - 1,
        )

    def reopen(restored):
        def unavailable(*_):
            raise AssertionError("Retired assets must not call a provider")

        async def verify(token):
            rights = {"platform.owner", "hardware.read"}
            if token == "manager":
                rights.update({"hardware.manage", "hardware.collect"})
            return ProductSession(
                "hardware", actor, tenant, frozenset(rights), int(time()) + 120
            )

        before = snapshot(restored)
        service = Hardware(sessionmaker(restored), unavailable, unavailable)
        prefix = "/api/v1/hardware/tenants/" + tenant
        path = prefix + "/retirement"
        item = prefix + "/equipment/" + reviewed["equipment_id"]
        with TestClient(create_app(verify=verify, service=service)) as client:
            client.headers["Authorization"] = "Bearer reader"
            history = client.get(item).json()
            assert history["retired"] and history["server_id"] == reviewed["server_id"]
            retirement_state = client.get(item + "/retirement/status")
            assert retirement_state.status_code == 200
            assert "no-store" in retirement_state.headers["cache-control"]
            assert retirement_state.json() == dict(
                reviewed, retired=True, revision=len(events), audit_id=str(event.id)
            )
            assert len(history["readings"]) == 2
            incident, = history["incidents"]
            assert incident["resolved"] is not None
            assert incident["id"] == str(ack.reference) and incident["acknowledged_by"] == str(ack.actor)
            status_path = item + "/incidents/" + incident["id"] + "/status"
            state = client.get(status_path)
            assert state.status_code == 200 and "no-store" in state.headers["cache-control"]
            assert state.json() == dict(
                tenant_id=tenant, equipment_id=reviewed["equipment_id"], tag=reviewed["tag"],
                server_id=reviewed["server_id"], revision=len(events),
                incident_id=incident["id"], opened=incident["opened"], status="resolved",
                resolved=incident["resolved"], severity=incident["severity"],
            )
            assert client.get(status_path.replace(tenant, str(uuid4()))).status_code == 403
            incident_path = prefix + "/incident-review"
            assert client.get(incident_path, params={"tag": reviewed["tag"]}).status_code == 409
            assert client.post(path, json=reviewed).status_code == 403
            client.headers["Authorization"] = "Bearer manager"
            assert client.get(path, params={"tag": reviewed["tag"]}).status_code == 409
            assert client.post(path, json=reviewed).status_code == 409
            rejected = client.post(incident_path, json={
                **reviewed, "incident_id": incident["id"], "severity": incident["severity"],
                "opened": incident["opened"], "summary": incident["summary"],
                "maintenance_until": None, "revision": len(events) - 3,
            })
            assert rejected.status_code == 409
            for operation in ("retire", "collect"):
                assert client.post(item + "/" + operation).status_code == 409
            assert client.post(path.replace(tenant, str(uuid4())), json=reviewed).status_code == 403
        assert before == snapshot(restored)

    return reopen


def reviewed_domains(original):
    """Reopen the local draft and registrar history without DNS or registration."""
    from dataclasses import replace
    from time import time
    from types import SimpleNamespace
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from ithute_shared import ProductSession
    from ithute_domains import create_app
    from ithute_domains.service import Domains, RegistrarReceipt, reconcile_order
    from ithute_domains.storage import Account, Audit, Domain, DomainOrder

    with sessionmaker(original)() as db:
        row = db.scalars(select(DomainOrder)).one()
        tenant, subject = row.tenant_id, row.created_by_user_id
        other = db.scalar(select(Account.tenant_id).where(Account.tenant_id != tenant))
        domain_id = db.scalars(select(Domain.id).filter_by(tenant_id=tenant)).one()
        receipt = RegistrarReceipt(
            tenant,
            row.id,
            "disposable.invalid",
            "register",
            1,
            "fixture",
            "sample-1",
            "completed",
        )
        events = db.scalars(
            select(Audit).filter_by(
                tenant_id=tenant,
                resource=row.id,
                action="domain.order.status",
            )
        ).all()
        (event,) = [e for e in events if e.details["status"] == "completed"]
        operator, audit_id = SimpleNamespace(id=event.actor), event.id

    def offline(*_):
        raise AssertionError("No provider or DNS requests during offline review")

    async def verify(token):
        rights = frozenset() if token == "denied" else frozenset({"dns.read"})
        org = other if token == "other" else tenant
        return ProductSession(
            "domains", str(subject), str(org), rights, int(time()) + 120
        )

    def read(engine):
        service = Domains(sessionmaker(engine), offline, offline, "mail.invalid")
        prefix = "/api/v1/domains/tenants/"
        path = f"/claims/{domain_id}/zone"
        with TestClient(create_app(verify=verify, service=service)) as client:
            client.headers["Authorization"] = "Bearer denied"
            assert client.get(prefix + str(tenant) + path).status_code == 403
            client.headers["Authorization"] = "Bearer other"
            assert client.get(prefix + str(other) + path).status_code == 404
            assert client.get(prefix + str(other) + "/orders").json() == []
            client.headers["Authorization"] = "Bearer reader"
            response = client.get(prefix + str(tenant) + path)
            assert response.status_code == 200
            zone = response.json()
            assert zone["published"] is False and zone["revision"] == 2
            assert zone["rrsets"][0]["ttl"] in (600, 900)
            (order,) = client.get(prefix + str(tenant) + "/orders").json()
            assert order["status"] == "completed" and order["id"] == str(
                receipt.order_id
            )
            return zone, order

    expected = read(original)

    def reopen(restored):
        before = snapshot(restored)
        sessions = sessionmaker(restored)
        with sessions.begin() as db:
            assert (
                reconcile_order(db, tenant, operator, receipt)["status"] == "completed"
            )
        for damaged in (False, True):
            with sessions() as db:
                if damaged:
                    db.delete(db.get(Audit, audit_id))
                    db.flush()
                item = receipt if damaged else replace(receipt, reference="different")
                try:
                    reconcile_order(db, tenant, operator, item)
                except HTTPException as exc:
                    assert exc.status_code == 409
                else:
                    raise AssertionError("Conflicting order replay accepted")
                db.rollback()
        assert read(restored) == expected
        assert snapshot(restored) == before

    return reopen


def reviewed_hosting(original):
    """Replay synthetic placement evidence against a separate restored store."""
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from datetime import timedelta
    from threading import Barrier
    from fastapi import HTTPException
    from sqlalchemy.orm import sessionmaker
    from ithute_hosting.service import Actor, ProvisionReceipt, reconcile_provision
    from ithute_hosting.storage import Audit, HostingDatabase, HostingProject

    with sessionmaker(original)() as db:
        row = db.scalars(
            select(HostingDatabase).where(
                HostingDatabase.database_name.in_(("test1", "test2")),
            )
        ).one()
        assert row.status == "ready" and row.internal_host == "db.fixture.invalid"
        operator = Actor(
            db.scalars(
                select(Audit.actor).filter_by(
                    tenant_id=row.tenant_id,
                    resource_id=row.id,
                    action="hosting.database.ready",
                )
            ).one()
        )
        receipt = ProvisionReceipt(
            row.tenant_id,
            row.id,
            row.project_id,
            row.node_id,
            row.engine,
            row.database_name,
            True,
            "db.fixture.invalid",
        )
        cancelled = db.scalars(
            select(HostingDatabase).filter_by(
                tenant_id=row.tenant_id,
                database_name="cancelme",
                status="cancelled",
            )
        ).one()
        late = replace(receipt, database_id=cancelled.id, name=cancelled.database_name)

    def reopen(restored):
        sessions = sessionmaker(restored)
        before = snapshot(restored)
        ready = Barrier(2)

        def replay(_):
            with sessions.begin() as db:
                ready.wait(timeout=10)
                return reconcile_provision(db, receipt.tenant_id, operator, receipt)

        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(replay, range(2))) == ["ready", "ready"]
        assert snapshot(restored) == before

        def refuse(db, evidence, code):
            try:
                reconcile_provision(db, receipt.tenant_id, operator, evidence)
            except HTTPException as exc:
                assert exc.status_code == code
            else:
                raise AssertionError("Restored receipt should have been refused")

        with sessions.begin() as db:
            refuse(db, late, 409)
            refuse(db, replace(receipt, tenant_id=uuid4()), 404)
            refuse(db, replace(receipt, hostname="other.invalid"), 409)
        for field in ("claimed_at", "completed_at", "recorded_at"):
            with sessions() as db:
                database = db.get(HostingDatabase, receipt.database_id)
                result = db.scalars(
                    select(Audit).filter_by(
                        resource_id=receipt.database_id, action="hosting.database.ready"
                    )
                ).one()
                event = result if field == "recorded_at" else database
                setattr(event, field, database.created_at - timedelta(seconds=1))
                db.flush()
                refuse(db, receipt, 409)
                db.rollback()
        with sessions() as db:
            # Prime the identity map before moving the synthetic project.
            stale = db.get(HostingProject, receipt.project_id)
            db.execute(
                HostingProject.__table__.update()
                .where(
                    HostingProject.id == receipt.project_id,
                    HostingProject.tenant_id == receipt.tenant_id,
                )
                .values(node_id=uuid4())
            )
            assert stale.node_id == receipt.node_id
            refuse(db, receipt, 409)
            db.rollback()
        with sessions() as db:
            result = db.scalars(
                select(Audit).filter_by(
                    resource_id=receipt.database_id,
                    action="hosting.database.ready",
                )
            ).one()
            result.details = "{}"
            db.flush()
            refuse(db, receipt, 409)
            db.rollback()
        assert snapshot(restored) == before

    return reopen


def reviewed_trial(original):
    """Compare trial boundaries after restore without running a billing cycle."""
    from datetime import timedelta
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from ithute_billing.models import SubscriptionStatus, TenantSubscription
    from ithute_billing.service import Billing
    from ithute_billing.usage import Usage

    with Session(original) as db:
        trial = db.scalars(
            select(TenantSubscription).filter_by(status=SubscriptionStatus.trialing)
        ).one()
        tenant, start, end = trial.tenant_id, trial.current_period_start, trial.current_period_end

    def meter(db, scope):
        assert scope == tenant
        return Usage(scope, 1, 1, 0, 0, 0, 0, 0, 0, 0).metrics()

    def check(engine):
        service = Billing(meter)
        tick = timedelta(microseconds=1)
        with Session(engine) as db:
            for moment, allowed in (
                (start - tick, False), (start, True), (end - tick, True), (end, False)
            ):
                result = service.entitlement_decision(db, tenant, "storage", now=moment)
                assert result["allowed"] is allowed
            assert not service.entitlement_decision(db, tenant, "storage")["allowed"]
            assert not (db.dirty or db.new or db.deleted)

    check(original)

    def reopen(restored):
        check(restored)
        assert snapshot(original) == snapshot(restored)

    return reopen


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
        reopen_checks = {
            "billing": reviewed_trial,
            "business_documents": seed_delivery,
            "customer_operations": reviewed_customer_decisions,
            "operations": reviewed_incident,
            "hardware": reviewed_retirement,
            "hosting": reviewed_hosting,
            "domains": reviewed_domains,
        }
        if product in reopen_checks:
            previous = sys.path[:]
            try:
                sys.path[:0] = paths
                reopen = reopen_checks[product](original)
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
