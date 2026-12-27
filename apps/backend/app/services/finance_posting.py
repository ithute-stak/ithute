"""Map corporate finance events to the GL in the caller's transaction."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import func, select

from app.models.finance import FinanceCreditNote, FinancePayment
from app.models.finance_control import FinanceRefund
from app.models.general_ledger import Account, Journal, PostingPolicy, SourcePosting
from app.services import general_ledger as gl

Event = Literal["invoice", "payment", "expense", "refund", "credit_note"]
PREFIX = "finance:auto:"


class Rule(gl.Input):
    event: Event
    currency: gl.Currency
    debit: gl.Code
    credit: gl.Code
    tax_account: gl.Code | None = None
    # Exact payment/refund method or expense category. Empty selects the fallback.
    match: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def valid(self):
        if self.debit == self.credit or self.tax_account in (self.debit, self.credit):
            raise ValueError("Use distinct posting accounts")
        if self.event in ("payment", "refund") and self.tax_account:
            raise ValueError("Cash movements cannot recognise tax again")
        if self.match and self.event in ("invoice", "credit_note"):
            raise ValueError("Invoice and credit note rules use currency only")
        return self


class Policy(gl.Input):
    version: int = Field(ge=0, strict=True)
    enabled: bool = Field(strict=True)
    # FinanceExpense has no currency field. Never infer it from the first rule.
    expense_currency: gl.Currency | None = None
    rules: list[Rule] = Field(max_length=500)

    @model_validator(mode="after")
    def complete(self):
        keys = {(r.event, r.currency, r.match.casefold()) for r in self.rules}
        if len(keys) != len(self.rules):
            raise ValueError("Duplicate posting rule")
        if self.enabled:
            if (
                not self.expense_currency
                or ("expense", self.expense_currency, "") not in keys
            ):
                raise ValueError("Configure the expense currency and its fallback")
            currencies = {r.currency for r in self.rules if r.event != "expense"}
            if not currencies:
                raise ValueError("Configure invoice and settlement rules")
            for currency in currencies:
                for event in ("invoice", "payment", "refund", "credit_note"):
                    if (event, currency, "") not in keys:
                        raise ValueError(f"Missing {currency} {event} fallback")
        return self

    def resolve(self, event, currency, match):
        rules = {
            r.match.casefold(): r
            for r in self.rules
            if r.event == event and r.currency == currency
        }
        rule = rules.get(match.strip().casefold()) or rules.get("")
        if not rule:
            raise HTTPException(409, f"No posting rule for {event} in {currency}")
        return rule


def current_policy(db):
    row = db.scalar(
        select(PostingPolicy).order_by(PostingPolicy.version.desc()).limit(1)
    )
    if not row:
        return Policy(version=0, enabled=False, rules=[])
    return Policy.model_validate_json(row.settings_json)


def configure(db, policy, actor):
    if current_policy(db).version != policy.version:
        raise HTTPException(409, "Posting rules changed. Refresh before saving.")
    accounts = {
        a.code: a for a in db.scalars(select(Account).with_for_update(read=True))
    }
    for rule in policy.rules:
        for code in filter(None, (rule.debit, rule.credit, rule.tax_account)):
            account = accounts.get(code)
            if (
                not account
                or account.currency != rule.currency
                or (policy.enabled and not account.active)
            ):
                raise HTTPException(
                    422, f"Account {code} missing, inactive or wrong currency"
                )
    saved = policy.model_copy(update={"version": policy.version + 1})
    db.add(
        PostingPolicy(
            version=saved.version, settings_json=saved.model_dump_json(), actor_id=actor
        )
    )
    gl.audit(
        db,
        actor,
        "configured",
        "gl_posting_policy",
        str(saved.version),
        {"enabled": saved.enabled},
    )
    db.flush()
    return saved


def build_lines(rule, gross, tax):
    if gross <= 0 or not 0 <= tax <= gross:
        raise HTTPException(409, "Invalid source amount or tax")
    split = tax if rule.tax_account else 0
    tax_on_credit = rule.event == "invoice"
    debit = gross if tax_on_credit else gross - split
    credit = gross - split if tax_on_credit else gross
    lines = []
    if debit:
        lines.append(gl.Line(account=rule.debit, debit_minor=debit))
    if credit:
        lines.append(gl.Line(account=rule.credit, credit_minor=credit))
    if split:
        lines.append(
            gl.Line(
                account=rule.tax_account,
                debit_minor=0 if tax_on_credit else split,
                credit_minor=split if tax_on_credit else 0,
            )
        )
    return lines


def credit_tax(db, invoice, note):
    # Difference of cumulative rounded shares so full credit clears every minor unit.
    prior = (
        db.scalar(
            select(func.sum(FinanceCreditNote.amount_minor)).where(
                FinanceCreditNote.invoice_id == invoice.id,
                FinanceCreditNote.id != note.id,
            )
        )
        or 0
    )
    total = invoice.total_minor
    if total <= 0 or prior + note.amount_minor > total:
        raise HTTPException(409, "Credit exceeds invoice")

    def share(value):
        return (value * invoice.tax_minor + total // 2) // total

    return share(prior + note.amount_minor) - share(prior)


def apply_event(db, event: Event, row, actor, invoice=None):
    policy = current_policy(db)
    if not policy.enabled:
        return
    existing = db.get(SourcePosting, (event, row.id))
    if existing:
        return existing.journal_id
    if not actor:
        raise HTTPException(
            409, "An accountable user is required for automatic posting"
        )
    tax = 0
    match = ""
    if event == "expense":
        if row.status != "posted":
            return
        currency = policy.expense_currency
        gross = row.amount_minor + row.tax_minor
        tax = row.tax_minor
        match = row.category
        day = row.expense_date
    elif event == "invoice":
        if row.sent_at is not None:
            return  # Resends never backfill earlier periods.
        currency = row.currency
        gross = row.total_minor
        tax = row.tax_minor
        day = datetime.now(UTC).date()
    else:
        if not invoice.sent_at or invoice.status == "cancelled":
            raise HTTPException(409, "Issue the invoice before recording settlements")
        currency = invoice.currency
        gross = row.amount_minor
        if event == "credit_note":
            day = row.created_at.date()
            tax = credit_tax(db, invoice, row)
        else:
            if event == "refund" and row.status != "processed":
                return
            day = row.payment_date if event == "payment" else row.refund_date
            match = row.method
    rule = policy.resolve(event, currency, match)
    reference = f"{PREFIX}{event}:{row.id}"
    if db.scalar(select(Journal.id).where(Journal.reference == reference)):
        raise HTTPException(409, "Reserved journal reference already exists")
    entry = gl.Entry(
        reference=reference,
        posted_on=day,
        currency=currency,
        description=f"{event} {row.id} (policy {policy.version})",
        lines=build_lines(rule, gross, tax),
    )
    key = gl.post(db, entry, actor)
    db.add(
        SourcePosting(
            event=event, source_id=row.id, journal_id=key, policy_version=policy.version
        )
    )
    db.flush()
    return key


def has_posted_children(db, event, row):
    # An older parent can have post-cutover children. Do not cascade-delete them.
    if event == "invoice":
        sources = (
            ("payment", FinancePayment, FinancePayment.invoice_id),
            ("credit_note", FinanceCreditNote, FinanceCreditNote.invoice_id),
            ("refund", FinanceRefund, FinanceRefund.invoice_id),
        )
    else:
        sources = (("refund", FinanceRefund, FinanceRefund.payment_id),)
    return any(
        db.scalar(
            select(SourcePosting.journal_id)
            .where(
                SourcePosting.event == kind,
                SourcePosting.source_id.in_(select(model.id).where(parent == row.id)),
            )
            .limit(1)
        )
        for kind, model, parent in sources
    )


def protect_delete(db, event, row):
    if db.get(SourcePosting, (event, row.id)) or has_posted_children(db, event, row):
        raise HTTPException(
            409,
            "Posted records cannot be deleted. Cancel the invoice or record a refund.",
        )


def undo(db, event, row, actor):
    link = db.get(SourcePosting, (event, row.id))
    if (
        event == "invoice"
        and (row.payments or row.credit_notes)
        and (link or has_posted_children(db, event, row))
    ):
        raise HTTPException(
            409, "Use a credit note for an invoice with financial activity"
        )
    if not link:
        return
    original = gl.journal_for(db, link.journal_id)
    return gl.reverse(
        db,
        original.id,
        gl.Header(
            reference=f"{PREFIX}undo:{event}:{row.id}",
            description=f"Reversal of {event} {row.id}",
            posted_on=original.posted_on,
        ),
        actor,
    )
