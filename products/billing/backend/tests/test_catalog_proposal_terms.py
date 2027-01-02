"""Pure checks for the exact catalog review; no services or production data."""
from copy import deepcopy
from unittest import TestCase
from uuid import uuid4

from ithute_billing.catalog_proposal_terms import review, validate_terms, verify_review


class CatalogProposalTerms(TestCase):
    def setUp(self):
        self.tenant = str(uuid4())
        self.source = {"name": "Synthetic plan", "code": "fixture", "currency": "LSL",
                       "terms_digest": "a" * 64}
        self.terms = {"source_plan_id": str(uuid4()), "name": "Reviewed plan",
                      "monthly_minor": 12345, "mailboxes": 3, "domains": 2,
                      "minimum_months": 12}

    def make(self, **change):
        return review(self.tenant, "requester", self.source, {**self.terms, **change})

    def test_exact_identity_and_review(self):
        result = self.make()
        self.assertEqual(len(result), 12)
        self.assertEqual(result, self.make())
        self.assertEqual(verify_review(result), result)
        self.assertIs(result["commercial_effect"], False)
        for key, value in (("name", "Other plan"), ("monthly_minor", 12346),
                           ("mailboxes", 4), ("domains", 3), ("minimum_months", 13),
                           ("source_plan_id", str(uuid4()))):
            with self.subTest(key=key):
                changed = self.make(**{key: value})
                self.assertNotEqual(result["review"], changed["review"])
                self.assertNotEqual(result["proposal_id"], changed["proposal_id"])

    def test_actor_tenant_source_are_bound(self):
        result = self.make()
        for tenant, actor, source in (
            (str(uuid4()), "requester", self.source),
            (self.tenant, "another", self.source),
            (self.tenant, "requester", {**self.source, "terms_digest": "b" * 64}),
            (self.tenant, "requester", {**self.source, "currency": "USD"}),
        ):
            changed = review(tenant, actor, source, self.terms)
            self.assertNotEqual(changed["proposal_id"], result["proposal_id"])
            self.assertNotEqual(changed["review"], result["review"])

    def test_no_unvalidated_numbers_or_fields(self):
        for key, value in (("monthly_minor", True), ("monthly_minor", 1.0),
                           ("monthly_minor", -1), ("monthly_minor", 2147483648),
                           ("mailboxes", 100001), ("domains", "3"), ("minimum_months", 121),
                           ("name", "  plan"), ("name", "line\nbreak"),
                           ("source_plan_id", "not-a-uuid"), ("currency", "USD")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_terms({**self.terms, key: value})
        self.assertEqual(validate_terms(self.terms), self.terms)

    def test_corrupt_or_extra_receipt_rejected(self):
        result = self.make()
        for field, value in (
            ("name", "Changed name"), ("review", "b" * 64), ("commercial_effect", True),
            ("commercial_effect", 0), ("proposal_id", str(uuid4())),
            ("status", "approved"), ("requester", "another"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_review({**result, field: value})
        revised = deepcopy(result)
        revised["source"]["terms_digest"] = "b" * 64
        with self.assertRaises(ValueError):
            verify_review(revised)
