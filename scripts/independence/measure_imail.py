"""Authenticated iMail settings and inbox reads with ephemeral Redis and simulated IMAP."""

from contextlib import ExitStack, contextmanager
from email.message import EmailMessage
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
from .fixture_runtime import elapsed, sample, summarize
from .reviewed_workload import (READS_PER_BATCH, ROUNDS, LATENCY_LIMIT_MS,
                                PROCESS_RSS_LIMIT_MIB, measure_batches, metrics,
                                process_peak_rss_mib)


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


class ArchiveFixture:
    """Identical UIDs in each account and in the existing INBOX fixture."""

    size = 257

    def __init__(self, lane):
        self.calls = []
        self.messages = {}
        for uid in range(1, self.size + 1):
            message = EmailMessage()
            message["Subject"] = f"Archive {lane} item {uid}"
            message["From"] = "archive@example.invalid"
            message.set_content(f"Private item {lane}/{uid}")
            if uid == 220:
                message.add_attachment(
                    bytes([lane]) * 65536,
                    maintype="application",
                    subtype="octet-stream",
                    filename="fixture.bin",
                )
            self.messages[str(uid)] = message.as_bytes()

    def fetch(self, command, ids, fields):
        if command == "search":
            return "OK", [" ".join(self.messages).encode()]
        assert command == "fetch"
        self.calls.append(ids)

        def item(uid):
            return f"{uid} (UID {uid} FLAGS ())".encode(), self.messages[uid]

        if fields == "(BODY.PEEK[] FLAGS)":
            return "OK", [item(ids)]
        assert fields == "(UID FLAGS BODY.PEEK[]<0.65536>)"
        # Reverse delivery, truncate the large fixture and omit one response.
        batch = []
        for uid in reversed(ids.split(",")):
            if uid != "48":
                meta, raw = item(uid)
                batch.append((meta, raw[:65536]))
        return "OK", batch


def archive_page(clients, addresses, archives, lane, offset=0, limit=50):
    address = addresses[lane]
    archive = archives[address]
    archive.calls.clear()
    start = perf_counter()
    response = clients[lane].get(
        "/api/v1/webmail/messages",
        params={"folder": "Archive", "offset": offset, "limit": limit},
    )
    duration = elapsed(start)
    assert (
        response.status_code == 200
        and "no-store" in response.headers["cache-control"]
    )
    result = response.json()
    assert result["folder"] == "Archive" and result["address"] == address
    assert result["skipped"] == 0 and result["total"] == archive.size
    expected = list(range(archive.size, 0, -1))[offset : offset + limit]
    assert [int(row["uid"]) for row in result["items"]] == expected
    for row, uid in zip(result["items"], expected, strict=True):
        assert row["subject"] == f"Archive {lane} item {uid}" and not row["seen"]
    calls = [",".join(map(str, expected))] if expected else []
    calls.extend(str(uid) for uid in expected if uid in (220, 48))
    assert archive.calls == calls
    return duration

def measure_pages(clients, addresses, archives):
    def page(lane, offset=0, limit=50):
        return archive_page(clients, addresses, archives, lane, offset, limit)

    for lane in range(len(clients)):
        for offset in (0, 100, 200, 300):
            page(lane, offset, 100)
    serial, parallel = sample(page)
    return dict(
        product="imail",
        resource="archive-page",
        messages_per_mailbox=ArchiveFixture.size,
        accounts=len(archives),
        page_size=50,
        serial=summarize(serial),
        parallel=summarize(parallel),
    )


