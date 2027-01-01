"""Reference discovery never accepts partial, wrong-kind or malformed labels."""
from unittest import TestCase

from scripts.independence.browser_controls import _review_reference_candidates


class ReferenceDiscovery(TestCase):
    reference = "10203040-1020-4040-8060-203040506071"
    other = "10203040-1020-4040-8060-203040506072"
    prefix = "Reference · "

    def test_exact_accessible_name_text_and_duplicate_representations(self):
        label = self.prefix + self.reference
        self.assertEqual(_review_reference_candidates(
            [None, label, "heading\n" + label + "\nstatus", label], self.prefix),
            {self.reference})

    def test_rejects_partial_wrong_kind_wrong_version_and_wrong_variant(self):
        label = self.prefix + self.reference
        invalid = ["Audit " + label, "before " + label, label + " after",
                   label.replace("-4040-", "-3040-"), label.replace("-8060-", "-7060-"),
                   self.prefix + self.reference[:-1], self.prefix + "not-a-uuid"]
        self.assertEqual(_review_reference_candidates(invalid, self.prefix), set())

    def test_multiple_distinct_exact_candidates_remain_ambiguous(self):
        self.assertEqual(_review_reference_candidates(
            [self.prefix + self.reference, self.prefix + self.other], self.prefix),
            {self.reference, self.other})

    def test_customer_request_reference_is_distinct_from_other_uuid_labels(self):
        prefix = "Request reference "
        label = prefix + self.reference
        self.assertEqual(_review_reference_candidates(
            ["Creation reference " + self.other,
             "Reference · " + self.other, "Original request reference " + self.other,
             "Review local support request\n" + label, label], prefix),
            {self.reference})
        self.assertEqual(_review_reference_candidates(
            [label, prefix + self.other], prefix), {self.reference, self.other})
        self.assertEqual(_review_reference_candidates(
            [label + " extra", "prefix " + label, prefix + self.reference[:-1]], prefix),
            set())
