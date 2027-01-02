"""Exercise the actual pure contract without product service dependencies."""
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from unittest import TestCase

path = Path(__file__).resolve().parents[2] / (
    "products/developer/backend/src/ithute_developer/webhook_contract.py")
spec = spec_from_file_location("webhook_contract_fixture", path)
contract = module_from_spec(spec)
spec.loader.exec_module(contract)


class Contract(TestCase):
    def test_exact_https_metadata(self):
        for url in ("https://hooks.example.invalid/events", "https://hooks.example.invalid/",
                    "https://hooks.example.invalid/events/next"):
            self.assertEqual(contract.canonical_target(url), url)

    def test_reject_noncanonical_or_unreviewed_target(self):
        for value in (None, {}, "", "http://hooks.example.invalid/events",
                      "https://hooks.example.invalid", "HTTPS://hooks.example.invalid/",
                      "https://hooks.example.invalid/events?secret=x",
                      "https://hooks.example.invalid/events#fragment",
                      "https://user:password@hooks.example.invalid/events",
                      " https://hooks.example.invalid/events",
                      "https://HOOKS.example.invalid/events"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    contract.canonical_target(value)

    def test_exact_receipt_commitment(self):
        receipt = dict(request_id="12345678-1234-4234-9234-123456789abc",
                       tenant_id="22345678-1234-4234-9234-123456789abc",
                       client="32345678-1234-4234-9234-123456789abc",
                       owner_user_id="42345678-1234-4234-9234-123456789abc",
                       requested_product="email", event="mail.received",
                       target="https://hooks.example.invalid/events",
                       reference_id="52345678-1234-4234-9234-123456789abc",
                       active=False, delivery_enabled=False)
        # Contract is independent of dictionary order, but no reviewed
        # identity, event, target or reference can be exchanged silently.
        action = contract.receipt_action(receipt)
        self.assertRegex(action, r"^webhook\.stage\.v1\.[0-9a-f]{64}$")
        self.assertEqual(contract.receipt_action(dict(reversed(list(receipt.items())))), action)
        for key in set(receipt) - {"active", "delivery_enabled"}:
            with self.subTest(key=key):
                self.assertNotEqual(contract.receipt_action({**receipt, key: receipt[key] + "-changed"}), action)
                with self.assertRaises(ValueError):
                    contract.receipt_action({k: v for k, v in receipt.items() if k != key})
        for invalid in ({"active": True}, {"active": 0}, {"delivery_enabled": True},
                        {"delivery_enabled": 0}, {"extra": "not-reviewed"}, {"event": ""}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    contract.receipt_action({**receipt, **invalid})
