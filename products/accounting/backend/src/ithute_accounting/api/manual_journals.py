"""Explicitly enabled, local-only, two-line manual journal workflow.

The existing directory token API remains read-only. No provider, event or
external posting adapter is involved; existing ledger SQL owns all mutations.
"""
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from psycopg.errors import CheckViolation, ForeignKeyViolation, InsufficientPrivilege, UniqueViolation
from pydantic import StringConstraints, model_validator

from ..access.membership import Scope
from ..companies.model import Contract
from ..ledger.models import Journal, Line
from ..persistence.repository import DatabaseDirectory, transaction

READ = "accounting.read"
PREPARE = "accounting.journal.prepare"
REVIEW = "accounting.journal.review"
Reference = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Amount = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,18}$")]
Day = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class ManualEntry(Contract):
    reference: Reference
    description: Description
    posted_on: Day
    debit_account: UUID
    credit_account: UUID
    amount_minor: Amount

    @model_validator(mode="after")
    def valid(self):
        date.fromisoformat(self.posted_on)
        if self.debit_account == self.credit_account:
            raise ValueError("Use distinct accounts")
        if int(self.amount_minor) > 9223372036854775807:
            raise ValueError("Amount exceeds integer minor units")
        return self

    def journal(self, currency: str) -> Journal:
        return Journal(
            reference=self.reference, description=self.description,
            posted_on=date.fromisoformat(self.posted_on), currency=currency,
            lines=(
                Line(account_id=self.debit_account, debit_minor=int(self.amount_minor)),
                Line(account_id=self.credit_account, credit_minor=int(self.amount_minor)),
            ),
        )


class Decision(Contract):
    reference: Reference
    decision: Literal["approve", "reject"]
    reason: Description | None = None

    @model_validator(mode="after")
    def valid(self):
        if (self.decision == "reject") != (self.reason is not None):
            raise ValueError("Supply a reason only when rejecting")
        return self


@dataclass(frozen=True)
class Authorised:
    scope: Scope
    prepare: bool
    review: bool


def receipt(books, journal_id, actor: Authorised):
    row = books.ledger.journal(journal_id)
    if (row["kind"] != "manual" or str(row["company_id"]) != str(actor.scope.company.id)
            or row["currency"] != actor.scope.company.currency
            or (not actor.review and row["submitted_by"] != actor.scope.subject)):
        raise LookupError("Journal unavailable")
    lines = row["lines"]
    if (len(lines) != 2 or not lines[0]["debit_minor"] or lines[0]["credit_minor"]
            or lines[1]["debit_minor"] or lines[1]["credit_minor"] != lines[0]["debit_minor"]
            or lines[0]["account_id"] == lines[1]["account_id"]):
        raise LookupError("Journal unavailable")
    return {
        "id": str(row["id"]), "company_id": str(row["company_id"]),
        "reference": row["reference"], "description": row["description"],
        "posted_on": row["posted_on"].isoformat(), "currency": row["currency"],
        "debit_account": str(lines[0]["account_id"]), "credit_account": str(lines[1]["account_id"]),
        "amount_minor": str(lines[0]["debit_minor"]), "status": row["status"],
        "submitted_by": row["submitted_by"], "decided_by": row["decided_by"],
        "rejection": row["rejection"],
    }


def routes(directory: DatabaseDirectory, access) -> APIRouter:
    router = APIRouter(prefix="/api/v1/accounting/companies/{company_id}/manual-journals")

    async def authorise(request: Request, company_id: UUID) -> Authorised:
        # Authenticate through the same installed local product verifier,
        # but never permit file, legacy or directory credentials to write.
        headers = request.headers.getlist("authorization")
        if len(headers) != 1 or not headers[0].partition(" ")[2].startswith("local.accounting."):
            raise HTTPException(401, "Local Accounting authentication required")
        session = await access.authenticate(request)
        if session.tenant != str(company_id):
            raise HTTPException(404, "Company unavailable")
        def permits(permission):
            licence = access.licenses
            # Previously configured access remains unchanged. An explicitly
            # licensed manual-journal feature requires its own mapping.
            licensed = licence is None or (
                (permission == READ or permission in licence.required)
                and licence.permits(session.tenant, permission)
            )
            return permission in session.permissions and licensed
        if not permits(READ):
            raise HTTPException(403, "Access denied")
        scopes = await run_in_threadpool(directory.for_subject, session.subject, session.tenant)
        scope = next((s for s in scopes if s.company.id == company_id), None)
        if scope is None:
            raise HTTPException(404, "Company unavailable")
        role = scope.grant.role
        prepare = permits(PREPARE) and role in {"owner", "admin", "approver", "clerk"}
        review = permits(REVIEW) and role in {"owner", "admin", "approver"}
        if not (prepare or review):
            raise HTTPException(403, "Manual journals unavailable")
        return Authorised(scope, prepare, review)

    Actor = Annotated[Authorised, Depends(authorise)]

    @router.get("/capabilities")
    def capabilities(actor: Actor):
        try:
            with transaction(directory.url, actor.scope) as books:
                return {"company_id": str(actor.scope.company.id), "subject": actor.scope.subject,
                        "prepare": actor.prepare, "review": actor.review,
                        "accounts": [a.model_dump(mode="json") for a in books.accounts()]}
        except PermissionError:
            raise HTTPException(404, "Company unavailable") from None

    @router.get("")
    def lookup(actor: Actor, reference: Annotated[str, Query(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")]):
        try:
            with transaction(directory.url, actor.scope) as books:
                row = books.ledger.manual_reference(reference)
                return receipt(books, row, actor)
        except (PermissionError, LookupError):
            raise HTTPException(404, "Journal unavailable") from None

    @router.post("", status_code=201)
    def prepare(draft: ManualEntry, actor: Actor):
        if not actor.prepare:
            raise HTTPException(403, "Preparation unavailable")
        try:
            with transaction(directory.url, actor.scope) as books:
                journal_id = books.ledger.submit(draft.journal(actor.scope.company.currency))
                return receipt(books, journal_id, actor)
        except (PermissionError, InsufficientPrivilege):
            raise HTTPException(403, "Preparation unavailable") from None
        except (CheckViolation, ForeignKeyViolation, UniqueViolation):
            # Never treat a duplicate reference as a successful submission.
            # The operator must read and compare the exact stored receipt.
            raise HTTPException(409, "Journal could not be prepared") from None

    @router.post("/{journal_id}/decision")
    def decide(journal_id: UUID, decision: Decision, actor: Actor):
        if not actor.review:
            raise HTTPException(403, "Review unavailable")
        try:
            with transaction(directory.url, actor.scope) as books:
                before = receipt(books, journal_id, actor)
                if before["reference"] != decision.reference:
                    raise LookupError("Journal unavailable")
                if before["status"] != "pending" or before["submitted_by"] == actor.scope.subject:
                    raise HTTPException(409, "Independent pending review required")
                # The existing locked decision function rechecks role, pending
                # state, distinct actor, open period and database constraints.
                if decision.decision == "approve":
                    books.ledger.approve(journal_id)
                else:
                    books.ledger.reject(journal_id, decision.reason)
                return receipt(books, journal_id, actor)
        except (PermissionError, LookupError):
            raise HTTPException(404, "Journal unavailable") from None
        except InsufficientPrivilege:
            raise HTTPException(403, "Review unavailable") from None
        except (CheckViolation, ForeignKeyViolation, UniqueViolation):
            raise HTTPException(409, "Journal could not be decided") from None

    return router
