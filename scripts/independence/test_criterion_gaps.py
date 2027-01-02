"""The planning register cannot change review scores or omit a product."""

import tomllib
import unittest
from unittest.mock import patch

from scripts.independence import criterion_gaps
from scripts.independence.check_readiness import ROOT, _matrix, check


class CriterionGaps(unittest.TestCase):
    def setUp(self):
        self.catalog = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
        self.review = (ROOT / "docs/product-independence/READINESS.md").read_text()

    def test_every_reviewed_cell_has_one_next_step(self):
        totals, matrix = _matrix(self.review, self.catalog)
        planned, cells = criterion_gaps.read_plan(self.review, self.catalog)
        self.assertEqual(totals, planned)
        self.assertEqual(len(cells), 224)
        for (name, number), cell in cells.items():
            score = matrix[name][number]
            self.assertEqual(score, cell["score"])
            self.assertEqual(min(score + 1, 10), cell["next"])
            self.assertTrue(cell["acceptance"])
            if score == 9:
                self.assertEqual(cell["status"], "external")
            elif score == 10:
                self.assertEqual(cell["status"], "complete")
            elif number == 11 and score == 8:
                self.assertEqual(cell["status"], "mixed")
                self.assertIn("full base wheel closure", cell["acceptance"])
                self.assertIn("independently accepted release artifact", cell["acceptance"])
        self.assertEqual(check(self.review, self.catalog), sorted(n for n, p in totals.items() if p < 159))

    def test_missing_workflow_is_rejected(self):
        product = next(iter(self.catalog))
        incomplete = dict(criterion_gaps.PRODUCTS)
        del incomplete[product]
        with patch.object(criterion_gaps, "PRODUCTS", incomplete):
            with self.assertRaises(ValueError):
                criterion_gaps.read_plan(self.review, self.catalog)

    def test_register_is_current_and_retains_proposed_not_earned_points(self):
        actual = (ROOT / "docs/product-independence/GAP_REGISTER.md").read_text()
        self.assertEqual(actual, criterion_gaps.render(self.review, self.catalog))
        self.assertIn("not an automatically awarded point", actual)
        self.assertIn("159/160", actual)
        self.assertIn("external", actual)
