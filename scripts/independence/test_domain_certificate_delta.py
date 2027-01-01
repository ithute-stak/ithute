import json
from copy import deepcopy
from unittest import TestCase
from scripts.independence.domain_certificate_delta import delta


class CertificateDelta(TestCase):
    def setUp(self):
        self.review = dict(request_id="request", tenant_id="tenant", actor_id="actor", domain_id="claim",
                           name="fixture.invalid", dns_mode="external", zone_revision=0,
                           verified_at="2026-12-31T10:00:00+00:00")
        self.receipt = dict(review=self.review, status="pending", issued=False,
                            requested_at="2026-12-31T10:01:00+00:00")
        self.claim = dict(id="claim", tenant_id="tenant", ascii_name="fixture.invalid",
                          status="verified", dns_mode="external", zone_revision=0,
                          ownership_verified_at=self.review["verified_at"])
        self.old = {("domains", "domains"): [json.dumps(self.claim)],
                    ("domains", "renewal_reviews"): ['{"id":"unrelated"}'],
                    ("domains", "audit"): ['{"id":"prior"}']}
        self.new = deepcopy(self.old)
        self.new[("domains", "renewal_reviews")].append(json.dumps(
            dict(domain_id="claim", actor="actor", requested_at=self.receipt["requested_at"])))
        self.new[("domains", "audit")].append(json.dumps(
            dict(id="request", tenant_id="tenant", actor="actor", resource="claim",
                 action="certificate.review.reviewed", details=self.receipt)))

    def test_only_exact_append(self):
        delta(self.old, self.new, self.receipt)

    def test_refuses_changed_original_extra_or_missing_row(self):
        for table in self.old:
            for action in ("missing", "extra"):
                with self.subTest(table=table, action=action):
                    bad = deepcopy(self.new)
                    if action == "missing":
                        bad[table].pop(0)
                    else:
                        bad[table].append('{"id":"unrelated-new"}')
                    with self.assertRaises(AssertionError):
                        delta(self.old, bad, self.receipt)

    def test_refuses_issued_or_actor_mismatch(self):
        with self.assertRaises(AssertionError):
            delta(self.old, self.new, {**self.receipt, "issued": True})
        with self.assertRaises(AssertionError):
            delta(self.old, self.new, {**self.receipt, "review": {**self.review, "actor_id": "peer"}})

    def test_refuses_missing_table_duplicate_and_mismatched_source_claim(self):
        for table in self.old:
            prior, actual = deepcopy(self.old), deepcopy(self.new)
            del prior[table], actual[table]
            with self.subTest(missing_table=table), self.assertRaises(AssertionError):
                delta(prior, actual, self.receipt)
            actual = deepcopy(self.new)
            actual[table].append(actual[table][0])
            with self.subTest(duplicate_row=table), self.assertRaises(AssertionError):
                delta(self.old, actual, self.receipt)
        for field, value in (("tenant_id", "foreign"), ("status", "pending_verification"),
                             ("ascii_name", "different.invalid"), ("dns_mode", "platform"),
                             ("zone_revision", 1), ("ownership_verified_at", "2026-12-30T10:00:00+00:00")):
            prior, actual = deepcopy(self.old), deepcopy(self.new)
            prior[("domains", "domains")][0] = json.dumps(dict(self.claim, **{field: value}))
            actual[("domains", "domains")][0] = prior[("domains", "domains")][0]
            with self.subTest(field=field), self.assertRaises(AssertionError):
                delta(prior, actual, self.receipt)
