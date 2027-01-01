from copy import deepcopy
import json
import unittest

from scripts.independence.billing_catalog_delta import PROPOSALS, DECISIONS, validate_delta


class Delta(unittest.TestCase):
    def setUp(self):
        self.before = {("billing", table): ["{}"] for table in (
            "billing_plans", "tenant_subscriptions", "billing_invoices",
            "billing_payment_events", "usage_snapshots")}
        self.before.update({PROPOSALS: [], DECISIONS: []})
        self.proposal = {"tenant_id": "test", "proposal_id": "fixture", "review": "x"}
        self.decision = {"tenant_id": "test", "proposal_id": "fixture", "review": "x",
                         "reviewer": "other", "outcome": "approved"}
        self.after = deepcopy(self.before)
        self.after[PROPOSALS] = [json.dumps({
            "tenant_id": "test", "proposal_id": "fixture", "snapshot": self.proposal})]
        self.after[DECISIONS] = [json.dumps(self.decision)]

    def test_exact_insert_only_delta(self):
        self.assertEqual(validate_delta(self.before, self.after,
                                        [self.proposal], [self.decision]), (1, 1))

    def test_foreign_or_changed_rows_and_unexpected_effect(self):
        for table in self.before:
            with self.subTest(table=table):
                changed = deepcopy(self.after)
                changed[table].append('{"unexpected": true}')
                with self.assertRaises(ValueError):
                    validate_delta(self.before, changed, [self.proposal], [self.decision])
        changed = deepcopy(self.after)
        changed[("billing", "billing_plans")] = ["{\"id\": 2}"]
        with self.assertRaises(ValueError):
            validate_delta(self.before, changed, [self.proposal], [self.decision])

    def test_wrong_decision_or_snapshot(self):
        for key, bad in (
            (DECISIONS, {**self.decision, "reviewer": "wrong"}),
            (PROPOSALS, {"tenant_id": "test", "proposal_id": "fixture",
                         "snapshot": {**self.proposal, "review": "different"}}),
        ):
            changed = deepcopy(self.after)
            changed[key] = [json.dumps(bad)]
            with self.assertRaises(ValueError):
                validate_delta(self.before, changed, [self.proposal], [self.decision])

    def test_json_number_does_not_match_boolean(self):
        proposed = {**self.proposal, "monthly_minor": 1}
        changed = deepcopy(self.after)
        changed[PROPOSALS] = [json.dumps({
            "tenant_id": "test", "proposal_id": "fixture",
            "snapshot": {**proposed, "monthly_minor": True},
        })]
        with self.assertRaises(ValueError):
            validate_delta(self.before, changed, [proposed], [self.decision])
