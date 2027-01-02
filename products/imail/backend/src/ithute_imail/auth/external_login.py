from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from ..inbox.providers import ExternalWebmailError
from .discovery import ExternalSetupError


@dataclass(frozen=True)
class ExternalLoginFlow:
    EXTERNAL_COOKIE: str
    SecurityControlUnavailable: type[Exception]
    client_ip: Callable
    config: Callable
    failure: Callable
    security_event: Callable
    clear_webmail_login_failures: Callable
    connect_external_account: Callable
    delete_session: Callable
    record_webmail_login_failure: Callable
    settings: Any
    webmail_login_allowed: Callable

    def _record_auth_failure(self, db, request, address, client_ip, exc):
        try:
            _, locked = self.record_webmail_login_failure(address, client_ip)
        except self.SecurityControlUnavailable as control_exc:
            raise HTTPException(
                status_code=503, detail=str(control_exc)
            ) from control_exc
        if locked:
            self.security_event(
                db,
                request,
                address,
                "security.webmail.external.login.locked",
                "failed",
                self.settings.webmail_login_lock_seconds,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many external mailbox sign-in failures. Try again later.",
                headers={"Retry-After": str(self.settings.webmail_login_lock_seconds)},
            ) from exc

    def login(self, payload, request, response, db):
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
                "security.webmail.external.login.blocked",
                "rate_limited",
                retry_after,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many external mailbox connection attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        try:
            result = self.connect_external_account(
                manual=payload.manual or bool(payload.imap_host and payload.smtp_host),
                address=address,
                username=payload.username,
                password=payload.password,
                display_name=payload.display_name,
                imap_host=payload.imap_host,
                imap_port=payload.imap_port,
                imap_security=payload.imap_security,
                smtp_host=payload.smtp_host,
                smtp_port=payload.smtp_port,
                smtp_security=payload.smtp_security,
            )
            token = result.token
            config = result.config
        except ExternalSetupError as exc:
            if exc.authentication_failed:
                self._record_auth_failure(db, request, address, client_ip, exc)
                self.security_event(
                    db,
                    request,
                    address,
                    "security.webmail.external.login.failed",
                    "failed",
                )
            else:
                # Host/port/TLS discovery errors are setup failures, not password
                # failures. Do not poison the mailbox login lockout counter.
                self.security_event(
                    db,
                    request,
                    address,
                    "security.webmail.external.setup.failed",
                    "failed",
                )
            raise self.failure(exc, 422) from exc
        except ExternalWebmailError as exc:
            self.security_event(
                db, request, address, "security.webmail.external.setup.failed", "failed"
            )
            raise self.failure(exc, 422) from exc

        try:
            self.clear_webmail_login_failures(address, client_ip)
        except self.SecurityControlUnavailable as exc:
            self.delete_session(token)
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        self.security_event(
            db,
            request,
            address,
            "security.webmail.external.login.succeeded",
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
            "auto_configured": result.auto_configured,
            **config.public_dict(),
        }

    def session(self, token):
        config = self.config(token)
        return {"authenticated": True, **config.public_dict()}

    def logout(self, response, token):
        if token:
            try:
                self.delete_session(token)
            except ExternalWebmailError as exc:
                raise self.failure(exc) from exc
        response.delete_cookie(
            self.EXTERNAL_COOKIE,
            path=getattr(
                self.settings, "external_cookie_path", "/api/v1/webmail/external"
            ),
        )
