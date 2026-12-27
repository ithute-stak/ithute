"""Corporate ledger. The caller owns the transaction, including the audit record."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from app.models.general_ledger import Account, Journal, Posting
from app.services.finance_audit import log_finance_action
from app.services.finance_periods import ensure_period_open

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9._-]{0,47}$")]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Minor = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]


class Input(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, from_attributes=True
    )


class AccountInput(Input):
    code: Code
    name: str = Field(min_length=1, max_length=160)
    kind: Literal["asset", "liability", "equity", "income", "expense"]
    currency: Currency


class Chart(Input):
    accounts: list[AccountInput] = Field(min_length=1, max_length=500)


class AccountEdit(Input):
    name: str = Field(min_length=1, max_length=160)
    active: bool = Field(strict=True)


class Line(Input):
    account: Code
    debit_minor: Minor = 0
    credit_minor: Minor = 0

    @model_validator(mode="after")
    def one_side(self):
        if bool(self.debit_minor) == bool(self.credit_minor):
            raise ValueError("Each line must have exactly one positive debit or credit")
        return self


class Header(Input):
    reference: str = Field(min_length=1, max_length=160)
    posted_on: date
    description: str = Field(min_length=1, max_length=500)


class Entry(Header):
    currency: Currency
    lines: list[Line] = Field(min_length=2, max_length=500)

    @model_validator(mode="after")
    def balanced(self):
        if len({line.account for line in self.lines}) < 2:
            raise ValueError("At least two distinct accounts are required")
        if sum(line.debit_minor - line.credit_minor for line in self.lines):
            raise ValueError("Debits must equal credits")
        return self


def audit(db, actor, action, resource, key, details):
    log_finance_action(
        db,
        action=f"finance.gl.{action}",
        resource_type=resource,
        resource_id=key,
        actor_user_id=actor,
        metadata=details,
    )


def add_accounts(db: Session, chart: Chart, actor: UUID):
    codes = {item.code for item in chart.accounts}
    if len(codes) != len(chart.accounts) or db.scalar(
        select(Account.code).where(Account.code.in_(codes))
    ):
        raise HTTPException(409, "Account code already exists or is repeated")
    for item in chart.accounts:
        db.add(Account(**item.model_dump()))
        audit(db, actor, "created", "gl_account", item.code, item.model_dump())
    db.flush()


def account_for(db, code, *, lock=False):
    row = db.get(Account, code, with_for_update=lock or None)
    if row is None:
        raise HTTPException(404, "Unknown account")
    return row


def lines_for(db, key):
    rows = db.scalars(
        select(Posting).where(Posting.journal_id == key).order_by(Posting.position)
    )
    return [Line.model_validate(row) for row in rows]


def journal_for(db, key):
    row = db.get(Journal, key)
    if row is None:
        raise HTTPException(404, "Unknown journal")
    return row


def post(db: Session, entry: Entry, actor: UUID, *, original: Journal | None = None):
    """A reference identifies one immutable request. Identical retries are read-only."""
    reversal = original.id if original else None
    existing = db.scalar(select(Journal).where(Journal.reference == entry.reference))
    if existing:
        if (
            existing.reversal_of == reversal
            and existing.posted_on == entry.posted_on
            and existing.description == entry.description
            and existing.currency == entry.currency
            and lines_for(db, existing.id) == entry.lines
        ):
            return existing.id
        raise HTTPException(409, "Reference already used for a different entry")
    if original and (
        original.reversal_of
        or entry.posted_on < original.posted_on
        or db.scalar(select(Journal.id).where(Journal.reversal_of == original.id))
    ):
        raise HTTPException(409, "Invalid reversal date or journal already reversed")
    try:
        ensure_period_open(db, entry.posted_on, operation="journal posting")
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    codes = {line.account for line in entry.lines}
    accounts = db.scalars(
        select(Account)
        .where(Account.code.in_(codes))
        .order_by(Account.code)
        .with_for_update(read=True)
    ).all()
    if len(accounts) != len(codes) or any(
        a.currency != entry.currency or (not a.active and not original)
        for a in accounts
    ):
        raise HTTPException(422, "Check account codes, active status and currency")
    row = Journal(
        **entry.model_dump(exclude={"lines"}),
        actor_id=actor,
        reversal_of=reversal,
        line_count=len(entry.lines),
    )
    db.add(row)
    db.flush()
    for position, line in enumerate(entry.lines, 1):
        db.add(Posting(journal_id=row.id, position=position, **line.model_dump()))
    audit(
        db,
        actor,
        "reversed" if original else "posted",
        "gl_journal",
        row.id,
        {"reference": row.reference, "reversal_of": reversal},
    )
    db.flush()
    return row.id


def reverse(db, key, header, actor):
    original = journal_for(db, key)
    opposite = [
        Line(
            account=line.account,
            debit_minor=line.credit_minor,
            credit_minor=line.debit_minor,
        )
        for line in lines_for(db, key)
    ]
    return post(
        db,
        Entry(**header.model_dump(), currency=original.currency, lines=opposite),
        actor,
        original=original,
    )


def movements(db, code, start, end, offset, limit):
    """Window runs before pagination. Positive balances represent net debits."""
    account = account_for(db, code)
    if end < start:
        raise HTTPException(422, "Invalid date range")
    order = (Journal.posted_on, Journal.created_at, Journal.id, Posting.position)
    delta = Posting.debit_minor - Posting.credit_minor
    history = (
        select(
            Journal.id,
            Journal.reference,
            Journal.description,
            Journal.posted_on,
            Journal.reversal_of,
            Journal.created_at,
            Posting.position,
            Posting.debit_minor,
            Posting.credit_minor,
            func.sum(delta).over(order_by=order).label("balance_minor"),
        )
        .join(Posting, Posting.journal_id == Journal.id)
        .where(Posting.account == code, Journal.posted_on <= end)
        .subquery()
    )
    h = history.c
    # One statement gives opening, closing and page the same snapshot, even on empty pages.
    totals = (
        select(
            func.coalesce(func.sum(delta).filter(Journal.posted_on < start), 0).label(
                "opening"
            ),
            func.coalesce(func.sum(delta), 0).label("closing"),
        )
        .select_from(Journal)
        .join(Posting)
        .where(Posting.account == code, Journal.posted_on <= end)
        .subquery()
    )
    page = (
        select(history)
        .where(h.posted_on >= start)
        .order_by(h.posted_on, h.created_at, h.id, h.position)
        .offset(offset)
        .limit(limit)
        .subquery()
    )
    p = page.c
    result = (
        db.execute(
            select(totals, page)
            .select_from(totals.outerjoin(page, true()))
            .order_by(p.posted_on, p.created_at, p.id, p.position)
        )
        .mappings()
        .all()
    )
    items = []
    for row in result:
        if row["id"] is not None:
            items.append(
                {
                    **{column.key: row[column.key] for column in p},
                    "balance_minor": int(row["balance_minor"]),
                }
            )
    return {
        "account": code,
        "currency": account.currency,
        "opening_minor": int(result[0]["opening"]),
        "closing_minor": int(result[0]["closing"]),
        "items": items,
    }
