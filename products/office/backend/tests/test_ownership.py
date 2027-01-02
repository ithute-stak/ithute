"""Fast owner review contract checks; the PostgreSQL restore is separate."""
from dataclasses import replace
import unittest

from ithute_office.cloud.ownership import OwnerBindingV1, reviewed_batch


class OwnerBindingTest(unittest.TestCase):
    def setUp(self):
        self.first = OwnerBindingV1("tenant-a", "subject-a", "account-a", "same@example.invalid", "a" * 64)
        self.second = OwnerBindingV1("tenant-b", "subject-a", "account-b", "same@example.invalid", "b" * 64)

    def test_exact_identity_and_duplicate_address(self):
        self.assertEqual(reviewed_batch((self.second, self.first)), (self.first, self.second))

    def test_ambiguous_ownership_and_identity(self):
        for other in (
            self.first,
            replace(self.first, scope="c" * 64),
            replace(self.second, scope=self.first.scope),
            replace(self.second, account_id=self.first.account_id),
        ):
            with self.subTest(other=type(other).__name__), self.assertRaises(ValueError):
                reviewed_batch((self.first, other))

    def test_malformed_or_unreviewed(self):
        for invalid in (
            replace(self.first, tenant=" "),
            replace(self.first, subject="actor\n"),
            replace(self.first, account_id=""),
            replace(self.first, address="not-an-address"),
            replace(self.first, address="@example.invalid"),
            replace(self.first, address="bad name@example.invalid"),
            replace(self.first, scope="A" * 64),
            replace(self.first, scope="a" * 63),
            replace(self.first, scope=None),
        ):
            with self.subTest(field_type=type(invalid).__name__), self.assertRaises(ValueError):
                reviewed_batch((invalid,))
        for invalid in ([], (), [self.first], (object(),), (self.first,) * 1001):
            with self.assertRaises(ValueError):
                reviewed_batch(invalid)


if __name__ == "__main__":
    unittest.main()