def mixed_cookie_workload(clients, addresses, archives, labels, signature,
                          read, render, download):
    """Use real product routes in two orders, keeping reader mailboxes fixed."""
    assert len(clients) == len(addresses) == len(archives) == len(labels) == 4
    # Declare the same bounded-workload limits before either run. These are
    # fixture limits, not provider SLA or production capacity acceptance.
    for reverse in (False, True):
        order = "reverse" if reverse else "forward"
        previous = tuple(labels)

        def write(lane, index):
            value = f"Synthetic reviewed signature {lane}/{order}/{index}"
            assert clients[lane].get(signature).json() == {"html": labels[lane]}
            start = perf_counter()
            changed = clients[lane].put(signature, json={"html": value})
            assert changed.status_code == 200
            checked = clients[lane].get(signature)
            duration = elapsed(start)
            assert checked.status_code == 200 and checked.json() == {"html": value}
            assert "no-store" in checked.headers["cache-control"]
            labels[lane] = value
            return duration

        def read_batch(lane, index):
            account = lane + 2
            for i in range(2):
                # Independent same-UID attachment and body reads, plus two
                # bounded pages and signature reads during the write rounds.
                yield read(account)
                yield render(account)
                yield download(account)
                offset = (index * 29 + lane * 17 + i * 53) % ArchiveFixture.size
                yield archive_page(clients, addresses, archives, account, offset, 50)

        writes, reads = measure_batches(write, read_batch, reverse=reverse)
        final_index = 0 if reverse else ROUNDS - 1
        assert labels[:2] == [f"Synthetic reviewed signature {lane}/{order}/{final_index}"
                             for lane in range(2)]
        assert tuple(labels[2:]) == previous[2:]
        for lane, client in enumerate(clients):
            assert client.get(signature).json() == {"html": labels[lane]}
        write_result = metrics(writes, 2 * ROUNDS)
        read_result = metrics(reads, 2 * ROUNDS * READS_PER_BATCH)
        memory = process_peak_rss_mib()
        result = dict(product="imail", resource="native-cookie-mixed",
                      order=order, accounts=4, messages_per_mailbox=ArchiveFixture.size,
                      files_per_mailbox=16, bytes_per_file=65536,
                      writers=2, readers=2, rounds=ROUNDS, checked_writes=2 * ROUNDS,
                      checked_reads=2 * ROUNDS * READS_PER_BATCH,
                      checked_signature_write_and_readback=write_result,
                      concurrent_private_reads=read_result, unexpected_errors=0,
                      latency_limit_ms=LATENCY_LIMIT_MS,
                      python_process_peak_rss_mib=round(memory, 2),
                      python_process_rss_limit_mib=PROCESS_RSS_LIMIT_MIB)
        print(json.dumps(result), flush=True)
        assert write_result["over_two_seconds"] == read_result["over_two_seconds"] == 0
        assert memory <= PROCESS_RSS_LIMIT_MIB


