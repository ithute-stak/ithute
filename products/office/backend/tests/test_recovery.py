import unittest
from datetime import datetime, timezone

from ithute_office.cloud.recovery import LibraryV1, compare_versions, verify_restore


class OfficeRecovery(unittest.TestCase):
    def setUp(self):
        self.owner = "a" * 64
        self.document = "b" * 32
        self.first = (self.owner, self.document, "docx", 7)
        self.second = ("c" * 64, self.document, "xlsx", 1)
        self.approved = LibraryV1((self.second, self.first))
        stamp = datetime.now(timezone.utc)
        self.rows = [
            (*key, stamp, f"sealed title {n}", f"sealed payload {n}")
            for n, key in enumerate(self.approved.retained())
        ]

    def test_retention_and_same_id_under_two_owners(self):
        self.assertEqual(self.approved.expected(), 2)
        self.assertEqual([r[2] for r in self.rows], [3, 4, 5, 6, 7, 1])
        self.assertEqual(
            compare_versions(self.approved.retained(), self.rows, self.rows), 6
        )
        self.assertNotIn(self.owner, repr(self.approved))

    def test_invalid_or_conflicting_approvals(self):
        for entries in [
            (),
            [self.first],
            (self.first, self.first),
            (self.first, (self.owner, self.document, "pptx", 7)),
            (("bad", self.document, "xlsx", 1),),
            ((self.owner, self.document, "docx", True),),
            ((self.owner, self.document, "docx", 0),),
            ((self.owner, self.document, "pdf", 1),),
        ]:
            with self.assertRaises(ValueError):
                LibraryV1(entries).expected()
        same = object()
        with self.assertRaises(ValueError):
            verify_restore(same, same, self.approved)

    def test_quota_and_upper_revision_bound(self):
        from ithute_office.cloud.store import MAX_DOCUMENTS

        approved = tuple(
            (self.owner, f"{index:032x}", "pptx", 2147483646)
            for index in range(MAX_DOCUMENTS)
        )
        self.assertEqual(LibraryV1(approved).expected(), 1)
        with self.assertRaises(ValueError):
            LibraryV1((*approved, self.first)).expected()
        with self.assertRaises(ValueError):
            LibraryV1(((self.owner, self.document, "docx", 2147483647),)).expected()

    def test_matching_incomplete_copies_are_rejected(self):
        for altered in [
            self.rows[1:],
            self.rows[:-1],
            self.rows + self.rows[-1:],
            self.rows[:2] + self.rows[3:],
        ]:
            with self.assertRaises(ValueError):
                compare_versions(self.approved.retained(), altered, altered)

    def test_owner_and_content_changes_never_return_private_details(self):
        for field in range(7):
            changed = list(self.rows)
            row = list(changed[0])
            row[field] = "private"
            changed[0] = tuple(row)
            with self.assertRaises(ValueError) as error:
                compare_versions(self.approved.retained(), self.rows, changed)
            self.assertNotIn("private", str(error.exception))
            self.assertNotIn(self.owner, str(error.exception))

    def test_reviewed_history_rejects_substitution_in_both_copies(self):
        from datetime import timedelta
        from ithute_office.cloud.recovery import SealedLibraryV1, history_digest

        digest = history_digest(self.approved, iter(self.rows))
        seal = SealedLibraryV1(self.approved, digest)
        seal.validate()
        self.assertNotIn(digest, repr(seal))
        shifted = [
            (*r[:4], r[4].astimezone(timezone(timedelta(hours=2))), *r[5:])
            for r in self.rows
        ]
        self.assertEqual(history_digest(self.approved, shifted), digest)
        for column, replacement in (
            (4, self.rows[0][4] + timedelta(microseconds=1)),
            (5, self.rows[-1][5]),
            (6, self.rows[-1][6]),
        ):
            row = list(self.rows[0])
            row[column] = replacement
            changed = [tuple(row), *self.rows[1:]]
            self.assertEqual(
                compare_versions(self.approved.retained(), changed, changed), 6
            )
            self.assertNotEqual(history_digest(self.approved, changed), digest)
        for rows in (
            self.rows[1:],
            self.rows[::-1],
            self.rows + self.rows[:1],
            [(*self.rows[0][:4], datetime.now(), *self.rows[0][5:]), *self.rows[1:]],
        ):
            with self.assertRaises(ValueError):
                history_digest(self.approved, rows)
        for invalid in (None, "f" * 63, "A" * 64, "private"):
            with self.assertRaises(ValueError):
                SealedLibraryV1(self.approved, invalid).validate()

    def test_ciphertext_history_v1_format_and_quota(self):
        from ithute_office.cloud.recovery import history_digest
        from ithute_office.cloud.store import MAX_DOCUMENTS, KEEP

        stamp = datetime(2026, 1, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
        library = LibraryV1(((self.owner, self.document, "docx", 1),))
        row = (
            self.owner,
            self.document,
            1,
            "docx",
            stamp,
            "opaque title",
            "opaque payload",
        )
        self.assertEqual(
            history_digest(library, (row,)),
            "1a2e917e7cfeeca2051717fa63e9f14399f508c84a04d897fa93cce6369c0127",
        )
        with self.assertRaises(ValueError):
            history_digest(library, ((*row[:2], True, *row[3:]),))

        full = LibraryV1(
            tuple(
                (owner, f"{index:032x}", "pptx", KEEP + 1)
                for owner in (self.owner, self.second[0])
                for index in range(MAX_DOCUMENTS)
            )
        )

        def rows(last):
            for i, key in enumerate(full.retained(), 1):
                yield (
                    *key,
                    stamp,
                    "opaque title",
                    last if i == 2 * MAX_DOCUMENTS * KEEP else "opaque payload",
                )

        self.assertNotEqual(
            history_digest(full, rows("final")), history_digest(full, rows("different"))
        )
