"""Exact v1 request identity/history is executable without application dependencies."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import TestCase

PATH = (Path(__file__).resolve().parents[2] /
        "products/developer/backend/src/ithute_developer/request_contract.py")
SPEC = spec_from_file_location("developer_request_contract", PATH)
contract = module_from_spec(SPEC)
SPEC.loader.exec_module(contract)


class ReviewedApplicationContract(TestCase):
    binding = {
        "request_id": "12345678-1234-4234-9234-123456789abc",
        "tenant_id": "22345678-1234-4234-9234-123456789abc",
        "owner_user_id": "32345678-1234-4234-9234-123456789abc",
        "product": "email", "justification": "Synthetic Lesotho application — exact reason",
        "status_at_creation": "pending", "credential_issued": False,
    }
    owner = binding["owner_user_id"]
    reviewer = "42345678-1234-4234-9234-123456789abc"

    def evidence(self):
        return [
            ("creation", "access.request", self.owner),
            ("marker", contract.request_action(self.binding), self.owner),
        ]

    def test_exact_canonical_digest_includes_all_reviewed_fields(self):
        original = contract.request_action(self.binding)
        self.assertEqual(original, contract.request_action(dict(reversed(list(self.binding.items())))))
        self.assertEqual(len(original), len(contract.PREFIX) + 64)
        for key, value in self.binding.items():
            changed = dict(self.binding)
            changed[key] = not value if isinstance(value, bool) else value + " changed"
            self.assertNotEqual(original, contract.request_action(changed))

    def test_historical_approval_and_rejection_preserve_same_receipt(self):
        expected = {**self.binding, "audit_id": "marker", "version": 1}
        self.assertEqual(contract.creation_receipt(self.binding, "pending", None, False, self.evidence()), expected)
        for decision in ("approved", "rejected"):
            history = [*self.evidence(), ("decision", "access." + decision, self.reviewer)]
            self.assertEqual(contract.creation_receipt(self.binding, decision, self.reviewer, True, history[::-1]), expected)

    def test_missing_legacy_and_conflicting_history_fail_closed(self):
        with self.assertRaises(contract.UnknownReviewedRequest):
            contract.creation_receipt(self.binding, "pending", None, False, [self.evidence()[0]])
        for events in ([], [(str(i), "legacy", self.owner) for i in range(4)], [self.evidence()[1]], [*self.evidence(), self.evidence()[1]],
                       [self.evidence()[0], ("marker", contract.request_action({**self.binding, "product": "billing"}), self.owner)],
                       [self.evidence()[0], ("marker", contract.request_action(self.binding), self.reviewer)],
                       [self.evidence()[0], ("creation", contract.request_action(self.binding), self.owner)],
                       [*self.evidence(), ("decision", "access.approved", self.reviewer)]):
            with self.assertRaises(contract.RequestHistoryConflict):
                contract.creation_receipt(self.binding, "pending", None, False, events)
        for reviewer, decided in ((self.owner, True), (self.reviewer, False), (None, True)):
            with self.assertRaises(contract.RequestHistoryConflict):
                contract.creation_receipt(self.binding, "approved", reviewer, decided,
                    [*self.evidence(), ("decision", "access.approved", reviewer)])
