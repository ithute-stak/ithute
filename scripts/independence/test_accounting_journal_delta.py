from copy import deepcopy
from unittest import TestCase, main

from scripts.independence.accounting_journal_delta import verify_journal_delta


class AccountingJournalDelta(TestCase):
    def setUp(self):
        self.heads = [dict(company_id="A", id="J", status="posted", reference="R",
                           submitted_by="clerk", decided_by="reviewer", decided_at="date")]
        self.lines = [dict(company_id="A", journal_id="J", position=i, account_id=account,
                           debit_minor=amount, credit_minor=100-amount)
                      for i, account, amount in ((1, "cash", 100), (2, "income", 0))]
        pending = dict(self.heads[0], status="pending", decided_by=None, decided_at=None)
        self.audit = [dict(company_id="A", entity="journals", operation="INSERT", actor="clerk",
                           db_actor="books_api", previous=None, state=pending),
                      dict(company_id="A", entity="journals", operation="UPDATE", actor="reviewer",
                           db_actor="books_api", previous=deepcopy(pending), state=deepcopy(self.heads[0]))]
        self.audit.extend(dict(company_id="A", entity="journal_lines", operation="INSERT",
                               actor="clerk", db_actor="books_api", previous=None, state=deepcopy(line))
                          for line in self.lines)
        self.expected = {("A", "J"): dict(header={"status": "posted", "reference": "R",
                                                 "submitted_by": "clerk", "decided_by": "reviewer"},
                                          lines=[{k: v for k, v in line.items() if k not in
                                                  ("company_id", "journal_id", "position")}
                                                 for line in self.lines])}

    def check(self):
        return verify_journal_delta(self.heads, self.lines, self.audit, self.expected)

    def test_exact_reviewed_chain(self):
        self.assertEqual(self.check(), 1)

    def test_reject_wrong_amount_or_missing_line(self):
        self.lines[0]["debit_minor"] = 101
        with self.assertRaisesRegex(ValueError, "committed journal line"):
            self.check()

    def test_reject_duplicate_and_missing_audit(self):
        self.audit.append(deepcopy(self.audit[0]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.check()
        self.audit.pop()
        self.audit.pop()
        with self.assertRaisesRegex(ValueError, "Unexpected journal audit"):
            self.check()

    def test_reject_wrong_actor(self):
        self.audit[1]["actor"] = "clerk"
        with self.assertRaisesRegex(ValueError, "Unexpected audit actor"):
            self.check()

    def test_reject_wrong_previous_audit_even_when_final_row_matches(self):
        self.audit[1]["previous"]["reference"] = "other"
        with self.assertRaisesRegex(ValueError, "does not preserve submitted"):
            self.check()

    def test_exact_rejection_with_unmodified_submitted_state(self):
        self.heads[0].update(status="rejected", rejection="Synthetic reason")
        self.expected[("A", "J")]["header"].update(status="rejected", rejection="Synthetic reason")
        self.audit[0]["state"]["rejection"] = None
        self.audit[1]["previous"]["rejection"] = None
        self.audit[1]["state"] = deepcopy(self.heads[0])
        self.assertEqual(self.check(), 1)
        self.audit[0]["state"]["rejection"] = "Synthetic reason"
        self.audit[1]["previous"]["rejection"] = "Synthetic reason"
        with self.assertRaisesRegex(ValueError, "Pending audit"):
            self.check()

    def test_reject_wrong_company(self):
        self.heads[0]["company_id"] = "B"
        with self.assertRaisesRegex(ValueError, "Unexpected committed journal"):
            self.check()


if __name__ == "__main__":
    main()
