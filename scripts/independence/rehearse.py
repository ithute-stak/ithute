"""PostgreSQL recovery and timing drill. No connection arguments or existing databases."""

from contextlib import contextmanager
import json
import os
import socket
import secrets
from pathlib import Path
import statistics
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
        (Path(path) / "pw").write_text(password + "\n")
        env = {
            "PATH": os.environ["PATH"],
            "HOME": path,
            "PGHOST": "127.0.0.1",
            "PGPASSWORD": password,
            "PGUSER": "drill",
            "PGPORT": str(port),
            "LC_ALL": "C",
        }

        def run(*args):
            subprocess.run(
                args,
                cwd=path,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=90,
            )

        run(
            "initdb",
            "-U",
            "drill",
            "-D",
            "data",
            "--auth-local=trust",
            "--auth-host=scram-sha-256",
            "--pwfile=pw",
            "-E",
            "UTF8",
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
                        username="drill",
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


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    products = tomllib.loads(catalog.read_text())["products"]
    assert len(products) == 14
    with disposable() as (fresh, run):
        for product in products:
            print(json.dumps(drill(product, fresh, run)), flush=True)
