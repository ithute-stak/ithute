from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from ..inbox.providers import ConnectedMailError


@dataclass(frozen=True)
class ConnectedConfig:
    account_id: str
    address: str
    username: str
    display_name: str
    provider: str
    auth_type: str
    password: str
    access_token: str
    imap_host: str
    imap_port: int
    imap_security: str
    smtp_host: str
    smtp_port: int
    smtp_security: str

    def public_dict(self) -> dict:
        return {
            "id": self.account_id,
            "address": self.address,
            "username": self.username,
            "display_name": self.display_name,
            "provider": self.provider,
            "auth_type": self.auth_type,
            "imap_host": self.imap_host,
            "imap_port": self.imap_port,
            "imap_security": self.imap_security,
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "smtp_security": self.smtp_security,
        }


@dataclass(frozen=True)
class ConnectedCredentials:
    MailOAuthError: type[Exception]
    imap: Callable
    smtp: Callable
    decrypt_secret: Callable
    encrypt_secret: Callable
    refresh_access_token: Callable
    decode_credential: Callable | None = None

    def _decrypt(self, value: str | None) -> str:
        if not value:
            return ""
        try:
            return self.decrypt_secret(value)
        except ValueError as exc:
            raise ConnectedMailError(
                "Stored mail credential could not be decrypted"
            ) from exc

    def _fresh_oauth(self, account: Any, db: Any) -> str:
        access = self._decrypt(account.oauth_access_token_encrypted)
        expires = account.oauth_access_token_expires_at
        now = datetime.now(timezone.utc)
        if access and expires and expires > now + timedelta(minutes=3):
            return access

        refresh = self._decrypt(account.oauth_refresh_token_encrypted)
        if not refresh:
            account.status = "needs_reauth"
            account.last_error = "OAuth authorization needs to be renewed"
            db.commit()
            raise ConnectedMailError(
                "This connected account needs to be authorized again"
            )
        try:
            token = self.refresh_access_token(account.provider, refresh)
        except self.MailOAuthError as exc:
            account.status = "needs_reauth"
            account.last_error = str(exc)[:2000]
            db.commit()
            raise ConnectedMailError(str(exc)) from exc

        access = str(token["access_token"])
        account.oauth_access_token_encrypted = self.encrypt_secret(access)
        account.oauth_refresh_token_encrypted = self.encrypt_secret(
            str(token.get("refresh_token") or refresh)
        )
        account.oauth_access_token_expires_at = token["expires_at"]
        if token.get("scope"):
            account.oauth_scopes_json = list(token["scope"])
        account.status = "active"
        account.last_error = None
        account.last_connected_at = now
        db.commit()
        return access

    def config_for_account(self, account: Any, db: Any) -> ConnectedConfig:
        auth_type = (account.auth_type or "password").lower()
        password = ""
        username = account.address
        access = ""
        if auth_type == "oauth":
            access = self._fresh_oauth(account, db)
        else:
            if self.decode_credential and (
                account.credential_encrypted or ""
            ).startswith("imail1:"):
                username, password = self.decode_credential(account)
            else:
                password = self._decrypt(account.credential_encrypted)
            if not password:
                account.status = "needs_reauth"
                db.commit()
                raise ConnectedMailError(
                    "This connected account needs its password or app password again"
                )
        return ConnectedConfig(
            account_id=str(account.id),
            address=account.address,
            username=username,
            display_name=account.display_name or "",
            provider=account.provider,
            auth_type=auth_type,
            password=password,
            access_token=access,
            imap_host=account.imap_host,
            imap_port=account.imap_port,
            imap_security=account.imap_security,
            smtp_host=account.smtp_host,
            smtp_port=account.smtp_port,
            smtp_security=account.smtp_security,
        )

    def test_account(self, config: ConnectedConfig) -> None:
        imap = self.imap(config)
        try:
            imap.noop()
        finally:
            try:
                imap.logout()
            except Exception:
                pass
        smtp = self.smtp(config)
        try:
            smtp.noop()
        finally:
            try:
                smtp.quit()
            except Exception:
                try:
                    smtp.close()
                except Exception:
                    pass
