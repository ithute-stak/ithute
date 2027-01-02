"""Business routes. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace
from typing import Annotated
from uuid import UUID as ArchiveId

from fastapi import Cookie, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..business import accounting, workspace as workspace_business


def bind(
    *,
    _scoped_credentials,
    decorate_first_contact_html,
    decorate_first_contact_text,
    get_db,
    imail_accounting=None,
    imail_archive,
    imail_ipay=None,
    imail_payroll_report,
    imail_reminders,
    imail_reports,
    ithute_docs,
    prepare_first_contact,
    record_successful_send,
    router,
    send_rich_message,
    settings,
):
    def _business_service():
        return workspace_business.Workspace(
            scoped_credentials=_scoped_credentials,
            decorate_first_contact_html=decorate_first_contact_html,
            decorate_first_contact_text=decorate_first_contact_text,
            accounting=imail_accounting,
            imail_archive=imail_archive,
            checkout=imail_ipay,
            imail_payroll_report=imail_payroll_report,
            imail_reminders=imail_reminders,
            imail_reports=imail_reports,
            ithute_docs=ithute_docs,
            prepare_first_contact=prepare_first_contact,
            record_successful_send=record_successful_send,
            send_rich_message=send_rich_message,
        )

    @router.post("/business-documents/draft")
    def draft_business_document(
        request: Request,
        payload: ithute_docs.Document,
        response: Response,
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _business_service().draft_business_document(
            request, payload, response, token
        )

    @router.post("/business-documents/render")
    def render_business_document(
        request: Request,
        payload: ithute_docs.Document,
        response: Response,
        db: Session = Depends(get_db),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
        invoice_id: ArchiveId | None = None,
        invoice_revision: int = Query(0, ge=0, lt=2147483647),
        draft_key: str | None = Query(None, pattern="^[0-9a-f]{32}$"),
    ):
        return _business_service().render_business_document(
            request,
            payload,
            response,
            db,
            token,
            invoice_id,
            invoice_revision,
            draft_key,
        )

    def _archive_owner(
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _business_service()._archive_owner(request, response, db, token)

    @router.get("/business-documents/branding")
    def document_branding(
        mailbox=Depends(_archive_owner), db: Session = Depends(get_db)
    ):
        return _business_service().document_branding(mailbox, db)

    @router.post("/business-documents/branding")
    def choose_document_branding(
        choice: imail_archive.BrandChoice,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().choose_document_branding(choice, mailbox, db)

    class ArchiveFilters(BaseModel):
        search: str = Field(default="", max_length=100)
        kind: str = Field(
            default="", pattern="^(|invoice|quotation|receipt|delivery|payslip)$"
        )

    @router.get("/business-documents/archive")
    def list_saved_documents(
        category: imail_archive.Category,
        filters: ArchiveFilters = Depends(),
        offset: int = Query(0, ge=0, le=1000000),
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().list_saved_documents(
            category, filters, offset, mailbox, db
        )

    @router.get("/business-documents/archive/{entry_id}")
    def open_saved_document(
        entry_id: ArchiveId,
        as_template: bool = False,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().open_saved_document(
            entry_id, as_template, mailbox, db
        )

    @router.post("/business-documents/archive")
    def save_document(
        payload: imail_archive.Save,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().save_document(payload, mailbox, db)

    @router.post("/business-documents/payslips/estimate")
    def estimate_payslip(
        payload: imail_archive.MonthlyPayslip,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().estimate_payslip(payload, mailbox, db)

    @router.post("/business-documents/payslips", status_code=201)
    def create_monthly_payslip(
        payload: imail_archive.MonthlyPayslip,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().create_monthly_payslip(payload, mailbox, db)

    @router.post("/business-documents/payslips/report")
    def payroll_report(
        payload: imail_payroll_report.Selection,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().payroll_report(payload, mailbox, db)

    @router.post("/business-documents/payslips/roster")
    def payroll_roster(
        payload: imail_archive.PayrollMonth,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().payroll_roster(payload, mailbox, db)

    @router.post("/business-documents/payslips/review")
    def review_payroll(
        request: Request,
        payload: imail_archive.PayrollReview,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _business_service().review_payroll(request, payload, mailbox, db, token)

    @router.post("/business-documents/payslips/send")
    def send_payroll(
        request: Request,
        payload: imail_archive.PayrollDelivery,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _business_service().send_payroll(request, payload, mailbox, db, token)

    @router.get("/business-documents/invoices")
    def invoice_dashboard(
        mailbox=Depends(_archive_owner), db: Session = Depends(get_db)
    ):
        return _business_service().invoice_dashboard(mailbox, db)

    @router.post("/business-documents/invoices/{entry_id}/reminders")
    def invoice_reminders(
        entry_id: ArchiveId,
        payload: imail_reminders.Preference,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().invoice_reminders(entry_id, payload, mailbox, db)

    def _deliver_receipt(db, mailbox, entry_id, index, address, password, attempt):
        return _business_service()._deliver_receipt(
            db, mailbox, entry_id, index, address, password, attempt
        )

    @router.post("/business-documents/invoices/{entry_id}/payments")
    def record_invoice_payment(
        request: Request,
        response: Response,
        entry_id: ArchiveId,
        payload: imail_archive.Payment,
        db: Session = Depends(get_db),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _business_service().record_invoice_payment(
            request, response, entry_id, payload, db, token
        )

    @router.get("/business-documents/invoices/{entry_id}/receipts/{index}")
    def download_payment_receipt(
        request: Request,
        response: Response,
        entry_id: ArchiveId,
        index: int,
        db: Session = Depends(get_db),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _business_service().download_payment_receipt(
            request, response, entry_id, index, db, token
        )

    @router.post("/business-documents/invoices/{entry_id}/receipts/{index}/email")
    def retry_payment_receipt(
        request: Request,
        response: Response,
        entry_id: ArchiveId,
        index: int,
        attempt: int = Query(ge=0),
        db: Session = Depends(get_db),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
    ):
        return _business_service().retry_payment_receipt(
            request, response, entry_id, index, attempt, db, token
        )

    @router.post("/business-documents/invoices/{entry_id}/reversals")
    def reverse_invoice_payment(
        entry_id: ArchiveId,
        payload: imail_archive.Reversal,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().reverse_invoice_payment(
            entry_id, payload, mailbox, db
        )

    @router.post("/business-documents/invoices/{entry_id}/repeat")
    def repeat_invoice(
        entry_id: ArchiveId,
        payload: imail_archive.Repeat,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().repeat_invoice(entry_id, payload, mailbox, db)

    @router.post("/business-documents/reports")
    def business_report(
        payload: imail_reports.Selection,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().business_report(payload, mailbox, db)

    @router.get("/business-documents/invoices/{entry_id}/credits/{index}")
    def invoice_credit_note(
        entry_id: ArchiveId,
        index: int,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().invoice_credit_note(entry_id, index, mailbox, db)

    @router.get("/business-documents/activity")
    def document_activity(
        offset: int = Query(0, ge=0, le=1000000),
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().document_activity(offset, mailbox, db)

    @router.get("/business-documents/reviews")
    def document_reviews(
        mailbox=Depends(_archive_owner), db: Session = Depends(get_db)
    ):
        return _business_service().document_reviews(mailbox, db)

    @router.post("/business-documents/reviews/{entry_id}/assign")
    def request_document_review(
        entry_id: ArchiveId,
        payload: imail_archive.Assignment,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().request_document_review(
            entry_id, payload, mailbox, db
        )

    @router.get("/business-documents/reviews/{entry_id}/preview")
    def preview_for_review(
        entry_id: ArchiveId,
        revision: int,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().preview_for_review(entry_id, revision, mailbox, db)

    @router.post("/business-documents/reviews/{entry_id}/decision")
    def document_review_decision(
        entry_id: ArchiveId,
        payload: imail_archive.Decision,
        mailbox=Depends(_archive_owner),
        db: Session = Depends(get_db),
    ):
        return _business_service().document_review_decision(
            entry_id, payload, mailbox, db
        )

    invoice_checkout = invoice_checkout_document = None
    if imail_ipay is not None:

        @router.post("/business-documents/invoices/{entry_id}/ipay")
        def invoice_checkout(
            entry_id: ArchiveId,
            payload: imail_ipay.Command,
            mailbox=Depends(_archive_owner),
            db: Session = Depends(get_db),
        ):
            return _business_service().invoice_checkout(entry_id, payload, mailbox, db)

        @router.get("/business-documents/invoices/{entry_id}/ipay/{file_kind}")
        def invoice_checkout_document(
            entry_id: ArchiveId,
            file_kind: imail_ipay.FileKind,
            mailbox=Depends(_archive_owner),
            db: Session = Depends(get_db),
        ):
            return _business_service().invoice_checkout_document(
                entry_id, file_kind, mailbox, db
            )

    accounts_report = accounts_entry = order_pdf = None
    if imail_accounting is not None:

        @router.post("/business-documents/accounts")
        def accounts_report(
            payload: accounting.Period,
            mailbox=Depends(_archive_owner),
            db: Session = Depends(get_db),
        ):
            return _business_service().accounts_report(payload, mailbox, db)

        @router.post("/business-documents/accounts/entries", status_code=201)
        def accounts_entry(
            payload: accounting.Entry,
            mailbox=Depends(_archive_owner),
            db: Session = Depends(get_db),
        ):
            return _business_service().accounts_entry(payload, mailbox, db)

        @router.get("/business-documents/accounts/orders/{entry_id}")
        def order_pdf(
            entry_id: ArchiveId,
            mailbox=Depends(_archive_owner),
            db: Session = Depends(get_db),
        ):
            return _business_service().order_pdf(entry_id, mailbox, db)

    return SimpleNamespace(
        _business_service=_business_service,
        draft_business_document=draft_business_document,
        render_business_document=render_business_document,
        _archive_owner=_archive_owner,
        document_branding=document_branding,
        choose_document_branding=choose_document_branding,
        ArchiveFilters=ArchiveFilters,
        list_saved_documents=list_saved_documents,
        open_saved_document=open_saved_document,
        save_document=save_document,
        estimate_payslip=estimate_payslip,
        create_monthly_payslip=create_monthly_payslip,
        payroll_report=payroll_report,
        payroll_roster=payroll_roster,
        review_payroll=review_payroll,
        send_payroll=send_payroll,
        invoice_dashboard=invoice_dashboard,
        invoice_reminders=invoice_reminders,
        _deliver_receipt=_deliver_receipt,
        record_invoice_payment=record_invoice_payment,
        download_payment_receipt=download_payment_receipt,
        retry_payment_receipt=retry_payment_receipt,
        reverse_invoice_payment=reverse_invoice_payment,
        repeat_invoice=repeat_invoice,
        business_report=business_report,
        invoice_credit_note=invoice_credit_note,
        document_activity=document_activity,
        document_reviews=document_reviews,
        request_document_review=request_document_review,
        preview_for_review=preview_for_review,
        document_review_decision=document_review_decision,
        invoice_checkout=invoice_checkout,
        invoice_checkout_document=invoice_checkout_document,
        accounts_report=accounts_report,
        accounts_entry=accounts_entry,
        order_pdf=order_pdf,
    )
