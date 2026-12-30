"""Check the review's arithmetic and coverage. This never authorizes release."""

import argparse
from html import escape
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[2]
TARGET = 159  # Smallest whole score satisfying points / 160 >= 99%.


def _matrix(text, products):
    catalog = set(products)
    if len(catalog) != 14:
        raise ValueError("Expected 14 distinct products")
    totals = {}
    scores = {product: {} for product in catalog}
    columns = ()
    for line in text.splitlines():
        if not line.startswith("| "):
            continue
        fields = [cell.strip() for cell in line.split("|")[1:-1]]
        label, *values = fields
        if label == "Product":
            columns = tuple(map(int, values)) if values[0].isdigit() else ()
            if columns and columns not in (tuple(range(1, 9)), tuple(range(9, 17))):
                raise ValueError("Unexpected criterion ordering")
            continue
        if label.startswith("---"):
            continue
        if columns:
            if label not in catalog or len(values) != len(columns):
                raise ValueError(f"Invalid evidence row for {label}")
            for criterion, value in zip(columns, values, strict=True):
                if criterion in scores[label] or not re.fullmatch(r"10|[0-9]", value):
                    raise ValueError(
                        f"Duplicate or invalid score for {label} at {criterion}"
                    )
                scores[label][criterion] = int(value)
        else:
            link = re.fullmatch(
                r"\[([a-z_]+)\]\(\.\./\.\./products/\1/README\.md\)", label
            )
            if not link or link[1] not in catalog or link[1] in totals:
                raise ValueError(f"Invalid or duplicate summary for {label}")
            total, percentage, gap, evidence = values
            points = int(total)
            expected = (Decimal(points) * 100 / 160).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
            if (
                percentage != f"{expected}%"
                or int(gap) != max(0, TARGET - points)
                or not evidence
            ):
                raise ValueError(f"Inconsistent summary for {link[1]}")
            totals[link[1]] = points
    if set(totals) != catalog:
        raise ValueError("Incomplete catalog coverage")
    for product, row in scores.items():
        if len(row) != 16 or sum(row.values()) != totals[product]:
            raise ValueError(f"Incomplete or inconsistent scores for {product}")
    return totals, scores


def check(text, products):
    totals, _ = _matrix(text, products)
    return sorted(name for name, total in totals.items() if total < TARGET)


def gap_report(text, products):
    """Summarize the review without changing it or treating a build as acceptance."""
    totals, scores = _matrix(text, products)
    names = {}
    tasks = {}
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:]
        if section == "How each score was assigned":
            match = re.match(r"^(\d+)\. \*\*([^*]+)\*\*", line)
            if match:
                number = int(match[1])
                if number in names:
                    raise ValueError("Repeated criterion")
                names[number] = match[2]
        if section == "What would change the current scores":
            match = re.fullmatch(r"- \*\*([^*]+)\*\* — (.+)", line)
            if match:
                key = match[1].lower().replace(" ", "_")
                if key in tasks or not match[2].strip():
                    raise ValueError("Invalid product task")
                tasks[key] = match[2]
    if set(names) != set(range(1, 17)) or set(tasks) != set(totals):
        raise ValueError("Expected a named rubric and one task per product")

    def cell(value):
        return escape(value).replace("|", "&#124;")

    lines = [
        "## Product independence review",
        "",
        "Reviewed points out of 160. A passed test does not assign points. "
        "The gap columns show additional points required per product.",
        "",
        "| Product | Points | To 152 | To 159 | Lowest criteria |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    order = sorted(totals, key=lambda key: (totals[key], key))
    for key in order:
        total = totals[key]
        row = scores[key]
        low = min(row.values())
        weakest = ", ".join(cell(names[i]) for i in sorted(row) if row[i] == low)
        lines.append(
            f"| {key} | {total} | {max(0, 152 - total)} | {max(0, TARGET - total)} "
            f"| {weakest} ({low}/10) |"
        )
    lines.extend(["", "### Evidence to review", ""])
    lines.extend(f"- **{key}** — {cell(tasks[key])}" for key in order)
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--require-target",
        action="store_true",
        help="Fail if any product is below 99 percent (159/160)",
    )
    parser.add_argument(
        "--gaps", action="store_true", help="Print the reviewed per-product gaps as Markdown"
    )
    args = parser.parse_args()
    catalog = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
    review = (ROOT / "docs/product-independence/READINESS.md").read_text()
    below = check(review, catalog)
    if args.gaps:
        print(gap_report(review, catalog))
    else:
        print("Checked 224 scores and 14 product summaries")
        print("Below target:", ", ".join(below) or "none")
    if args.require_target and below:
        raise SystemExit(1)
