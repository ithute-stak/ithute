"""Full-content Office recovery and bounded reads, with only disposable fixtures."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from math import ceil
import secrets
from statistics import median
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Barrier, Lock
from time import perf_counter, time
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, select
from sqlalchemy.orm import sessionmaker

from ithute_office import create_app
from ithute_office.cloud import KEEP, VersionStore, endpoints, register_versions
from ithute_shared.login import ProductLogin, initialize

from .office_revision_delta import verify_revision_delta
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices

ROOT = "/api/v1/office/documents/"
KINDS = ("docx", "xlsx", "pptx")
DOCUMENTS_PER_FORMAT = 6
ADDRESS = "fixture@example.invalid"


def pages(kind, lane, number, revision):
    # Each tenant has different actual editable content even though the
    # address and document IDs are reused. No real records are loaded.
    marker = f"synthetic owner {lane} document {number} revision {revision}"
    if kind == "docx":
        return [dict(title=marker, text=marker + "\n" + "document text " * 600,
                     cells={})]
    if kind == "xlsx":
        cells = {f"A{i}": str(lane * 10000 + number * 100 + revision + i)
                 for i in range(1, 65)}
        cells["B1"] = "=SUM(A1:A64)"
        return [dict(title=marker, text="", cells=cells, fx={"B1": True})]
    return [dict(title=marker + f" slide {i}", text=marker + " presentation " * 200,
                 cells={}, theme=i, layout=1) for i in (1, 2)]


def encrypted_rows(table, engine):
    with engine.connect() as db:
        return tuple(tuple(row) for row in db.execute(select(table).order_by(
            table.c.owner, table.c.document, table.c.revision)))


def exercise(source, restored, auth, restore, *, mixed=False, reverse=False, secured=False):
    """All engines are created by the two disposable entry points below."""
    cipher = Fernet(Fernet.generate_key())
    table = register_versions(MetaData())
    table.create(source)
    tenants = (str(uuid4()), str(uuid4()))
    subject = str(uuid4())
    owners = (secrets.token_hex(32), secrets.token_hex(32))
    bindings = {(tenant, subject): (ADDRESS, owners[i]) for i, tenant in enumerate(tenants)}
    docs = ([(kind, number, uuid4().hex) for number in range(12) for kind in KINDS]
            if mixed else [(kind, number, uuid4().hex) for kind in KINDS
                           for number in range(DOCUMENTS_PER_FORMAT)])
    assert not mixed or (auth is not None and len(docs) > ROUNDS)
    store = VersionStore(table, lambda value: cipher.encrypt(value.encode()).decode(),
                         lambda value: cipher.decrypt(value.encode()).decode())
    tokens = []
    if auth is None:
        # Local SQLite cannot implement the PostgreSQL ProductLogin store.
        # Use a deliberately simulated verifier only for the SQLite fixture,
        # exercising real Office API/storage but NOT claiming native login.
        from ithute_shared.product_access import ProductAccess, ProductSession
        class FixtureLogin:
            def __init__(self):
                self.sessions = {}
            def resolve(self, token):
                return self.sessions.get(token)
            def logout(self, token):
                self.sessions.pop(token, None)
            def install(self, app, product):
                async def verify(token):
                    return self.resolve(token)
                access = ProductAccess(product, verify)
                access.install(app)
                return access
        login = FixtureLogin()
        for tenant in tenants:
            token = secrets.token_urlsafe(24)
            tokens.append(token)
            login.sessions[token] = ProductSession("office", subject, tenant,
                frozenset({"office.documents"}), int(time()) + 1800)
    else:
        initialize(auth, "office")
        policy = None
        if secured:
            from ithute_shared.security import ProductSecurity, initialize as controls
            controls(auth, "office")
            policy = ProductSecurity("office", auth)
        login = ProductLogin("office", auth, security=policy)
        for tenant in tenants:
            password = secrets.token_urlsafe(24)
            login.provision(tenant, subject, ADDRESS, ["office.documents"], password=password)
            tokens.append(login.local(tenant, ADDRESS, password)["token"])

    lost = []
    lost_guard = Lock()
    def application(engine, lose=False):
        sessions = sessionmaker(engine)
        def session():
            with sessions() as db:
                yield db
        class LocalStorage:
            def routes(self, prefix, resolve):
                return endpoints(prefix, resolve, get_db=session, store=store)
        app = create_app(login=login, cloud=LocalStorage(),
                         owner=lambda t, s: bindings.get((t, s)))
        if lose:
            @app.middleware("http")
            async def unavailable(request, call_next):
                response = await call_next(request)
                if request.url.path == ROOT + "save" and response.status_code == 200:
                    with lost_guard:
                        lose_this = (request.headers.get("x-fixture-lost-reply") == "1"
                                     if mixed else not lost)
                        if lose_this:
                            lost.append(response.status_code)
                            return JSONResponse({"detail": "Synthetic lost reply"}, status_code=503)
                return response
        return app

    def client(app, lane):
        return TestClient(app, headers={"Authorization": "Bearer " + tokens[lane]})

    def fields(lane, doc):
        kind, _, key = doc
        return dict(address=ADDRESS, scope=owners[lane], kind=kind, document=key)

    def body(lane, doc, revision):
        kind, number, _ = doc
        return dict(**fields(lane, doc), previous=revision - 1,
                    title=f"Synthetic {kind} {lane} {number} v{revision}",
                    pages=pages(kind, lane, number, revision))

    def exact_open(c, lane, doc, revision):
        result = c.post(ROOT + "open", json=dict(**fields(lane, doc), revision=revision))
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        data = result.json()
        expected = body(lane, doc, revision)
        assert data["pages"] == expected["pages"] and data["title"] == expected["title"]
        assert data["revision"] == revision and data["document"] == doc[2]
        assert data["scope"] == owners[lane] and data["kind"] == doc[0]
        return data

    original = application(source)
    try:
        receipts = {}
        with ExitStack() as stack:
            clients = [stack.enter_context(client(original, i)) for i in (0, 1)]
            for lane, c in enumerate(clients):
                for doc in docs:
                    for revision in range(1, KEEP + 1):
                        response = c.post(ROOT + "save", json=body(lane, doc, revision))
                        assert response.status_code == 200 and response.json()["revision"] == revision
                        receipts[lane, doc, revision] = exact_open(c, lane, doc, revision)
                    forbidden = c.post(ROOT + "open", json=dict(
                        **fields(1-lane, doc), revision=KEEP))
                    assert forbidden.status_code == 403
        before = encrypted_rows(table, source)
        assert len(before) == 2 * len(docs) * KEEP
        # The stored title and content are encrypted, not the plaintext
        # returned by the API, and survive the database restore byte-for-byte.
        for row in before:
            assert str(row[-2]).startswith("gAAAA") and str(row[-1]).startswith("gAAAA")
            assert "Synthetic " not in row[-2] and "synthetic owner" not in row[-1]
        restore()
        assert encrypted_rows(table, restored) == before

        recovered = application(restored, lose=True)
        if mixed:
            # Each lane has a separate HTTP client. The initial two owner
            # sessions deliberately share subject/address but not tenant.
            # Reads use unchanged documents while saves rotate exactly one
            # revision on different documents for each owner.
            from httpx import Client
            from ithute_shared.licensing import ProductLicenses, Subscription
            from .measure_tenant_sessions import _loopback
            expired_tenant, expired_subject = str(uuid4()), str(uuid4())
            expired_owner = secrets.token_hex(32)
            bindings[expired_tenant, expired_subject] = (ADDRESS, expired_owner)
            expired_password = secrets.token_urlsafe(24)
            login.provision(expired_tenant, expired_subject, ADDRESS, ["office.documents"],
                            password=expired_password)
            expired_token = login.local(expired_tenant, ADDRESS, expired_password)["token"]
            now = int(time())
            ProductLicenses(
                "office", {"local": {"office": ["documents"]}},
                [Subscription(t, "local", "active", 0, now + 1800) for t in tenants]
                + [Subscription(expired_tenant, "local", "active", 0, now - 1)],
                required={"office.documents": "documents"},
            ).install(recovered)
            with ExitStack() as stack:
                origin = stack.enter_context(_loopback(recovered))
                def signed(token=None):
                    headers = {"Authorization": "Bearer " + token} if token else {}
                    return stack.enter_context(Client(base_url=origin, headers=headers,
                        trust_env=False, follow_redirects=False, timeout=15))
                clients = [signed(tokens[i % 2]) for i in range(4)]
                # Real signed-in account without the document permission.
                denied_subject = str(uuid4())
                denied_password = secrets.token_urlsafe(24)
                login.provision(tenants[0], denied_subject, "denied@example.invalid",
                                [], password=denied_password)
                denied_token = login.local(tenants[0], "denied@example.invalid",
                                           denied_password)["token"]
                denied = signed(denied_token)
                anonymous = signed()
                expired = signed(expired_token)
                try:
                    expired_response = expired.post(ROOT + "save", json={
                        **body(0, docs[0], 1), "scope": expired_owner})
                    assert expired_response.status_code == 403
                    assert expired_response.json()["detail"] == "Feature unavailable"
                    assert expired_response.headers["cache-control"] == "no-store"
                    assert denied.post(ROOT + "save", json=body(0, docs[0], KEEP + 1)).status_code == 403
                    assert anonymous.post(ROOT + "history", json=fields(0, docs[0])).status_code == 401
                    assert encrypted_rows(table, restored) == before

                    def write(lane, index):
                        doc, c = docs[index], clients[lane]
                        request = body(lane, doc, KEEP + 1)
                        started = perf_counter()
                        assert exact_open(c, lane, doc, KEEP) == receipts[lane, doc, KEEP]
                        saved = c.post(ROOT + "save", json=request,
                                       headers={"x-fixture-lost-reply": "1"})
                        assert saved.status_code == 503
                        receipt = exact_open(c, lane, doc, KEEP + 1)
                        history = c.post(ROOT + "history", json=fields(lane, doc))
                        assert history.status_code == 200
                        assert [r["revision"] for r in history.json()["items"]] == list(range(KEEP+1, 1, -1))
                        assert [r["title"] for r in history.json()["items"]] == [
                            body(lane, doc, rev)["title"] for rev in range(KEEP+1, 1, -1)]
                        duration = (perf_counter() - started) * 1000
                        assert c.post(ROOT + "save", json=request).status_code == 200
                        assert exact_open(c, lane, doc, KEEP + 1) == receipt
                        assert c.post(ROOT + "save", json={**request,
                                      "title": "Conflicting synthetic edit"}).status_code == 409
                        assert c.post(ROOT + "open", json=dict(**fields(lane, doc),
                                                             revision=1)).status_code == 404
                        assert c.post(ROOT + "save", json=body(1-lane, doc, KEEP+2)).status_code == 403
                        return duration

                    def read(lane, index):
                        c = clients[lane + 2]
                        durations = []
                        for n in reader_indices(index, lane, len(docs)):
                            doc = docs[n]
                            revision = 1 + (index + n) % KEEP
                            started = perf_counter()
                            assert exact_open(c, lane, doc, revision) == receipts[lane, doc, revision]
                            history = c.post(ROOT + "history", json=fields(lane, doc))
                            assert history.status_code == 200
                            entries = history.json()["items"]
                            assert [r["revision"] for r in entries] == list(range(KEEP, 0, -1))
                            assert [r["title"] for r in entries] == [
                                body(lane, doc, rev)["title"] for rev in range(KEEP, 0, -1)]
                            durations.append((perf_counter() - started) * 1000)
                            assert c.post(ROOT + "open", json=dict(**fields(1-lane, doc),
                                                                 revision=revision)).status_code == 403
                        return durations

                    writes, reads = measure_batches(write, read, reverse=reverse)
                    assert len(lost) == 2 * ROUNDS and all(status == 200 for status in lost)
                    expected = {(owners[lane], doc[2]): doc[0]
                                for lane in (0, 1) for doc in docs[:ROUNDS]}
                    changed = verify_revision_delta(before, encrypted_rows(table, restored),
                                                    expected, keep=KEEP)
                    assert len(changed) == 2 * ROUNDS
                    # Inspect all new ciphertexts with the fixture-only key,
                    # and independently re-open every retained version from
                    # both owners, including all the untouched documents.
                    for lane in (0, 1):
                        c = clients[lane]
                        for index, doc in enumerate(docs):
                            first = 2 if index < ROUNDS else 1
                            for rev in range(first, first + KEEP):
                                actual = exact_open(c, lane, doc, rev)
                                if rev <= KEEP:
                                    assert actual == receipts[lane, doc, rev]
                                else:
                                    row = changed[owners[lane], doc[2], rev]
                                    assert cipher.decrypt(row[-2].encode()).decode() == actual["title"]
                                    assert json.loads(cipher.decrypt(row[-1].encode())) == actual["pages"]
                        for kind in KINDS:
                            library = c.post(ROOT + "list", json=dict(address=ADDRESS, kind=kind))
                            assert library.status_code == 200
                            assert {r["document"]: r["revision"] for r in library.json()["items"]} == {
                                doc[2]: KEEP + (index < ROUNDS) for index, doc in enumerate(docs)
                                if doc[0] == kind}
                    assert encrypted_rows(table, source) == before
                    assert clients[0].post("/api/v1/office/auth/logout").status_code == 200
                    assert login.resolve(tokens[0]) is None
                    assert clients[0].post(ROOT + "history", json=fields(0, docs[0])).status_code == 401
                    assert exact_open(clients[1], 1, docs[-1], KEEP) == receipts[1, docs[-1], KEEP]
                    assert clients[1].post("/api/v1/office/auth/logout").status_code == 200
                    assert login.resolve(tokens[1]) is None
                    assert clients[1].post(ROOT + "history", json=fields(1, docs[0])).status_code == 401
                finally:
                    login.logout(denied_token)
                    login.logout(expired_token)
            report = evidence(writes, reads, reverse=reverse, secured=secured)
            report.update(product="office", owners=2, formats=len(KINDS), documents=2*len(docs),
                          exact_retained_rows=len(before), lost_committed_replies=len(lost),
                          reconciled_new_revisions=len(changed), replay_conflicts=2*ROUNDS,
                          actual_loopback_http=True, expired_license_denial=True)
            print(json.dumps(report), flush=True)
            assert report["within_bounds"], "Office mixed restore workload exceeded declared bounds"
            return
        orders = [(lane, doc, revision) for lane in (0, 1) for doc in docs
                  for revision in range(1, KEEP + 1)]
        timings = []
        for reverse in (False, True):
            order = orders[::-1] if reverse else orders
            gate = Barrier(4)
            def reader(worker):
                durations = []
                # Each worker has separate authenticated clients so the same
                # request path and owner scope are exercised concurrently.
                with ExitStack() as stack:
                    clients = [stack.enter_context(client(recovered, i)) for i in (0, 1)]
                    gate.wait(timeout=20)
                    for lane, doc, revision in order[worker::4]:
                        c = clients[lane]
                        started = perf_counter()
                        actual = exact_open(c, lane, doc, revision)
                        assert actual == receipts[lane, doc, revision]
                        history = c.post(ROOT + "history", json=fields(lane, doc))
                        assert history.status_code == 200
                        entries = history.json()["items"]
                        assert [item["revision"] for item in entries] == list(range(KEEP, 0, -1))
                        assert all(item["title"] == body(lane, doc, item["revision"])["title"]
                                   for item in entries)
                        assert c.post(ROOT + "open", json=dict(
                            **fields(1-lane, doc), revision=revision)).status_code == 403
                        durations.append((perf_counter() - started) * 1000)
                return durations
            with ThreadPoolExecutor(4) as pool:
                values = sorted(ms for group in pool.map(reader, range(4)) for ms in group)
            assert len(values) == len(orders)
            p95 = values[ceil(.95 * len(values))-1]
            print("Synthetic Office restore workload", json.dumps(dict(
                order="reverse" if reverse else "forward", batches=len(values), lanes=4,
                median_ms=round(median(values), 2), p95_ms=round(p95, 2),
                max_ms=round(values[-1], 2), above_2s=sum(ms > 2000 for ms in values))),
                flush=True)
            timings.append((p95, values[-1]))
        assert encrypted_rows(table, restored) == before

        with ExitStack() as stack:
            clients = [stack.enter_context(client(recovered, i)) for i in (0, 1)]
            for lane, c in enumerate(clients):
                for kind in KINDS:
                    listed = c.post(ROOT + "list", json=dict(address=ADDRESS, kind=kind))
                    assert listed.status_code == 200
                    assert {item["document"] for item in listed.json()["items"]} == {
                        doc[2] for doc in docs if doc[0] == kind}
            # A recovered edit loses one synthetic reply. A read-only history
            # and exact open establish what committed before any replay.
            doc = docs[0]
            request = body(0, doc, KEEP + 1)
            assert clients[0].post(ROOT + "save", json=request).status_code == 503
            assert lost == [200]
            recovered_receipt = exact_open(clients[0], 0, doc, KEEP + 1)
            history = clients[0].post(ROOT + "history", json=fields(0, doc)).json()
            assert [item["revision"] for item in history["items"]] == list(range(KEEP+1, 1, -1))
            assert clients[0].post(ROOT + "open", json=dict(
                **fields(0, doc), revision=1)).status_code == 404
            committed = encrypted_rows(table, restored)
            assert len(committed) == len(before)
            assert clients[0].post(ROOT + "save", json=request).status_code == 200
            assert exact_open(clients[0], 0, doc, KEEP + 1) == recovered_receipt
            assert clients[0].post(ROOT + "save", json={
                **request, "title": "Conflicting synthetic edit"}).status_code == 409
            assert encrypted_rows(table, restored) == committed
            assert exact_open(clients[1], 1, doc, KEEP) == receipts[1, doc, KEEP]
            assert encrypted_rows(table, source) == before
            login.logout(tokens[0])
            assert clients[0].post(ROOT + "history", json=fields(0, doc)).status_code == 401
            assert exact_open(clients[1], 1, doc, KEEP) == receipts[1, doc, KEEP]
            login.logout(tokens[1])
            assert clients[1].post(ROOT + "history", json=fields(1, doc)).status_code == 401
        print("Office source/restore exact ciphertext rows", len(before),
              "formats", len(KINDS), "owners", len(owners),
              "source revision reads", len(receipts), flush=True)
        assert all(p95 <= 2000 and maximum <= 5000 for p95, maximum in timings), (
            "Office restored content fixture exceeded latency bounds")
    finally:
        for token in tokens:
            if login.resolve(token) is not None:
                login.logout(token)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--sqlite-fixture", action="store_true")
    parser.add_argument("--mixed", action="store_true",
                        help="Complete both write/read orders and security modes on disposable PostgreSQL")
    args = parser.parse_args()
    if args.sqlite_fixture and args.mixed:
        parser.error("Mixed acceptance requires native PostgreSQL login and storage")
    if args.sqlite_fixture:
        with TemporaryDirectory(prefix="office-restore-fixture-") as tmp:
            root = Path(tmp)
            source, restored = (create_engine("sqlite:///" + str(root / f"{x}.db"),
                    hide_parameters=True) for x in ("source", "restore"))
            def backup():
                with source.connect() as src, restored.connect() as dest:
                    src.connection.driver_connection.backup(dest.connection.driver_connection)
            try:
                exercise(source, restored, None, backup)
            finally:
                for engine in (source, restored):
                    engine.dispose()
    else:
        from .rehearse import disposable
        configurations = [(secured, reverse) for secured in (False, True)
                          for reverse in (False, True)] if args.mixed else [(False, False)]
        for secured, reverse in configurations:
            with disposable() as (fresh, pg):
                source, restored, auth = (fresh("office_content_" + x)
                        for x in ("source", "restore", "auth"))
                def backup():
                    pg("pg_dump", "-Fc", "--table=imail_office_versions", "-f", "office-content.dump",
                       "office_content_source")
                    pg("pg_restore", "-e", "-1", "-d", "office_content_restore", "office-content.dump")
                try:
                    exercise(source, restored, auth, backup, mixed=args.mixed,
                             reverse=reverse, secured=secured)
                finally:
                    for engine in (source, restored, auth):
                        engine.dispose()


if __name__ == "__main__":
    main()
