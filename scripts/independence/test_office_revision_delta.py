from unittest import TestCase, main

from scripts.independence.office_revision_delta import verify_revision_delta


def row(owner, doc, revision, kind="docx", title="gAAAA-title"):
    return (owner, doc, revision, kind, "fixture", title, "gAAAA-payload")


class RevisionDeltaTest(TestCase):
    def setUp(self):
        self.before = tuple(row(owner, "same", rev)
                            for owner in ("A", "B") for rev in (1, 2))
        self.expected = {("A", "same"): "docx"}
        self.after = self.before[1:] + (row("A", "same", 3),)

    def check(self, after):
        return verify_revision_delta(self.before, after, self.expected, keep=2)

    def test_exact_owner_revision(self):
        self.assertEqual(self.check(self.after), {("A", "same", 3): self.after[-1]})

    def test_reject_wrong_owner_or_missing_row(self):
        for invalid in (self.after[:-1], self.after[:-1] + (row("B", "same", 3),)):
            with self.assertRaisesRegex(ValueError, "Unexpected retained"):
                self.check(invalid)

    def test_reject_mutated_old_ciphertext(self):
        with self.assertRaisesRegex(ValueError, "Existing ciphertext"):
            self.check((row("A", "same", 2, title="gAAAA-different"),) + self.after[1:])

    def test_reject_duplicate_and_wrong_format_and_plaintext(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.check(self.after + (self.after[-1],))
        for invalid in (row("A", "same", 3, kind="xlsx"),
                        row("A", "same", 3, title="plaintext")):
            with self.assertRaisesRegex(ValueError, "Incorrect new"):
                self.check(self.after[:-1] + (invalid,))


if __name__ == "__main__":
    main()
