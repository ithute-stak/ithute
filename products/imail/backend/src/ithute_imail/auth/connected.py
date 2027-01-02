from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import HTTPException
from fastapi.responses import RedirectResponse

from ..compose.markup import WebmailError
from ..inbox.providers import ConnectedMailError, ExternalWebmailError


@dataclass(frozen=True)
class ConnectedAccounts:
    ConnectedMailAccount: Any
    IntegrityError: type[Exception]
    MailOAuthError: type[Exception]
    Mailbox: Any
    MailboxStatus: Any
    failure: Callable
    begin_oauth: Callable
    config_for_account: Callable
    connected_test: Callable
    consume_state: Callable
    encrypt_secret: Callable
    exchange_code: Callable
    external_session_config: Callable
    migration_provider_key: Callable
    provider_capabilities: Callable
    provider_detection_payload: Callable
    select: Callable
    session_credentials: Callable
    settings: Any
    encode_credential: Callable | None = None

    def _hosted_identity(self, token, db):
        try:
            address, password = self.session_credentials(token or "")
        except WebmailError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        mailbox = db.scalar(
            self.select(self.Mailbox).where(
                self.Mailbox.address == address.lower(),
                self.Mailbox.status == self.MailboxStatus.active,
            )
        )
        if mailbox is None:
            raise HTTPException(
                status_code=401, detail="Sign in to an active Ithute-hosted mailbox"
            )
        return mailbox, password

    def _account(self, db, mailbox, account_id):
        item = db.get(self.ConnectedMailAccount, account_id)
        if item is None or item.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Connected account not found")
        return item

    def _account_payload(self, item):
        return {
            "id": str(item.id),
            "provider": item.provider,
            "address": item.address,
            "display_name": item.display_name,
            "auth_type": item.auth_type,
            "status": item.status,
            "sync_enabled": item.sync_enabled,
            "imap_host": item.imap_host,
            "imap_port": item.imap_port,
            "imap_security": item.imap_security,
            "smtp_host": item.smtp_host,
            "smtp_port": item.smtp_port,
            "smtp_security": item.smtp_security,
            "last_connected_at": item.last_connected_at.isoformat()
            if item.last_connected_at
            else None,
            "last_sync_at": item.last_sync_at.isoformat()
            if item.last_sync_at
            else None,
            "last_error": item.last_error,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }

    def connected_capabilities(self, token, db):
        mailbox, _ = self._hosted_identity(token, db)
        return {
            "hosted_mailbox": mailbox.address,
            "oauth": self.provider_capabilities(),
            "features": {
                "persistent_accounts": True,
                "unified_inbox": True,
                "conversation_threads": True,
                "advanced_search": True,
                "snooze": True,
                "migration": getattr(self.settings, "migration_enabled", True),
            },
        }

    def list_connected_accounts(self, token, db):
        mailbox, _ = self._hosted_identity(token, db)
        rows = db.scalars(
            self.select(self.ConnectedMailAccount)
            .where(self.ConnectedMailAccount.mailbox_id == mailbox.id)
            .order_by(self.ConnectedMailAccount.created_at.asc())
        ).all()
        return {
            "hosted": {
                "address": mailbox.address,
                "display_name": mailbox.display_name or "",
                "type": "hosted",
            },
            "items": [self._account_payload(row) for row in rows],
        }

    def remember_external_session(self, payload, external_token, hosted_token, db):
        mailbox, _ = self._hosted_identity(hosted_token, db)
        try:
            config = self.external_session_config(external_token or "")
        except ExternalWebmailError as exc:
            raise HTTPException(
                status_code=401, detail="Connect the external mailbox before saving it"
            ) from exc

        try:
            detection = self.provider_detection_payload(config.address)
            provider = str((detection.get("provider") or {}).get("key") or "custom")
        except ValueError:
            provider = self.migration_provider_key(config.address, config.imap_host)

        existing = db.scalar(
            self.select(self.ConnectedMailAccount).where(
                self.ConnectedMailAccount.mailbox_id == mailbox.id,
                self.ConnectedMailAccount.address == config.address.lower(),
            )
        )
        now = datetime.now(timezone.utc)
        item = existing or self.ConnectedMailAccount(
            tenant_id=mailbox.tenant_id,
            mailbox_id=mailbox.id,
            address=config.address.lower(),
            provider=provider,
            imap_host=config.imap_host,
            imap_port=config.imap_port,
            imap_security=config.imap_security,
            smtp_host=config.smtp_host,
            smtp_port=config.smtp_port,
            smtp_security=config.smtp_security,
        )
        item.display_name = payload.label.strip() or config.display_name
        item.auth_type = "app_password" if provider == "google" else "password"
        if self.encode_credential is not None:
            # A verified replacement must not send a new secret to stale servers.
            item.provider = provider
            for name in (
                "imap_host",
                "imap_port",
                "imap_security",
                "smtp_host",
                "smtp_port",
                "smtp_security",
            ):
                setattr(item, name, getattr(config, name))
            item.oauth_refresh_token_encrypted = None
            item.oauth_access_token_encrypted = None
            item.oauth_access_token_expires_at = None
            item.oauth_scopes_json = []
            item.credential_encrypted = self.encode_credential(config, mailbox.id)
        else:
            item.credential_encrypted = self.encrypt_secret(config.password)
        item.sync_enabled = payload.sync_enabled
        item.status = "active"
        item.last_connected_at = now
        item.last_error = None
        db.add(item)
        try:
            db.commit()
        except self.IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=409, detail="This mailbox is already connected"
            ) from exc
        db.refresh(item)
        return self._account_payload(item)

    def update_connected_account(self, account_id, payload, token, db):
        mailbox, _ = self._hosted_identity(token, db)
        item = self._account(db, mailbox, account_id)
        if payload.display_name is not None:
            item.display_name = " ".join(payload.display_name.split())[:255]
        if payload.sync_enabled is not None:
            item.sync_enabled = payload.sync_enabled
        db.commit()
        return self._account_payload(item)

    def remove_connected_account(self, account_id, token, db):
        mailbox, _ = self._hosted_identity(token, db)
        item = self._account(db, mailbox, account_id)
        db.delete(item)
        db.commit()

    def verify_connected_account(self, account_id, token, db):
        mailbox, _ = self._hosted_identity(token, db)
        item = self._account(db, mailbox, account_id)
        try:
            config = self.config_for_account(item, db)
            self.connected_test(config)
            item.status = "active"
            item.last_connected_at = datetime.now(timezone.utc)
            item.last_error = None
            db.commit()
            return {"ok": True, "account": self._account_payload(item)}
        except ConnectedMailError as exc:
            item.status = "error" if item.status != "needs_reauth" else item.status
            item.last_error = str(exc)[:2000]
            db.commit()
            raise self.failure(exc) from exc

    def start_connected_oauth(self, provider, return_to, token, db):
        mailbox, _ = self._hosted_identity(token, db)
        try:
            return self.begin_oauth(provider, str(mailbox.id), return_to)
        except self.MailOAuthError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    def connected_oauth_callback(self, provider, request, state, code, error, db):
        try:
            state_payload = self.consume_state(state)
            if state_payload.get("provider") != self.provider_config_key(provider):
                raise self.MailOAuthError(
                    "OAuth provider does not match the original request"
                )
            mailbox = db.get(self.Mailbox, UUID(str(state_payload["mailbox_id"])))
            if mailbox is None or mailbox.status != self.MailboxStatus.active:
                raise self.MailOAuthError(
                    "The destination Ithute mailbox is no longer active"
                )
            if error:
                raise self.MailOAuthError(
                    "Authorization was cancelled or rejected by the mail provider"
                )
            result = self.exchange_code(provider, code)
            existing = db.scalar(
                self.select(self.ConnectedMailAccount).where(
                    self.ConnectedMailAccount.mailbox_id == mailbox.id,
                    self.ConnectedMailAccount.address == result["address"],
                )
            )
            item = existing or self.ConnectedMailAccount(
                tenant_id=mailbox.tenant_id,
                mailbox_id=mailbox.id,
                address=result["address"],
                provider=result["provider"],
                imap_host=result["imap_host"],
                imap_port=result["imap_port"],
                imap_security=result["imap_security"],
                smtp_host=result["smtp_host"],
                smtp_port=result["smtp_port"],
                smtp_security=result["smtp_security"],
            )
            if (
                self.encode_credential is not None
                and item.provider != result["provider"]
            ):
                item.oauth_refresh_token_encrypted = None
            item.provider = result["provider"]
            item.display_name = result["display_name"]
            item.auth_type = "oauth"
            item.credential_encrypted = None
            item.oauth_access_token_encrypted = self.encrypt_secret(
                result["access_token"]
            )
            if result["refresh_token"]:
                item.oauth_refresh_token_encrypted = self.encrypt_secret(
                    result["refresh_token"]
                )
            item.oauth_access_token_expires_at = result["expires_at"]
            item.oauth_scopes_json = result["scope"]
            item.imap_host = result["imap_host"]
            item.imap_port = result["imap_port"]
            item.imap_security = result["imap_security"]
            item.smtp_host = result["smtp_host"]
            item.smtp_port = result["smtp_port"]
            item.smtp_security = result["smtp_security"]
            item.status = "active"
            item.sync_enabled = True
            item.last_connected_at = datetime.now(timezone.utc)
            item.last_error = None
            db.add(item)
            db.commit()
            db.refresh(item)
            return_to = str(state_payload.get("return_to") or "/webmail/accounts")
            separator = "&" if "?" in return_to else "?"
            destination = f"{self.settings.frontend_url.rstrip('/')}{return_to}{separator}connected={quote(item.address)}"
            return RedirectResponse(destination, status_code=303)
        except (self.MailOAuthError, ValueError) as exc:
            destination = f"{self.settings.frontend_url.rstrip('/')}/webmail/accounts?oauth_error={quote(str(exc)[:300])}"
            return RedirectResponse(destination, status_code=303)

    def provider_config_key(self, provider):
        key = provider.strip().lower()
        if key in {"google", "gmail", "google-workspace"}:
            return "google"
        if key in {"microsoft", "microsoft365", "office365", "outlook"}:
            return "microsoft"
        return key
