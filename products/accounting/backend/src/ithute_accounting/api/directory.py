from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..access.membership import Directory, Scope
from ..companies.model import Company
from ..persistence.models import ChartEntry, Dates
from ..persistence.repository import DatabaseDirectory, transaction


def routes(directory: Directory | DatabaseDirectory, login=None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/accounting")

    def memberships(
        request: Request,
        auth: Annotated[
            HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
        ],
    ) -> tuple[Scope, ...]:
        if login is not None and auth and auth.credentials.startswith("local."):
            if len(request.headers.getlist("authorization")) != 1:
                raise HTTPException(401, "Authentication required")
            session = login.resolve(auth.credentials)
            if session is None:
                raise HTTPException(401, "Authentication required")
            if "accounting.read" not in session.permissions:
                raise HTTPException(403, "Company access required")
            scopes = directory.for_subject(session.subject, session.tenant)
            if not scopes:
                raise HTTPException(403, "Company unavailable")
            return scopes
        scopes = (
            directory.resolve(auth.credentials)
            if auth and len(request.headers.getlist("authorization")) == 1
            else None
        )
        if scopes is None:
            raise HTTPException(
                401, "Authentication required", headers={"WWW-Authenticate": "Bearer"}
            )
        return scopes

    @router.get("/companies")
    def companies(scopes: tuple[Scope, ...] = Depends(memberships)) -> list[Company]:
        return [scope.company for scope in scopes]

    @router.get("/companies/{company_id}")
    def company(
        company_id: UUID, scopes: tuple[Scope, ...] = Depends(memberships)
    ) -> Company:
        for scope in scopes:
            if scope.company.id == company_id:
                return scope.company
        raise HTTPException(404, "Company unavailable")

    @router.get("/companies/{company_id}/accounts")
    def accounts(
        company_id: UUID, scopes: tuple[Scope, ...] = Depends(memberships)
    ) -> list[ChartEntry]:
        scope = next((row for row in scopes if row.company.id == company_id), None)
        if scope is None:
            raise HTTPException(404, "Company unavailable")
        if not isinstance(directory, DatabaseDirectory):
            raise HTTPException(503, "Chart of accounts unavailable")
        try:
            # Recheck the company and grant inside the same transaction as the read.
            with transaction(directory.url, scope) as books:
                return books.accounts()
        except PermissionError:
            raise HTTPException(404, "Company unavailable") from None

    @router.get("/companies/{company_id}/statements")
    def statements(
        company_id: UUID,
        starts: date,
        ends: date,
        scopes: tuple[Scope, ...] = Depends(memberships),
    ) -> dict[str, str]:
        scope = next((row for row in scopes if row.company.id == company_id), None)
        if scope is None:
            raise HTTPException(404, "Company unavailable")
        if ends < starts:
            raise HTTPException(422, "End date precedes start date")
        if not isinstance(directory, DatabaseDirectory):
            raise HTTPException(503, "Statements unavailable")
        try:
            with transaction(directory.url, scope) as books:
                return books.ledger.reports.statements(
                    Dates(starts=starts, ends=ends), scope.company.currency
                )
        except PermissionError:
            raise HTTPException(404, "Company unavailable") from None
        except ArithmeticError:
            raise HTTPException(409, "Statements require reconciliation") from None

    return router
