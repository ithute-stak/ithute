import json
import unittest

from scripts.independence.reviewed_control_plane_delta import reconcile_batch


ROW, AUDIT, OTHER = ("fixture", "row"), ("fixture", "audit"), ("fixture", "other")


def row(**fields):
    return json.dumps(fields, sort_keys=True)


def snapshot():
    return {
        ROW: [row(id="a", value=0), row(id="b", value=0), row(id="c", value=0)],
        AUDIT: [row(id="past", value="c")],
        OTHER: [row(value="untouched")],
    }


def fixture():
    before = snapshot()
    after = snapshot()
    after[ROW] = [row(id="a", value=1), row(id="b", value=1), row(id="c", value=0)]
    after[AUDIT] += [row(id="one", value="a"), row(id="two", value="b")]
    receipts = [{"review": {"request_id": r, "project_id": p}}
                for r, p in (("one", "a"), ("two", "b"))]
    return before, after, receipts


def single(before, after, receipt):
    subject = receipt["review"]["project_id"]
    ref = receipt["review"]["request_id"]
    assert sorted(after[ROW]) == sorted(
        row(id=record["id"], value=1) if record["id"] == subject else raw
        for raw in before[ROW] for record in [json.loads(raw)])
    assert sorted(after[AUDIT]) == sorted(before[AUDIT] + [row(id=ref, value=subject)])
    assert after[OTHER] == before[OTHER]


