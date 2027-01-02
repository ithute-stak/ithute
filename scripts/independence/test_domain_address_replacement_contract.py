"""Pure exact contract negatives; the database and real HTTP gate is separate."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from uuid import uuid4

from pydantic import ValidationError

path = (Path(__file__).resolve().parents[2] /
        "products/domains/backend/src/ithute_domains/address_replacement_contract.py")
spec = spec_from_file_location("address_replacement_contract", path)
contract = module_from_spec(spec)
spec.loader.exec_module(contract)


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.review = dict(request_id=str(uuid4()), tenant_id=str(uuid4()),
                           actor_id=str(uuid4()), domain_id=str(uuid4()),
                           domain="reviewed.invalid", name="www.reviewed.invalid",
                           revision=4, ttl=600, previous=["192.0.2.4", "192.0.2.5"])
        self.body = dict(review=self.review, addresses=["192.0.2.7", "192.0.2.8"])

    def test_exact_round_trip(self):
        result = dict(**self.body, revision=5, published=False)
        self.assertEqual(contract.AddressReplacementReceipt.model_validate(result).model_dump(mode="json"), result)
        self.assertEqual(contract.AddressReplacement.model_validate(self.body).model_dump(mode="json"), self.body)

    def test_review_rejects_foreign_noncanonical_duplicate_invalid_revision_or_ttl(self):
        for change in ({"name":"outside.invalid"},{"domain":"Reviewed.invalid"},
                       {"name":"www.reviewed.invalid."},{"revision":True},
                       {"revision":2147483647},{"ttl":59},{"ttl":"600"},
                       {"previous":[]},{"previous":["192.0.2.4","192.0.2.4"]},
                       {"previous":["192.0.02.4"]},{"previous":["2001:db8::1"]},
                       {"published":False}, {"request_id":str(uuid4()).replace("-", "") + "x"}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                contract.AddressReplacementReview.model_validate({**self.review, **change})

    def test_reject_unchanged_reordered_empty_and_invalid_replacement(self):
        for desired in ([],["192.0.2.5","192.0.2.4"],["192.0.2.7","192.0.2.7"],
                        ["256.0.2.7"],["192.0.02.7"],["2001:db8::1"],
                        [f"192.0.2.{i}" for i in range(1,10)]):
            with self.subTest(desired=desired), self.assertRaises(ValidationError):
                contract.AddressReplacement.model_validate({**self.body,"addresses":desired})

    def test_reject_inconsistent_historical_receipts(self):
        for changes in ({"published":True},{"published":0},{"revision":4},
                        {"revision":"5"},{"revision":6},{"current":True}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                contract.AddressReplacementReceipt.model_validate({**self.body,"revision":5,
                    "published":False,**changes})


if __name__ == "__main__":
    unittest.main()
