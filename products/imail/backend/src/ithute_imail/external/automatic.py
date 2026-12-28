"""External automatic. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    Query,
    Request,
    Response,
)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import automatic as automatic_auth


def bind(
    *, Domain, Mailbox, get_db, legacy_external, provider_detection_payload, settings
):
    router = APIRouter(prefix="/webmail/external", tags=["external-webmail-smart"])
    EXTERNAL_COOKIE = f"{settings.webmail_session_cookie_name}_external"
    HOSTED_COOKIE = settings.webmail_session_cookie_name
    MigrationPhase = Literal["initial", "delta", "final"]

    class WebmailMigrationStart(BaseModel):
        destination_address: str = Field(min_length=3, max_length=320)
        phase: MigrationPhase = "initial"

    def _auth_service():
        return automatic_auth.AutomaticLogin(
            Domain=Domain,
            Mailbox=Mailbox,
            call_provider_adjusted_login=_provider_adjusted_login,
            legacy_external=legacy_external,
            provider_detection_payload=provider_detection_payload,
            select=select,
        )

    def _looks_generated(host: str, domain: str, role: str) -> bool:
        return _auth_service()._looks_generated(host, domain, role)

    def _provider_adjusted_login(
        payload: legacy_external.ExternalLogin,
    ) -> tuple[legacy_external.ExternalLogin, dict]:
        return _auth_service()._provider_adjusted_login(payload)

    @router.get("/provider-detect")
    def provider_detect(address: str = Query(min_length=3, max_length=320)):
        return _auth_service().provider_detect(address)

    @router.post("/auto-session")
    def automatic_login(
        payload: legacy_external.ExternalLogin,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ):
        """Route hosted addresses locally before doing any external discovery."""
        return _auth_service().automatic_login(payload, request, response, db)

    @router.post("/session")
    def smart_login(
        payload: legacy_external.ExternalLogin,
        request: Request,
        response: Response,
        db: Session = Depends(get_db),
    ):
        return _auth_service().smart_login(payload, request, response, db)

    return SimpleNamespace(
        router=router,
        EXTERNAL_COOKIE=EXTERNAL_COOKIE,
        HOSTED_COOKIE=HOSTED_COOKIE,
        MigrationPhase=MigrationPhase,
        WebmailMigrationStart=WebmailMigrationStart,
        _auth_service=_auth_service,
        _looks_generated=_looks_generated,
        _provider_adjusted_login=_provider_adjusted_login,
        provider_detect=provider_detect,
        automatic_login=automatic_login,
        smart_login=smart_login,
    )
