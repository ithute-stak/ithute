from unittest import TestCase
from scripts.independence.hardware_registration_delta import registration_delta


class RegistrationDelta(TestCase):
    def setUp(self):
        self.before = {("hardware", k): [k + "-prior"] for k in
                       ("accounts", "equipment", "audit", "readings", "incidents")}
        self.after = {table: rows[:] for table, rows in self.before.items()}
        self.after[("hardware", "equipment")].append("equipment-new")
        self.after[("hardware", "audit")].append("audit-new")

    def test_append_only(self):
        self.assertEqual(registration_delta(self.before, self.after, 1), 1)

    def test_historical_row_replaced(self):
        self.after[("hardware", "equipment")][0] = "changed"
        with self.assertRaises(ValueError):
            registration_delta(self.before, self.after, 1)

    def test_unrelated_synthetic_reading_changed(self):
        self.after[("hardware", "readings")].append("unrequested")
        with self.assertRaises(ValueError):
            registration_delta(self.before, self.after, 1)

    def test_missing_or_duplicate_audit(self):
        self.after[("hardware", "audit")].pop()
        with self.assertRaises(ValueError):
            registration_delta(self.before, self.after, 1)
        self.after[("hardware", "audit")].extend(["one", "duplicate"])
        with self.assertRaises(ValueError):
            registration_delta(self.before, self.after, 1)

    def test_complete_schema(self):
        del self.before[("hardware", "incidents")]
        del self.after[("hardware", "incidents")]
        with self.assertRaises(ValueError):
            registration_delta(self.before, self.after, 1)
