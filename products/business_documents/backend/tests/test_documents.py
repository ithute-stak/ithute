"""No network, mail relay, payment gateway or shared records."""

import base64
import hashlib
import time
import unittest
from datetime import date, datetime
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ithute_shared import ProductSession
from ithute_document_engine import archive
from ithute_business_documents import create_app
from ithute_business_documents.service import BusinessDocuments
from ithute_business_documents.storage import Base, Owner, tables


def fixture(sessions):
    # Reversible test marker in place of production key material.
    return BusinessDocuments(
        sessions=sessions,
        encrypt=lambda x: x[::-1],
        decrypt=lambda x: x[::-1],
        digest=lambda x: hashlib.sha256(x.encode()).hexdigest(),
        worker_url="http://totals.invalid",
        relay=Mock(),
    )


def payload(kind="invoice"):
    return dict(
        kind=kind,
        company="Synthetic",
        party="Example Buyer",
        issued="2026-12-10",
        detail="2026-12-20",
        items=[
            dict(
                description="Example",
                price="0" if kind == "delivery" else "12.50",
                quantity=2,
            )
        ],
    )


class Workflows(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
            execution_options={"schema_translate_map": {"business_documents": None}},
        )
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine)
        self.tenant = uuid4()
        with self.sessions.begin() as db:
            for name in ("writer", "other", "inactive"):
                db.add(
                    Owner(
                        subject=name,
                        tenant_id=self.tenant,
                        address=name + "@example.invalid",
                        status="inactive" if name == "inactive" else "active",
                    )
                )
        self.service = fixture(self.sessions)

        async def verify(token):
            rights = {"documents.read"}
            if token == "writer":
                rights.add("documents.write")
            return ProductSession(
                "business_documents",
                token,
                str(self.tenant),
                frozenset(rights),
                int(time.time()) + 300,
            )

        self.client = self.enterContext(
            TestClient(create_app(verify=verify, service=self.service))
        )
        self.worker = self.enterContext(
            patch("ithute_document_engine.documents.httpx.post")
        )
        self.worker.return_value.json.return_value = dict(
            gross="25.00", tax="0.00", deductions="0.00", total="25.00"
        )

    def call(self, path, body=None, token="writer", tenant=None):
        url = f"/api/v1/business_documents/tenants/{tenant or self.tenant}/" + path
        return self.client.request(
            "GET" if body is None else "POST",
            url,
            json=body,
            headers={"Authorization": "Bearer " + token},
        )

    def test_all_formats_and_reopen(self):
        for kind in ("invoice", "quotation", "receipt", "delivery", "payslip"):
            doc = payload(kind)
            preview = self.call("preview", doc)
            self.assertEqual(preview.status_code, 200, preview.text[:100])
            doc["reference"] = preview.json()["reference"]
            result = self.call("documents", dict(data=doc)).json()
            key = "documents/" + result["id"]
            self.assertEqual(self.call(key).json()["data"]["kind"], kind)
            pdf = self.call(key + "/pdf")
            self.assertIn("no-store", pdf.headers["cache-control"])
            self.assertTrue(
                base64.b64decode(pdf.json()["pdf_base64"]).startswith(b"%PDF")
            )
        with self.sessions() as db:
            for row in db.execute(select(tables[0])):
                self.assertNotIn("Example Buyer", row.payload + row.caption)

    def test_scope_and_revision(self):
        doc = dict(payload(), reference="INV-1")
        saved = self.call("documents", dict(data=doc)).json()
        path = "documents/" + saved["id"]
        self.assertEqual(self.call(path, token="other").status_code, 404)
        self.assertEqual(self.call(path, tenant=uuid4()).status_code, 403)
        self.assertEqual(self.call(path, token="inactive").status_code, 403)
        self.assertEqual(
            self.call("documents", dict(data=doc), token="other").status_code, 403
        )
        update = dict(saved, data=dict(doc, party="Updated"))
        self.assertEqual(self.call("documents", update).json()["revision"], 2)
        self.assertEqual(self.call("documents", update).status_code, 409)
        self.assertEqual(self.call(path).json()["data"]["party"], "Updated")

    def test_tracked_reference_and_lock(self):
        req = dict(data=dict(payload(), reference="INV-10"), track=True)
        first = self.call("documents", req).json()
        self.assertEqual(self.call("documents", req).status_code, 409)
        self.assertEqual(
            self.call("documents", dict(first, data=req["data"])).status_code, 409
        )
        with self.sessions() as db:
            self.assertEqual(len(db.execute(select(tables[0])).all()), 1)

    def test_reconciliation_failure_rolls_back_number(self):
        self.worker.return_value.json.return_value = {}
        self.assertEqual(self.call("preview", payload()).status_code, 503)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(tables[1])))

    def test_reminder_rules_without_delivery(self):
        stage = self.service.reminders._stage
        data = dict(due="2026-12-10", total="25.00", payments=[])

        def check(day):
            return stage(
                data,
                datetime(2026, 12, day, 9, tzinfo=archive.LOCAL),
                date(2026, 12, 1),
            )

        self.assertEqual(check(7), "before")
        self.assertIsNone(check(10))
        self.assertEqual(check(11), "overdue")
        data["reminders_enabled"] = False
        self.assertIsNone(check(11))
        self.assertFalse(self.service.reminders.transactional_mail.mock_calls)
