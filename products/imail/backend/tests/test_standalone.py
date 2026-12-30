import base64
import imaplib
import os
import shlex
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from ithute_imail.main import standalone
from ithute_imail.standalone.runtime import Config, build

API = "/api/v1/webmail/"
LOGIN = {"address": "author@example.com", "password": "disposable"}


def maildir(home):
    return imaplib.IMAP4_stream(
        shlex.join(
            [
                "env",
                "USER=mailtest",
                "HOME=" + home,
                os.environ["DOVECOT_IMAP_BIN"],
                "-O",
                "-o",
                "mail_location=maildir:" + home + "/Maildir",
            ]
        )
    )


class Standalone(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(
            "imap.example.com",
            "smtp.example.com",
            os.getenv("IMAIL_TEST_REDIS_URL", "redis://localhost"),
            base64.urlsafe_b64encode(os.urandom(32)).decode(),
        )
        self.store = MagicMock()
        self.store.ttl.return_value = -2
        self.store.get.return_value = None
        self.connect = MagicMock()
        self.client = TestClient(
            build(self.cfg, store=self.store, connect=self.connect),
            base_url="https://testserver",
        )

    def test_configuration_required(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(RuntimeError, "IMAIL_IMAP_HOST"),
        ):
            standalone()

    def test_scope(self):
        self.assertEqual(self.client.get(API + "messages").status_code, 401)
        for key in ("x-imail-account-id", "x-imail-account-request"):
            self.assertEqual(
                self.client.get(API + "messages", headers={key: "1"}).status_code, 403
            )
        self.assertEqual(
            self.client.post(
                API + "session",
                json=LOGIN,
                headers={"origin": "https://other.example.com"},
            ).status_code,
            403,
        )
        self.connect.assert_not_called()

    def test_cookie(self):
        response = self.client.post(API + "session", json=LOGIN)
        self.assertEqual(response.status_code, 200, response.text)
        for flag in ("Secure", "HttpOnly", "SameSite=lax"):
            self.assertIn(flag, response.headers["set-cookie"])
        key, ttl, raw = self.store.setex.call_args.args
        self.assertNotIn(LOGIN["password"], raw)
        self.assertNotIn(response.cookies["__Host-imail"], key)
        self.assertEqual(ttl, 86400)
        self.store.get.return_value = raw
        self.assertEqual(
            self.client.get(API + "session").json()["address"], LOGIN["address"]
        )
        self.assertEqual(self.client.delete(API + "session").status_code, 204)
        self.store.delete.assert_called_with(key)

    def test_invalid_password(self):
        self.connect.side_effect = imaplib.IMAP4.error("private failure")
        self.store.incr.return_value = 1
        result = self.client.post(API + "session", json=LOGIN)
        self.assertEqual(result.status_code, 401)
        self.assertNotIn("private failure", result.text)
        self.assertFalse(result.cookies)

    @unittest.skipUnless(
        os.getenv("IMAIL_TEST_REDIS_URL") and os.getenv("DOVECOT_IMAP_BIN"),
        "requires disposable Redis and Dovecot",
    )
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as home, patch("smtplib.SMTP") as smtp:

            def connect(address, password, *args):
                self.assertEqual((address, password), tuple(LOGIN.values()))
                return maildir(home)

            imap = connect(*LOGIN.values())
            imap.append(
                "INBOX",
                None,
                None,
                b"From: friend@example.com\r\nSubject: Welcome\r\n\r\nHello there",
            )
            imap.logout()
            with TestClient(
                build(self.cfg, connect=connect), base_url="https://testserver"
            ) as client:

                def call(method, path, **kw):
                    result = client.request(method, API + path, **kw)
                    self.assertTrue(result.is_success, (path, result.text))
                    return result

                call("POST", "external/auto-session", json=LOGIN)
                token = call("POST", "session", json=LOGIN).cookies["__Host-imail"]
                self.assertEqual(
                    client.get(
                        API + "messages", headers={"x-imail-account-id": "invalid"}
                    ).status_code,
                    403,
                )
                call("GET", "folders")
                call("GET", "folder-counts")
                self.assertIn("Welcome", call("GET", "messages?live=true").text)
                self.assertIn(
                    "Hello there", call("GET", "messages/1?rich_mobile=true").text
                )
                call(
                    "POST",
                    "follow-ups",
                    json={
                        "recipient": "friend@example.com",
                        "subject": "Reply",
                        "remind_at": (
                            datetime.now(UTC) + timedelta(days=1)
                        ).isoformat(),
                    },
                )
                self.assertIn("Reply", call("GET", "follow-ups").text)
                self.assertEqual(
                    client.get(
                        API + "follow-ups", headers={"x-imail-account-id": "other"}
                    ).status_code,
                    403,
                )
                call("PUT", "signature", json={"html": "Kind regards"})
                self.assertIn("Kind regards", call("GET", "signature").text)
                draft = call(
                    "POST", "drafts", json={"body_text": "Thanks", "subject": "Reply"}
                ).json()
                restored = call(
                    "POST",
                    "drafts/restore",
                    json={"uid": draft["uid"], "message_id": draft["message_id"]},
                )
                self.assertEqual(restored.json()["body_text"].strip(), "Thanks")
                sent = call(
                    "POST",
                    "send-rich",
                    json={
                        "draft_version": {
                            key: draft[key] for key in ("uid", "uidvalidity")
                        },
                        "to": ["friend@example.com"],
                        "subject": "Reply",
                        "body_text": "Thanks",
                    },
                )
                self.assertTrue(sent.json()["draft_retired"])
                smtp.return_value.__enter__.return_value.send_message.assert_called_once()
                self.assertIn("Reply", call("GET", "messages?folder=Sent").text)
                call("DELETE", "session")
                client.cookies.set("__Host-imail", token)
                self.assertEqual(client.get(API + "messages").status_code, 401)

    @unittest.skipUnless(
        os.getenv("IMAIL_TEST_REDIS_URL") and os.getenv("DOVECOT_IMAP_BIN"),
        "requires disposable Redis and Dovecot",
    )
    def test_parallel_mailbox_pages_and_attachment_ownership(self):
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import ExitStack
        from email import policy
        from email.message import EmailMessage
        from secrets import token_urlsafe

        with ExitStack() as stack:
            homes = {}
            secrets = {}
            payloads = {}
            page_fetches = {}
            for lane in range(2):
                address = f"page{lane}@example.com"
                homes[address] = stack.enter_context(tempfile.TemporaryDirectory())
                page_fetches[address] = []
                secrets[address] = token_urlsafe(24)
                payloads[address] = bytes([65 + lane]) * 65536
                with maildir(homes[address]) as box:
                    for index in range(1, 258):
                        msg = EmailMessage(policy=policy.SMTP)
                        msg["From"] = "sample@example.invalid"
                        msg["To"] = address
                        msg["Subject"] = f"Private {lane} item {index}"
                        msg.set_content(f"Body for mailbox {lane}")
                        if index == 220:
                            msg.add_attachment(
                                payloads[address],
                                maintype="application",
                                subtype="octet-stream",
                                filename="sample.bin",
                            )
                        self.assertEqual(
                            box.append("INBOX", None, None, msg.as_bytes())[0], "OK"
                        )

            def connect(address, password, *args):
                if address not in secrets or password != secrets[address]:
                    raise imaplib.IMAP4.error("Invalid test session")
                box = maildir(homes[address])
                original = box.uid

                def record(command, *args):
                    if command.lower() == "fetch":
                        page_fetches[address].append(args[0])
                    return original(command, *args)

                box.uid = record
                return box

            app = build(self.cfg, connect=connect)
            users = list(homes)
            clients = [
                stack.enter_context(TestClient(app, base_url="https://testserver"))
                for _ in users
            ]

            def walk(lane):
                address = users[lane]
                c = clients[lane]
                self.assertEqual(
                    c.post(
                        API + "session",
                        json=dict(address=address, password=secrets[address]),
                    ).status_code,
                    200,
                )
                seen = []
                for offset in (0, 100, 200, 300):
                    result = c.get(
                        API + "messages", params={"limit": 100, "offset": offset}
                    )
                    self.assertEqual(result.status_code, 200)
                    self.assertIn("no-store", result.headers["cache-control"])
                    page = result.json()
                    self.assertEqual(page["address"], address)
                    self.assertEqual((page["total"], page["skipped"]), (257, 0))
                    for row in page["items"]:
                        self.assertEqual(
                            row["subject"], f"Private {lane} item {row['uid']}"
                        )
                        self.assertFalse(row["seen"])
                        seen.append(int(row["uid"]))
                self.assertEqual(seen, list(range(257, 0, -1)))
                # Three complete pages of UIDs plus one full read for the
                # message whose base64 attachment exceeds the partial limit.
                calls = page_fetches[address]
                self.assertEqual(
                    [len(ids.split(",")) for ids in calls], [100, 1, 100, 57]
                )
                self.assertEqual(calls[1], "220")
                resource = API + "messages/220/attachments/0"
                self.assertEqual(
                    c.get(
                        resource, headers={"x-imail-account-id": "other"}
                    ).status_code,
                    403,
                )
                result = c.get(resource)
                self.assertEqual(result.status_code, 200)
                self.assertTrue(
                    result.content == payloads[address], "Attachment ownership changed"
                )
                self.assertEqual(c.delete(API + "session").status_code, 204)
                self.assertEqual(c.get(resource).status_code, 401)
                with maildir(homes[address]) as box:
                    self.assertEqual(box.select("INBOX", readonly=True)[0], "OK")
                    self.assertEqual(box.uid("search", None, "SEEN"), ("OK", [b""]))

            with ThreadPoolExecutor(max_workers=2) as workers:
                list(workers.map(walk, range(2)))

    @unittest.skipUnless(os.getenv("DOVECOT_IMAP_BIN"), "requires disposable Dovecot")
    def test_offline_maildir_recovery(self):
        from email import policy
        from email.message import EmailMessage
        from email.parser import BytesParser
        from pathlib import Path
        from ithute_imail.standalone.runtime import MailboxArchive
        from ithute_imail.inbox.hosted import _select, _fetch_raw
        from ithute_imail.notifications.events import mailbox_counts

        payload = bytes(range(256))
        message = EmailMessage(policy=policy.SMTP)
        message["Subject"] = "Offline recovery · synthetic"
        message.set_content("Recovered text")
        message.add_attachment(
            payload,
            maintype="application",
            subtype="octet-stream",
            filename="fixture.bin",
        )

        def check(home):
            counts = mailbox_counts(lambda *_: maildir(home), *LOGIN.values())
            inbox = next(row for row in counts if row["name"] == "INBOX")
            self.assertEqual((inbox["messages"], inbox["unseen"]), (1, 1))
            with maildir(home) as client:
                _select(client, "INBOX", readonly=True)
                validity = client.response("UIDVALIDITY")[1][0]
                self.assertTrue(validity)
                status, items = client.uid("search", None, "ALL")
                self.assertEqual(status, "OK")
                (uid,) = items[0].split()
                raw, flags = _fetch_raw(client, uid.decode("ascii"))
                self.assertNotIn(b"\\Seen", flags)
                parsed = BytesParser(policy=policy.default).parsebytes(raw)
                self.assertEqual(parsed["Subject"], message["Subject"])
                self.assertEqual(
                    parsed.get_body().get_content().strip(), "Recovered text"
                )
                (attachment,) = parsed.iter_attachments()
                self.assertEqual(attachment.get_filename(), "fixture.bin")
                self.assertEqual(attachment.get_payload(decode=True), payload)
                return validity, uid, raw

        with tempfile.TemporaryDirectory() as source, tempfile.TemporaryDirectory() as target:
            with maildir(source) as client:
                self.assertEqual(
                    client.append("INBOX", None, None, message.as_bytes())[0], "OK"
                )
            before = check(source)
            # All fixture connections have closed before capturing files and UID metadata.
            key = base64.urlsafe_b64encode(os.urandom(32))
            archive = {}
            root = Path(source) / "Maildir"
            for path in root.rglob("*"):
                self.assertFalse(path.is_symlink())
                relative = path.relative_to(root)
                if path.is_file():
                    archive[relative] = MailboxArchive(key).seal(
                        relative.as_posix(), path.read_bytes()
                    )
                elif path.is_dir():
                    (Path(target) / "Maildir" / relative).mkdir(
                        parents=True, exist_ok=True
                    )
            self.assertTrue(archive)
            first = next(iter(archive))
            with self.assertRaises(ValueError):
                MailboxArchive(base64.urlsafe_b64encode(os.urandom(32))).open(
                    first.as_posix(), archive[first]
                )
            with self.assertRaises(ValueError):
                MailboxArchive(key).open("other/" + first.as_posix(), archive[first])
            for relative, content in archive.items():
                with (Path(target) / "Maildir" / relative).open("xb") as output:
                    output.write(MailboxArchive(key).open(relative.as_posix(), content))
            self.assertEqual(check(target), before)

            # Rehearse the owner-bound copy independently of the legacy entry format.
            from hashlib import sha256
            from uuid import uuid4
            from ithute_imail.standalone.maildir_recovery import (
                FileV1,
                MaildirV1,
                OwnerV1,
                rehearse,
            )

            owner = OwnerV1(uuid4(), uuid4(), uuid4(), uuid4())
            files = tuple(
                FileV1(
                    name.as_posix(),
                    (root / name).stat().st_size,
                    (root / name).stat().st_mtime_ns,
                    sha256((root / name).read_bytes()).digest(),
                )
                for name in archive
            )
            review = MaildirV1(owner, uuid4(), ("",), files)
            codec = MailboxArchive(key)
            encrypted = tuple(
                (
                    item.name,
                    codec.seal(review.identity(item), (root / item.name).read_bytes()),
                )
                for item in files
            )
            with rehearse(review) as trial:
                self.assertEqual(
                    trial.stage(owner, codec, encrypted, apply=True)["inserted"],
                    len(files),
                )
                self.assertEqual(
                    trial.stage(owner, codec, encrypted, apply=True)["matched"],
                    len(files),
                )
                self.assertEqual(check(trial.home), before)
