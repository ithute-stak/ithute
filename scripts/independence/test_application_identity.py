"""Connection-free application record identity; not database acceptance."""
import importlib.util
from pathlib import Path
from unittest import TestCase
from uuid import UUID, uuid4

path = Path(__file__).resolve().parents[2] / "products/customer_operations/backend/src/ithute_customer_operations/application_identity.py"
spec = importlib.util.spec_from_file_location("application_identity", path)
identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(identity)


class ApplicationIdentity(TestCase):
    def test_versioned_record_binds_every_immutable_field(self):
        tenant, applicant = uuid4(), uuid4()
        args = (tenant, applicant, "Société synthétique", "business")
        key = identity.creation_reference(*args)
        self.assertEqual(key, identity.creation_reference(*args))
        self.assertEqual(key.version, 5)
        for index, value in enumerate((uuid4(), uuid4(), "Société synthétique!", "other")):
            changed = list(args)
            changed[index] = value
            self.assertNotEqual(key, identity.creation_reference(*changed))

    def test_canonical_boundaries_and_known_version(self):
        tenant = UUID("12345678-1234-4234-9234-123456789abc")
        applicant = UUID("22345678-1234-4234-9234-123456789abc")
        self.assertEqual(
            str(identity.creation_reference(tenant, applicant, "Synthetic company", "business")),
            "e66fac91-a47a-5aaf-9cb7-c0a4cb95ae5e"
        )
        self.assertNotEqual(
            identity.creation_reference(tenant, applicant, "ab", "cde"),
            identity.creation_reference(tenant, applicant, "abc", "de"),
        )
