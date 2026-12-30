"""Database-backed sign-in with disposable PostgreSQL, Redis and fake transports."""

import imaplib
import os
import unittest
from datetime import UTC, datetime
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
from ithute_imail import HostedConfig, ServiceConfig
from ithute_imail.persistence.database import engine_for
from ithute_imail.persistence.models import ConnectedMailAccount, Mailbox, MailboxStatus
from sqlalchemy import inspect, select

URL = os.getenv("IMAIL_TEST_IDENTITY_URL")
REDIS = os.getenv("IMAIL_TEST_REDIS_URL")
ROOT = "https://mail.example.org"
API = "/api/v1/webmail/"
HEAD = {"x-imail-account-request": "1"}
PASSWORD = "only-a-fixture"


@unittest.skipUnless(URL and REDIS, "requires disposable identity stores")
class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cryptography.fernet import Fernet
        from ithute_imail.identity import build
        from ithute_imail.persistence.migrations import migrate

        cls.engine = engine_for(URL)
        cls.addClassCleanup(cls.engine.dispose)
        if (
            cls.engine.url.host != "127.0.0.1"
            or cls.engine.url.database != "identity_tmp"
            or urlsplit(REDIS).hostname != "127.0.0.1"
            or inspect(cls.engine).get_table_names()
        ):
            raise RuntimeError("Use disposable loopback stores")
        migrate(URL)
        cfg = HostedConfig(
            "imap.example.org",
            "smtp.example.org",
            REDIS,
            Fernet.generate_key(),
            webmail_login_max_attempts=2,
        )

        def connect(address, password, *args):
            if password != PASSWORD:
                raise imaplib.IMAP4.error("denied")
            return Mock()

        cls.app = build(
            ServiceConfig(cfg, URL),
            origin=ROOT,
            credential_key=Fernet.generate_key(),
            business_key=Fernet.generate_key(),
            totals_url="http://127.0.0.1:18023",
            relay=Mock(),
            connect=connect,
        )

    def setUp(self):
        self.first, self.second = [uuid4().hex + "@example.org" for _ in range(2)]
        with self.engine.begin() as c:
            for name in (self.first, self.second):
                c.execute(
                    Mailbox.__table__.insert().values(
                        tenant_id=uuid4(),
                        domain_id=uuid4(),
                        local_part=name.split("@")[0],
                        address=name,
                        password_hash="opaque",
                        created_by_user_id=uuid4(),
                    )
                )
        self.client = self.enterContext(
            TestClient(self.app, base_url=ROOT, follow_redirects=False)
        )

    def login(self, address=None):
        r = self.client.post(
            API + "session",
            json={"address": address or self.first, "password": PASSWORD},
        )
        self.assertEqual(r.status_code, 200, r.text)

    def test_lockout_and_origin(self):
        data = {"address": self.first, "password": "wrong"}
        self.assertEqual(
            self.client.post(
                API + "session", json=data, headers={"origin": "https://other.invalid"}
            ).status_code,
            403,
        )
        for status in (401, 429, 429):
            self.assertEqual(
                self.client.post(API + "session", json=data).status_code, status
            )

    def test_switch_and_revoke(self):
        self.login()
        r = self.client.post(
            API + "accounts",
            headers=HEAD,
            json={"address": self.second, "password": PASSWORD},
        )
        self.assertEqual(r.status_code, 201, r.text)
        account = r.json()["id"]
        headers = {**HEAD, "x-imail-account-id": account}
        self.assertEqual(
            self.client.get(API + "session", headers=headers).json()["address"],
            self.second,
        )
        self.assertEqual(self.client.get(API + "session").json()["address"], self.first)
        self.assertEqual(
            self.client.get(API + "external/session", headers=headers).status_code, 403
        )
        self.assertEqual(
            self.client.delete(API + "accounts/" + account, headers=HEAD).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(API + "session", headers=headers).status_code, 401
        )
        self.assertEqual(self.client.delete(API + "session").status_code, 204)
        self.assertEqual(self.client.get(API + "session").status_code, 401)

    def test_suspension_and_password_change(self):
        for address, change in (
            (self.first, {"status": MailboxStatus.suspended}),
            (self.second, {"password_changed_at": datetime.now(UTC)}),
        ):
            self.login(address)
            with self.engine.begin() as c:
                c.execute(
                    Mailbox.__table__.update()
                    .where(Mailbox.address == address)
                    .values(**change)
                )
            self.assertEqual(self.client.get(API + "session").status_code, 401)

    def test_hosted_never_probes_external(self):
        with patch(
            "ithute_imail.auth.discovery.ExternalSetup.connect_external_account"
        ) as probe:
            r = self.client.post(
                API + "external/auto-session",
                json={"address": self.first, "password": PASSWORD},
            )
            self.assertEqual(r.status_code, 204, r.text)
            probe.assert_not_called()

    def test_external_save_and_isolation(self):
        self.login()
        payload = {
            "address": "external@gmail.com",
            "password": PASSWORD,
            "manual": True,
            "username": "custom",
            "imap_host": "imap.gmail.com",
            "smtp_host": "smtp.gmail.com",
        }
        with (
            patch(
                "ithute_imail.auth.discovery.ExternalSetup._probe_imap",
                return_value="ok",
            ),
            patch(
                "ithute_imail.auth.discovery.ExternalSetup._probe_smtp",
                return_value="ok",
            ),
            patch("ithute_imail.auth.external.ExternalSessions._assert_public_host"),
        ):
            r = self.client.post(API + "external/session", json=payload)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertNotIn(PASSWORD, r.text)
            r = self.client.post(
                API + "connected-accounts/from-external-session", json={}
            )
            self.assertEqual(r.status_code, 201, r.text)
            self.assertNotIn(PASSWORD, r.text)
            key = r.json()["id"]
        with self.engine.connect() as c:
            value = c.scalar(
                select(ConnectedMailAccount.credential_encrypted).where(
                    ConnectedMailAccount.id == key
                )
            )
            self.assertTrue(value and PASSWORD not in value)
        with (
            patch("ithute_imail.auth.external.ExternalSessions._assert_public_host"),
            patch("imaplib.IMAP4_SSL") as imap,
            patch("smtplib.SMTP"),
            patch("smtplib.SMTP_SSL"),
        ):
            r = self.client.post(API + "connected-accounts/" + key + "/verify")
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(imap.return_value.login.call_args.args[0], "custom")
        self.login(self.second)
        self.assertEqual(self.client.get(API + "external/session").status_code, 401)
        self.assertEqual(
            self.client.get(API + "connected-accounts").json()["items"], []
        )
        self.assertEqual(
            self.client.get(API + "connected-accounts/" + key + "/folders").status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(API + "connected-accounts/" + key).status_code, 404
        )

    def test_oauth_single_use(self):
        self.login()
        base = API + "connected-accounts/oauth/google/"
        with patch.dict(
            os.environ,
            IMAIL_GOOGLE_CLIENT_ID="id",
            IMAIL_GOOGLE_CLIENT_SECRET="secret",
            IMAIL_GOOGLE_REDIRECT_URI=ROOT + base + "callback",
        ):
            r = self.client.get(base + "start")
            self.assertEqual(r.status_code, 200, r.text)
            data = r.json()
            self.assertIn("nonce", parse_qs(urlsplit(data["authorization_url"]).query))
            with patch(
                "ithute_imail.identity.oauth.exchange_code",
                return_value={
                    "provider": "google",
                    "address": "oauth@gmail.com",
                    "display_name": "Test",
                    "access_token": "fixture-access",
                    "refresh_token": "fixture-refresh",
                    "expires_at": datetime.now(UTC),
                    "scope": ["mail"],
                    "imap_host": "imap.gmail.com",
                    "imap_port": 993,
                    "imap_security": "ssl",
                    "smtp_host": "smtp.gmail.com",
                    "smtp_port": 587,
                    "smtp_security": "starttls",
                },
            ) as exchange:
                for expected in ("connected=", "oauth_error="):
                    r = self.client.get(
                        base + "callback",
                        params={"code": "fake", "state": data["state"]},
                    )
                    self.assertEqual(r.status_code, 303, r.text)
                    self.assertIn(expected, r.headers["location"])
                exchange.assert_called_once()

    def test_registry_replay(self):
        self.login()
        account = self.client.post(
            API + "accounts",
            headers=HEAD,
            json={"address": self.second, "password": PASSWORD},
        ).json()["id"]
        registry = self.client.cookies["imail_account_registry"]
        self.login(self.second)
        self.client.cookies.set(
            "imail_account_registry", registry, path="/api/v1/webmail"
        )
        r = self.client.get(
            API + "session", headers={**HEAD, "x-imail-account-id": account}
        )
        self.assertEqual(r.status_code, 401)

    def test_signed_identity(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from ithute_imail.identity import oauth

        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = int(datetime.now(UTC).timestamp())
        claims = {
            "sub": "user",
            "nonce": "one",
            "iss": "accounts.google.com",
            "email_verified": True,
            "aud": "id",
            "iat": now,
            "exp": now + 300,
        }
        with (
            patch.dict(
                os.environ,
                IMAIL_GOOGLE_CLIENT_ID="id",
                IMAIL_GOOGLE_CLIENT_SECRET="secret",
                IMAIL_GOOGLE_REDIRECT_URI=ROOT + "/callback",
            ),
            patch.object(oauth, "keys") as keys,
        ):
            keys.return_value.get_signing_key_from_jwt.return_value.key = (
                private.public_key()
            )
            config = oauth.provider_config("google")

            def verify(**changes):
                token = jwt.encode({**claims, **changes}, private, algorithm="RS256")
                return oauth.verify_identity(config, token, "one")

            self.assertEqual(verify(), claims)
            for change in (
                {"nonce": "two"},
                {"aud": "other"},
                {"iss": "invalid"},
                {"email_verified": False},
            ):
                with self.assertRaises(oauth.MailOAuthError):
                    verify(**change)

    def test_microsoft_tenant_and_refresh(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from ithute_imail.identity import oauth

        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        tenant = str(uuid4())
        now = int(datetime.now(UTC).timestamp())
        with (
            patch.dict(
                os.environ,
                IMAIL_MICROSOFT_CLIENT_ID="id",
                IMAIL_MICROSOFT_CLIENT_SECRET="secret",
                IMAIL_MICROSOFT_REDIRECT_URI=ROOT + "/callback",
                IMAIL_MICROSOFT_TENANT=tenant,
            ),
            patch.object(oauth, "keys") as keys,
            patch.object(oauth.httpx, "post") as post,
        ):
            keys.return_value.get_signing_key_from_jwt.return_value.key = (
                private.public_key()
            )

            def token(tid):
                return jwt.encode(
                    {
                        "tid": tid,
                        "iss": f"https://login.microsoftonline.com/{tid}/v2.0",
                        "nonce": "one",
                        "aud": "id",
                        "iat": now,
                        "exp": now + 300,
                        "sub": "user",
                        "preferred_username": "user@example.org",
                    },
                    private,
                    algorithm="RS256",
                )

            post.return_value.status_code = 200
            post.return_value.json.return_value = {
                "id_token": token(str(uuid4())),
                "access_token": "fixture",
            }
            with self.assertRaises(oauth.MailOAuthError):
                oauth.exchange_code("microsoft", "code", "one")
            post.return_value.json.return_value["id_token"] = token(tenant)
            account = oauth.exchange_code("microsoft", "code", "one")
            self.assertEqual(account["address"], "user@example.org")
            post.return_value.json.return_value = {
                "access_token": "new",
                "refresh_token": "rotated",
            }
            renewed = oauth.refresh_access_token("microsoft", "old")
            self.assertEqual(renewed["refresh_token"], "rotated")
            self.assertEqual(post.call_args.kwargs["data"]["refresh_token"], "old")

    def queue(self):
        self.login()
        r = self.client.post(
            API + "scheduled",
            json={
                "to": ["recipient@example.org"],
                "delay_seconds": 30,
                "subject": "queued",
                "body_text": "fixture",
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def due(self, key, **overrides):
        from ithute_imail.persistence.models import ScheduledMail

        with self.engine.begin() as c:
            c.execute(
                ScheduledMail.__table__.update()
                .where(ScheduledMail.id == key)
                .values(scheduled_at=datetime.now(UTC), **overrides)
            )

    def test_concurrent_delivery(self):
        from concurrent.futures import ThreadPoolExecutor

        from ithute_imail.persistence.models import ScheduledMail

        key = self.queue()
        process = self.app.state.workers.delivery.process_due_scheduled_mail
        self.assertEqual(process(), 0)
        self.due(key)
        with patch("smtplib.SMTP") as smtp, ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(process, [1, 1])), 1)
            smtp.return_value.__enter__.return_value.send_message.assert_called_once()
            self.assertEqual(process(), 0)
        with self.engine.begin() as c:
            self.assertEqual(
                tuple(
                    c.execute(
                        select(
                            ScheduledMail.status, ScheduledMail.auth_secret_encrypted
                        ).where(ScheduledMail.id == key)
                    ).one()
                ),
                ("sent", None),
            )

    def test_revocation_and_job_isolation(self):
        key = self.queue()
        self.login(self.second)
        self.assertEqual(
            self.client.post(API + "scheduled/" + key + "/cancel").status_code, 404
        )
        self.due(key)
        with self.engine.begin() as c:
            c.execute(
                Mailbox.__table__.update()
                .where(Mailbox.address == self.first)
                .values(password_changed_at=datetime.now(UTC))
            )
        with patch("smtplib.SMTP") as smtp:
            self.assertEqual(
                self.app.state.workers.delivery.process_due_scheduled_mail(), 1
            )
            smtp.assert_not_called()
        self.login()
        self.assertEqual(
            self.client.get(API + "scheduled/" + key).json()["status"], "failed"
        )

    def test_skip_legacy_and_uncertain_jobs(self):
        self.due(self.queue(), auth_secret_encrypted="legacy")
        self.due(self.queue(), status="sending")
        key = self.queue()
        self.assertEqual(
            self.client.post(API + "scheduled/" + key + "/cancel").status_code, 200
        )
        self.due(key)
        with patch("smtplib.SMTP") as smtp:
            self.assertEqual(
                self.app.state.workers.delivery.process_due_scheduled_mail(), 0
            )
            smtp.assert_not_called()

    def test_push_rechecks_principal(self):
        self.login()
        push = self.app.state.workers.browser
        payload = {
            "action": "enable",
            "endpoint": "https://fcm.googleapis.com/fcm/send/" + uuid4().hex,
            "address": self.first,
        }
        with (
            patch.object(push, "probe", side_effect=[[1, 2, 1], [1, 3, 2]]) as probe,
            patch.object(push, "send", return_value=201) as send,
        ):
            r = self.client.post(
                API + "browser-push", headers={"x-imail-push": "1"}, json=payload
            )
            self.assertEqual(r.status_code, 200, r.text)
            name = push.record_key(self.client.cookies["__Secure-imail"])
            store = self.app.state.workers.sync.store
            store.zadd(push.queue_key, {name: 0})
            push.tick()
            send.assert_called_once()
            with self.engine.begin() as c:
                c.execute(
                    Mailbox.__table__.update()
                    .where(Mailbox.address == self.first)
                    .values(status=MailboxStatus.suspended)
                )
            store.zadd(push.queue_key, {name: 0})
            push.tick()
            self.assertFalse(store.exists(name))
            self.assertEqual(probe.call_count, 2)

    def assert_socket_denied(self, path, code, headers=None):
        # Wait for the entire ASGI call. Closing a TestClient session on a
        # pre-accept rejection can cancel the middleware's listener cleanup.
        import asyncio
        from ithute_imail.identity.sessions import current_request

        request = self.client.build_request("GET", ROOT + path, headers=headers)
        scope = {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "scheme": "wss",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": request.headers.raw,
            "client": ("127.0.0.1", 12345),
            "server": ("mail.example.org", 443),
            "subprotocols": [],
            "state": {},
        }

        async def exercise():
            incoming = asyncio.Queue()
            incoming.put_nowait({"type": "websocket.connect"})
            frames = []

            async def send(message):
                frames.append((message["type"], message.get("code")))

            previous = current_request.get(None)
            pending = asyncio.all_tasks()
            async with asyncio.timeout(5):
                await self.app(scope, incoming.get, send)
            self.assertIs(current_request.get(None), previous)
            self.assertFalse(asyncio.all_tasks() - pending)
            self.assertEqual(frames, [("websocket.close", code)])

        asyncio.run(exercise())

    def test_socket_revocation(self):
        from fastapi import WebSocketDisconnect

        self.login()
        url = "wss://mail.example.org" + API + "events/ws"
        realtime = self.app.state.workers.realtime
        self.assert_socket_denied(
            API + "events/ws", 4403, {"origin": "https://other.invalid"}
        )
        for header in ("x-imail-account-id", "x-imail-account-request"):
            self.assert_socket_denied(API + "events/ws", 4403, {header: "1"})
        with self.client.websocket_connect(url) as ws:
            self.assertEqual(ws.receive_json()["type"], "ready")
            realtime.publish(self.second, "wrong")
            realtime.publish(self.first, "correct")
            self.assertEqual(ws.receive_json()["type"], "correct")
            self.client.delete(API + "session")
            realtime.publish(self.first, "revoked")
            with self.assertRaises(WebSocketDisconnect) as closed:
                ws.receive_json()
            self.assertEqual(closed.exception.code, 4401)

    def test_connected_snapshot_isolation(self):
        from ithute_imail.notifications import events

        self.login()
        workers = self.app.state.workers
        with self.engine.begin() as c:
            owner = c.execute(
                select(Mailbox.tenant_id, Mailbox.id).where(
                    Mailbox.address == self.first
                )
            ).one()
            key = uuid4()
            c.execute(
                ConnectedMailAccount.__table__.insert().values(
                    id=key,
                    tenant_id=owner.tenant_id,
                    mailbox_id=owner.id,
                    address="a@example.org",
                    imap_host="imap.example.org",
                    smtp_host="smtp.example.org",
                )
            )
        sync = workers.sync
        with (
            patch.object(sync, "config"),
            patch.object(
                sync, "counts", return_value=[{"name": "Private", "unseen": 1}]
            ) as counts,
        ):
            sync.check(key)
            sync.check(key)
            counts.assert_called_once()
        first, second = [
            events.stream_key(workers.realtime.key(a))
            for a in (self.first, self.second)
        ]
        self.assertEqual(sync.store.xlen(first), 1)
        self.assertNotIn("Private", str(sync.store.xrange(first)))
        self.assertFalse(sync.store.exists(second))

    def test_worker_shutdown_and_fault_isolation(self):
        import asyncio

        workers = self.app.state.workers

        async def exercise():
            stop = asyncio.Event()
            with (
                patch.object(
                    workers.sync, "tick", side_effect=RuntimeError("fixture")
                ) as sync,
                patch.object(workers.browser, "tick") as push,
            ):
                loop = asyncio.get_running_loop()
                loop.call_later(0.15, stop.set)
                await asyncio.wait_for(workers.run(["sync", "push", "push"], stop), 2)
                push.assert_called_once()
                sync.assert_called_once()

        with self.assertLogs("ithute_imail.workers.service", level="WARNING"):
            asyncio.run(exercise())

    def test_external_socket_rejects_unknown_session(self):
        self.assert_socket_denied(API + "external/events/ws", 4401)

    def test_accounting_and_supplier_scope(self):
        self.login()
        base = API + "business-documents/"
        r = self.client.post(
            base + "archive",
            json={"data": {"category": "supplier", "name": "Fixture company"}},
        )
        self.assertEqual(r.status_code, 200, r.text)
        day = datetime.now(UTC).date().isoformat()
        item = {
            "kind": "order",
            "amount": "100.50",
            "supplier": r.json()["id"],
            "currency": "LSL",
            "day": day,
            "reference": "PO-1",
            "description": "Order",
        }

        def post():
            return self.client.post(base + "accounts/entries", json=item)

        r = post()
        self.assertEqual(r.status_code, 201, r.text)
        doc = base + "accounts/orders/" + r.json()["id"]
        self.assertEqual(post().status_code, 409)
        self.assertEqual(self.client.get(doc).status_code, 200)
        period = {"month": day}
        report = self.client.post(base + "accounts", json=period)
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(len(report.json()["items"]), 1)
        self.login(self.second)
        self.assertEqual(self.client.get(doc).status_code, 404)
        self.assertEqual(
            self.client.post(base + "accounts", json=period).json()["items"], []
        )

    def invoice(self):
        day = datetime.now(UTC).date().isoformat()
        return {
            "company": "Test",
            "kind": "invoice",
            "party": "Client",
            "issued": day,
            "detail": day,
            "items": [{"description": "Goods", "quantity": 2, "price": "50.25"}],
        }

    def test_totals_disagreement_rolls_back_archive(self):
        from ithute_imail.persistence.models import documents

        self.login()
        with self.engine.connect() as c:
            before = c.execute(select(documents.c.id)).all()
        with patch("ithute_imail.business.documents.httpx.post") as worker:
            worker.return_value.json.return_value = {"total": "0.00"}
            r = self.client.post(API + "business-documents/render", json=self.invoice())
            self.assertEqual(r.status_code, 503, r.text)
        with self.engine.connect() as c:
            self.assertCountEqual(before, c.execute(select(documents.c.id)).all())

    def test_invoice_tracking_and_payment(self):
        self.login()
        base = API + "business-documents/"
        with (
            patch("ithute_imail.business.documents.httpx.post") as worker,
            patch("smtplib.SMTP") as smtp,
        ):
            worker.return_value.json.return_value = {
                "gross": "100.50",
                "deductions": "0.00",
                "tax": "0.00",
                "total": "100.50",
            }
            r = self.client.post(base + "render", json=self.invoice())
            self.assertEqual(r.status_code, 200, r.text[:160])
            result = r.json()
            file = {
                "invoice_ticket": result["invoice_ticket"],
                "filename": "invoice.pdf",
                "content_b64": "AAAA",
                "content_type": "application/pdf",
            }
            body = {
                "to": ["user@example.org"],
                "subject": "Invoice",
                "attachments": [file],
            }
            send = API + "send-rich"
            self.assertEqual(self.client.post(send, json=body).status_code, 412)
            file["content_b64"] = result["pdf_base64"]
            self.login(self.second)
            self.assertEqual(self.client.post(send, json=body).status_code, 412)
            smtp.assert_not_called()
            self.login()
            r = self.client.post(send, json=body)
            self.assertEqual(r.status_code, 202, r.text[:180])
            self.assertTrue(r.json()["tracked_invoices"])
            dashboard = self.client.get(base + "invoices").json()
            invoice = dashboard["items"][0]
            path = base + "invoices/" + invoice["id"] + "/payments"
            payload = {
                "revision": invoice["revision"],
                "amount": "30.50",
                "receipt": "REC-1",
            }
            r = self.client.post(path, json=payload)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(self.client.post(path, json=payload).status_code, 409)
            self.assertEqual(
                len(self.client.get(base + "invoices").json()["items"][0]["payments"]),
                1,
            )
