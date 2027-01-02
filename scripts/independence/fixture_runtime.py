"""Product-neutral helpers for isolated PostgreSQL, timings and actual local HTTP.

These are synthetic fixture utilities, never production application code.
No product package or caller-supplied database URL is accepted.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from math import ceil
import os
import secrets
import socket
from statistics import median
import subprocess
import tempfile
from time import perf_counter


@contextmanager
def disposable():
    from sqlalchemy import create_engine, URL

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


def summarize(values):
    return {
        "count": len(values),
        "median_ms": round(median(values), 2),
        "p95_ms": sorted(values)[ceil(0.95 * len(values)) - 1],
        "max_ms": max(values),
    }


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


@contextmanager
def loopback(app, *, certificate=None, key=None):
    """Serve a single synthetic application on an ephemeral IPv4 loopback port."""
    from threading import Thread
    from time import sleep

    import uvicorn

    if (certificate is None) != (key is None):
        raise ValueError("Both TLS fixture files are required")
    # Bind first so another local process cannot claim the port before startup.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            access_log=False,
            log_config=None,
            proxy_headers=False,
            server_header=False,
            ws="none",
            timeout_graceful_shutdown=5,
            ssl_certfile=str(certificate) if certificate is not None else None,
            ssl_keyfile=str(key) if key is not None else None,
        )
        server = uvicorn.Server(config)
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = perf_counter() + 10
            while not server.started:
                if not worker.is_alive() or perf_counter() >= deadline:
                    raise RuntimeError("Disposable HTTP server unavailable")
                sleep(0.01)
            scheme = "https" if certificate is not None else "http"
            yield f"{scheme}://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            if worker.is_alive():
                raise RuntimeError("Disposable HTTP server did not stop")


@contextmanager
def tls_loopback_client(app):
    """Verified HTTPS loopback for real Secure cookie traffic.

    Generate a unique short-lived certificate in a private temporary folder.
    The client trusts only that fixture certificate and never the host's
    proxy or ambient CA configuration. Credentials stay in the fixture.
    """
    from datetime import datetime, timedelta, timezone
    from ipaddress import ip_address
    from pathlib import Path
    import ssl

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    from httpx import Client, Limits

    with tempfile.TemporaryDirectory(prefix="ithute-tls-", dir="/tmp") as path:
        root = Path(path)
        certificate, key_file = root / "certificate.pem", root / "key.pem"
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ithute disposable loopback")])
        now = datetime.now(timezone.utc)
        signed = (x509.CertificateBuilder()
                  .subject_name(name).issuer_name(name).public_key(key.public_key())
                  .serial_number(x509.random_serial_number())
                  .not_valid_before(now - timedelta(minutes=1))
                  .not_valid_after(now + timedelta(minutes=20))
                  .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                  .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), critical=False)
                  .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                  .sign(key, hashes.SHA256()))
        certificate.write_bytes(signed.public_bytes(serialization.Encoding.PEM))
        with os.fdopen(os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=str(certificate))
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        with loopback(app, certificate=certificate, key=key_file) as origin:
            with Client(base_url=origin, verify=context, trust_env=False,
                        follow_redirects=False, timeout=30,
                        limits=Limits(max_keepalive_connections=0)) as client:
                yield client
