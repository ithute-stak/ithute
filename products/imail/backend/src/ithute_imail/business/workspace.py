from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException

from .contracts import Accounting, Checkout


@dataclass(frozen=True)
class Workspace:
    scoped_credentials: Callable
    decorate_first_contact_html: Callable
    decorate_first_contact_text: Callable
    accounting: Accounting | None
    imail_archive: Any
    checkout: Checkout | None
    imail_payroll_report: Any
    imail_reminders: Any
    imail_reports: Any
    ithute_docs: Any
    prepare_first_contact: Callable
    record_successful_send: Callable
    send_rich_message: Callable

    def draft_business_document(self, request, payload, response, token):
        address, _ = self.scoped_credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        payload.reference = payload.reference or "DRAFT"
        try:
            return self.ithute_docs.render(payload, address, draft=True)
        except ValueError as exc:
            raise HTTPException(
                422, detail="Check logo, payment and deductions"
            ) from exc
        except (httpx.HTTPError, RuntimeError) as exc:
            raise HTTPException(503, detail="Cannot verify document totals") from exc

    def render_business_document(
        self,
        request,
        payload,
        response,
        db,
        token,
        invoice_id,
        invoice_revision,
        draft_key,
    ):
        address, _ = self.scoped_credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        try:
            allocate = not payload.reference
            if payload.kind == "invoice":
                if bool(invoice_id) != bool(invoice_revision) or (
                    invoice_id and draft_key
                ):
                    raise HTTPException(422, "Invalid invoice version")
                mailbox = self.imail_archive.owner(db, address)
                saved = self.imail_archive.autosave_invoice(
                    db, mailbox, payload, invoice_id, invoice_revision, draft_key
                )
            elif allocate:
                mailbox = self.imail_archive.owner(db, address)
                payload.reference = self.imail_archive.next_reference(
                    db, mailbox, payload
                )
            result = self.ithute_docs.render(payload, address)
            if payload.kind == "invoice":
                result["invoice_ticket"] = self.imail_archive.invoice_ticket(
                    address, payload, result["pdf_base64"], saved
                )
                result["saved_invoice"] = saved
            if allocate or payload.kind == "invoice":
                db.commit()
            return result
        except ValueError as exc:
            raise HTTPException(
                422, detail="Check logo, payment and deductions"
            ) from exc
        except (httpx.HTTPError, RuntimeError) as exc:
            raise HTTPException(503, detail="Cannot verify document totals") from exc

    def _archive_owner(self, request, response, db, token):
        address, _ = self.scoped_credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        return self.imail_archive.owner(db, address)

    def document_branding(self, mailbox, db):
        return {"profile": self.imail_archive.default_profile(db, mailbox)}

    def choose_document_branding(self, choice, mailbox, db):
        return self.imail_archive.choose_brand(db, mailbox, choice)

    def list_saved_documents(self, category, filters, offset, mailbox, db):
        return self.imail_archive.listing(
            db, mailbox, category, offset, filters.search, filters.kind
        )

    def open_saved_document(self, entry_id, as_template, mailbox, db):
        entry = self.imail_archive.read(db, mailbox, entry_id)
        if as_template and isinstance(entry["data"], self.imail_archive.Document):
            entry["data"] = self.imail_archive.branded_copy(db, mailbox, entry["data"])
        if (
            isinstance(entry["data"], self.imail_archive.Document)
            and entry["data"].kind == "quotation"
        ):
            profile = self.imail_archive.default_profile(
                db, mailbox, entry["data"].company
            )
            if profile and "invoice" in profile["data"].details_by_kind:
                entry["invoice_details"] = profile["data"].details_by_kind["invoice"]
            if profile and "invoice" in profile["data"].layouts:
                entry["invoice_layout"] = profile["data"].design("invoice")
        return entry

    def save_document(self, payload, mailbox, db):
        try:
            return self.imail_archive.save(db, mailbox, payload)
        except ValueError as exc:
            raise HTTPException(422, "Check logo, payment and deductions") from exc
        except (httpx.HTTPError, RuntimeError) as exc:
            raise HTTPException(503, "Cannot verify document totals") from exc

    def estimate_payslip(self, payload, mailbox, db):
        try:
            return self.imail_archive.monthly_payslip(
                db, mailbox, payload, preview=True
            )
        except ValueError as exc:
            raise HTTPException(422, "Check pay items and deductions") from exc

    def create_monthly_payslip(self, payload, mailbox, db):
        try:
            return self.imail_archive.monthly_payslip(db, mailbox, payload)
        except ValueError as exc:
            raise HTTPException(422, "Check salary and deductions") from exc
        except (httpx.HTTPError, RuntimeError) as exc:
            raise HTTPException(503, "Cannot verify payslip totals") from exc

    def payroll_report(self, payload, mailbox, db):
        return self.imail_payroll_report.generate(db, mailbox, payload)

    def payroll_roster(self, payload, mailbox, db):
        return self.imail_archive.payroll_roster(db, mailbox, payload.month)

    def review_payroll(self, request, payload, mailbox, db, token):
        address, _ = self.scoped_credentials(request, token)
        return self.imail_archive.payroll_review(db, mailbox, payload, address)

    def send_payroll(self, request, payload, mailbox, db, token):
        address, password = self.scoped_credentials(request, token)
        marker, event, doc, pdf = self.imail_archive.payroll_review(
            db, mailbox, payload, address
        )
        recipient = event["recipient"]
        try:
            sender, plan = self.prepare_first_contact(
                db, sender_address=address, visible_recipients=[recipient]
            )
            body = (
                f"Dear {doc.party},\n\nPlease find your confidential payslip for {doc.detail} attached."
                f"\n\nKind regards,\n{doc.company}"
            )
            result = self.send_rich_message(
                address,
                password,
                [recipient],
                [],
                [],
                f"Confidential payslip for {doc.detail}",
                self.decorate_first_contact_text(body, plan),
                self.decorate_first_contact_html("", plan),
                attachments=[
                    dict(
                        filename=f"{doc.reference}.pdf",
                        content_type="application/pdf",
                        content_b64=pdf["pdf_base64"],
                    )
                ],
            )
            if result.get("sent") is True:
                self.imail_archive.payroll_sent(db, mailbox, marker, event)
                self.record_successful_send(db, mailbox=sender, recipients=[recipient])
        except Exception:
            db.rollback()
        return {"status": event["status"]}

    def invoice_dashboard(self, mailbox, db):
        return dict(
            self.imail_archive.dashboard(db, mailbox),
            ipay_enabled=self.checkout is not None and self.checkout.available(mailbox),
        )

    def invoice_reminders(self, entry_id, payload, mailbox, db):
        return self.imail_reminders.configure(db, mailbox, entry_id, payload)

    def _deliver_receipt(
        self, db, mailbox, entry_id, index, address, password, attempt
    ):
        row, data, payment = self.imail_archive.receipt_entry(
            db, mailbox, entry_id, index, lock=True
        )
        if (
            payment["receipt_attempt"] != attempt
            or payment["receipt_status"] == "sent"
            or any(p.get("reverses") == payment["receipt"] for p in data["payments"])
        ):
            raise HTTPException(409, "Receipt already handled or payment reversed")
        if payment["receipt_status"] == "sending":
            elapsed = datetime.now(timezone.utc) - datetime.fromisoformat(
                payment["receipt_started"]
            )
            if elapsed.total_seconds() < 300:
                raise HTTPException(409, "Receipt delivery in progress")
        source = self.imail_archive.read(db, mailbox, entry_id)["data"]
        recipient = self.imail_archive.customer_email(db, mailbox, source)
        number = payment["receipt_number"]
        payment["receipt_attempt"] += 1
        payment["receipt_started"] = datetime.now(timezone.utc).isoformat()
        try:
            pdf = self.ithute_docs.payment_receipt(source, address, payment)
        except Exception:
            self.imail_archive.receipt_status(
                db, row, data, payment, "generation_failed"
            )
            return "generation_failed"
        if not recipient:
            self.imail_archive.receipt_status(db, row, data, payment, "no_email")
            return "no_email"
        self.imail_archive.receipt_status(db, row, data, payment, "sending")
        status = "unconfirmed"
        try:
            sender, plan = self.prepare_first_contact(
                db, sender_address=address, visible_recipients=[recipient]
            )
            body = (
                f"Dear {source.party},\n\nThank you for your payment of {source.currency} "
                f"{payment['amount']} towards invoice {source.reference}. "
                f"Your receipt {number} is attached.\n\n"
                f"Balance after this payment: {source.currency} {payment['balance_after']}."
                f"\n\nKind regards,\n{source.company}"
            )
            result = self.send_rich_message(
                address,
                password,
                [recipient],
                [],
                [],
                f"Receipt {number} for invoice {source.reference}",
                self.decorate_first_contact_text(body, plan),
                self.decorate_first_contact_html("", plan),
                attachments=[
                    dict(
                        filename=f"{number}.pdf",
                        content_type="application/pdf",
                        content_b64=pdf["pdf_base64"],
                    )
                ],
            )
            if result.get("sent") is True:
                status = "sent"
                self.record_successful_send(db, mailbox=sender, recipients=[recipient])
        except Exception:
            db.rollback()
        row, data, payment = self.imail_archive.receipt_entry(
            db, mailbox, entry_id, index, lock=True
        )
        if payment["receipt_attempt"] == attempt + 1:
            self.imail_archive.receipt_status(db, row, data, payment, status)
        return status

    def record_invoice_payment(self, request, response, entry_id, payload, db, token):
        address, password = self.scoped_credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        mailbox = self.imail_archive.owner(db, address)
        result = self.imail_archive.record(db, mailbox, entry_id, payload)
        if "receipt_index" in result:
            try:
                result["receipt_status"] = self._deliver_receipt(
                    db, mailbox, entry_id, result["receipt_index"], address, password, 0
                )
            except Exception:
                # The payment is already committed. Never prompt a second payment on a mail error.
                db.rollback()
                result["receipt_status"] = "unconfirmed"
        return result

    def download_payment_receipt(self, request, response, entry_id, index, db, token):
        address, _ = self.scoped_credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        mailbox = self.imail_archive.owner(db, address)
        _, data, payment = self.imail_archive.receipt_entry(
            db, mailbox, entry_id, index
        )
        if any(p.get("reverses") == payment["receipt"] for p in data["payments"]):
            raise HTTPException(409, "Payment reversed")
        source = self.imail_archive.read(db, mailbox, entry_id)["data"]
        pdf = self.ithute_docs.payment_receipt(source, address, payment)
        return {
            "filename": payment["receipt_number"] + ".pdf",
            "content": pdf["pdf_base64"],
        }

    def retry_payment_receipt(
        self, request, response, entry_id, index, attempt, db, token
    ):
        address, password = self.scoped_credentials(request, token)
        response.headers["Cache-Control"] = "private, no-store"
        mailbox = self.imail_archive.owner(db, address)
        return {
            "receipt_status": self._deliver_receipt(
                db, mailbox, entry_id, index, address, password, attempt
            )
        }

    def reverse_invoice_payment(self, entry_id, payload, mailbox, db):
        return self.imail_archive.record(db, mailbox, entry_id, payload)

    def repeat_invoice(self, entry_id, payload, mailbox, db):
        return self.imail_archive.repeat(db, mailbox, entry_id, payload)

    def business_report(self, payload, mailbox, db):
        return self.imail_reports.generate(db, mailbox, payload)

    def invoice_credit_note(self, entry_id, index, mailbox, db):
        return self.imail_reports.credit_note(db, mailbox, entry_id, index)

    def document_activity(self, offset, mailbox, db):
        return self.imail_archive.history(db, mailbox, offset)

    def document_reviews(self, mailbox, db):
        return self.imail_archive.review_queue(db, mailbox)

    def request_document_review(self, entry_id, payload, mailbox, db):
        return self.imail_archive.assign(db, mailbox, entry_id, payload)

    def preview_for_review(self, entry_id, revision, mailbox, db):
        try:
            return self.imail_archive.review_preview(db, mailbox, entry_id, revision)
        except (httpx.HTTPError, RuntimeError) as exc:
            raise HTTPException(503, "Cannot verify totals") from exc

    def document_review_decision(self, entry_id, payload, mailbox, db):
        return self.imail_archive.decide(db, mailbox, entry_id, payload)

    def invoice_checkout(self, entry_id, payload, mailbox, db):
        return self.checkout.execute(db, mailbox, entry_id, payload)

    def invoice_checkout_document(self, entry_id, file_kind, mailbox, db):
        try:
            return self.checkout.document(db, mailbox, entry_id, file_kind)
        except (httpx.HTTPError, RuntimeError) as exc:
            raise HTTPException(503, "Document totals unavailable") from exc

    def accounts_report(self, payload, mailbox, db):
        return self.accounting.generate(db, mailbox, payload)

    def accounts_entry(self, payload, mailbox, db):
        return self.accounting.post(db, mailbox, payload)

    def order_pdf(self, entry_id, mailbox, db):
        return self.accounting.purchase_order(db, mailbox, entry_id)
