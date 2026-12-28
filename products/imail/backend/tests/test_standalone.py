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