class ReconcileTest(unittest.TestCase):
    def apply(self, before, after, receipts):
        reconcile_batch(before, after, receipts,
                        changed={ROW: ("id", "project_id")},
                        added={AUDIT: ("id", "request_id")},
                        subject_key="project_id", single_delta=single)

    def test_both_orders(self):
        before, after, receipts = fixture()
        self.apply(before, after, receipts)
        self.apply(before, after, list(reversed(receipts)))

    def test_rejects_duplicate_receipt_or_unreported_mutation(self):
        before, after, receipts = fixture()
        with self.assertRaises(AssertionError):
            self.apply(before, after, [receipts[0], receipts[0]])
        after[ROW][-1] = row(id="c", value=99)
        with self.assertRaises(AssertionError):
            self.apply(before, after, receipts)

    def test_rejects_missing_or_unexpected_audit_and_unrelated_table(self):
        for table, transform in ((AUDIT, lambda rows: rows[:-1]),
                                 (AUDIT, lambda rows: rows + [rows[0]]),
                                 (OTHER, lambda rows: rows + [row(value="unexpected")])):
            before, after, receipts = fixture()
            after[table] = transform(after[table])
            with self.assertRaises(AssertionError):
                self.apply(before, after, receipts)

    def test_two_append_only_tables(self):
        renewal = ("fixture", "renewals")
        before = {ROW: [row(id="a"), row(id="b")], AUDIT: [], renewal: []}
        after = {ROW: list(before[ROW]),
                 AUDIT: [row(id="one", subject="a"), row(id="two", subject="b")],
                 renewal: [row(domain_id="a"), row(domain_id="b")]}
        receipts = [{"review": {"request_id": ref, "domain_id": subject}}
                    for ref, subject in (("one", "a"), ("two", "b"))]

        def single(old, new, saved):
            review = saved["review"]
            assert old[ROW] == new[ROW]
            assert sorted(old[AUDIT] + [row(id=review["request_id"],
                subject=review["domain_id"])]) == new[AUDIT]
            assert sorted(old[renewal] + [row(domain_id=review["domain_id"])]) == new[renewal]

        def apply():
            reconcile_batch(before, after, receipts, changed={},
                added={AUDIT: ("id", "request_id"), renewal: ("domain_id", "domain_id")},
                subject_key="domain_id", single_delta=single)

        apply()
        after[renewal][0] = row(domain_id="a", unexpected="misattribution")
        with self.assertRaises(AssertionError):
            apply()

    def test_actual_hosting_delta_composes_across_two_tenants(self):
        from scripts.independence.hosting_project_status_delta import exact_delta
        from scripts.independence.test_hosting_project_status_delta import ProjectDelta
        from copy import deepcopy
        fixture = ProjectDelta()
        fixture.setUp()
        before, after = deepcopy(fixture.before), deepcopy(fixture.after)
        second_review = {**fixture.review, "project_id": "project-two",
            "tenant_id": "tenant-two", "actor_id": "owner-two", "request_id": "receipt-two",
            "node_id": "node-two", "name": "Second project", "slug": "second-project"}
        second_receipt = {**fixture.receipt, "review": second_review}
        second_project = {**fixture.project, "id": second_review["project_id"],
            **{key: second_review[key] for key in ("tenant_id", "node_id", "name", "slug")}}
        second_original_audit = {**fixture.prior_event, "id": "created-two",
            "resource_id": "project-two", "tenant_id": "tenant-two", "actor": "owner-two"}
        second_audit = {**fixture.event, "id": "receipt-two", "resource_id": "project-two",
            "tenant_id": "tenant-two", "actor": "owner-two", "details": json.dumps(second_receipt)}
        before[fixture.projects].append(row(**second_project))
        before[fixture.audit].append(row(**second_original_audit))
        after[fixture.projects].append(row(**{**second_project, "status": "suspended",
            "updated_at": second_receipt["updated_at"]}))
        after[fixture.audit].extend([row(**second_original_audit), row(**second_audit)])
        def apply(receipts):
            reconcile_batch(before, after, receipts,
                            changed={fixture.projects: ("id", "project_id")},
                            added={fixture.audit: ("id", "request_id")},
                            subject_key="project_id", single_delta=exact_delta)
        apply([fixture.receipt, second_receipt])
        apply([second_receipt, fixture.receipt])
        after[fixture.audit][-1] = row(**{**second_audit, "actor": "owner"})
        with self.assertRaises(AssertionError):
            apply([fixture.receipt, second_receipt])

    def test_actual_domains_delta_composes_across_two_tenants(self):
        from scripts.independence.domain_certificate_delta import delta, DOMAINS, RENEWALS, AUDIT
        from scripts.independence.test_domain_certificate_delta import CertificateDelta
        from copy import deepcopy
        fixture = CertificateDelta()
        fixture.setUp()
        before, after = deepcopy(fixture.old), deepcopy(fixture.new)
        # Synthetic single-delta tests use an abbreviated other renewal row.
        # Supply the real renewal table primary-key column for batch indexing.
        before[RENEWALS][0] = after[RENEWALS][0] = row(domain_id="other")
        second_review = {**fixture.review, "domain_id": "claim-two",
                         "request_id": "request-two", "tenant_id": "tenant-two",
                         "actor_id": "actor-two", "name": "second.invalid"}
        second_receipt = {**fixture.receipt, "review": second_review}
        claim = row(**{**fixture.claim, "id": "claim-two", "tenant_id": "tenant-two",
                       "ascii_name": "second.invalid"})
        before[DOMAINS].append(claim)
        after[DOMAINS].append(claim)
        after[RENEWALS].append(row(domain_id="claim-two", actor="actor-two",
                                   requested_at=second_receipt["requested_at"]))
        audit = dict(id="request-two", tenant_id="tenant-two", actor="actor-two",
                     resource="claim-two", action="certificate.review.reviewed", details=second_receipt)
        after[AUDIT].append(row(**audit))
        def apply(receipts):
            reconcile_batch(before, after, receipts, changed={},
                            added={AUDIT: ("id", "request_id"),
                                   RENEWALS: ("domain_id", "domain_id")},
                            subject_key="domain_id", single_delta=delta)
        apply([fixture.receipt, second_receipt])
        apply([second_receipt, fixture.receipt])
        after[AUDIT][-1] = row(**{**audit, "details": {**second_receipt, "issued": True}})
        with self.assertRaises(AssertionError):
            apply([fixture.receipt, second_receipt])


if __name__ == "__main__":
    unittest.main()
