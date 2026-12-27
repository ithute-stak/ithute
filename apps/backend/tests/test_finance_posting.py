from datetime import date
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.v1 import finance as sales
from app.api.v1 import finance_accounting as costs
from app.api.v1 import finance_control as control
from app.api.v1 import finance_documents as docs
from app.db.session import Base
from app.models import (
    AuditLog,
    FinanceAccountingPeriod,
    FinanceCreditNote,
    FinanceDeliveryEvent,
    FinanceInvoice,
    FinanceInvoiceItem,
    FinancePayment,
    FinanceRefund,
)
from app.models.finance_accounting import FinanceBankTransaction, FinanceExpense
from app.models.general_ledger import (
    Account,
    Journal,
    Posting,
    PostingPolicy,
    SourcePosting,
)
from app.services import finance_delivery
from app.services import finance_posting as fp
from app.services import general_ledger as gl


def policy():
    return fp.Policy(
        version=0,
        enabled=True,
        expense_currency="EUR",
        rules=[
            fp.Rule(
                event=event,
                currency="EUR",
                debit=d,
                credit=c,
                tax_account=tax,
                match=match,
            )
            for event, d, c, tax, match in [
                ("invoice", "AR", "SALES", "OUTPUT", ""),
                ("payment", "BANK", "AR", None, ""),
                ("payment", "WALLET", "AR", None, "mobile"),
                ("refund", "AR", "BANK", None, ""),
                ("credit_note", "SALES", "AR", "OUTPUT", ""),
                ("expense", "COST", "BANK", "INPUT", ""),
                ("expense", "VPS", "BANK", "INPUT", "hosting"),
            ]
        ],
    )


