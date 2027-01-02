"""Exercise both installed products on empty loopback databases and a real totals worker."""

import os
from base64 import b64decode, b64encode
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from ithute_accounting.integrations.imail_purchases import purchase_entry
from ithute_imail.business.archive import LOCAL
from ithute_imail.persistence.database import engine_for
from ithute_imail.persistence.migrations import migrate
from ithute_imail.persistence.models import ConnectedMailAccount, Mailbox, ScheduledMail
from ithute_imail.standalone.runtime import digest
from ithute_office.cloud.database import initialize
from sqlalchemy import inspect, select

from apps.imail_backend.main import create_app


@contextmanager
def office_unavailable(mail_engine, office_target):
    # This is a deliberate local connection outage, never a shared or live
    # database operation. The caller has already checked both empty stores.
    probe = engine_for(office_target)
    try:
        if (mail_engine.url.host != "127.0.0.1"
                or mail_engine.url.database != "business_tmp"
                or probe.url.host != "127.0.0.1"
                or probe.url.database != "office_tmp"
                or (mail_engine.url.port or 5432) != (probe.url.port or 5432)):
            raise ValueError("Use disposable loopback databases")
    finally:
        probe.dispose()
    with mail_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        state = "SELECT datallowconn FROM pg_database WHERE datname = 'office_tmp'"
        assert db.exec_driver_sql(state).scalar_one() is True
        db.exec_driver_sql("ALTER DATABASE office_tmp ALLOW_CONNECTIONS false")
        try:
            assert db.exec_driver_sql(state).scalar_one() is False
            yield
        finally:
            db.exec_driver_sql("ALTER DATABASE office_tmp ALLOW_CONNECTIONS true")
            assert db.exec_driver_sql(state).scalar_one() is True


