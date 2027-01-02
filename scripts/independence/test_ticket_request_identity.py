"""Pure versioned identity and exact reviewed receipt content checks."""
import importlib.util
from pathlib import Path
from unittest import TestCase
from uuid import UUID

PATH = (Path(__file__).resolve().parents[2] / "products/customer_operations/backend/src"
        / "ithute_customer_operations/ticket_request.py")
spec = importlib.util.spec_from_file_location("ticket_request_identity", PATH)
identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(identity)


class TicketRequestIdentityTest(TestCase):
    def test_scope_and_canonical_versioned_review(self):
        tenant, actor, request, foreign = [UUID(int=i) for i in range(1, 5)]
        key = identity.ticket_identity(tenant, actor, request)
        self.assertEqual(key, identity.ticket_identity(tenant, actor, request))
        self.assertNotEqual(key, identity.ticket_identity(foreign, actor, request))
        self.assertNotEqual(key, identity.ticket_identity(tenant, foreign, request))
        self.assertNotEqual(key, identity.ticket_identity(tenant, actor, foreign))
        fields = identity.reviewed_fields(" Synthetic ", " SUPPORT ", " A detailed request ", "normal")
        self.assertEqual(fields, dict(subject="Synthetic", category="support",
                                     description="A detailed request", priority="normal"))
        number = "MD-20270101-1234ABCD"
        audit = identity.creation_identity(key, number, fields)
        self.assertEqual(audit, identity.creation_identity(key, number, dict(reversed(list(fields.items())))))
        for field, value in fields.items():
            self.assertNotEqual(audit, identity.creation_identity(key, number, {**fields, field: value + "x"}))
        self.assertNotEqual(audit, identity.creation_identity(key, "MD-20270101-1234ABCE", fields))
        self.assertNotEqual(audit, identity.creation_identity(foreign, number, fields))
