"""Opt-in reviewed withdrawal of one account's optional Identity binding.

The existing trusted local unlink operation remains authoritative. This adapter
does not link accounts, create permissions, contact an issuer or issue credentials.
"""
import json
from time import time

from fastapi import Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Column, JSON, MetaData, String, Table, select
from sqlalchemy.exc import SQLAlchemyError
from . import ProductLogin, fingerprint
from .storage import accounts, sessions, check
from ..security.storage import devices
from .withdrawal_policy import (WithdrawalPolicy, HEX, make_review, make_receipt,
                                validate_receipt)

metadata = MetaData(schema="product_login")
receipts = Table(
    "identity_withdrawal_receipts_v1", metadata,
    Column("account", String, primary_key=True),
    Column("tenant", String, nullable=False),
    Column("subject", String, nullable=False),
    Column("receipt", JSON, nullable=False),
)


def initialize(engine):
    """Explicit version-1 setup only, not application-startup DDL."""
    check(engine, "identity")
    with engine.begin() as db:
        receipts.create(db, checkfirst=False)


def _error(status):
    return HTTPException(status, {
        401: "Local session unavailable", 403: "Withdrawal unavailable",
        404: "Withdrawal receipt unavailable", 409: "Review current Identity binding again",
        422: "Exact reviewed request required", 503: "Withdrawal result unavailable",
    }[status], headers={"Cache-Control": "private, no-store"})


