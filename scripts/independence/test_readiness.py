"""Validate the reviewed matrix and the per-product 99% threshold."""

import tomllib
import unittest

from check_readiness import ROOT, check


class Readiness(unittest.TestCase):
    def setUp(self):
        self.products = list(
            tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
        )

    def review(self, first=159):
        # Every other product has full marks to expose any averaging.
        rows = ["| Product | Points | Readiness | Gap | Evidence |"]
        for index, name in enumerate(self.products):
            total = 160 if index else first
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
                if not index and start == 9:
                    scores[-1] = first - 150
                rows.append(f"| {name} | " + " | ".join(map(str, scores)) + " |")
        return "\n".join(rows)

    def test_current_matrix_is_consistent(self):
        # CI checks the data without requiring unfinished products to pass.
        review = ROOT / "docs/product-independence/READINESS.md"
        check(review.read_text(), self.products)

    def test_whole_point_threshold_for_each_product(self):
        for first in (152, 158, 159, 160):
            with self.subTest(first=first):
                expected = self.products[:1] if first in (152, 158) else []
                self.assertEqual(check(self.review(first), self.products), expected)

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
