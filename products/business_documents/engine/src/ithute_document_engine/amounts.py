"""Pure document amounts for reviewed, stored offers and verified rendering."""
from decimal import ROUND_HALF_UP, Decimal


def calculate_totals(doc):
    """Deterministic local totals; no provider or accounting action."""
    gross = deductions = Decimal(0)
    for line in doc.items:
        amount = Decimal(line.price) * line.quantity
        if line.deduction:
            deductions += amount
        else:
            gross += amount
    tax = (gross * Decimal(doc.tax) / 100).quantize(
        Decimal(".01"), rounding=ROUND_HALF_UP
    )
    total = gross - deductions + tax
    if total < 0 or (doc.kind == "receipt" and total == 0):
        raise ValueError("Check payment or deductions")
    return {"gross": gross, "deductions": deductions, "tax": tax, "total": total}
