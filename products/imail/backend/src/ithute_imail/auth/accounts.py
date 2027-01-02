from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from ..compose.markup import WebmailError

ACCOUNT_COOKIE = "imail_account_registry"


@dataclass(frozen=True)
class HostedAccounts:
    SecurityControlUnavailable: type[Exception]
    WebmailLogin: Callable
    call_authenticate_mailbox: Callable
    client_ip: Callable
    failure: Callable
    mailbox_transport: Callable
    call_scoped_credentials: Callable
    security_event: Callable
    account_registry: Any
    clear_webmail_login_failures: Callable
    create_session: Callable
    delete_session: Callable
    record_webmail_login_failure: Callable
    session_credentials: Callable
    settings: Any
    webmail_login_allowed: Callable

    def _credentials(self, token):
        try:
            return self.session_credentials(token or "")
        except WebmailError as exc:
            raise self.failure(exc, 401) from exc

    def _scoped_credentials(self, request, token):
        """Explicit selector takes precedence; never fall back on invalid scope.

        Kept separate from legacy routes until the full endpoint contract is tested.
        """
        selector = request.headers.get("x-imail-account-id")
        registry = request.cookies.get(ACCOUNT_COOKIE)
        if selector is None and request.headers.get("x-imail-account-request") is None:
            return self._credentials(token)
        self._account_request_guard(request)
        if not selector or not registry:
            raise HTTPException(
                status_code=401, detail="Explicit mailbox account required"
            )
        try:
            return self.account_registry.resolve_account(registry, selector)
        except WebmailError as exc:
            raise HTTPException(
                status_code=401, detail="Mailbox account not authorized"
            ) from exc

    def _authenticate_mailbox(self, payload, request, db):
        address = payload.address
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
                "security.webmail.login.blocked",
                "rate_limited",
                retry_after,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many mailbox login attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )
        transport = self.mailbox_transport(db, address)
        try:
            token = self.create_session(
                address,
                payload.password,
                **transport,
                **({"remember_me": True} if payload.remember_me else {}),
            )
        except WebmailError as exc:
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
                    "security.webmail.login.locked",
                    "failed",
                    self.settings.webmail_login_lock_seconds,
                )
                raise HTTPException(
                    status_code=429,
                    detail="Too many mailbox login attempts. Try again later.",
                    headers={
                        "Retry-After": str(self.settings.webmail_login_lock_seconds)
                    },
                ) from exc
            self.security_event(
                db, request, address, "security.webmail.login.failed", "failed"
            )
            raise self.failure(exc, 401) from exc
        try:
            self.clear_webmail_login_failures(address, client_ip)
        except self.SecurityControlUnavailable as exc:
            self.delete_session(token)
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        try:
            self.security_event(
                db, request, address, "security.webmail.login.succeeded", "succeeded"
            )
        except HTTPException:
            self.delete_session(token)
            raise
        return token

    def login(self, payload, request, response, db):
        token = self.call_authenticate_mailbox(payload, request, db)
        address = payload.address
        # A fresh primary login must not inherit another user's connected accounts.
        if request.cookies.get(ACCOUNT_COOKIE):
            response.delete_cookie(ACCOUNT_COOKIE, path="/api/v1/webmail")
        response.set_cookie(
            self.settings.webmail_session_cookie_name,
            token,
            max_age=(
                30 * 86400
                if payload.remember_me
                else None
                if payload.remember_me is False
                else self.settings.webmail_session_ttl_seconds
            ),
            httponly=True,
            secure=self.settings.cookie_secure,
            samesite=self.settings.cookie_samesite,
            path="/api/v1/webmail",
        )
        return {"authenticated": True, "address": address}

    def _account_request_guard(self, request):
        if request.headers.get("x-imail-account-request") != "1":
            raise HTTPException(
                status_code=403, detail="Account request header required"
            )

    def _add_account(self, payload, request, response, db):
        self._account_request_guard(request)
        registry = request.cookies.get(ACCOUNT_COOKIE)
        created = not registry
        token = self.call_authenticate_mailbox(
            self.WebmailLogin(
                address=payload.address, password=payload.password, remember_me=False
            ),
            request,
            db,
        )
        try:
            if created:
                registry = self.account_registry.create_registry()
            account_id = self.account_registry.register_authenticated_session(
                registry, token
            )
        except WebmailError as exc:
            self.delete_session(token)
            raise self.failure(exc, 401) from exc
        if created:
            response.set_cookie(
                ACCOUNT_COOKIE,
                registry,
                httponly=True,
                secure=self.settings.cookie_secure,
                samesite="strict",
                path="/api/v1/webmail",
            )
        response.headers["Cache-Control"] = "no-store"
        return {"id": account_id, "address": payload.address}

    def _list_accounts(self, request, response):
        self._account_request_guard(request)
        try:
            items = self.account_registry.list_accounts(
                request.cookies.get(ACCOUNT_COOKIE, "")
            )
        except WebmailError as exc:
            raise self.failure(exc, 401) from exc
        response.headers["Cache-Control"] = "no-store"
        return {"items": items}

    def _remove_account(self, account_id, request):
        self._account_request_guard(request)
        try:
            removed = self.account_registry.revoke_account(
                request.cookies.get(ACCOUNT_COOKIE, ""), account_id
            )
        except WebmailError as exc:
            raise self.failure(exc, 401) from exc
        if not removed:
            raise HTTPException(status_code=404, detail="Account not found")
        return {"removed": True}

    def _remove_all_accounts(self, request, response):
        self._account_request_guard(request)
        try:
            self.account_registry.revoke_registry(
                request.cookies.get(ACCOUNT_COOKIE, "")
            )
        except WebmailError as exc:
            raise self.failure(exc, 401) from exc
        response.delete_cookie(ACCOUNT_COOKIE, path="/api/v1/webmail")
        return {"removed": True}

    def session(self, request, token):
        address, _ = self.call_scoped_credentials(request, token)
        return {"authenticated": True, "address": address}

    def logout(self, request, response, token, db):
        address = None
        if token:
            try:
                address, _ = self.session_credentials(token)
            except WebmailError:
                address = None
            try:
                self.delete_session(token)
            except WebmailError as exc:
                raise self.failure(exc) from exc
        if address:
            self.security_event(
                db, request, address, "security.webmail.logout", "succeeded"
            )
        response.delete_cookie(
            self.settings.webmail_session_cookie_name, path="/api/v1/webmail"
        )
        registry = request.cookies.get(ACCOUNT_COOKIE)
        if registry:
            response.delete_cookie(ACCOUNT_COOKIE, path="/api/v1/webmail")
            try:
                self.account_registry.revoke_registry(registry)
            except WebmailError:
                # Expired registries still require clearing both browser cookies.
                pass
