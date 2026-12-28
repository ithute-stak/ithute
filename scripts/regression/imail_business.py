"""Exercise both installed products on empty loopback databases and a real totals worker."""

import os
from base64 import b64decode
from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from ithute_accounting.integrations.imail_purchases import purchase_entry
from ithute_imail.business.archive import LOCAL
from ithute_imail.persistence.database import engine_for
from ithute_imail.persistence.migrations import migrate
from ithute_imail.persistence.models import Mailbox, ScheduledMail
from ithute_office.cloud.database import initialize
from sqlalchemy import inspect

from apps.imail_backend.main import create_app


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
        TestClient(app, base_url=root) as client,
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

        post("session", {"address": names[0], "password": "fixture"})
        head = {"x-imail-account-request": "1"}
        other = post(
            "accounts", {"address": names[1], "password": "fixture"}, 201, head
        )
        head["x-imail-account-id"] = other["id"]
        for kind in ("xlsx", "pptx", "docx"):
            library = {"address": names[0], "kind": kind}
            owner = post("office/list", library)["scope"]
            document = dict(**library, scope=owner, document=uuid4().hex)
            body = dict(
                **document,
                previous=0,
                title="Sample",
                pages=[{"title": "Page", "text": "Private", "cells": {}}],
            )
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
        print(
            "Office scope, independent databases, Java totals, delivery and reminder checks passed"
        )


if __name__ == "__main__":
    run()