@pytest.fixture()
def company(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(
        engine,
        tables=[
            m.__table__
            for m in (
                Account,
                Journal,
                Posting,
                PostingPolicy,
                SourcePosting,
                AuditLog,
                FinanceAccountingPeriod,
                FinanceInvoice,
                FinanceInvoiceItem,
                FinanceDeliveryEvent,
                FinanceCreditNote,
                FinancePayment,
                FinanceRefund,
                FinanceExpense,
                FinanceBankTransaction,
            )
        ],
    )
    monkeypatch.setattr(
        finance_delivery, "ensure_invoice_approved_for_send", lambda *args: None
    )
    monkeypatch.setattr(finance_delivery, "render_invoice_pdf", lambda invoice: b"pdf")
    monkeypatch.setattr(finance_delivery, "build_email_html", lambda invoice: "test")
    monkeypatch.setattr(
        finance_delivery, "send_finance_message", lambda *args, **kwargs: {}
    )
    monkeypatch.setattr(docs, "next_credit_number", lambda db: uuid4().hex)
    with Session(engine, autoflush=False) as db:
        user = SimpleNamespace(id=uuid4())
        for code in ("AR", "BANK", "WALLET", "COST", "VPS", "INPUT", "OUTPUT", "SALES"):
            db.add(Account(code=code, name=code, kind="asset", currency="EUR"))
        invoice = FinanceInvoice(
            invoice_number="EX",
            client_name="Example",
            recipient_email="a@example.com",
            description="Service",
            rate_minor=100,
            subtotal_minor=100,
            total_minor=115,
            tax_minor=15,
            currency="EUR",
            due_date=date.today(),
            email_subject="Sample",
            email_body="Test",
        )
        db.add(invoice)
        db.commit()
        yield db, user, invoice
    engine.dispose()


def issue(db, user, invoice):
    fp.configure(db, policy(), user.id)
    db.commit()
    sales.send_finance_invoice(invoice.id, sales.SendInvoiceRequest(), db, user)


def amounts(db, event, key):
    source = db.get(SourcePosting, (event, key))
    return {
        line.account: line.debit_minor - line.credit_minor
        for line in gl.lines_for(db, source.journal_id)
    }


def test_all_five_sources_and_retries(company):
    db, user, invoice = company
    issue(db, user, invoice)
    sales.send_finance_invoice(
        invoice.id, sales.SendInvoiceRequest(resend=True), db, user
    )
    assert amounts(db, "invoice", invoice.id) == {
        "AR": 115,
        "SALES": -100,
        "OUTPUT": -15,
    }
    payment = sales.record_invoice_payment(
        invoice.id,
        sales.FinancePaymentCreate(
            payment_date=date.today(), amount_minor=90, method="Mobile"
        ),
        db,
        user,
    )
    key = UUID(payment["payment"]["id"])
    assert amounts(db, "payment", key) == {"WALLET": 90, "AR": -90}
    control.create_refund(
        control.RefundCreate(
            payment_id=key, refund_date=date.today(), amount_minor=15, reason="Return"
        ),
        db,
        user,
    )
    refund = db.scalar(select(FinanceRefund))
    assert amounts(db, "refund", refund.id) == {"AR": 15, "BANK": -15}
    credit = docs.create_credit_note(
        invoice.id,
        docs.CreditNoteCreate(amount_minor=23, reason="Adjustment"),
        db,
        user,
    )
    assert amounts(db, "credit_note", UUID(credit["id"])) == {
        "AR": -23,
        "SALES": 20,
        "OUTPUT": 3,
    }
    costs.create_expense(
        costs.ExpenseCreate(
            expense_date=date.today(),
            vendor="Provider",
            category="Hosting",
            amount_minor=70,
            tax_minor=7,
        ),
        db,
        user,
    )
    expense = db.scalar(select(FinanceExpense))
    assert amounts(db, "expense", expense.id) == {"VPS": 70, "INPUT": 7, "BANK": -77}
    fp.apply_event(db, "expense", expense, user.id)
    assert len(db.scalars(select(Journal)).all()) == 5
    with pytest.raises(HTTPException):
        sales.delete_finance_payment(key, db, user)
    with pytest.raises(HTTPException):
        sales.delete_finance_invoice(invoice.id, db, user)
    with pytest.raises(HTTPException):
        sales.cancel_finance_invoice(invoice.id, db, user)
    costs.void_expense(expense.id, db, user)
    undo = db.scalar(select(Journal).where(Journal.reversal_of.is_not(None)))
    assert undo.reversal_of == db.get(SourcePosting, ("expense", expense.id)).journal_id


def test_bank_match_posts_one_payment(company):
    db, user, invoice = company
    issue(db, user, invoice)
    bank = FinanceBankTransaction(
        transaction_date=date.today(), amount_minor=115, fingerprint="example"
    )
    db.add(bank)
    db.commit()
    costs.reconcile_bank_row(
        bank.id, costs.ReconcilePayload(invoice_id=invoice.id), db, user
    )
    assert amounts(db, "payment", bank.matched_payment_id) == {"BANK": 115, "AR": -115}
    with pytest.raises(HTTPException):
        costs.reconcile_bank_row(
            bank.id, costs.ReconcilePayload(invoice_id=invoice.id), db, user
        )
    assert len(db.scalars(select(Journal)).all()) == 2


def test_disabled_no_backfill_and_cancellation(company):
    db, user, invoice = company
    assert not fp.current_policy(db).enabled
    sales.send_finance_invoice(invoice.id, sales.SendInvoiceRequest(), db, user)
    fp.configure(db, policy(), user.id)
    db.commit()
    sales.send_finance_invoice(
        invoice.id, sales.SendInvoiceRequest(resend=True), db, user
    )
    assert not db.scalar(select(Journal))


def test_failure_rolls_back_before_retry(company, monkeypatch):
    db, user, invoice = company

    def fail(*args, **kwargs):
        raise RuntimeError("failed delivery")

    with monkeypatch.context() as patch:
        patch.setattr(finance_delivery, "send_finance_message", fail)
        with pytest.raises(HTTPException):
            issue(db, user, invoice)
    assert not db.scalar(select(Journal))
    assert not db.scalar(select(SourcePosting))
    sales.send_finance_invoice(invoice.id, sales.SendInvoiceRequest(), db, user)
    sales.cancel_finance_invoice(invoice.id, db, user)
    assert len(db.scalars(select(Journal)).all()) == 2


def test_missing_account_stale_version_and_incomplete_rules(company):
    db, user, invoice = company
    config = policy()
    config.rules[0].debit = "MISSING"
    with pytest.raises(HTTPException):
        fp.configure(db, config, user.id)
    with pytest.raises(ValidationError):
        fp.Policy.model_validate(
            {**policy().model_dump(), "rules": policy().rules[:-3]}
        )
    fp.configure(db, policy(), user.id)
    with pytest.raises(HTTPException):
        fp.configure(db, policy(), user.id)
    with pytest.raises(HTTPException):
        sales.record_invoice_payment(
            invoice.id,
            sales.FinancePaymentCreate(amount_minor=5, payment_date=date.today()),
            db,
            user,
        )
    db.rollback()
    assert not db.scalar(select(FinancePayment))


def test_cumulative_credit_rounding(company):
    db, user, invoice = company
    issue(db, user, invoice)
    totals = {}
    for value in (4, 4, 107):
        item = docs.create_credit_note(
            invoice.id,
            docs.CreditNoteCreate(amount_minor=value, reason="Adjustment"),
            db,
            user,
        )
        for code, amount in amounts(db, "credit_note", UUID(item["id"])).items():
            totals[code] = totals.get(code, 0) + amount
    assert totals == {"AR": -115, "OUTPUT": 15, "SALES": 100}


def test_rule_change_does_not_rewrite_history(company):
    db, user, invoice = company
    issue(db, user, invoice)
    old = db.get(SourcePosting, ("invoice", invoice.id))
    saved = fp.current_policy(db)
    saved.rules[1].debit = "WALLET"
    fp.configure(db, saved, user.id)
    db.commit()
    result = sales.record_invoice_payment(
        invoice.id,
        sales.FinancePaymentCreate(amount_minor=115, payment_date=date.today()),
        db,
        user,
    )
    key = UUID(result["payment"]["id"])
    assert amounts(db, "payment", key) == {"WALLET": 115, "AR": -115}
    assert (
        old.policy_version == 1
        and db.get(SourcePosting, ("payment", key)).policy_version == 2
    )
    assert amounts(db, "invoice", invoice.id) == {
        "AR": 115,
        "SALES": -100,
        "OUTPUT": -15,
    }


def test_inactive_account_blocks_send_before_smtp(company, monkeypatch):
    db, user, invoice = company
    fp.configure(db, policy(), user.id)
    db.get(Account, "SALES").active = False
    db.commit()
    monkeypatch.setattr(
        finance_delivery,
        "send_finance_message",
        lambda *args, **kwargs: pytest.fail("unexpected SMTP"),
    )
    with pytest.raises(HTTPException) as exc:
        sales.send_finance_invoice(invoice.id, sales.SendInvoiceRequest(), db, user)
    assert exc.value.status_code == 422
    assert invoice.sent_at is None and not db.scalar(select(Journal))
