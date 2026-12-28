from datetime import date
from unittest import TestCase
from uuid import uuid4

from ithute_accounting.banking.statements import Statement
from ithute_accounting.cash.models import Movement


class StatementContracts(TestCase):
    header = b"external_id,booked,amount_minor,description\n"

    def parse(self, rows, closing=0):
        return Statement.from_csv(
            self.header + rows,
            account_id=uuid4(),
            currency="LSL",
            reference="Jan",
            starts=date(2027, 1, 1),
            ends=date(2027, 1, 31),
            opening_minor=0,
            closing_minor=closing,
        )

    def test_signed_minor_units(self):
        result = self.parse(
            b'A,2027-01-20,200,Inbound\nB,2027-01-21,-150,"Service, fee"\n', 50
        )
        self.assertEqual(result.rows[1].description, "Service, fee")
        self.assertEqual(result.rows[1].amount_minor, -150)

    def test_reject_ambiguous_or_malformed_data(self):
        for rows in (
            b"X,2027-01-01,1.00,Money",
            b"X,2027-01-01,0,Zero",
            b'X,2027-01-01,100,"incomplete',
            b"X,2027-01-01,100,Extra,column",
            b"X,2027-01-01,100,Deposit\nX,2027-01-01,-100,Duplicate",
            b"X,2027-02-01,100,Later",
            b"X,01/02/2027,100,Ambiguous",
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.parse(rows, 0 if b"Duplicate" in rows or b"Zero" in rows else 100)

    def test_balance_and_required_columns(self):
        with self.assertRaises(ValueError):
            self.parse(b"X,2027-01-01,100,Deposit", 99)
        with self.assertRaises(ValueError):
            Statement.from_csv(b"Date,Amount\n")

    def test_cash_contracts(self):
        book = uuid4()
        for amount, other in (
            (0, uuid4()),
            (True, uuid4()),
            (1.5, uuid4()),
            (-1, uuid4()),
            (100, book),
        ):
            with self.assertRaises(ValueError):
                Movement(
                    reference="T",
                    currency="LSL",
                    description="Transfer",
                    posted_on=date(2027, 1, 1),
                    account_id=book,
                    counterpart_id=other,
                    amount_minor=amount,
                    kind="transfer",
                )
