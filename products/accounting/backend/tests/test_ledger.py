from datetime import date
from unittest import TestCase
from uuid import uuid4

from ithute_accounting.ledger.models import Journal, Line, Rule


class ContractTests(TestCase):
    def test_one_integer_side(self):
        for amount in (-1, 0, 1.1, True, "10", 2**63):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                Line(account_id=uuid4(), debit_minor=amount)
        with self.assertRaises(ValueError):
            Line(account_id=uuid4(), debit_minor=1, credit_minor=1)

    def test_balanced_distinct_lines(self):
        account = uuid4()
        line = Line(account_id=account, debit_minor=100)
        for other in (
            Line(account_id=uuid4(), credit_minor=99),
            Line(account_id=account, credit_minor=100),
        ):
            with self.assertRaises(ValueError):
                Journal(
                    reference="J",
                    description="Check",
                    currency="LSL",
                    posted_on=date(2027, 1, 1),
                    lines=[line, other],
                )

    def test_rule_constraints(self):
        account = uuid4()
        for credit, tax in [(account, None), (uuid4(), uuid4())]:
            with self.assertRaises(ValueError):
                Rule(
                    source="billing",
                    kind="payment",
                    debit=account,
                    credit=credit,
                    tax=tax,
                )
