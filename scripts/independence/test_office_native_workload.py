"""Dependency-light checks of the installed native workload evidence plan."""
from dataclasses import dataclass
import unittest

from scripts.independence.office_native_workload import (
    KINDS, STABLE, body, document_plan, fields, manifest_heads, round_plan,
)
from scripts.independence.reviewed_workload import ROUNDS, reader_indices


@dataclass(frozen=True)
class Owner:
    scope: str
    tenant: str
    subject: str = "same-subject"


class NativeOfficeWorkloadContract(unittest.TestCase):
    def test_two_orders_are_disjoint_and_never_read_written_documents(self):
        reserved = ("a" * 32, "b" * 32, "c" * 32)
        docs = document_plan(reserved)
        self.assertEqual(len(docs), 2 * ROUNDS + STABLE)
        self.assertEqual(len(set(doc[2] for doc in docs)), len(docs))
        self.assertFalse(set(reserved) & {doc[2] for doc in docs})
        forward, reverse = round_plan(docs, False), round_plan(docs, True)
        self.assertFalse(set(forward[:ROUNDS]) & set(reverse[:ROUNDS]))
        self.assertEqual(set(forward[ROUNDS:]), set(reverse[ROUNDS:]))
        self.assertEqual({doc[0] for doc in forward[:ROUNDS]}, set(KINDS))
        self.assertEqual({doc[0] for doc in reverse[:ROUNDS]}, set(KINDS))
        for order in forward, reverse:
            for lane in (0, 1):
                for index in range(ROUNDS):
                    actual = {order[j] for j in reader_indices(index, lane, len(order))}
                    self.assertTrue(actual <= set(order[ROUNDS:]))
                    self.assertFalse(actual & set(forward[:ROUNDS] + reverse[:ROUNDS]))

    def test_bad_or_duplicate_plan_refused(self):
        docs = document_plan()
        for invalid in (docs[:-1], docs[:-1] + docs[:1]):
            with self.assertRaises(ValueError):
                round_plan(invalid, False)

    def test_owner_document_and_opaque_history_are_independent(self):
        docs = document_plan()
        owners = (Owner("a" * 64, "a-tenant"), Owner("b" * 64, "b-tenant"))
        manifest = manifest_heads(owners, docs, 5)
        self.assertEqual(len(manifest), 2*len(docs))
        self.assertEqual(len({(o, doc) for o, doc, _, _ in manifest}), len(manifest))
        for doc in docs[:3]:
            one, two = (body(owner, doc, 5) for owner in owners)
            self.assertEqual(one["document"], two["document"])
            self.assertNotEqual(one["scope"], two["scope"])
            self.assertNotEqual(one["pages"], two["pages"])
            self.assertEqual(one["previous"], 4)
            self.assertEqual(fields(owners[0], doc), {k: one[k] for k in ("kind", "scope", "document")})
            self.assertNotIn("address", one)
            edited = body(owners[0], doc, 6)
            self.assertNotEqual(one["title"], edited["title"])
            self.assertNotEqual(one["pages"], edited["pages"])
        self.assertEqual(body(owners[0], docs[1], 5)["pages"][0]["cells"]["B1"], "=SUM(A1:A64)")


if __name__ == "__main__":
    unittest.main()
