"""No network, mail relay, payment gateway or shared records."""

import base64
import hashlib
import time
import unittest
from datetime import date, datetime
from unittest.mock import Mock, patch
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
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
            if token == "write-only":
                token = "writer"
                rights.clear()
            if token == "writer":
                rights.add("documents.write")
            if token == "read-only":
                token = "writer"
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

    def test_employee_list_only_exposes_public_metadata_even_when_id_matches_salary(self):
        # A deterministic synthetic owner creates an employee ID containing 6000.
        # This is not a payroll field, and must not cause a false-positive privacy failure.
        owner_id = UUID("00000000-0000-0000-0000-000000003968")
        with self.sessions.begin() as db:
            db.add(Owner(id=owner_id, subject="payroll-test", tenant_id=self.tenant,
                         address="payroll@example.invalid", status="active"))
        with self.sessions() as db:
            other = db.scalar(select(Owner.id).where(Owner.subject == "other"))
            store = self.service.store
            saved = jsonable_encoder(store.save(db, owner_id, archive.Save(data=dict(
                category="employee", number="E-1", company="Example", name="Employee One",
                email="employee@example.org", position="Manager", salary="6000.00",
            ))))
            result = jsonable_encoder(store.listing(db, owner_id, "employee", 0))
            self.assertEqual(set(result), {"more", "items"})
            self.assertIs(result["more"], False)
            (row,) = result["items"]
            self.assertEqual(set(row), {"id", "revision", "updated", "caption"})
            self.assertEqual(row["id"], saved["id"])
            self.assertEqual(row["id"], "0298f011-e6b7-5be2-bc43-b88d6000179e")
            self.assertIn("6000", row["id"])
            self.assertEqual(row["revision"], 1)
            self.assertEqual(row["caption"], "E-1 · Employee One")
            datetime.fromisoformat(row["updated"])
            self.assertEqual(store.listing(db, other, "employee", 0),
                             {"more": False, "items": []})
            with self.assertRaises(HTTPException) as denied:
                store.read(db, other, UUID(row["id"]))
            self.assertEqual(denied.exception.status_code, 404)
            detail = jsonable_encoder(store.read(db, owner_id, UUID(row["id"])))
            self.assertEqual(detail["data"]["salary"], "6000.00")
            self.assertEqual(jsonable_encoder(store.listing(db, owner_id, "employee", 0)), result)

    def delivery(self):
        response = self.call("delivery-notes")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        doc = payload("delivery")
        doc.pop("kind")
        doc["items"] = [
            dict(description="First", quantity=2),
            dict(description="Second", quantity=1),
        ]
        return response.json() | doc

    def test_reviewed_delivery_retries_preserve_number_and_history(self):
        body = self.delivery()
        result = self.call("delivery-notes", body)
        self.assertEqual(result.status_code, 200)
        receipt = result.json()
        self.assertEqual(receipt["reference"], "DLV-2026-000001")
        for key in ("request_id", "owner_id", "tenant_id"):
            self.assertEqual(receipt[key], body[key])
        self.assertEqual(self.call("delivery-notes", body).json(), receipt)
        self.assertEqual(
            self.call("delivery-notes", body | dict(party="Changed")).status_code, 409
        )
        path = "documents/" + receipt["id"]
        row = self.call(path).json()
        self.assertFalse(row["tracked"])
        self.assertEqual([i["quantity"] for i in row["data"]["items"]], [2, 1])
        self.assertEqual(self.call(path, token="other").status_code, 404)
        self.assertEqual(
            self.call(
                "delivery-detail", dict(id=receipt["id"], revision=1, detail="Changed")
            ).status_code,
            200,
        )
        self.assertEqual(self.call("delivery-notes", body).status_code, 409)
        self.assertEqual(self.call(path).json()["data"]["detail"], "Changed")
        second = self.call("delivery-notes", self.delivery()).json()
        self.assertEqual(second["reference"], "DLV-2026-000002")
        self.worker.assert_not_called()
        self.assertEqual(self.service.reminders.transactional_mail.mock_calls, [])

    def test_delivery_receipt_reads_exact_owner_and_never_reserves_a_number(self):
        body = self.delivery()
        path = "delivery-notes/receipt?request_id=" + body["request_id"]

        def snapshot():
            with self.sessions() as db:
                return [list(db.execute(select(table))) for table in tables]

        before = snapshot()
        self.assertEqual(self.call(path).status_code, 404)
        self.assertEqual(snapshot(), before)
        saved = self.call("delivery-notes", body).json()
        after = snapshot()
        for token in ("writer", "read-only"):
            response = self.call(path, token=token)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertEqual(response.json(), saved | body)
        for token, code in (("other", 404), ("write-only", 403), ("inactive", 403)):
            self.assertEqual(self.call(path, token=token).status_code, code)
        self.assertEqual(self.call(path, tenant=uuid4()).status_code, 403)
        self.assertEqual(self.call("delivery-notes/receipt?request_id=" + str(uuid4())).status_code, 404)
        self.assertEqual(self.call("delivery-notes/receipt?request_id=00000000-0000-0000-0000-000000000000").status_code, 422)
        self.assertEqual(snapshot(), after)
        self.assertEqual(self.call("delivery-detail", dict(id=saved["id"], revision=1, detail="Changed")).status_code, 200)
        changed = snapshot()
        self.assertEqual(self.call(path).status_code, 409)
        self.assertEqual(snapshot(), changed)
        self.assertEqual(self.call("delivery-notes", self.delivery()).json()["reference"], "DLV-2026-000002")
        self.worker.assert_not_called()
        self.assertEqual(self.service.reminders.transactional_mail.mock_calls, [])

    def test_delivery_receipt_rejects_nonstandard_initial_note(self):
        body = self.delivery()
        key = uuid5(UUID(body["owner_id"]), "delivery:" + UUID(body["request_id"]).hex)
        document = {k: v for k, v in body.items() if k not in ("tenant_id", "owner_id", "request_id")}
        with self.sessions() as db:
            # A synthetic import preserves this ID but has additional content.
            # The receipt must not present only a matching projection as proof.
            self.service.store.save(db, UUID(body["owner_id"]), archive.Save(
                data=dict(document, kind="delivery", reference="DLV-2026-000001", notes="Different history")
            ), create_id=key)
            before = [list(db.execute(select(table))) for table in tables]
        self.assertEqual(self.call("delivery-notes/receipt?request_id=" + body["request_id"]).status_code, 409)
        with self.sessions() as db:
            self.assertEqual([list(db.execute(select(table))) for table in tables], before)
        self.worker.assert_not_called()

    def test_delivery_requires_current_scope_and_nonfinancial_items(self):
        body = self.delivery()
        for token in ("other", "write-only", "inactive"):
            for data in (None, body):
                self.assertEqual(
                    self.call("delivery-notes", data, token=token).status_code, 403
                )
        self.assertEqual(
            self.call("delivery-notes", body, tenant=uuid4()).status_code, 403
        )
        for field in ("tenant_id", "owner_id"):
            self.assertEqual(
                self.call("delivery-notes", body | {field: str(uuid4())}).status_code,
                403,
            )
        for change in (
            dict(issued="2026-02-29"),
            dict(issued="20261210"),
            dict(items=[]),
            dict(items=[dict(description="Test", quantity=True)]),
            dict(items=[dict(description="Test", quantity=1, price="1")]),
            dict(request_id="00000000-0000-0000-0000-000000000000"),
            dict(reference="CUSTOM"),
            dict(track=True),
            dict(company=" "),
        ):
            self.assertEqual(
                self.call("delivery-notes", body | change).status_code, 422
            )
        with self.sessions() as db:
            for table in tables[:2]:
                self.assertFalse(db.execute(select(table)).all())

    def test_failed_archive_rolls_back_note_and_number(self):
        body = self.delivery()
        with patch.object(
            archive.Archive, "log_event", side_effect=RuntimeError("fixture")
        ):
            with self.assertRaisesRegex(RuntimeError, "fixture"):
                self.call("delivery-notes", body)
        with self.sessions() as db:
            for table in tables[:4]:
                self.assertFalse(db.execute(select(table)).all())
        self.assertEqual(
            self.call("delivery-notes", body).json()["reference"], "DLV-2026-000001"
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

    def test_quotation_deadline_requires_an_exact_untracked_revision(self):
        doc = dict(payload("quotation"), reference="QTN-01")
        saved = self.call("documents", dict(data=doc)).json()
        path = "documents/" + saved["id"]
        original = self.call(path).json()["data"]
        request = dict(
            saved,
            kind="quotation",
            reference="QTN-01",
            previous=doc["detail"],
            detail="2027-01-11",
        )
        for update, status in (
            (dict(reference="QTN-02"), 409),
            (dict(previous="2026-12-19"), 409),
            (dict(detail="2026-02-30"), 422),
            (dict(detail="2026-12-09"), 422),
            (dict(detail="2026-12-20"), 422),
            (dict(detail="20270111"), 422),
            (dict(party="Changed"), 422),
            (dict(kind="invoice"), 422),
            (dict(revision=2), 409),
        ):
            result = self.call("document-detail", {**request, **update})
            self.assertEqual(result.status_code, status, result.text)
        for token in ("other", "write-only", "inactive"):
            self.assertEqual(
                self.call("document-detail", request, token=token).status_code, 403
            )
        with patch.object(
            self.service.store,
            "read",
            return_value={
                "data": archive.Document.model_validate(original),
                "tracked": True,
                "revision": 1,
            },
        ):
            self.assertEqual(self.call("document-detail", request).status_code, 409)
        self.assertEqual(
            self.call("document-detail", request, tenant=uuid4()).status_code, 403
        )
        self.assertEqual(
            self.call("delivery-detail", saved | {"detail": "test"}).status_code, 409
        )
        self.worker.return_value.json.return_value = {}
        self.assertEqual(self.call("document-detail", request).status_code, 503)
        self.assertEqual(self.call(path).json()["data"], original)
        self.worker.return_value.json.return_value = dict(
            gross="25.00", tax="0.00", deductions="0.00", total="25.00"
        )
        result = self.call("document-detail", request)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(
            result.json(),
            dict(
                id=saved["id"],
                revision=2,
                reference="QTN-01",
                detail="2027-01-11",
            ),
        )
        self.assertEqual(self.call("document-detail", request).status_code, 409)
        self.assertEqual(
            self.call(path).json()["data"], dict(original, detail="2027-01-11")
        )
        invoice = self.call(
            "documents", dict(data=dict(payload(), reference="QTN-01"))
        ).json()
        self.assertEqual(
            self.call("document-detail", {**request, **invoice}).status_code, 409
        )

    def test_delivery_editor_preserves_the_original_route(self):
        doc = dict(payload("delivery"), reference="DN-01")
        saved = self.call("documents", dict(data=doc)).json()
        for route, detail, revision in (
            ("document-detail", "First location", 2),
            ("delivery-detail", "Next location", 3),
        ):
            response = self.call(route, {**saved, "detail": detail})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"id": saved["id"], "revision": revision})
            saved = response.json()
        self.worker.assert_not_called()

    def test_unreadable_worker_result_is_unavailable_and_preserves_revision(self):
        doc = dict(payload("quotation"), reference="QTN-09")
        saved = self.call("documents", dict(data=doc)).json()
        path = "documents/" + saved["id"]
        self.worker.return_value.json.side_effect = ValueError(
            "private provider response"
        )
        for response in (self.call(path + "/pdf"), self.call("preview", doc)):
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private provider", response.text)
        update = dict(saved, data=dict(doc, detail="2027-01-12"))
        result = self.call("documents", update)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("private provider", result.text)
        self.assertEqual(self.call(path).json()["revision"], 1)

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
