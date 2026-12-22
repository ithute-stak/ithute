"""Read-only monthly payroll from locked, mailbox-owned employee payslips."""
import re
from decimal import Decimal
from typing import Literal
from uuid import uuid5

from fastapi import HTTPException
from sqlalchemy import select

from app.core.security import decrypt_secret
from app.services import imail_archive as store, imail_reports as reports

COLUMNS = ("Basic", "Allowances", "Other pay", "Gross", "PAYE", "Other ded.", "Deductions", "Net")
NOTE = ("Gross includes allowances and other pay. Deductions include PAYE. "
        "Only saved employee payslips count. Label manual tax PAYE and one-time allowances Allowance.")
LEGACY = " * Older earnings without an allowance label are in Other pay. Check starred payslips."


class Selection(store.PayrollMonth):
    output: Literal["screen", "pdf", "xlsx"] = "screen"
    version: str | None = None


def amounts(doc):
    basic = allowances = other = paye = deductions = Decimal("0.00")
    uncertain = False
    for index, line in enumerate(doc.items):
        value = Decimal(line.price) * line.quantity
        if line.deduction:
            if line.description.casefold() == "tax" or re.search(r"\b(?:p\W*a\W*y\W*e|pay\s+as\s+you\s+earn|income\s+tax)\b", line.description, re.I):
                paye += value
            else:
                deductions += value
        elif index == 0:
            basic += value
        elif (store.allowance_label(line.description) if doc.allowance_indices is None
              else index in doc.allowance_indices):
            allowances += value
        else:
            other += value
            uncertain |= doc.allowance_indices is None
    gross = basic + allowances + other
    total = paye + deductions
    return (basic, allowances, other, gross, paye, deductions, total, gross - total), uncertain


def snapshots(db, mailbox, month):
    c = store.archive.c
    # Include former employees without using current salary, name or tax settings for paid rows.
    employees = {}
    for key, payload in db.execute(select(c.id, c.payload).where(
            c.mailbox_id == mailbox, c.category == "employee")):
        employee = store.Employee.model_validate_json(decrypt_secret(payload))
        employees[uuid5(key, "payslip:" + month)] = (key, employee)
    ids = list(employees)
    paid = []
    for start in range(0, len(ids), 400):
        for key, payload in db.execute(select(c.id, c.payload).where(
                c.mailbox_id == mailbox, c.category == "document", c.id.in_(ids[start:start+400]))):
            employee_id, employee = employees.pop(key)
            doc = store.Document.model_validate_json(decrypt_secret(payload))
            if doc.kind != "payslip" or doc.detail != month or doc.employee_id != employee_id:
                raise HTTPException(409, "Payroll record mismatch")
            paid.append((employee, doc))
    return paid, [e for _, e in employees.values() if e.active]


def records(db, mailbox, month):
    paid, absent = snapshots(db, mailbox, month)
    groups = {}
    legacy = False
    for employee, doc in paid:
        values, uncertain = amounts(doc)
        legacy |= uncertain
        label = f"{employee.number} · {doc.party} · {doc.reference}" + (" *" if uncertain else "")
        groups.setdefault(doc.currency, []).append((label, *values))
    missing = sorted((e.number, e.name) for e in absent)
    return [(currency, sorted(rows)) for currency, rows in sorted(groups.items())], missing, legacy


def generate(db, mailbox, selection):
    month = selection.month
    groups, missing, legacy = records(db, mailbox, month)
    version = store.hash_token(repr((mailbox, month, groups, missing)))
    if selection.version is not None and selection.version != version:
        raise HTTPException(409, "Payroll changed. Refresh before exporting.")
    count = sum(len(rows) for _, rows in groups)
    title = f"Monthly payroll | {month}"
    note = NOTE + (LEGACY if legacy else "")
    subtitle = f"Confidential · {count} payslips · {len(missing)} active employees without a payslip. {note}"
    screen, totals, sections = [], [], []
    widths = [153, 74, 79, 74, 78, 68, 74, 81, 76]
    for currency, rows in groups:
        sums = tuple(sum(col) for col in list(zip(*rows))[1:])
        totals.append((f"{currency} ({len(rows)})", *sums))
        sections.append((f"Employees {currency}", ["Employee / payslip", *COLUMNS], widths, rows))
        screen.append(dict(currency=currency, totals=[f"{n:.2f}" for n in sums],
                           employees=[dict(label=r[0], values=[f"{n:.2f}" for n in r[1:]]) for r in rows]))
    if selection.output == "screen":
        return dict(month=month, count=count, columns=COLUMNS, groups=screen, missing=missing,
                    version=version, note=note)
    sections.insert(0, ("Totals", ["Currency (slips)", *COLUMNS], widths, totals))
    if missing:
        sections.append(("Missing payslips", ["Employee number", "Active employee"], [180, 577], missing))
    renderer = reports.pdf if selection.output == "pdf" else reports.spreadsheet
    content = renderer(title, subtitle, sections)
    return reports.file_result(f"Payroll-{month}.{selection.output}", content)
