"""Authenticated iMail settings reads with ephemeral Redis and simulated IMAP."""

from contextlib import ExitStack, contextmanager
import imaplib
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from time import perf_counter, sleep
from unittest.mock import MagicMock

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from redis import Redis, RedisError

from ithute_imail.standalone.runtime import Config, build
from .measure_workflows import elapsed, sample, summarize


@contextmanager
def isolated_redis():
    executable = shutil.which("redis-server")
    if not executable:
        raise RuntimeError("Install the local Redis server for this separate exercise")
    with tempfile.TemporaryDirectory(prefix="imail-read-", dir="/tmp") as root:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        password = secrets.token_hex(32)
        with subprocess.Popen(
            [
                executable,
                "-",
                "--port",
                str(port),
                "--bind",
                "127.0.0.1",
                "--save",
                "",
                "--appendonly",
                "no",
                "--dir",
                root,
            ],
            cwd=root,
            env={"PATH": os.environ["PATH"], "HOME": root},
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        ) as process:
            try:
                process.stdin.write(f"requirepass {password}\n".encode())
                process.stdin.close()
                with Redis(
                    host="127.0.0.1",
                    port=port,
                    password=password,
                    decode_responses=True,
                    socket_timeout=1,
                    socket_connect_timeout=1,
                ) as db:
                    for _ in range(100):
                        if process.poll() is not None:
                            raise RuntimeError("Disposable Redis exited")
                        try:
                            if (
                                db.ping()
                                and db.info("server")["process_id"] == process.pid
                            ):
                                break
                        except RedisError:
                            pass
                        sleep(0.05)
                    else:
                        raise RuntimeError("Disposable Redis unavailable")
                    yield db, process, f"redis://127.0.0.1:{port}"
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    users = {f"sample{n}@example.com": secrets.token_urlsafe(24) for n in range(4)}
    addresses = list(users)
    labels = [f"Synthetic signature {n}" for n in range(4)]

    def simulate(address, password, *_):
        if users.get(address) != password:
            raise imaplib.IMAP4.error("Invalid synthetic credentials")
        return MagicMock(spec=imaplib.IMAP4)

    with isolated_redis() as (db, process, url), ExitStack() as stack:
        config = Config(
            "imap.invalid", "smtp.invalid", url, Fernet.generate_key().decode()
        )
        clients = [
            stack.enter_context(
                TestClient(
                    build(config, store=db, connect=simulate),
                    base_url="https://testserver",
                )
            )
            for _ in users
        ]
        session = "/api/v1/webmail/session"
        signature = "/api/v1/webmail/signature"
        assert clients[0].get(signature).status_code == 401
        assert (
            clients[0]
            .post(session, json=dict(address=addresses[0], password="wrong"))
            .status_code
            == 401
        )
        for lane, client in enumerate(clients):
            address = addresses[lane]
            response = client.post(
                session, json=dict(address=address, password=users[address])
            )
            assert response.status_code == 200 and response.json() == {
                "address": address
            }
            assert all(
                flag in response.headers["set-cookie"]
                for flag in (
                    "Secure",
                    "HttpOnly",
                    "SameSite=lax",
                )
            )
            assert client.get(signature).json() == {"html": ""}
            assert (
                client.put(signature, json=dict(html=labels[lane])).status_code == 200
            )
            assert (
                client.get(
                    signature, headers={"x-imail-account-id": "other"}
                ).status_code
                == 403
            )
            assert (
                client.put(
                    signature,
                    headers={"origin": "https://foreign.invalid"},
                    json=dict(html="changed"),
                ).status_code
                == 403
            )

        def read(lane):
            start = perf_counter()
            result = clients[lane].get(signature)
            duration = elapsed(start)
            assert result.status_code == 200 and result.json() == {"html": labels[lane]}
            assert "no-store" in result.headers["cache-control"]
            return duration

        serial, parallel = sample(read)
        old = clients[0].cookies["__Host-imail"]
        assert clients[0].delete(session).status_code == 204
        assert (
            clients[0]
            .get(signature, headers={"cookie": "__Host-imail=" + old})
            .status_code
            == 401
        )
        read(1)
        process.terminate()
        process.wait(timeout=5)
        unavailable = clients[1].get(signature)
        assert unavailable.status_code == 503 and labels[1] not in unavailable.text
        print(
            json.dumps(
                dict(
                    product="imail",
                    resource="webmail/signature",
                    serial=summarize(serial),
                    parallel=summarize(parallel),
                )
            )
        )


if __name__ == "__main__":
    run()
