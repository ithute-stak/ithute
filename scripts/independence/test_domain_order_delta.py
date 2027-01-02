from unittest import TestCase
from scripts.independence.domain_order_delta import order_delta


class OrderDelta(TestCase):
    def setUp(self):
        self.before = {("domains", "orders"): ["prior", "foreign"],
                       ("domains", "audit"): ["created", "canceled", "foreign"],
                       ("domains", "domains"): ["owner"], ("domains", "records"): ["draft"]}
        self.after = {table: rows[:] for table, rows in self.before.items()}
        self.after[("domains", "orders")].append("request")
        self.after[("domains", "audit")].append("request-audit")

    def test_exact_delta(self):
        self.assertEqual(order_delta(self.before, self.after, 1), 1)

    def test_old_order_changed(self):
        self.after[("domains", "orders")][0] = "changed"
        with self.assertRaises(ValueError):
            order_delta(self.before, self.after, 1)

    def test_unrelated_draft_changed(self):
        self.after[("domains", "records")].append("unreviewed")
        with self.assertRaises(ValueError):
            order_delta(self.before, self.after, 1)

    def test_missing_audit_and_duplicate(self):
        self.after[("domains", "audit")].pop()
        with self.assertRaises(ValueError):
            order_delta(self.before, self.after, 1)
        self.after[("domains", "audit")].extend(["request-audit", "duplicate"])
        with self.assertRaises(ValueError):
            order_delta(self.before, self.after, 1)

    def test_omitted_table(self):
        del self.after[("domains", "records")]
        with self.assertRaises(ValueError):
            order_delta(self.before, self.after, 1)
