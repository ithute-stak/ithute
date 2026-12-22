"""Fill a blank monthly PAYE schedule from the employer's RSL eTax portal."""
import base64
import re
from collections import Counter
from copy import copy
from decimal import Decimal
from io import BytesIO
from typing import Literal
from zipfile import ZipFile

from fastapi import HTTPException
from pydantic import Field

from app.core.security import hash_token
from app.services import imail_archive as store, imail_payroll_report as payroll, imail_reports

FIELDS = {
    "name": "Employee name", "tin": "Employee TIN", "given": "Given names",
    "surname": "Surname", "number": "Employee number", "basic": "Basic salary",
    "allowances": "Allowances", "other": "Other earnings", "gross": "Gross pay",
    "taxable": "Chargeable income", "paye": "PAYE", "net": "Net pay",
}
ALIASES = {
    "tin": "tin", "taxpayeridentificationnumber": "tin", "employeetin": "tin",
    "employeefullname": "name", "fullname": "name", "nameofemployee": "name",
    "firstname": "given", "firstnames": "given", "lastname": "surname",
    "employeeno": "number", "grossincome": "gross", "grosssalary": "gross",
    "grossremuneration": "gross", "grossmonthlyincome": "gross",
    "taxableincome": "taxable", "taxdeducted": "paye", "payewithheld": "paye",
    "payededucted": "paye", "payasyouearn": "paye",
    **{v.lower().replace(" ", ""): k for k, v in FIELDS.items()},
}


class Selection(store.PayrollMonth):
    output: Literal["screen", "review", "inspect", "fill"] = "screen"
    company: str = Field(default="", max_length=100)
    version: str = Field(default="", max_length=128)
    template: str = Field(default="", max_length=2800000)
    sheet: str = Field(default="", max_length=31)
    header: int = Field(default=0, ge=0, le=50)
    mapping: dict[str, str] = Field(default_factory=dict, max_length=80)


def workbook(encoded):
    from openpyxl import load_workbook

    try:
        data = BytesIO(base64.b64decode(encoded, validate=True))
        with ZipFile(data) as package:
            parts = package.infolist()
            if len(parts) > 200 or sum(i.file_size for i in parts) > 12_000_000:
                raise ValueError()
            for part in parts:
                name = part.filename.lower()
                if any(word in name for word in (".bin", "externallinks/", "embeddings/", "connections.xml")):
                    raise ValueError()
                raw = package.read(part)
                if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                    raise ValueError()
                if name.endswith(".rels") and b"external" in raw.lower():
                    raise ValueError()
        data.seek(0)
        book = load_workbook(data, keep_links=False)
        if not book.worksheets or len(book.worksheets) > 15:
            raise ValueError()
        for sheet in book.worksheets:
            if sheet.max_column > 80 or sheet.max_row > 20000 or sheet.max_row * sheet.max_column > 500000:
                raise ValueError()
            if sheet.protection.sheet:
                raise ValueError()
        return book
    except Exception as exc:
        raise HTTPException(422, "Select a blank, unprotected .xlsx PAYE schedule") from exc


def layout(book, query):
    visible = [s for s in book.worksheets if s.sheet_state == "visible"]
    candidates = []
    for ws in visible:
        if query.sheet and ws.title != query.sheet:
            continue
        for index in ([query.header] if query.header else range(1, min(ws.max_row, 50) + 1)):
            headers = {cell.column_letter: str(cell.value).strip() for cell in ws[index]
                       if cell.value is not None and cell.data_type != "f"}
            if len(headers) < 2:
                continue
            guess = {col: ALIASES.get(re.sub("[^a-z]", "", text.lower()), "")
                     for col, text in headers.items()}
            score = (len(set(guess.values()) - {""}), len(headers))
            candidates.append((score, ws, index, headers, guess))
    if not candidates:
        raise HTTPException(422, "Cannot locate the schedule headers")
    _, ws, index, headers, guess = max(candidates, key=lambda c: c[0])
    return ws, dict(sheets=[s.title for s in visible], sheet=ws.title, header=index,
                    headers=headers, mapping=guess, fields=FIELDS)


