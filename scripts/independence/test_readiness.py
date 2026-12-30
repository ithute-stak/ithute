"""Validate the reviewed matrix and the per-product 99% threshold."""

import tomllib
import unittest

from check_readiness import ROOT, check, gap_report


class Readiness(unittest.TestCase):
    def setUp(self):
        self.products = list(
            tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
        )

    def review(self, points=159, *, position=0):
        # Every other product has full marks to expose any averaging.
        rows = ["| Product | Points | Readiness | Gap | Evidence |"]
        for index, name in enumerate(self.products):
            total = points if index == position else 160
            percent = {152: "95.0", 158: "98.8", 159: "99.4", 160: "100.0"}[total]
            rows.append(
                f"| [{name}](../../products/{name}/README.md) | {total} | "
                f"{percent}% | {max(0, 159 - total)} | Synthetic case |"
            )
        for start in (1, 9):
            columns = " | ".join(str(i) for i in range(start, start + 8))
            rows.append(f"| Product | {columns} |")
            for index, name in enumerate(self.products):
                scores = [10] * 8
                if index == position and start == 9:
                    scores[-1] = points - 150
                rows.append(f"| {name} | " + " | ".join(map(str, scores)) + " |")
        return "\n".join(rows)

    def test_current_matrix_is_consistent(self):
        # CI checks the data without requiring unfinished products to pass.
        review = ROOT / "docs/product-independence/READINESS.md"
        check(review.read_text(), self.products)

    def test_whole_point_threshold_for_each_product(self):
        for position, product in enumerate(self.products):
            for points in (152, 158, 159, 160):
                with self.subTest(product=product, points=points):
                    expected = [product] if points in (152, 158) else []
                    review = self.review(points, position=position)
                    self.assertEqual(check(review, self.products), expected)

    def test_gap_report_preserves_gates_and_requires_complete_tasks(self):
        rubric = ["## How each score was assigned"]
        rubric += [f"{i}. **Criterion {i}**" for i in range(1, 17)]
        rubric.append("## What would change the current scores")
        rubric += [f"- **{key}** — Verify {key}" for key in self.products]
        key = self.products[0]
        for total in (152, 158, 159, 160):
            review = self.review(total) + "\n" + "\n".join(rubric)
            report = gap_report(review, self.products)
            self.assertIn(f"| {key} | {total} | 0 | {max(0, 159 - total)} |", report)
            self.assertEqual(report.count(" — Verify "), 14)
            if total < 160:
                self.assertIn(f"Criterion 16 ({total - 150}/10)", report)
            self.assertEqual(check(review, self.products), [key] if total < 159 else [])
        for invalid in (
            review.rsplit("\n", 1)[0],
            review + "\n" + rubric[-1],
            review.replace("1. **Criterion 1**", "2. **Duplicate**", 1),
        ):
            with self.assertRaises(ValueError):
                gap_report(invalid, self.products)

    def test_real_gap_report_covers_catalog(self):
        review = (ROOT / "docs/product-independence/READINESS.md").read_text()
        report = gap_report(review, self.products)
        for name in self.products:
            self.assertEqual(report.count(f"| {name} |"), 1)
            self.assertEqual(report.count(f"- **{name}**"), 1)

    def test_inconsistent_evidence_fails(self):
        review = self.review(158)
        for bad in (
            review.replace("98.8%", "99.0%", 1),
            review.replace("| 1 | Synthetic case", "| 0 | Synthetic case", 1),
            review.replace("| 10 | 8 |", "| 10 | 7 |", 1),
            review.rsplit("\n", 1)[0],
            review + "\n" + review.splitlines()[-1],
            review.replace("Synthetic case", "", 1),
        ):
            with self.assertRaises(ValueError):
                check(bad, self.products)
