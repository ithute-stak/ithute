from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException

from ..inbox.providers import ExternalWebmailError
from .discovery import ExternalSetupError


@dataclass(frozen=True)
class Registration:
    SecurityControlUnavailable: type[Exception]
    client_ip: Callable
    persist_verified_session: Callable
    probe_imap: Callable
    probe_smtp: Callable
    record_auth_failure: Callable
    security_event: Callable
    clear_webmail_login_failures: Callable
    delete_session: Callable
    normalized_config: Callable
    webmail_login_allowed: Callable

    def _setup_error(
        self, message: str, *, authentication_failed: bool = False
    ) -> HTTPException:
        return HTTPException(
            status_code=401 if authentication_failed else 422, detail=message
        )

    def register_verified_external(self, payload, request, db):
        """Remember settings already discovered and verified by iMail.

        The server verifies the exact IMAP and SMTP endpoints once. It does not run
        hostname/port discovery again and does not create a browser/mobile login
        session. Later normal mailbox login uses the remembered profile directly.
        """
        address = str(payload.address).strip().lower()
        client_ip = self.client_ip(request)

        try:
            allowed, retry_after = self.webmail_login_allowed(address, client_ip)
        except self.SecurityControlUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many mailbox sign-in attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        try:
            config = self.normalized_config(
                address=address,
                username=payload.username or address,
                password=payload.password,
                display_name=payload.display_name,
                imap_host=payload.imap_host,
                imap_port=payload.imap_port,
                imap_security=payload.imap_security,
                smtp_host=payload.smtp_host,
                smtp_port=payload.smtp_port,
                smtp_security=payload.smtp_security,
            )
        except ExternalWebmailError as exc:
            self.security_event(
                db,
                request,
                address,
                "security.webmail.external.register.invalid",
                "failed",
            )
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        incoming = self.probe_imap(
            config.imap_host,
            config.imap_port,
            config.imap_security,
            config.username,
            config.password,
        )
        if incoming != "ok":
            auth_failed = incoming == "auth"
            exc = ExternalSetupError(
                "The saved incoming mail settings could not be verified. Check the mailbox password or IMAP settings.",
                authentication_failed=auth_failed,
            )
            if auth_failed:
                self.record_auth_failure(db, request, address, client_ip, exc)
            self.security_event(
                db,
                request,
                address,
                "security.webmail.external.register.imap_failed",
                "failed",
            )
            raise self._setup_error(str(exc), authentication_failed=auth_failed)

        outgoing = self.probe_smtp(
            config.smtp_host,
            config.smtp_port,
            config.smtp_security,
            config.username,
            config.password,
        )
        if outgoing != "ok":
            auth_failed = outgoing == "auth"
            exc = ExternalSetupError(
                "Incoming mail was verified, but the saved outgoing SMTP settings could not be verified.",
                authentication_failed=auth_failed,
            )
            if auth_failed:
                self.record_auth_failure(db, request, address, client_ip, exc)
            self.security_event(
                db,
                request,
                address,
                "security.webmail.external.register.smtp_failed",
                "failed",
            )
            raise self._setup_error(str(exc), authentication_failed=auth_failed)

        # Reuse the existing atomic profile writer, then immediately remove the
        # short-lived session it creates. The long-lived known-account profile does
        # not contain the password; the password exists only in that deleted session.
        token = self.persist_verified_session(config)
        try:
            self.delete_session(token)
            self.clear_webmail_login_failures(address, client_ip)
        except self.SecurityControlUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        self.security_event(
            db,
            request,
            address,
            "security.webmail.external.register.succeeded",
            "succeeded",
        )
        return {
            "known_account": True,
            "address": config.address,
            "verified": True,
        }