def run(*, pages=False, mixed=False, client_factory=None):
    if not __debug__:
        raise RuntimeError("Assertions required")
    if mixed and not pages:
        raise ValueError("The mixed workload requires the complete archive fixture")
    users = {f"sample{n}@example.com": secrets.token_urlsafe(24) for n in range(4)}
    addresses = list(users)
    labels = [f"Synthetic signature {n}" for n in range(4)]

    # The same folder and UID exist in each mailbox. Only the signed-in
    # address selects the private MIME fixture. No network transport is used.
    inbox = {}
    files = {}
    expected = {}
    offline = set()
    for lane, address in enumerate(addresses):
        message = EmailMessage()
        message["Subject"] = f"Receipt {lane}"
        message["From"] = "sender@example.invalid"
        message["To"] = address
        message.set_content(f"Mailbox {lane}")
        message.add_alternative(
            f'<b style="color:#123">Mailbox {lane}</b>'
            '<img src="https://remote.invalid/pixel">'
            "<script>hidden()</script>",
            subtype="html",
        )
        inbox[address] = message.as_bytes()
        for uid in range(2, 18):
            document = EmailMessage()
            document["From"] = "sender@example.invalid"
            document["To"] = address
            document["Subject"] = "Synthetic attachment"
            document.set_content("Offline file sample")
            payload = secrets.token_bytes(64 * 1024)
            expected[lane, uid] = payload
            document.add_attachment(
                payload,
                maintype="application",
                subtype="octet-stream",
                filename="../report.bin",
            )
            files[address, str(uid)] = document.as_bytes()

    archives = {a: ArchiveFixture(i) for i, a in enumerate(addresses)} if pages else {}

    def simulate(address, password, *_):
        if users.get(address) != password:
            raise imaplib.IMAP4.error("Invalid synthetic credentials")
        if address in offline:
            raise imaplib.IMAP4.error("Simulated outage")

        def fetch(command, uid, fields):
            if uid != "1":
                assert (command, fields) == ("fetch", "(BODY.PEEK[] FLAGS)")
                return "OK", [
                    (f"{uid} (UID {uid} FLAGS ())".encode(), files[address, uid])
                ]
            assert (command, uid, fields) == ("fetch", "1", "(RFC822 FLAGS)")
            return "OK", [(b"1 (UID 1 FLAGS ())", inbox[address])]

        client = MagicMock(spec=imaplib.IMAP4)

        def select(folder, readonly=False):
            if folder == "Archive":
                assert pages and readonly
                client.uid.side_effect = archives[address].fetch
                return "OK", [str(ArchiveFixture.size).encode()]
            assert folder == "INBOX"
            client.uid.side_effect = fetch
            return "OK", [b"17"]

        client.select.side_effect = select
        client.uid.side_effect = fetch
        return client

    if client_factory is None:
        def client_factory(app):
            return TestClient(app, base_url="https://testserver")

    with isolated_redis() as (db, process, url), ExitStack() as stack:
        config = Config(
            "imap.invalid", "smtp.invalid", url, Fernet.generate_key().decode()
        )
        clients = [
            stack.enter_context(
                client_factory(build(config, store=db, connect=simulate))
            )
            for _ in users
        ]
        session = "/api/v1/webmail/session"
        reader = "/api/v1/webmail/messages/1?rich_mobile=true"
        assert clients[0].get(reader).status_code == 401
        attachment = "/api/v1/webmail/messages/{}/attachments/0"
        path = attachment.format(2)
        assert clients[0].get(path).status_code == 401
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

        def render(lane):
            start = perf_counter()
            result = clients[lane].get(reader)
            duration = elapsed(start)
            assert (
                result.status_code == 200
                and "no-store" in result.headers["cache-control"]
            )
            body = result.json()
            assert body["subject"] == f"Receipt {lane}"
            assert body["body_text"].strip() == f"Mailbox {lane}"
            assert (
                f"Mailbox {lane}" in body["body_html"]
                and "color:#123" in body["body_html"]
            )
            assert (
                "remote.invalid" not in body["body_html"]
                and "hidden()" not in body["body_html"]
            )
            assert all(f"Mailbox {i}" not in result.text for i in range(4) if i != lane)
            return duration

        assert (
            clients[0].get(reader, headers={"x-imail-account-id": "other"}).status_code
            == 403
        )
        reads, concurrent = sample(render)
        positions = [0] * len(clients)

        def download(lane):
            uid = 2 + positions[lane] % 16
            positions[lane] += 1
            start = perf_counter()
            response = clients[lane].get(attachment.format(uid))
            duration = elapsed(start)
            assert response.status_code == 200
            assert response.content == expected[lane, uid]
            assert response.headers["content-type"] == "application/octet-stream"
            assert response.headers["x-content-type-options"] == "nosniff"
            assert "sandbox" in response.headers["content-security-policy"]
            assert "no-store" in response.headers["cache-control"]
            disposition = response.headers["content-disposition"]
            assert disposition.startswith("attachment;") and "report.bin" in disposition
            assert "/" not in disposition and "%2f" not in disposition.lower()
            return duration

        assert (
            clients[0].get(path, headers={"x-imail-account-id": "other"}).status_code
            == 403
        )
        # Cover every same-UID collision before the standard timed sample.
        for lane in range(len(clients)):
            for _ in range(16):
                download(lane)
        downloads, simultaneous = sample(download)
        if pages:
            page_result = measure_pages(clients, addresses, archives)
        if mixed:
            mixed_cookie_workload(clients, addresses, archives, labels, signature,
                                  read, render, download)
        offline.add(addresses[0])
        if pages:
            assert (
                clients[0].get("/api/v1/webmail/messages?folder=Archive").status_code
                == 503
            )
        assert clients[0].get(path).status_code == 503
        download(1)
        unavailable = clients[0].get(reader)
        assert unavailable.status_code == 503 and "Mailbox 0" not in unavailable.text
        render(1)
        offline.clear()
        download(0)
        render(0)
        old = clients[0].cookies["__Host-imail"]
        assert clients[0].delete(session).status_code == 204
        assert (
            clients[0]
            .get(signature, headers={"cookie": "__Host-imail=" + old})
            .status_code
            == 401
        )
        assert (
            clients[0]
            .get(reader, headers={"cookie": "__Host-imail=" + old})
            .status_code
            == 401
        )
        assert (
            clients[0].get(path, headers={"cookie": "__Host-imail=" + old}).status_code
            == 401
        )
        if pages:
            assert (
                clients[0]
                .get(
                    "/api/v1/webmail/messages?folder=Archive",
                    headers={"cookie": "__Host-imail=" + old},
                )
                .status_code
                == 401
            )
        download(1)
        read(1)
        render(1)
        process.terminate()
        process.wait(timeout=5)
        assert clients[1].get(path).status_code == 503
        unavailable = clients[1].get(signature)
        assert unavailable.status_code == 503 and labels[1] not in unavailable.text
        unavailable = clients[1].get(reader)
        assert unavailable.status_code == 503 and "Mailbox 1" not in unavailable.text
        if pages:
            assert (
                clients[1].get("/api/v1/webmail/messages?folder=Archive").status_code
                == 503
            )
            print(json.dumps(page_result))
        print(
            json.dumps(
                dict(
                    product="imail",
                    resource="attachments",
                    files=len(files),
                    bytes_per_file=65536,
                    serial=summarize(downloads),
                    parallel=summarize(simultaneous),
                )
            )
        )
        print(
            json.dumps(
                dict(
                    product="imail",
                    resource="webmail/messages/1",
                    serial=summarize(reads),
                    parallel=summarize(concurrent),
                )
            )
        )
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
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pages",
        action="store_true",
        help="Also read four 257-message synthetic archives",
    )
    parser.add_argument(
        "--mixed", action="store_true",
        help="Also measure two signature writers and two mailbox readers in both orders",
    )
    args = parser.parse_args()
    run(pages=args.pages, mixed=args.mixed)
