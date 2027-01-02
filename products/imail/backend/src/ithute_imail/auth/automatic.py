from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Response


@dataclass(frozen=True)
class AutomaticLogin:
    Domain: Any
    Mailbox: Any
    call_provider_adjusted_login: Callable
    legacy_external: Any
    provider_detection_payload: Callable
    select: Callable

    def _looks_generated(self, host, domain, role):
        value = (host or "").strip().lower()
        if not value:
            return True
        names = {f"mail.{domain}"}
        if role == "imap":
            names.add(f"imap.{domain}")
        else:
            names.add(f"smtp.{domain}")
        return value in names

    def _provider_adjusted_login(self, payload):
        address = str(payload.address).strip().lower()
        detection = self.provider_detection_payload(address)
        provider = detection["provider"]
        if payload.manual or not detection["detected"]:
            return payload, detection

        domain = address.rsplit("@", 1)[1]
        imap_generated = self._looks_generated(payload.imap_host, domain, "imap")
        smtp_generated = self._looks_generated(payload.smtp_host, domain, "smtp")
        if not (imap_generated and smtp_generated):
            return payload, detection

        adjusted = payload.model_copy(
            update={
                "username": payload.username.strip() or address,
                "imap_host": provider["imap_host"],
                "imap_port": provider["imap_port"],
                "imap_security": provider["imap_security"],
                "smtp_host": provider["smtp_host"],
                "smtp_port": provider["smtp_port"],
                "smtp_security": provider["smtp_security"],
            }
        )
        return adjusted, detection

    def provider_detect(self, address):
        try:
            return self.provider_detection_payload(address)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    def automatic_login(self, payload, request, response, db):
        """Route hosted addresses locally before doing any external discovery."""
        address = str(payload.address).strip().lower()
        domain = address.rsplit("@", 1)[1].encode("idna").decode("ascii")
        if db.scalar(
            self.select(self.Domain.id).where(
                self.Domain.ascii_name == domain, self.Domain.mail_enabled.is_(True)
            )
        ) or db.scalar(
            self.select(self.Mailbox.id).where(self.Mailbox.address == address)
        ):
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        # Only accept credentials here. The separate manual form owns overrides.
        credentials = self.legacy_external.ExternalLogin(
            address=address, password=payload.password
        )
        try:
            return self.legacy_external.login(credentials, request, response, db)
        except HTTPException as exc:
            if exc.status_code in (401, 422):
                exc.headers = {**(exc.headers or {}), "X-iMail-Setup": "manual"}
            raise

    def smart_login(self, payload, request, response, db):
        adjusted, detection = self.call_provider_adjusted_login(payload)
        result = self.legacy_external.login(adjusted, request, response, db)
        result["provider_detected"] = bool(detection["detected"])
        result["provider"] = detection["provider"]
        return result