def fill(book, ws, info, query, rows):
    mapping = {c: field for c, field in query.mapping.items() if field}
    fields = set(mapping.values())
    if (query.header != info["header"] or query.sheet != ws.title or
            not mapping.keys() <= info["headers"].keys() or not fields <= FIELDS.keys() or
            len(fields) != len(mapping) or "paye" not in fields or
            not fields.intersection({"name", "tin", "surname", "number"}) or
            not fields.intersection({"gross", "taxable", "basic"})):
        raise HTTPException(422, "Check column mapping")
    for field in fields:
        if any(row[field] in (None, "") for row in rows):
            raise HTTPException(422, "Missing " + FIELDS[field])
    first = query.header + 1
    for cells in ws.iter_rows(min_row=first, max_row=ws.max_row):
        if any(c.value is not None and c.data_type != "f" for c in cells):
            raise HTTPException(422, "Use a blank schedule")
    for index, row in enumerate(rows, first):
        for col, field in mapping.items():
            cell = ws[f"{col}{index}"]
            if cell.value is not None or cell.coordinate in ws.merged_cells:
                raise HTTPException(422, "Cannot overwrite formulas or merged cells")
            if index > first and not cell.has_style:
                cell._style = copy(ws[f"{col}{first}"]._style)
            value = row[field]
            cell.value = value
            if isinstance(value, str):
                cell.data_type = "s"
    out = BytesIO()
    book.save(out)
    return imail_reports.file_result(f"PAYE-{query.month}.xlsx", out.getvalue())


def generate(db, mailbox, query):
    if query.output == "inspect":
        return layout(workbook(query.template), query)[1]
    paid, absent = payroll.snapshots(db, mailbox, query.month)
    companies = sorted({doc.company for _, doc in paid} | {emp.company for emp in absent})
    company = query.company or (companies[0] if companies else "")
    if company and company not in companies:
        raise HTTPException(409, "Refresh employer selection")
    rows, warnings = [], []
    for emp, doc in sorted(paid, key=lambda pair: pair[0].number):
        if doc.company != company:
            continue
        if doc.currency != "LSL":
            warnings.append(f"{emp.number}: {doc.currency} excluded. Check conversion separately.")
            continue
        (basic, allowances, other, gross, paye, _, _, net), legacy = payroll.amounts(doc)
        match = re.search(r" · Taxable LSL ([0-9]+\.\d{2}) · PAYE LSL [0-9]+\.\d{2}$", doc.notes)
        taxable = Decimal(match[1]) if match else None
        if not match:
            warnings.append(f"{emp.number}: verify manual PAYE and chargeable income.")
        if legacy:
            warnings.append(f"{emp.number}: check older allowance labels.")
        if emp.name != doc.party:
            warnings.append(f"{emp.number}: name changed since payroll. Verify identity.")
        rows.append(dict(number=emp.number, name=doc.party, tin=emp.tax_tin,
                         given=emp.tax_names, surname=emp.tax_surname, basic=basic,
                         allowances=allowances, other=other, gross=gross, taxable=taxable, paye=paye, net=net))
    warnings.extend(sorted(f"{e.number}: no saved payslip." for e in absent if e.company == company))
    tins = Counter(row["tin"] for row in rows if row["tin"])
    duplicates = any(n > 1 for n in tins.values())
    if duplicates:
        warnings.append("Duplicate employee TIN. Correct the profiles before export.")
    version = hash_token(repr((mailbox, query.month, company, rows, warnings)))
    if query.output == "screen":
        return dict(company=company, companies=companies, version=version, warnings=warnings,
                    gross=f"{sum(r['gross'] for r in rows):.2f}", paye=f"{sum(r['paye'] for r in rows):.2f}",
                    rows=[{k: f"{v:.2f}" if isinstance(v, Decimal) else v for k, v in r.items()} for r in rows])
    if not rows or version != query.version:
        raise HTTPException(409, "Refresh the monthly PAYE review")
    if query.output == "review":
        table = [[r[key] if r[key] is not None else "" for key in FIELDS] for r in rows]
        table.append(["Totals", "", "", "", "", *[sum(r[k] for r in rows) if all(
            r[k] is not None for r in rows) else "" for k in list(FIELDS)[5:]]])
        sections = [("PAYE review", list(FIELDS.values()), [105] * len(FIELDS), table)]
        if warnings:
            sections.append(("Review notes", ["Check before filing"], [450], [[w] for w in warnings]))
        return imail_reports.file_result(f"PAYE-review-{query.month}.xlsx", imail_reports.spreadsheet(
            "Review only - not an RSL upload", f"{company} | {query.month} | LSL", sections))
    if duplicates:
        raise HTTPException(422, "Duplicate TIN")
    book = workbook(query.template)
    ws, info = layout(book, query)
    return fill(book, ws, info, query, rows)
