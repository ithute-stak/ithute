from copy import deepcopy
from unittest import TestCase

from scripts.independence.hosting_reservation_delta import reservation_delta


DATABASES = ("hosting", "hosting_databases")
AUDIT = ("hosting", "hosting_audit")
PROJECTS = ("hosting", "hosting_projects")


class HostingReservationDelta(TestCase):
    def setUp(self):
        self.before = {DATABASES: ["old"], AUDIT: ["old audit"], PROJECTS: ["same"]}
        self.after = deepcopy(self.before)
        self.after[DATABASES].append("new")
        self.after[AUDIT].append("new audit")

    def check(self):
        return reservation_delta(self.before, self.after, 1, database_table=DATABASES, audit_table=AUDIT)

    def test_exact(self):
        self.assertEqual(self.check(), 1)

    def test_missing_original(self):
        self.after[DATABASES][0] = "changed"
        with self.assertRaisesRegex(ValueError, "Original"):
            self.check()

    def test_duplicate(self):
        self.after[AUDIT].append("old audit")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.check()

    def test_extra_or_missing_audit(self):
        self.after[AUDIT].pop()
        with self.assertRaisesRegex(ValueError, "Original"):
            self.check()

    def test_unrelated_table_and_missing_table(self):
        self.after[PROJECTS].append("extra")
        with self.assertRaisesRegex(ValueError, "Unrelated"):
            self.check()
        del self.after[PROJECTS]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.check()
