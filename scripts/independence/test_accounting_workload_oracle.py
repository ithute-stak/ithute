"""Exact arithmetic and scoped independent statement-oracle regression."""
from datetime import date
import unittest

from scripts.independence.accounting_workload_oracle import HISTORY, WINDOWS, model_statement


class AccountingWorkloadOracleTests(unittest.TestCase):
    def test_history_total_and_period_movement_are_distinct(self):
        first, last = date(2027, 1, 1), date(2027, 1, 31)
        self.assertEqual(HISTORY, 128)
        self.assertEqual(len(WINDOWS), 16)
        for lane in (0, 1):
            base = (lane+1)*100
            # Full closed month preserves all historical amounts.
            full = model_statement(f"company-{lane}", lane, first, last)
            self.assertEqual(full["company_id"], f"company-{lane}")
            self.assertEqual(full["currency"], "LSL")
            self.assertEqual(full["assets_minor"], str(128*base+8128))
            self.assertEqual(full["profit_minor"], full["assets_minor"])
            # 5 journals fall on day 1; all later windows start after that.
            first_day = model_statement(f"company-{lane}", lane, first, first)
            self.assertEqual(first_day["profit_minor"], str(5*base+310))
            remaining = model_statement(f"company-{lane}", lane, date(2027,1,2), last)
            self.assertEqual(remaining["assets_minor"], full["assets_minor"])
            self.assertEqual(int(remaining["profit_minor"])+int(first_day["profit_minor"]),
                             int(full["profit_minor"]))

    def test_approved_only_exact_receipts_and_tenant_specific_amount(self):
        for lane in (0, 1):
            full= model_statement(str(lane), lane, date(2027,1,1), date(2027,2,28),
                                  approved=range(24))
            historical=128*(lane+1)*100+8128
            reviewed=23*(lane+1)*1000+299+9007199254740993
            self.assertEqual(full["profit_minor"], str(historical+reviewed))
            self.assertEqual(full["assets_minor"], str(historical+reviewed))
            self.assertEqual(full["unclosed_earnings_minor"], full["assets_minor"])
            future= model_statement(str(lane), lane, date(2027,2,1), date(2027,2,28),
                                    approved=range(24))
            self.assertEqual(future["income_minor"], str(reviewed))
            self.assertEqual(future["assets_minor"], full["assets_minor"])
            self.assertEqual(future["expenses_minor"], "0")
            self.assertEqual(future["liabilities_minor"], "0")
            self.assertEqual(future["equity_minor"], "0")
            no_approval= model_statement(str(lane), lane, date(2027,2,1), date(2027,2,28))
            self.assertEqual(no_approval["profit_minor"], "0")
            self.assertEqual(no_approval["assets_minor"], str(historical))
            large = model_statement(str(lane), lane, date(2027,2,1), date(2027,2,28), approved=[0])
            self.assertEqual(large["profit_minor"], "9007199254740993")

    def test_duplicate_or_out_of_scope_sequence_is_rejected(self):
        for lane, indices in ((0,[0,0]), (0,[24]), (1,[-1]), (2,[0]), (1,[True])):
            with self.assertRaises(ValueError):
                model_statement("company",lane,date(2027,1,1),date(2027,2,28),approved=indices)


if __name__=="__main__":
    unittest.main()
