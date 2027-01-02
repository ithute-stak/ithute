"""Bind session tokens to mailbox identity, credential epoch and browser scope."""

import imaplib
from contextvars import ContextVar

from fastapi import HTTPException

from ..auth.accounts import ACCOUNT_COOKIE
from ..auth.registry import AccountRegistry
from ..errors import WebmailError
from ..standalone.runtime import digest

current_request = ContextVar("imail_request")


class BrowserRegistry(AccountRegistry):
    def _key(self, registry):
        request = current_request.get()
        primary = request.cookies.get(COOKIE)
        if not primary:
            raise WebmailError("Primary session required")
        return super()._key(registry) + ":" + digest(primary)

    def list_accounts(self, registry):
        return super().list_accounts(registry) if registry else []


COOKIE = "__Secure-imail"


class Sessions:
    def __init__(self, hosted, identities, redis):
        self.login_provider = None
        self.hosted = hosted
        self.identities = identities
        self.redis = redis
        self.registry = BrowserRegistry(
            lambda: redis, hosted._session_key, digest, self.credentials
        )

    def _stamp(self, token):
        return "imail:principal:" + digest(token)

    def create(self, address, password, *, delegated=None, **options):
        owner = self.identities.active(address)
        if owner is None:
            raise WebmailError("Mailbox authentication failed")
        try:
            token = self.hosted.create_session(address, password, **options)
        except imaplib.IMAP4.abort as exc:
            raise HTTPException(503, "IMAP unavailable") from exc
        except imaplib.IMAP4.error as exc:
            raise WebmailError("Mailbox authentication failed") from exc
        ttl = self.redis.ttl(self.hosted._session_key(token))
        if ttl <= 0:
            raise WebmailError("Session expired")
        stamp = owner.stamp()
        if delegated is not None:
            grant, digest_value = delegated
            if (str(owner.tenant_id), str(owner.id)) != (grant.tenant, grant.subject):
                self.delete(token)
                raise WebmailError("Mailbox authentication failed")
            stamp += "|" + digest_value
        self.redis.set(self._stamp(token), stamp, ex=ttl)
        return token

    def delete(self, token):
        if token:
            self.redis.delete(self._stamp(token))
        self.hosted.delete_session(token)

    def credentials(self, token):
        address, password = self.hosted.session_credentials(token)
        owner = self.identities.active(address)
        stored = self.redis.get(self._stamp(token)) or ""
        stamp, marker, key = stored.partition("|")
        valid = owner is not None and stamp == owner.stamp()
        if valid and marker:
            grant = (
                self.login_provider.resolve_digest(key) if self.login_provider else None
            )
            valid = (
                grant is not None
                and (grant.tenant, grant.subject)
                == (str(owner.tenant_id), str(owner.id))
                and "imail.mailbox" in grant.permissions
            )
        if not valid:
            self.delete(token)
            raise WebmailError("Mailbox session expired")
        return address, password

    def selected(self, token):
        request = current_request.get()
        primary = self.credentials(token)
        selector = request.headers.get("x-imail-account-id")
        if selector is None:
            return primary
        return self.registry.resolve_account(
            request.cookies.get(ACCOUNT_COOKIE, ""), selector
        )

    def resolve(self, request, token):
        try:
            return self.selected(token)
        except WebmailError as exc:
            raise HTTPException(401, "Mailbox session unavailable") from exc
