from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from ..inbox.providers import ExternalWebmailError
from .discovery import ExternalSetupError


@dataclass(frozen=True)
class KnownLogin:
    EXTERNAL_COOKIE: str
    SecurityControlUnavailable: type[Exception]
    client_ip: Callable
    failure: Callable
    record_auth_failure: Callable
    security_event: Callable
    clear_webmail_login_failures: Callable
    connect_known_external_account: Callable
    delete_session: Callable
    settings: Any
    webmail_login_allowed: Callable

    def known_login(self, payload, request, response, db):
        """Fast login for an external mailbox that iMail has verified before.

        This endpoint never performs server discovery. If the mailbox is unknown,
        callers get a quick 404 and can send the user through external setup once.
        """
        address = str(payload.address).strip().lower()
        client_ip = self.client_ip(request)

        try:
            allowed, retry_after = self.webmail_login_allowed(address, client_ip)
        except self.SecurityControlUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if not allowed:
            self.security_event(
                db,
                request,
                address,
                "security.webmail.external.known_login.blocked",
                "rate_limited",
                retry_after,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many mailbox sign-in attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        try:
            result = self.connect_known_external_account(
                address=address, password=payload.password
            )
        except ExternalSetupError as exc:
            if exc.authentication_failed:
                self.record_auth_failure(db, request, address, client_ip, exc)
                self.security_event(
                    db,
                    request,
                    address,
                    "security.webmail.external.known_login.failed",
                    "failed",
                )
            else:
                self.security_event(
                    db,
                    request,
                    address,
                    "security.webmail.external.known_login.unavailable",
                    "failed",
                )
            raise self.failure(exc, 422) from exc
        except ExternalWebmailError as exc:
            self.security_event(
                db,
                request,
                address,
                "security.webmail.external.known_login.unavailable",
                "failed",
            )
            raise self.failure(exc, 422) from exc

        if result is None:
            self.security_event(
                db,
                request,
                address,
                "security.webmail.external.known_login.miss",
                "not_found",
            )
            raise HTTPException(
                status_code=404,
                detail="This mailbox has not been connected to !THUTE Mail before.",
            )

        token = result.token
        try:
            self.clear_webmail_login_failures(address, client_ip)
        except self.SecurityControlUnavailable as exc:
            self.delete_session(token)
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        self.security_event(
            db,
            request,
            address,
            "security.webmail.external.known_login.succeeded",
            "succeeded",
        )
        response.set_cookie(
            self.EXTERNAL_COOKIE,
            token,
            max_age=self.settings.webmail_session_ttl_seconds,
            httponly=True,
            secure=self.settings.cookie_secure,
            samesite=self.settings.cookie_samesite,
            path=getattr(
                self.settings, "external_cookie_path", "/api/v1/webmail/external"
            ),
        )
        return {
            "authenticated": True,
            "known_account": True,
            "provider": "external",
            **result.config.public_dict(),
        }
