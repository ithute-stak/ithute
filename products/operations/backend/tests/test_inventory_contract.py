"""Pure reviewed metadata contract: no provider or database dependency."""
from unittest import TestCase
from uuid import uuid4, uuid1
from pydantic import ValidationError
from ithute_operations.inventory import InventoryRegistration


class InventoryContract(TestCase):
    def setUp(self):
        self.payload = dict(request_id=str(uuid4()), name="Synthetic site",
                            hostname="node-1.example.invalid", region="lesotho",
                            role="application")

    def test_canonical_metadata_is_not_rewritten(self):
        for role in ("mail", "application", "database", "storage", "build", "backup"):
            payload = dict(self.payload, role=role)
            self.assertEqual(InventoryRegistration.model_validate(payload).model_dump(mode="json"), payload)
        unicode_name = dict(self.payload, name="Lefapha la Litšebeletso")
        self.assertEqual(InventoryRegistration.model_validate(unicode_name).model_dump(mode="json"), unicode_name)

    def test_reject_noncanonical_and_unexpected_fields(self):
        for change in (
            {"request_id": str(uuid1())}, {"request_id": "bad"}, {"name": "a"},
            {"name": " padded "}, {"name": "line\nbreak"}, {"name": "x" * 121},
            {"hostname": "Upper.invalid"}, {"hostname": "x.invalid."},
            {"hostname": "http://x.invalid"}, {"hostname": "192.0.2.1"},
            {"hostname": "a..invalid"}, {"hostname": "a_" + ".invalid"},
            {"hostname": "-a.invalid"}, {"hostname": "a-.invalid"},
            {"hostname": "a" * 64 + ".invalid"}, {"hostname": ".".join(["a"*63]*5)},
            {"region": "UPPER"}, {"region": "-region"}, {"region": "region-"},
            {"region": "a"}, {"region": "x"*81}, {"role": "unknown"},
            {"status": "active"}, {"notes": "unexpected"}, {"provider": "unexpected"},
            {"public_ip": "192.0.2.2"}, {"tenant_id": str(uuid4())},
        ):
            with self.subTest(change=change):
                with self.assertRaises(ValidationError):
                    InventoryRegistration.model_validate(dict(self.payload, **change))
