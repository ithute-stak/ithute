"""Exact integer/Decimal parity; no HTTP or financial action."""
from decimal import Decimal
from types import SimpleNamespace
import unittest

from ithute_document_engine.amounts import calculate_totals


def fixture(kind="quotation", tax="15.00", lines=(("12.50", 2, False),("0.05", 1, False))):
    return SimpleNamespace(kind=kind,tax=tax,items=[SimpleNamespace(price=p,quantity=q,deduction=d)
                                                 for p,q,d in lines])


class QuoteAmountsTests(unittest.TestCase):
    def test_exact_rounding_of_total_tax_once(self):
        self.assertEqual(calculate_totals(fixture()),dict(gross=Decimal("25.05"),
            deductions=Decimal("0.00"),tax=Decimal("3.76"),total=Decimal("28.81")))
        value=calculate_totals(fixture(tax="50",lines=(("0.01",1,False),)))
        self.assertEqual(value["tax"],Decimal("0.01"))
        self.assertEqual(value["total"],Decimal("0.02"))

    def test_largest_supported_single_line_matches_web_bigint(self):
        result=calculate_totals(fixture(tax="100",lines=(("999999999.99",99999,False),)))
        self.assertEqual(result["total"],Decimal("199997999998000.02"))

    def test_existing_payroll_deductions_and_quantity_only_rules_preserved(self):
        result=calculate_totals(fixture(kind="payslip",tax="0",lines=(("10.50",2,False),("1",2,True))))
        self.assertEqual(result["total"],Decimal("19.00"))
        self.assertEqual(result["deductions"],Decimal("2"))
        self.assertEqual(calculate_totals(fixture(kind="delivery",tax="0",lines=(("0",4,False),)))["total"],Decimal(0))
        with self.assertRaises(ValueError):
            calculate_totals(fixture(kind="receipt",tax="0",lines=(("0",1,False),)))
        with self.assertRaises(ValueError):
            calculate_totals(fixture(kind="payslip",tax="0",lines=(("1",1,True),)))


if __name__=="__main__":unittest.main()