class ReviewedWithdrawal:
    def __init__(self, login, policy):
        if (not isinstance(login, ProductLogin) or login.product != "identity"
                or login.identity is None or not isinstance(policy, WithdrawalPolicy)):
            raise ValueError("Trusted local Identity configuration required")
        self.login, self.policy = login, policy
        with login.engine.connect() as db:
            db.execute(select(receipts.c.account).limit(0))

    def install(self, app, access):
        if access._verify is not self.login or access.product != "identity":
            raise ValueError("Wrong withdrawal access")
        login = self.login
        base = "/api/v1/identity/tenants/{tenant_id}/withdrawal"

        def scope(request: Request, response: Response, tenant_id: str,
                  grant=Depends(access.require("identity.manage"))):
            response.headers["Cache-Control"] = "private, no-store"
            token = request.headers["authorization"].partition(" ")[2]
            if (not token.startswith(login.prefix)
                    or not self.policy.permits(grant.tenant, grant.subject)):
                raise _error(403)
            return grant, fingerprint(token)

        def actor(db, ctx):
            grant, key = ctx
            # Lock the same account as trusted provision/change/federation.
            row = db.execute(select(accounts).filter_by(
                tenant=grant.tenant, subject=grant.subject, active=True,
            ).with_for_update()).one_or_none()
            if row is None or not row.salt or not row.digest:
                raise _error(401)
            if login.organisations is not None and not login.organisations.active(db, row.tenant, lock=True):
                raise _error(403)
            # Direct existing grant only; a concurrent role change is not a
            # source of new authority here. Lock current session against logout.
            if ("identity.manage" not in row.permissions
                    or not self.policy.permits(row.tenant, row.subject)
                    or (access.licenses is not None and not access.licenses.permits(row.tenant, "identity.manage"))):
                raise _error(403)
            current = db.execute(select(sessions.c.fingerprint, sessions.c.issuer,
                                        sessions.c.external_id).where(
                sessions.c.account == row.id, sessions.c.fingerprint == key,
                sessions.c.pending_until.is_(None), sessions.c.expires > int(time()),
            ).with_for_update()).one_or_none()
            if current is None:
                raise _error(401)
            if current.issuer is not None or current.external_id is not None:
                raise _error(403)
            if login.security is not None and not db.scalar(
                select(devices.c.id).where(devices.c.account == row.id,
                    devices.c.fingerprint == key, devices.c.method == "password",
                    devices.c.verified == 1)
            ):
                raise _error(403)
            return row

        def history(db, row):
            prior = db.execute(select(receipts).filter_by(account=row.id)).one_or_none()
            if prior is None:
                return None
            if (prior.tenant, prior.subject) != (row.tenant, row.subject):
                raise _error(409)
            try:
                return validate_receipt(prior.receipt, row.tenant, row.subject)
            except ValueError:
                raise _error(409) from None

        def review(db, row):
            if (row.issuer != login.identity.issuer or not row.external_id
                    or history(db, row) is not None):
                raise _error(409)
            keys = list(db.scalars(select(sessions.c.fingerprint).where(
                sessions.c.account == row.id,
                sessions.c.issuer == row.issuer,
                sessions.c.external_id == row.external_id,
            ).limit(257).with_for_update()))
            try:
                return make_review(account=row.id, tenant=row.tenant, subject=row.subject,
                                   issuer=row.issuer, external=row.external_id, sessions=keys)
            except ValueError:
                raise _error(409) from None

        @app.get(base)
        def status(ctx=Depends(scope)):
            try:
                with login.engine.begin() as db:
                    row = actor(db, ctx)
                    prior = history(db, row)
                    return dict(version=1, product="identity", tenant=row.tenant,
                                subject=row.subject, linked=bool(row.issuer or row.external_id),
                                can_withdraw=prior is None and row.issuer == login.identity.issuer
                                             and bool(row.external_id), receipt=prior)
            except SQLAlchemyError:
                raise _error(503) from None

        @app.get(base + "/review")
        def preview(ctx=Depends(scope)):
            try:
                with login.engine.begin() as db:
                    return review(db, actor(db, ctx))
            except SQLAlchemyError:
                raise _error(503) from None

        @app.get(base + "/receipt")
        def read_receipt(review_id: str, ctx=Depends(scope)):
            if not HEX.fullmatch(review_id):
                raise _error(422)
            try:
                with login.engine.begin() as db:
                    row = actor(db, ctx)
                    prior = history(db, row)
                    if prior is None or prior["review"] != review_id:
                        raise _error(404)
                    return prior
            except SQLAlchemyError:
                raise _error(503) from None

        def commit(review_id, ctx):
            try:
                with login.engine.begin() as db:
                    row = actor(db, ctx)
                    prior = history(db, row)
                    if prior is not None:
                        if prior["review"] != review_id:
                            raise _error(409)
                        return prior
                    checked = review(db, row)
                    if checked["review"] != review_id:
                        raise _error(409)
                    # Reuse the existing trusted operation in the caller's
                    # transaction, including pending SSO sessions and Security events.
                    if not login._apply_federation_end(db, row.tenant, row.issuer,
                                                       row.external_id, row.subject):
                        raise _error(409)
                    result = make_receipt(checked, int(time()))
                    db.execute(receipts.insert().values(account=row.id, tenant=row.tenant,
                                                       subject=row.subject, receipt=result))
                    return result
            except SQLAlchemyError:
                raise _error(503) from None

        @app.post(base)
        async def withdraw(request: Request, ctx=Depends(scope)):
            # Bound both parsing and accepted fields. Repeated JSON keys are
            # ambiguous, even if the last digest happens to match the review.
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                raise _error(422)
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 256:
                    raise _error(422)
                raw.extend(chunk)

            def unique(pairs):
                value = {}
                for key, item in pairs:
                    if key in value:
                        raise ValueError("Ambiguous request")
                    value[key] = item
                return value

            try:
                payload = json.loads(raw, object_pairs_hook=unique)
                if (not isinstance(payload, dict) or set(payload) != {"review"}
                        or not isinstance(payload["review"], str)
                        or not HEX.fullmatch(payload["review"])):
                    raise ValueError("Invalid review digest")
            except (ValueError, UnicodeError):
                raise _error(422) from None
            return await run_in_threadpool(commit, payload["review"], ctx)