def run():
    url = os.environ["IMAIL_TEST_BUSINESS_URL"]
    office = os.environ["IMAIL_TEST_OFFICE_URL"]
    redis = os.environ["IMAIL_TEST_REDIS_URL"]
    java = os.environ["IMAIL_TEST_TOTALS_URL"]
    for target, dbname in [(url, "business_tmp"), (office, "office_tmp")]:
        probe = engine_for(target)
        if (
            probe.url.host != "127.0.0.1"
            or probe.url.database != dbname
            or inspect(probe).get_table_names()
        ):
            raise ValueError("Expected disposable empty database")
        probe.dispose()
    if any(urlsplit(x).hostname != "127.0.0.1" for x in (redis, java)):
        raise ValueError("Loopback only")
    migrate(url)
    initialize(office)
    config = {
        k: Fernet.generate_key().decode()
        for k in (
            "IMAIL_SESSION_KEY",
            "IMAIL_BUSINESS_KEY",
            "IMAIL_CREDENTIAL_KEY",
            "OFFICE_STORAGE_KEY",
        )
    }
    root = "https://mail.example.org"
    config.update(
        IMAIL_DATABASE_URL=url,
        OFFICE_DATABASE_URL=office,
        IMAIL_PUBLIC_ORIGIN=root,
        IMAIL_TOTALS_URL=java,
        IMAIL_REDIS_URL=redis,
        IMAIL_IMAP_HOST="imap.invalid",
        IMAIL_SMTP_HOST="smtp.invalid",
        IMAIL_IPAY_ENABLED="0",
        IMAIL_REMINDER_SMTP_USER="test",
        IMAIL_REMINDER_SMTP_PASSWORD="fixture",
        IMAIL_WEB_ROOT="",
    )
    with patch.dict(os.environ, config):
        with patch.dict(os.environ, OFFICE_DATABASE_URL=url):
            try:
                create_app()
            except ValueError:
                pass
            else:
                raise AssertionError("shared database accepted")
        app = create_app()
    names = ["a@example.org", "b@example.org"]
    engine = engine_for(url)
    with engine.begin() as db:
        for name in names:
            db.execute(
                Mailbox.__table__.insert().values(
                    tenant_id=uuid4(),
                    domain_id=uuid4(),
                    local_part=name[0],
                    address=name,
                    password_hash="fixture",
                    created_by_user_id=uuid4(),
                )
            )
    assert "imail_office_versions" not in inspect(engine).get_table_names()
    assert set(inspect(engine_for(office)).get_table_names()) == {
        "imail_office_versions"
    }
    with (
        ExitStack() as clients,
        patch("imaplib.IMAP4_SSL") as imap,
        patch("smtplib.SMTP") as smtp,
    ):
        imap.return_value.status.return_value = ("OK", [])
        imap.return_value.append.return_value = ("OK", [])
        api = "/api/v1/webmail/"

        def post(path, body, status=200, headers=None):
            r = client.post(api + path, json=body, headers=headers)
            assert r.status_code == status, (path, r.status_code, r.text[:180])
            return r.json()

        # Boot the actual configured composition with the Office database
        # refusing new connections. The mail DB and Redis stay real and
        # separate; only the external transport probes are simulated.
        with office_unavailable(engine, office):
            client = clients.enter_context(TestClient(app, base_url=root))
            library = {"address": names[0], "kind": "docx"}
            post("office/list", library, 401)
            post("external/office/list", library, 401)
            post("session", {"address": names[0], "password": "fixture"})
            assert client.get(api + "session").json()["address"] == names[0]
            failure = post("office/list", library, 503)
            assert failure == {"detail": "Office service unavailable"}
            repeated = client.post(api + "office/list", json=library)
            assert repeated.status_code == 503
            assert repeated.json() == failure
            assert "no-store" in repeated.headers["cache-control"]
            external_account = {
                "address": "optional-office@example.net",
                "manual": True,
                "password": "synthetic-connected-secret",
                "imap_host": "imap.gmail.com",
                "smtp_host": "smtp.gmail.com",
                "username": "fixture-outage",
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
                post("external/session", external_account)
                assert post("external/office/list",
                            {**library, "address": external_account["address"]},
                            503) == failure
                item = post("connected-accounts/from-external-session", {}, 201)
            key = item["id"]
            assert external_account["password"] not in str(item)
            visible = client.get(api + "connected-accounts")
            assert visible.status_code == 200 and [r["id"] for r in visible.json()["items"]] == [key]
            with engine.connect() as db:
                owner = db.execute(select(Mailbox.id, Mailbox.tenant_id).where(
                    Mailbox.address == names[0])).one()
                row = db.execute(select(
                    ConnectedMailAccount.mailbox_id, ConnectedMailAccount.tenant_id,
                    ConnectedMailAccount.credential_encrypted,
                ).where(ConnectedMailAccount.id == key)).one()
                ciphertext = row.credential_encrypted
                assert (row.mailbox_id, row.tenant_id) == tuple(owner)
                assert ciphertext and external_account["password"] not in ciphertext

            # A precisely scoped write must be refused, not queued or replayed.
            blocked = dict(
                **library, scope=digest("office:hosted:" + str(owner.id)),
                document=uuid4().hex, previous=0, title="Sample",
                pages=[{"title": "Page", "text": "Private", "cells": {}}],
            )
            assert post("office/save", blocked, 503) == failure
            # Persist a future synthetic queue item during the outage;
            # it will be cancelled and never become due or reach a provider.
            content = b"optional-office outage\x00attachment"
            attachment = {
                "filename": "fixture.bin", "content_type": "application/octet-stream",
                "content_b64": b64encode(content).decode(),
            }
            draft = {
                "to": ["fixture-recipient@example.org"],
                "subject": "Optional Office outage",
                "body_text": "Preserve this synthetic mail body.",
                "attachments": [attachment],
                "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            }
            queued = post("scheduled", draft, 201)
            queue_path = api + "scheduled/" + queued["id"]
            assert queued["status"] == "queued" and queued["to"] == draft["to"]
            assert client.get(queue_path).json() == {"status": "queued"}
            def stored_queue():
                with engine.connect() as db:
                    return db.execute(select(
                        ScheduledMail.mailbox_id, ScheduledMail.to_json,
                        ScheduledMail.subject, ScheduledMail.body_text,
                        ScheduledMail.attachments_json, ScheduledMail.auth_secret_encrypted,
                        ScheduledMail.status, ScheduledMail.sent_at,
                    ).where(ScheduledMail.id == UUID(queued["id"]))).one()
            saved = stored_queue()
            assert saved.mailbox_id == owner.id and saved.to_json == draft["to"]
            assert saved.subject == draft["subject"] and saved.body_text == draft["body_text"]
            assert saved.attachments_json == [attachment]
            assert b64decode(saved.attachments_json[0]["content_b64"]) == content
            assert saved.auth_secret_encrypted and "fixture" not in saved.auth_secret_encrypted
            assert saved.status == "queued" and saved.sent_at is None

            # A fresh tenant session cannot see or mutate the persisted
            # account or queued item of the original mailbox.
            post("session", {"address": names[1], "password": "fixture"})
            assert client.get(api + "connected-accounts").json()["items"] == []
            assert client.get(api + "connected-accounts/" + key + "/folders").status_code == 404
            assert client.get(api + "scheduled").json()["items"] == []
            assert client.get(queue_path).status_code == 404
            assert client.post(queue_path + "/cancel", json={}).status_code == 404
            assert stored_queue() == saved
            post("session", {"address": names[0], "password": "fixture"})
            assert [r["id"] for r in client.get(api + "connected-accounts").json()["items"]] == [key]
            assert client.get(queue_path).json() == {"status": "queued"}
            assert [row["id"] for row in client.get(api + "scheduled").json()["items"]] == [queued["id"]]
            cancelled = post("scheduled/" + queued["id"] + "/cancel", {})
            assert cancelled["status"] == "cancelled"
            after_cancel = stored_queue()
            assert tuple(after_cancel) == (*tuple(saved)[:5], None, "cancelled", None)
            assert client.post(queue_path + "/cancel", json={}).status_code == 409
            smtp.return_value.__enter__.return_value.send_message.assert_not_called()
            imap.return_value.append.assert_not_called()

        # Same process, no mail restart or polling worker: the next explicit
        # owner request checks the recovered database. Preserve prior scope and
        # encrypted mail account while running the original Office operations.
        recovered = post("office/list", library)
        assert recovered["items"] == [] and recovered["scope"] == digest("office:hosted:" + str(owner.id))
        assert client.get(queue_path).json() == {"status": "cancelled"}
        assert stored_queue() == after_cancel
        with engine.connect() as db:
            assert db.scalar(select(ConnectedMailAccount.credential_encrypted).where(
                ConnectedMailAccount.id == key)) == ciphertext
        print("Independent iMail account and exact cancelled queue body/attachment persisted through actual optional Office connection outage and recovery")
        head = {"x-imail-account-request": "1"}
        other = post(
            "accounts", {"address": names[1], "password": "fixture"}, 201, head
        )
        head["x-imail-account-id"] = other["id"]
        for kind in ("xlsx", "pptx", "docx"):
            library = {"address": names[0], "kind": kind}
            owner = post("office/list", library)["scope"]
            document = dict(
                **library, scope=owner,
                document=blocked["document"] if kind == "docx" else uuid4().hex,
            )
            body = dict(
                **document,
                previous=0,
                title="Sample",
                pages=[{"title": "Page", "text": "Private", "cells": {}}],
            )
            if kind == "docx":
                assert body == blocked  # deliberate explicit retry, never automatic
            post("office/save", body)
            assert post("office/save", body)["revision"] == 1
            post("office/save", {**body, "title": "Stale edit"}, 409)
            rev = dict(**document, revision=1)
            assert post("office/open", rev)["pages"][0]["text"] == "Private"
            post("office/open", rev, 403, head)
            post("office/open", {**rev, "address": names[1]}, 403, head)
            assert (
                post("office/list", {**library, "address": names[1]}, 200, head)[
                    "items"
                ]
                == []
            )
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
            external = {
                "address": "other@gmail.com",
                "manual": True,
                "password": "fixture",
                "imap_host": "imap.gmail.com",
                "smtp_host": "smtp.gmail.com",
            }
            library = {"address": external["address"], "kind": "docx"}
            post("external/session", {**external, "username": "first"})
            scope = post("external/office/list", library)["scope"]
            post("external/office/save", {**body, **library, "scope": scope})
            post("external/session", {**external, "username": "second"})
            changed = post("external/office/list", library)
            assert changed["scope"] != scope and not changed["items"]
            post("external/office/open", {**rev, **library, "scope": scope}, 403)
        base = "business-documents/"
        customer = post(
            base + "archive",
            {
                "data": {
                    "category": "customer",
                    "name": "Buyer",
                    "contact": "buyer@example.org",
                }
            },
        )
        now = datetime.now(LOCAL).replace(hour=10)
        # The only write here is to the disposable iMail Business fixture.
        supplier = UUID(
            post(
                base + "archive",
                {
                    "data": {
                        "category": "supplier",
                        "name": "Vendor",
                        "contact": "vendor@example.org",
                    }
                },
            )["id"]
        )
        row = {
            "kind": "order",
            "issued": now.date(),
            "deadline": now.date() + timedelta(days=7),
            "currency": "LSL",
            "reference": "PO1",
            "gross_minor": 11500,
            "order_id": None,
            "request": {"items": [{"description": "Transport"}]},
        }
        entries = base + "accounts/entries"
        payload = purchase_entry(row, supplier)
        order = post(entries, payload, 201)
        path = api + base + "accounts/orders/" + order["id"]
        assert b64decode(client.get(path).json()["content"]).startswith(b"%PDF")
        assert client.get(path, headers=head).status_code == 404
        bill = purchase_entry(
            {**row, "kind": "bill", "reference": "B1", "order_id": uuid4()},
            supplier,
            UUID(order["id"]),
        )
        assert bill["amount"] == "115.00"
        post(entries, bill, 201)
        assert client.get(path).status_code == 409
        expense = purchase_entry(
            {**row, "kind": "expense", "reference": "E1", "deadline": None}, supplier
        )
        post(entries, expense, 201)
        print(
            "Purchase order PDF, mailbox isolation, bill conversion and paid expense verified"
        )
        invoice = {
            "kind": "invoice",
            "party": "Buyer",
            "customer_id": customer["id"],
            "company": "Issuer",
            "issued": now.date().isoformat(),
            "detail": (now.date() + timedelta(days=3)).isoformat(),
            "tax": "15",
            "items": [{"description": "Service", "price": "100.00", "quantity": 1}],
        }
        doc = post(base + "render", invoice)
        file = {
            "filename": "invoice.pdf",
            "content_type": "application/pdf",
            "content_b64": doc["pdf_base64"],
            "invoice_ticket": doc["invoice_ticket"],
        }
        delivery = {
            "subject": "Invoice",
            "to": ["buyer@example.org"],
            "attachments": [file],
        }
        post("send-rich", delivery, 412, head)
        submit = smtp.return_value.__enter__.return_value.send_message
        submit.side_effect = OSError("test transport failure")
        post("send-rich", delivery, 503)
        assert client.get(api + base + "invoices").json()["items"] == []
        submit.reset_mock()
        submit.side_effect = None
        assert post("send-rich", delivery, 202)["tracked_invoices"]
        service = app.state.workers.business.reminders
        now += timedelta(days=1)
        smtp.return_value.__enter__.return_value.send_message.return_value = {}
        assert service.process_reminders(now.date(), lambda: now) == 1
        assert service.process_reminders(now.date(), lambda: now) == 0
        assert smtp.return_value.__enter__.return_value.send_message.call_count == 2
        rows = client.get(api + base + "invoices").json()["items"]
        assert len(rows) == 1 and rows[0]["total"] == "115.00"
        assert client.get(api + base + "invoices", headers=head).json()["items"] == []
        another = post(base + "render", {**invoice, "reference": "SCHEDULED23"})
        scheduled = {
            **file,
            "invoice_ticket": another["invoice_ticket"],
            "content_b64": another["pdf_base64"],
        }
        job = post(
            "scheduled",
            {**delivery, "attachments": [scheduled], "delay_seconds": 30},
            201,
        )
        with engine.begin() as db:
            db.execute(
                ScheduledMail.__table__.update()
                .where(ScheduledMail.id == job["id"])
                .values(scheduled_at=datetime.now(LOCAL))
            )
        assert app.state.workers.delivery.process_due_scheduled_mail() == 1
        assert client.get(api + "scheduled/" + job["id"]).json()["status"] == "sent"
        assert len(client.get(api + base + "invoices").json()["items"]) == 2
        assert imap.return_value.append.call_count == 2
        assert all(c.args[0] == "Sent" for c in imap.return_value.append.call_args_list)
        assert stored_queue() == after_cancel
        assert client.delete(api + "session").status_code == 204
        assert client.get(api + "session").status_code == 401
        assert client.get(queue_path).status_code == 401
        post("office/list", {"address": names[0], "kind": "docx"}, 401)
        print(
            "Office scope, independent databases, Java totals, delivery and reminder checks passed"
        )


if __name__ == "__main__":
    run()
