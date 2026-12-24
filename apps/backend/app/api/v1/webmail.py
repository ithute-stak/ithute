import re
from time import perf_counter
from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, BeforeValidator, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

import httpx
from uuid import UUID as ArchiveId
from app.services import imail_payroll_report
from app.services import ithute_docs, imail_archive, imail_reminders, imail_reports, imail_ipay, imail_accounting
from app.services.mail_appearance import SidebarChange, ThemeChange, appearance, sidebar
from app.core.config import settings
from app.services import imail_push
from app.db.session import get_db
from app.models import MailNode, MailRelationship, MailThreatModelVersion, MailThreatShadowPrediction, PhishingFinding, TrustedSenderProfile
from app.models.mail import Mailbox, MailboxStatus, MailboxStorageType
from app.services.mailboxes import normalize_destination
from app.services.mail_first_contact import (
    decorate_first_contact_html,
    decorate_first_contact_text,
    prepare_first_contact,
    record_successful_send,
)
from app.services.mail_intelligence import analyze_mail_message
from app.services.mail_intelligence_learning import feature_snapshot, training_readiness
from app.services.mail_reputation import observe_reputation, record_verified_verdict, reputation_context
from app.services.mail_sender_behavior import observe_sender_behavior
from app.services.mail_threat_model import predict
from app.services.mail_threat_shadow import baseline_probabilities
from app.services.mail_threat_canary import automatic_rollback, baseline_floor, deterministic_canary_member, serving_source
from app.services.security_audit import record_webmail_security_event
from app.services.security_controls import SecurityControlUnavailable, clear_webmail_login_failures, record_webmail_login_failure, webmail_login_allowed
from app.services.webmail import (
    WebmailError,
    attachment,
    create_session,
    delete_message,
    delete_session,
    display_name,
    folders,
    message,
    messages,
    messages_with_bodies,
    conversation_messages,
    move_message,
    save_display_name,
    save_draft,
    retire_sent_draft,
    restore_draft,
    send_message,
    session_credentials,
    set_flags,
)
from app.services import webmail_account_registry as account_registry
from app.services.webmail_polish import (
    add_relationship_note,
    add_relationship_task,
    contact_presence,
    contacts,
    folder_counts,
    internal_chat_messages,
    relationship_notes,
    relationship_changes,
    relationship_tasks,
    save_contact,
    save_signature,
    sanitize_html,
    send_internal_chat,
    send_rich_message,
    set_contact_pinned,
    shared_contacts,
    signature,
)

router = APIRouter(prefix="/webmail", tags=["webmail"])
UID_RE = re.compile(r"^[0-9]+$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _normalize_webmail_address(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("destination must be an email address")
    try:
        return normalize_destination(value)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


WebmailAddress = Annotated[str, BeforeValidator(_normalize_webmail_address)]


class WebmailLogin(BaseModel):
    address: WebmailAddress = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=512)
    remember_me: bool | None = None


class WebmailAttachment(BaseModel):
    invoice_ticket: str | None = Field(default=None, min_length=1, max_length=600000)
    invoice_id: ArchiveId | None = None
    invoice_revision: int = Field(default=0, ge=0, lt=2147483647)
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(default="application/octet-stream", min_length=1, max_length=255)
    content_b64: str = Field(min_length=1, max_length=25_000_000)


class WebmailSend(BaseModel):
    to: list[WebmailAddress] = Field(min_length=1, max_length=100)
    cc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
    bcc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
    subject: str = Field(default="", max_length=998)
    body_text: str = Field(default="", max_length=2_000_000)
    attachments: list[WebmailAttachment] = Field(default_factory=list, max_length=20)
    in_reply_to: str = Field(default="", max_length=998)
    references: str = Field(default="", max_length=4000)
    request_read_receipt: bool = False


class WebmailDraftVersion(BaseModel):
    uidvalidity: int = Field(strict=True, ge=1, le=4294967295)
    uid: int = Field(strict=True, ge=1, le=4294967295)


class WebmailRichSend(BaseModel):
    draft_version: WebmailDraftVersion | None = None
    to: list[WebmailAddress] = Field(min_length=1, max_length=100)
    cc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
    bcc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
    subject: str = Field(default="", max_length=998)
    body_text: str = Field(default="", max_length=2_000_000)
    body_html: str = Field(default="", max_length=2_000_000)
    signature_html: str = Field(default="", max_length=20000)
    attachments: list[WebmailAttachment] = Field(default_factory=list, max_length=20)
    in_reply_to: str = Field(default="", max_length=998)
    references: str = Field(default="", max_length=4000)
    request_read_receipt: bool = False


class WebmailDraft(BaseModel):
    previous_version: WebmailDraftVersion | None = None
    to: list[WebmailAddress] = Field(default_factory=list, max_length=100)
    cc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
    subject: str = Field(default="", max_length=998)
    body_text: str = Field(default="", max_length=2_000_000)

    bcc: list[WebmailAddress] = Field(default_factory=list, max_length=100)
    body_html: str = Field(default="", max_length=2_000_000)
    attachments: list[WebmailAttachment] = Field(default_factory=list, max_length=20)


class WebmailFlags(BaseModel):
    seen: bool | None = None
    flagged: bool | None = None
    answered: bool | None = None


class WebmailMove(BaseModel):
    destination: str = Field(min_length=1, max_length=255)


class WebmailSignature(BaseModel):
    html: str = Field(default="", max_length=20000)


class WebmailIdentity(BaseModel):
    display_name: str = Field(default="", max_length=255)


class WebmailContact(BaseModel):
    email: EmailStr
    name: str = Field(default="", max_length=255)


class WebmailBusinessPin(BaseModel):
    email: EmailStr
    pinned: bool = True


class WebmailBusinessNote(BaseModel):
    email: EmailStr
    text: str = Field(min_length=1, max_length=2000)


class WebmailBusinessTask(BaseModel):
    email: EmailStr
    text: str = Field(min_length=1, max_length=1000)
    due_at: str = Field(default="", max_length=64)


class WebmailBusinessChat(BaseModel):
    email: EmailStr
    text: str = Field(min_length=1, max_length=4000)


class MailIntelligenceVerdict(BaseModel):
    label: str = Field(pattern=r"^(legitimate|phishing|bec)$")
    confidence: float = Field(ge=0.80, le=1.0)


def _failure(exc: WebmailError, status: int = 503) -> HTTPException:
    text = str(exc)
    if "session" in text.lower() or "authentication" in text.lower():
        status = 401
    elif "not found" in text.lower():
        status = 404
    return HTTPException(status_code=status, detail=text)


def _trusted_sender_registry(db: Session, address: str) -> tuple[Mailbox | None, list[dict]]:
    mailbox = db.scalar(
        select(Mailbox).where(
            Mailbox.address == address.lower(),
            Mailbox.status == MailboxStatus.active,
        )
    )
    if mailbox is None:
        return None, []
    rows = db.scalars(
        select(TrustedSenderProfile).where(
            TrustedSenderProfile.tenant_id == mailbox.tenant_id,
            TrustedSenderProfile.active.is_(True),
        )
    ).all()
    return mailbox, [
        {
            "name": row.name,
            "category": row.category,
            "sender_addresses": row.sender_addresses_json or [],
            "sender_domains": row.sender_domains_json or [],
            "allowed_link_domains": row.allowed_link_domains_json or [],
            "require_spf": row.require_spf,
            "require_dkim": row.require_dkim,
            "require_dmarc": row.require_dmarc,
            "source": "tenant_registry",
        }
        for row in rows
    ]


def _analyze_with_reputation(
    db: Session,
    *,
    mailbox: Mailbox | None,
    address: str,
    payload: dict,
    trusted_registry: list[dict],
) -> dict:
    baseline = analyze_mail_message(
        payload,
        mailbox_address=address,
        trusted_sender_registry=trusted_registry,
    )
    if mailbox is None:
        return baseline
    try:
        reputation = observe_reputation(
            db,
            tenant_id=mailbox.tenant_id,
            message=payload,
            intelligence=baseline,
        )
        enriched = analyze_mail_message(
            payload,
            mailbox_address=address,
            trusted_sender_registry=trusted_registry,
            reputation=reputation,
        )
        return enriched
    except Exception:
        db.rollback()
        return baseline


def _credentials(token: str | None) -> tuple[str, str]:
    try:
        return session_credentials(token or "")
    except WebmailError as exc:
        raise _failure(exc, 401) from exc


def _scoped_credentials(
    request: Request,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
) -> tuple[str, str]:
    """Explicit selector takes precedence; never fall back on invalid scope.

    Kept separate from legacy routes until the full endpoint contract is tested.
    """
    selector = request.headers.get("x-imail-account-id")
    registry = request.cookies.get(ACCOUNT_COOKIE)
    if selector is None and request.headers.get("x-imail-account-request") is None:
        return _credentials(token)
    _account_request_guard(request)
    if not selector or not registry:
        raise HTTPException(status_code=401, detail="Explicit mailbox account required")
    try:
        return account_registry.resolve_account(registry, selector)
    except WebmailError as exc:
        raise HTTPException(status_code=401, detail="Mailbox account not authorized") from exc


def _uid(value: str) -> str:
    if not UID_RE.fullmatch(value):
        raise HTTPException(status_code=422, detail="Invalid IMAP UID")
    return value


def _client_ip(request: Request) -> str:
    # Only trust the direct peer. Trusted proxy forwarding is configured at the
    # edge rather than accepting spoofable X-Forwarded-For values here.
    return request.client.host if request.client else "unknown"


def _security_event(db: Session, request: Request, address: str, action: str, outcome: str, retry_after: int | None = None) -> None:
    try:
        record_webmail_security_event(
            db,
            action=action,
            address=address,
            client_ip=_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            request_id=getattr(request.state, "request_id", None),
            outcome=outcome,
            retry_after=retry_after,
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Security audit service is unavailable") from exc


def _resolve_shadow_predictions(
    db: Session,
    *,
    mailbox_id,
    message_ref: str,
    label: str,
) -> None:
    rows = db.scalars(
        select(MailThreatShadowPrediction).where(
            MailThreatShadowPrediction.mailbox_id == mailbox_id,
            MailThreatShadowPrediction.message_ref == message_ref,
            MailThreatShadowPrediction.verified_label.is_(None),
        )
    ).all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.verified_label = label
        row.resolved_at = now


def _automatic_rollback_models(db: Session, *, tenant_id) -> None:
    models = db.scalars(
        select(MailThreatModelVersion).where(
            MailThreatModelVersion.tenant_id == tenant_id,
            MailThreatModelVersion.lifecycle_state.in_(["canary", "active"]),
        )
    ).all()
    now = datetime.now(timezone.utc)
    for model in models:
        start_at = model.canary_started_at if model.lifecycle_state == "canary" else model.activated_at
        if start_at is None:
            continue
        predictions = db.scalars(
            select(MailThreatShadowPrediction)
            .where(
                MailThreatShadowPrediction.model_id == model.id,
                MailThreatShadowPrediction.verified_label.is_not(None),
                MailThreatShadowPrediction.created_at >= start_at,
            )
            .order_by(MailThreatShadowPrediction.created_at.asc())
        ).all()
        rows = []
        for row in predictions:
            if model.lifecycle_state == "canary" and not deterministic_canary_member(
                model_id=str(model.id),
                mailbox_id=str(row.mailbox_id),
                message_ref=row.message_ref,
            ):
                continue
            rows.append({
                "verified_label": row.verified_label,
                "candidate_probabilities": row.probabilities_json,
                "baseline_probabilities": row.baseline_json,
                "latency_ms": row.latency_ms,
            })
        decision = automatic_rollback(rows)
        if not decision["rollback"]:
            continue
        model.lifecycle_state = "retired_or_rolled_back"
        model.retired_at = now
        model.rollback_reason = "Automatic rollback: " + ", ".join(decision["reasons"])
        model.shadow_metrics_json = decision.get("validation") or model.shadow_metrics_json
        model.promotion_evidence_json = {
            **(model.promotion_evidence_json or {}),
            "automatic_rollback": decision,
        }


def _prediction_for_model(
    db: Session,
    *,
    model: MailThreatModelVersion,
    mailbox: Mailbox,
    message_ref: str,
    features: dict,
    baseline: dict,
) -> dict:
    existing = db.scalar(
        select(MailThreatShadowPrediction).where(
            MailThreatShadowPrediction.model_id == model.id,
            MailThreatShadowPrediction.mailbox_id == mailbox.id,
            MailThreatShadowPrediction.message_ref == message_ref,
        )
    )
    if existing is not None:
        return {
            "model_id": str(model.id),
            "version": model.version,
            "lifecycle_state": model.lifecycle_state,
            "probabilities": existing.probabilities_json,
            "baseline": existing.baseline_json,
            "latency_ms": existing.latency_ms,
        }

    started = perf_counter()
    probabilities = predict(model.artifact_json or {}, features)
    latency_ms = round((perf_counter() - started) * 1000.0, 3)
    db.add(
        MailThreatShadowPrediction(
            tenant_id=mailbox.tenant_id,
            mailbox_id=mailbox.id,
            model_id=model.id,
            message_ref=message_ref,
            probabilities_json=probabilities,
            baseline_json=baseline,
            feature_snapshot_json=features,
            latency_ms=latency_ms,
        )
    )
    return {
        "model_id": str(model.id),
        "version": model.version,
        "lifecycle_state": model.lifecycle_state,
        "probabilities": probabilities,
        "baseline": baseline,
        "latency_ms": latency_ms,
    }


def _shadow_score_message(
    db: Session,
    *,
    mailbox: Mailbox,
    message_payload: dict,
    intelligence: dict,
) -> dict | None:
    challenger = db.scalar(
        select(MailThreatModelVersion)
        .where(
            MailThreatModelVersion.tenant_id == mailbox.tenant_id,
            MailThreatModelVersion.lifecycle_state.in_(["shadow", "qualified", "canary"]),
        )
        .order_by(MailThreatModelVersion.created_at.desc())
        .limit(1)
    )
    active = db.scalar(
        select(MailThreatModelVersion)
        .where(
            MailThreatModelVersion.tenant_id == mailbox.tenant_id,
            MailThreatModelVersion.lifecycle_state == "active",
        )
        .order_by(MailThreatModelVersion.activated_at.desc(), MailThreatModelVersion.created_at.desc())
        .limit(1)
    )
    if challenger is None and active is None:
        return None

    message_ref = str(
        message_payload.get("message_id")
        or f"uid:{message_payload.get('uid') or ''}"
    )[:512]
    features = feature_snapshot(message_payload, intelligence)
    security = intelligence.get("security") if isinstance(intelligence.get("security"), dict) else {}
    baseline = baseline_probabilities(
        float(security.get("phishing_probability") or 0.0),
        float(security.get("bec_probability") or 0.0),
    )

    challenger_result = (
        _prediction_for_model(
            db,
            model=challenger,
            mailbox=mailbox,
            message_ref=message_ref,
            features=features,
            baseline=baseline,
        )
        if challenger is not None
        else None
    )
    active_result = (
        _prediction_for_model(
            db,
            model=active,
            mailbox=mailbox,
            message_ref=message_ref,
            features=features,
            baseline=baseline,
        )
        if active is not None and (challenger is None or active.id != challenger.id)
        else None
    )
    db.commit()

    canary_applied = (
        challenger is not None
        and challenger.lifecycle_state == "canary"
        and deterministic_canary_member(
            model_id=str(challenger.id),
            mailbox_id=str(mailbox.id),
            message_ref=message_ref,
        )
    )
    route = serving_source(
        challenger_state=challenger.lifecycle_state if challenger is not None else None,
        canary_member=canary_applied,
        active_present=active_result is not None,
    )
    serving_result = (
        challenger_result
        if route == "challenger"
        else active_result
        if route == "active"
        else None
    )

    effective_security = None
    if serving_result is not None:
        effective_security = baseline_floor(
            security,
            serving_result.get("probabilities") or {},
        )
        intelligence["security"] = {
            **security,
            "phishing_probability": effective_security["phishing_probability"],
            "bec_probability": effective_security["bec_probability"],
            "recommended_action": effective_security["recommended_action"],
        }

    primary = challenger_result or active_result
    if primary is None:
        return None
    primary_state = str(primary.get("lifecycle_state") or "")
    return {
        **primary,
        "shadow_only": (
            primary_state in {"shadow", "qualified"}
            or (primary_state == "canary" and not canary_applied)
        ),
        "canary_applied": canary_applied,
        "effective_security": effective_security,
        "baseline_preserved": True,
        "serving_model_id": serving_result.get("model_id") if serving_result else None,
        "active_champion": (
            {
                "model_id": active_result["model_id"],
                "version": active_result["version"],
                "probabilities": active_result["probabilities"],
                "latency_ms": active_result["latency_ms"],
            }
            if active_result is not None and primary.get("model_id") != active_result.get("model_id")
            else None
        ),
    }

def _safe_attachment_name(filename: str) -> str:
    value = CONTROL_CHARS_RE.sub(" ", filename or "").replace("/", "_").replace("\\", "_").strip(" .")
    if not value or value in {".", ".."}:
        return "attachment.bin"
    return value[:180]


def _mailbox_transport(db: Session, address: str) -> dict:
    mailbox = db.scalar(
        select(Mailbox).where(
            Mailbox.address == address.lower(),
            Mailbox.status == MailboxStatus.active,
        )
    )
    if mailbox is None or mailbox.storage_type != MailboxStorageType.external:
        return {
            "imap_host": settings.webmail_imap_host,
            "imap_port": settings.webmail_imap_port,
            "smtp_host": settings.webmail_smtp_host,
            "smtp_port": settings.webmail_smtp_port,
        }
    if mailbox.mail_node_id is None:
        raise HTTPException(status_code=503, detail="Mailbox storage node is not assigned")
    node = db.scalar(
        select(MailNode).where(
            MailNode.id == mailbox.mail_node_id,
            MailNode.status == "active",
            (MailNode.tenant_id.is_(None)) | (MailNode.tenant_id == mailbox.tenant_id),
        )
    )
    if node is None:
        raise HTTPException(status_code=503, detail="Mailbox storage node is unavailable")
    return {
        "imap_host": node.hostname,
        "imap_port": 993,
        "smtp_host": node.hostname,
        "smtp_port": 587,
    }


def _authenticate_mailbox(payload: WebmailLogin, request: Request, db: Session) -> str:
    address = payload.address
    client_ip = _client_ip(request)
    try:
        allowed, retry_after = webmail_login_allowed(address, client_ip)
    except SecurityControlUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not allowed:
        _security_event(db, request, address, "security.webmail.login.blocked", "rate_limited", retry_after)
        raise HTTPException(status_code=429, detail="Too many mailbox login attempts. Try again later.", headers={"Retry-After": str(retry_after)})
    transport = _mailbox_transport(db, address)
    try:
        token = create_session(address, payload.password, **transport, **({'remember_me': True} if payload.remember_me else {}))
    except WebmailError as exc:
        try:
            _, locked = record_webmail_login_failure(address, client_ip)
        except SecurityControlUnavailable as control_exc:
            raise HTTPException(status_code=503, detail=str(control_exc)) from control_exc
        if locked:
            _security_event(db, request, address, "security.webmail.login.locked", "failed", settings.webmail_login_lock_seconds)
            raise HTTPException(status_code=429, detail="Too many mailbox login attempts. Try again later.", headers={"Retry-After": str(settings.webmail_login_lock_seconds)}) from exc
        _security_event(db, request, address, "security.webmail.login.failed", "failed")
        raise _failure(exc, 401) from exc
    try:
        clear_webmail_login_failures(address, client_ip)
    except SecurityControlUnavailable as exc:
        delete_session(token)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        _security_event(db, request, address, "security.webmail.login.succeeded", "succeeded")
    except HTTPException:
        delete_session(token)
        raise
    return token


@router.post("/session")
def login(payload: WebmailLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    token = _authenticate_mailbox(payload, request, db)
    address = payload.address
    # A fresh primary login must not inherit another user's connected accounts.
    if request.cookies.get(ACCOUNT_COOKIE):
        response.delete_cookie(ACCOUNT_COOKIE, path="/api/v1/webmail")
    response.set_cookie(settings.webmail_session_cookie_name, token, max_age=(30 * 86400 if payload.remember_me else None if payload.remember_me is False else settings.webmail_session_ttl_seconds), httponly=True, secure=settings.cookie_secure, samesite=settings.cookie_samesite, path="/api/v1/webmail")
    return {"authenticated": True, "address": address}


# Separate browser registry for explicitly scoped multi-account requests.
ACCOUNT_COOKIE = "imail_account_registry"


def _account_request_guard(request: Request) -> None:
    if request.headers.get("x-imail-account-request") != "1":
        raise HTTPException(status_code=403, detail="Account request header required")


@router.post("/accounts", status_code=201)
def _add_account(payload: WebmailLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    _account_request_guard(request)
    registry = request.cookies.get(ACCOUNT_COOKIE)
    created = not registry
    token = _authenticate_mailbox(
        WebmailLogin(address=payload.address, password=payload.password, remember_me=False),
        request, db,
    )
    try:
        if created:
            registry = account_registry.create_registry()
        account_id = account_registry.register_authenticated_session(registry, token)
    except WebmailError as exc:
        delete_session(token)
        raise _failure(exc, 401) from exc
    if created:
        response.set_cookie(ACCOUNT_COOKIE, registry, httponly=True,
                            secure=settings.cookie_secure, samesite="strict",
                            path="/api/v1/webmail")
    response.headers["Cache-Control"] = "no-store"
    return {"id": account_id, "address": payload.address}


@router.get("/accounts")
def _list_accounts(request: Request, response: Response):
    _account_request_guard(request)
    try:
        items = account_registry.list_accounts(request.cookies.get(ACCOUNT_COOKIE, ""))
    except WebmailError as exc:
        raise _failure(exc, 401) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"items": items}


@router.delete("/accounts/{account_id}")
def _remove_account(account_id: str, request: Request):
    _account_request_guard(request)
    try:
        removed = account_registry.revoke_account(request.cookies.get(ACCOUNT_COOKIE, ""), account_id)
    except WebmailError as exc:
        raise _failure(exc, 401) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"removed": True}


@router.delete("/accounts")
def _remove_all_accounts(request: Request, response: Response):
    _account_request_guard(request)
    try:
        account_registry.revoke_registry(request.cookies.get(ACCOUNT_COOKIE, ""))
    except WebmailError as exc:
        raise _failure(exc, 401) from exc
    response.delete_cookie(ACCOUNT_COOKIE, path="/api/v1/webmail")
    return {"removed": True}


@router.get("/session")
def session(request: Request, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    return {"authenticated": True, "address": address}


@router.delete("/session", status_code=204)
def logout(request: Request, response: Response, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None, db: Session = Depends(get_db)):
    address = None
    if token:
        try:
            address, _ = session_credentials(token)
        except WebmailError:
            address = None
        try:
            delete_session(token)
        except WebmailError as exc:
            raise _failure(exc) from exc
    if address:
        _security_event(db, request, address, "security.webmail.logout", "succeeded")
    response.delete_cookie(settings.webmail_session_cookie_name, path="/api/v1/webmail")
    registry = request.cookies.get(ACCOUNT_COOKIE)
    if registry:
        response.delete_cookie(ACCOUNT_COOKIE, path="/api/v1/webmail")
        try:
            account_registry.revoke_registry(registry)
        except WebmailError:
            # Expired registries still require clearing both browser cookies.
            pass


class BrowserPush(BaseModel):
    action: str = Field(pattern="^(status|enable|disable)$")
    endpoint: str = Field(default="", max_length=2300)
    address: str = Field(default="", max_length=320)


@router.post("/browser-push")
def browser_push(request: Request, payload: BrowserPush,
                 token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    if request.headers.get("x-imail-push") != "1" or "x-imail-account-id" in request.headers or "x-imail-account-request" in request.headers:
        raise HTTPException(status_code=403, detail="Primary mailbox required")
    credentials = _credentials(token)
    if payload.action != "status" and payload.address != credentials[0]:
        raise HTTPException(status_code=409, detail="Mailbox changed")
    try:
        with imail_push._redis() as store:
            if payload.action == "disable":
                imail_push.revoke(store, token)
                return {"enabled": False}
            if payload.action == "enable":
                imail_push.register(store, token, payload.endpoint, credentials)
            return {
                "enabled": imail_push.active(store, token, payload.endpoint),
                "public_key": imail_push.public_key(imail_push.signing_key(store)),
                "address": credentials[0],
            }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Check browser support and session") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Browser push unavailable") from exc


@router.get("/folders")
def list_folders(request: Request, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    try:
        return {"items": folders(address, password)}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/folder-counts")
def counts(request: Request, response: Response, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None, live: bool = False):
    address, password = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    try:
        if live:
            return {"address": address, "items": folder_counts(address, password, discover_contacts=False)}
        return {"items": folder_counts(address, password)}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/messages")
def list_messages(request: Request, response: Response, live: bool = False, folder: str = Query(default="INBOX", min_length=1, max_length=255), limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=100000), q: str = Query(default="", max_length=255), token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    try:
        response.headers["Cache-Control"] = "private, no-store"
        options = {"live": True} if live else {}
        return {**messages(address, password, folder=folder, limit=limit, offset=offset, query=q, **options), "address": address}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/messages/{uid}/conversation")
def related_messages(
    request: Request, response: Response, uid: str,
    folder: str = Query(default="INBOX", pattern="^(INBOX|Sent)$"),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, password = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "no-store"
    try:
        return conversation_messages(address, password, folder, _uid(uid))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid conversation selection") from exc
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/messages/{uid}")
def get_message(request: Request, 
    uid: str,
    folder: str = Query(default="INBOX", min_length=1, max_length=255),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
    rich_mobile: bool = False,
):
    address, password = _scoped_credentials(request, token)
    try:
        options = {"rich_mobile": True} if rich_mobile else {}
        payload = message(address, password, uid=_uid(uid), folder=folder, **options)
        mailbox, trusted_registry = _trusted_sender_registry(db, address)
        intelligence = _analyze_with_reputation(
            db,
            mailbox=mailbox,
            address=address,
            payload=payload,
            trusted_registry=trusted_registry,
        )
        behavior = observe_sender_behavior(address, payload)
        if behavior is not None:
            if bool((intelligence.get("trust") or {}).get("verified")):
                retained = [
                    signal for signal in (behavior.get("signals") or [])
                    if signal.get("signal") != "first_seen_sender"
                ]
                score = min(100, sum(int(signal.get("weight") or 0) for signal in retained))
                behavior = {
                    **behavior,
                    "score": score,
                    "state": "high" if score >= 50 else "elevated" if score >= 25 else "watch" if score >= 12 else "stable",
                    "signals": retained,
                    "trusted_identity_context": True,
                }
            intelligence["behavior"] = behavior
        payload["intelligence"] = intelligence
        if mailbox is not None:
            try:
                shadow = _shadow_score_message(
                    db,
                    mailbox=mailbox,
                    message_payload=payload,
                    intelligence=intelligence,
                )
                if shadow is not None:
                    payload["intelligence"]["supervised_shadow"] = shadow
                else:
                    db.commit()
            except Exception:
                db.rollback()
                payload["intelligence"]["supervised_shadow"] = {
                    "available": False,
                    "shadow_only": True,
                    "fallback": "ithute-mail-intelligence-v1",
                }
        return payload
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/messages/{uid}/intelligence")
def get_message_intelligence(request: Request, 
    uid: str,
    folder: str = Query(default="INBOX", min_length=1, max_length=255),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
):
    address, password = _scoped_credentials(request, token)
    try:
        payload = message(address, password, uid=_uid(uid), folder=folder)
        mailbox, trusted_registry = _trusted_sender_registry(db, address)
        intelligence = _analyze_with_reputation(
            db,
            mailbox=mailbox,
            address=address,
            payload=payload,
            trusted_registry=trusted_registry,
        )
        if mailbox is not None:
            db.commit()
        return intelligence
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/intelligence")
def analyze_message_batch(request: Request, 
    folder: str = Query(default="INBOX", min_length=1, max_length=255),
    limit: int = Query(default=20, ge=1, le=25),
    offset: int = Query(default=0, ge=0, le=100000),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
):
    address, password = _scoped_credentials(request, token)
    try:
        listing = messages_with_bodies(
            address,
            password,
            folder=folder,
            limit=limit,
            offset=offset,
            query="",
        )
        source_items = listing.get("items", []) if isinstance(listing, dict) else []
        mailbox, trusted_registry = _trusted_sender_registry(db, address)
        analyzed = [
            {
                "uid": str(item.get("uid") or ""),
                "subject": item.get("subject"),
                "from": item.get("from"),
                "date": item.get("date"),
                "intelligence": _analyze_with_reputation(
                    db,
                    mailbox=mailbox,
                    address=address,
                    payload=item,
                    trusted_registry=trusted_registry,
                ),
            }
            for item in source_items
        ]
        if mailbox is not None:
            db.commit()
        return {
            "folder": folder,
            "items": analyzed,
            "failures": [],
            "count": len(analyzed),
            "requested": len(source_items),
            "total": int(listing.get("total") or 0),
            "offset": offset,
            "limit": limit,
            "skipped": int(listing.get("skipped") or 0),
            "automatic_blocking": False,
        }
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.post("/messages/{uid}/intelligence/verdict")
def save_message_intelligence_verdict(request: Request, 
    uid: str,
    payload: MailIntelligenceVerdict,
    folder: str = Query(default="INBOX", min_length=1, max_length=255),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
):
    address, password = _scoped_credentials(request, token)
    mailbox = db.scalar(
        select(Mailbox).where(
            Mailbox.address == address.lower(),
            Mailbox.status == MailboxStatus.active,
        )
    )
    if mailbox is None:
        raise HTTPException(status_code=404, detail="Mailbox was not found")

    try:
        message_payload = message(address, password, uid=_uid(uid), folder=folder)
    except WebmailError as exc:
        raise _failure(exc) from exc

    _mailbox, trusted_registry = _trusted_sender_registry(db, address)
    intelligence = _analyze_with_reputation(
        db,
        mailbox=mailbox,
        address=address,
        payload=message_payload,
        trusted_registry=trusted_registry,
    )
    message_ref = str(message_payload.get("message_id") or f"{folder}:{uid}")[:512]
    existing = db.scalar(
        select(PhishingFinding).where(
            PhishingFinding.mailbox_id == mailbox.id,
            PhishingFinding.message_ref == message_ref,
            PhishingFinding.finding_type == "mail_intelligence_training_label",
        )
    )
    if existing is not None:
        existing_label = str((existing.metadata_json or {}).get("verified_label") or existing.action_taken or "")
        if existing_label != payload.label:
            raise HTTPException(status_code=409, detail="Verified mail intelligence verdict is immutable")
        _resolve_shadow_predictions(
            db,
            mailbox_id=mailbox.id,
            message_ref=message_ref,
            label=existing_label,
        )
        _automatic_rollback_models(db, tenant_id=mailbox.tenant_id)
        db.commit()
        return {
            "saved": True,
            "finding_id": str(existing.id),
            "message_ref": message_ref,
            "label": existing_label,
            "confidence": float((existing.metadata_json or {}).get("label_confidence") or payload.confidence),
            "already_verified": True,
        }

    snapshot = feature_snapshot(message_payload, intelligence)
    finding = PhishingFinding(
        tenant_id=mailbox.tenant_id,
        mailbox_id=mailbox.id,
        message_ref=message_ref,
        severity="info",
        finding_type="mail_intelligence_training_label",
        sender=str(message_payload.get("from") or "")[:320] or None,
        subject=str(message_payload.get("subject") or "")[:500] or None,
        indicators_json=list(snapshot.get("signal_names") or []),
        action_taken=payload.label,
        resolved=True,
        resolved_at=datetime.now(timezone.utc),
        metadata_json={
            "verified_label": payload.label,
            "label_confidence": payload.confidence,
            "feature_snapshot": snapshot,
            "verified_by_mailbox": address.lower(),
            "raw_body_stored": False,
        },
    )
    db.add(finding)
    record_verified_verdict(
        db,
        tenant_id=mailbox.tenant_id,
        message=message_payload,
        label=payload.label,
    )
    _resolve_shadow_predictions(
        db,
        mailbox_id=mailbox.id,
        message_ref=message_ref,
        label=payload.label,
    )
    _automatic_rollback_models(db, tenant_id=mailbox.tenant_id)
    db.commit()
    db.refresh(finding)
    return {
        "saved": True,
        "finding_id": str(finding.id),
        "message_ref": message_ref,
        "label": payload.label,
        "confidence": payload.confidence,
        "already_verified": False,
    }


@router.get("/intelligence/training-status")
def mail_intelligence_training_status(request: Request, 
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
):
    address, _password = _scoped_credentials(request, token)
    mailbox = db.scalar(
        select(Mailbox).where(
            Mailbox.address == address.lower(),
            Mailbox.status == MailboxStatus.active,
        )
    )
    if mailbox is None:
        raise HTTPException(status_code=404, detail="Mailbox was not found")

    findings = db.scalars(
        select(PhishingFinding)
        .where(
            PhishingFinding.tenant_id == mailbox.tenant_id,
            PhishingFinding.finding_type == "mail_intelligence_training_label",
            PhishingFinding.resolved.is_(True),
        )
        .order_by(PhishingFinding.created_at.asc())
    ).all()
    rows = [
        {
            "label": str((finding.metadata_json or {}).get("verified_label") or finding.action_taken or ""),
            "confidence": float((finding.metadata_json or {}).get("label_confidence") or 0.0),
        }
        for finding in findings
    ]
    return training_readiness(rows)


@router.patch("/messages/{uid}/flags")
def update_flags(request: Request, uid: str, payload: WebmailFlags, folder: str = Query(default="INBOX", min_length=1, max_length=255), token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    try:
        return set_flags(address, password, _uid(uid), folder, payload.seen, payload.flagged, payload.answered)
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.post("/messages/{uid}/move")
def move(request: Request, uid: str, payload: WebmailMove, folder: str = Query(default="INBOX", min_length=1, max_length=255), token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    try:
        return move_message(address, password, _uid(uid), folder, payload.destination)
    except WebmailError as exc:
        raise _failure(exc, 409) from exc


@router.delete("/messages/{uid}")
def remove(request: Request, uid: str, folder: str = Query(default="INBOX", min_length=1, max_length=255), token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    try:
        return delete_message(address, password, _uid(uid), folder)
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/messages/{uid}/attachments/{index}")
def download_attachment(request: Request, uid: str, index: int, folder: str = Query(default="INBOX", min_length=1, max_length=255), token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    try:
        filename, _content_type, payload = attachment(address, password, _uid(uid), folder, index)
    except WebmailError as exc:
        raise _failure(exc) from exc
    safe_name = _safe_attachment_name(filename)
    return Response(
        content=payload,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(safe_name)}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, no-store",
        },
    )


class DraftSelection(BaseModel):
    uid: int = Field(strict=True, ge=1, le=4294967295)
    message_id: str = Field(min_length=1, max_length=998)


@router.post("/drafts/restore")
def reopen_draft(request: Request, response: Response, payload: DraftSelection,
                 token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "no-store"
    try:
        return restore_draft(address, password, payload.uid, payload.message_id)
    except (ValueError, WebmailError) as exc:
        raise HTTPException(status_code=409, detail="Unable to safely edit this draft") from exc


@router.post("/drafts", status_code=201)
def draft(request: Request, payload: WebmailDraft, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    revision = payload.previous_version
    options = {} if revision is None else {"previous_version": (revision.uidvalidity, revision.uid)}
    try:
        return save_draft(address, password, [str(value).lower() for value in payload.to], [str(value).lower() for value in payload.cc], payload.subject, payload.body_text, bcc=[str(value).lower() for value in payload.bcc], body_html=sanitize_html(payload.body_html), attachments=[item.model_dump(mode="json", exclude_defaults=True) | {"content_type": item.content_type} for item in payload.attachments], **options)
    except WebmailError as exc:
        if revision is not None and str(exc) in {
            "Draft mailbox version changed", "Draft replacement target unavailable",
            "Draft is being edited by another session",
        }:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise _failure(exc) from exc


@router.get("/appearance")
def get_appearance(
    request: Request,
    response: Response,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    return appearance(response, address, "hosted")


@router.put("/appearance")
def put_appearance(
    request: Request,
    response: Response,
    payload: ThemeChange,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    return appearance(response, address, "hosted", payload)


@router.get("/appearance/sidebar")
def get_sidebar(
    request: Request,
    response: Response,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    return sidebar(response, address, "hosted")


@router.put("/appearance/sidebar")
def put_sidebar(
    request: Request,
    response: Response,
    payload: SidebarChange,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    return sidebar(response, address, "hosted", payload)


@router.get("/identity")
def get_identity(request: Request, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    try:
        return {"address": address, "display_name": display_name(address)}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.put("/identity")
def put_identity(request: Request, payload: WebmailIdentity, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    try:
        result = save_display_name(address, payload.display_name)
        return {"address": address, **result}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/signature")
def get_signature(request: Request, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    try:
        return {"html": signature(address)}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.put("/signature")
def put_signature(request: Request, payload: WebmailSignature, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    try:
        return save_signature(address, payload.html)
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/contacts")
def get_contacts(request: Request, q: str = Query(default="", max_length=255), token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    try:
        return {"items": contacts(address, q)}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/business-changes")
def get_business_changes(
    request: Request,
    response: Response,
    email: WebmailAddress | None = None,
    since: str = Query(default="", max_length=64),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return relationship_changes(address, email, since)
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/business-contacts")
def get_business_contacts(request: Request, 
    limit: int = Query(default=12, ge=1, le=50),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    try:
        rows = contacts(address)
        presence = contact_presence([str(row.get("email") or "") for row in rows])
        enriched = []
        for row in rows:
            email_address = str(row.get("email") or "").lower()
            interactions = int(row.get("interactions") or 0)
            last_seen = str(row.get("last_seen") or "")
            source_set = {str(item) for item in row.get("sources", [])}
            enriched.append({
                **row,
                "online": bool(presence.get(email_address, False)),
                "business": bool("incoming" in source_set or "outgoing" in source_set),
                "score": interactions * 10 + (100000 if presence.get(email_address, False) else 0) + (1000000 if row.get("pinned") else 0),
                "last_seen": last_seen,
                "company": email_address.rsplit("@", 1)[-1] if "@" in email_address else "",
            })
        enriched.sort(
            key=lambda row: (
                bool(row.get("pinned")),
                bool(row["online"]),
                int(row["score"]),
                str(row["last_seen"]),
                str(row.get("name") or "").lower(),
                str(row.get("email") or "").lower(),
            ),
            reverse=True,
        )
        return {"items": enriched[:limit]}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.get("/business-conversation")
def get_business_conversation(request: Request, 
    email: WebmailAddress,
    limit: int = Query(default=25, ge=1, le=50),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, password = _scoped_credentials(request, token)
    try:
        available = folders(address, password)
        names = [str(item.get("name") or "") for item in available]
        inbox_name = next((name for name in names if name.lower() == "inbox"), "INBOX")
        sent_name = next((name for name in names if "sent" in name.lower()), "")
        inbox = messages(address, password, folder=inbox_name, limit=limit, offset=0, query=email)
        sent = messages(address, password, folder=sent_name, limit=limit, offset=0, query=email) if sent_name else {"items": []}
        rows = [
            *[{**row, "folder": inbox_name} for row in inbox.get("items", [])],
            *[{**row, "folder": sent_name} for row in sent.get("items", [])],
        ]
        rows.sort(key=lambda row: str(row.get("date") or ""), reverse=True)
        return {"items": rows[:limit], "email": email}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.put("/business-contacts/pin")
def pin_business_contact(request: Request, 
    payload: WebmailBusinessPin,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    try:
        return set_contact_pinned(address, str(payload.email), payload.pinned)
    except WebmailError as exc:
        raise _failure(exc, 422) from exc


def _business_conversation_rows(address: str, password: str, email_address: str, limit: int = 50) -> list[dict]:
    available = folders(address, password)
    names = [str(item.get("name") or "") for item in available]
    inbox_name = next((name for name in names if name.lower() == "inbox"), "INBOX")
    sent_name = next((name for name in names if "sent" in name.lower()), "")
    inbox = messages(address, password, folder=inbox_name, limit=limit, offset=0, query=email_address)
    sent = messages(address, password, folder=sent_name, limit=limit, offset=0, query=email_address) if sent_name else {"items": []}
    rows = [
        *[{**row, "folder": inbox_name, "direction": "incoming"} for row in inbox.get("items", [])],
        *[{**row, "folder": sent_name, "direction": "outgoing"} for row in sent.get("items", [])],
    ]
    rows.sort(key=lambda row: str(row.get("date") or ""), reverse=True)
    return rows[:limit]


@router.get("/business-workspace")
def get_business_workspace(request: Request, 
    email: WebmailAddress,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, password = _scoped_credentials(request, token)
    try:
        rows = _business_conversation_rows(address, password, email, 50)
        contact = next((item for item in contacts(address) if str(item.get("email") or "").lower() == email.lower()), None) or {
            "email": email,
            "name": "",
            "interactions": len(rows),
            "last_seen": "",
            "pinned": False,
            "domain": email.rsplit("@", 1)[-1] if "@" in email else "",
        }
        domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""
        company_people = [
            item for item in contacts(address)
            if str(item.get("email") or "").lower().endswith(f"@{domain}")
        ][:50]
        documents = []
        for row in rows:
            for item in row.get("attachments") or []:
                documents.append({
                    **item,
                    "message_uid": row.get("uid"),
                    "folder": row.get("folder"),
                    "subject": row.get("subject") or "",
                    "date": row.get("date") or "",
                    "direction": row.get("direction"),
                })
        latest = rows[0] if rows else {}
        unread_from_them = sum(1 for row in rows if row.get("direction") == "incoming" and not row.get("seen", True))
        status = "No conversation yet"
        stale = False
        last_seen = str(contact.get("last_seen") or "")
        if last_seen:
            try:
                seen_at = datetime.fromisoformat(last_seen.replace("Z", "+00:00"))
                if seen_at.tzinfo is None:
                    seen_at = seen_at.replace(tzinfo=timezone.utc)
                stale = (datetime.now(timezone.utc) - seen_at).days >= 30
            except ValueError:
                stale = False
        if unread_from_them:
            status = "You owe a reply"
        elif latest and latest.get("direction") == "outgoing":
            status = "Waiting for reply"
        elif stale:
            status = "No contact for 30+ days"
        elif latest:
            status = "Conversation active"
        timeline = [
            {
                "type": "email",
                "direction": row.get("direction"),
                "subject": row.get("subject") or "(no subject)",
                "date": row.get("date") or "",
                "uid": row.get("uid"),
                "folder": row.get("folder"),
                "attachments": len(row.get("attachments") or []),
            }
            for row in rows
        ]
        owner_domain = address.rsplit("@", 1)[-1].lower() if "@" in address else ""
        internal = bool(domain and domain == owner_domain)
        return {
            "contact": contact,
            "company": {"domain": domain, "people": company_people},
            "overview": {
                "emails": len(rows),
                "documents": len(documents),
                "status": status,
                "online": bool(contact_presence([email]).get(email.lower(), False)),
                "internal_chat": internal,
                "unread_from_them": unread_from_them,
                "stale": stale,
            },
            "emails": rows,
            "documents": documents,
            "notes": relationship_notes(address, email),
            "tasks": relationship_tasks(address, email),
            "timeline": timeline,
            "shared_contacts": shared_contacts(address),
            "chat": internal_chat_messages(address, email) if internal else [],
        }
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.post("/business-notes", status_code=201)
def create_business_note(request: Request, 
    payload: WebmailBusinessNote,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    try:
        return add_relationship_note(address, str(payload.email), payload.text)
    except WebmailError as exc:
        raise _failure(exc, 422) from exc


@router.post("/business-tasks", status_code=201)
def create_business_task(request: Request, 
    payload: WebmailBusinessTask,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    try:
        return add_relationship_task(address, str(payload.email), payload.text, payload.due_at)
    except WebmailError as exc:
        raise _failure(exc, 422) from exc


@router.get("/business-chat")
def get_business_chat(request: Request, 
    email: WebmailAddress,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    try:
        return {"items": internal_chat_messages(address, email)}
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.post("/business-chat", status_code=201)
def create_business_chat(request: Request, 
    payload: WebmailBusinessChat,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    try:
        return send_internal_chat(address, str(payload.email), payload.text)
    except WebmailError as exc:
        raise _failure(exc, 422) from exc


@router.get("/relationships")
def mail_relationships(request: Request, 
    limit: int = Query(default=100, ge=1, le=500),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
):
    address, _ = _scoped_credentials(request, token)
    mailbox = db.scalar(select(Mailbox).where(Mailbox.address == address.lower()))
    if mailbox is None:
        raise HTTPException(status_code=404, detail="Mailbox not found")
    rows = db.scalars(
        select(MailRelationship)
        .where(MailRelationship.mailbox_id == mailbox.id)
        .order_by(MailRelationship.last_sent_at.desc().nullslast(), MailRelationship.created_at.desc())
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "peer_address": row.peer_address,
                "state": row.state,
                "messages_sent": row.messages_sent,
                "replies_received": row.replies_received,
                "first_contact_at": row.first_contact_at.isoformat() if row.first_contact_at else None,
                "last_sent_at": row.last_sent_at.isoformat() if row.last_sent_at else None,
                "last_reply_at": row.last_reply_at.isoformat() if row.last_reply_at else None,
            }
            for row in rows
        ]
    }


@router.post("/contacts", status_code=201)
def put_contact(request: Request, payload: WebmailContact, token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    try:
        return save_contact(address, str(payload.email), payload.name)
    except WebmailError as exc:
        raise _failure(exc, 422) from exc


@router.post("/send", status_code=202)
def compose(request: Request, 
    payload: WebmailSend,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
):
    address, password = _scoped_credentials(request, token)
    recipients = [str(value).lower() for value in payload.to]
    cc = [str(value).lower() for value in payload.cc]
    bcc = [str(value).lower() for value in payload.bcc]
    try:
        mailbox, first_contact = prepare_first_contact(
            db,
            sender_address=address,
            visible_recipients=[*recipients, *cc],
            hidden_recipients=bcc,
        )
        body_text = decorate_first_contact_text(payload.body_text, first_contact)
        result = send_message(address, password, recipients, cc, bcc, payload.subject, body_text, [item.model_dump(include={"filename", "content_type", "content_b64"}) for item in payload.attachments], payload.in_reply_to, payload.references, payload.request_read_receipt)
        record_successful_send(db, mailbox=mailbox, recipients=[*recipients, *cc, *bcc])
        return {**result, "first_contact": first_contact.public_dict()}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except WebmailError as exc:
        raise _failure(exc) from exc


@router.post("/send-rich", status_code=202)
def compose_rich(request: Request, 
    payload: WebmailRichSend,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    db: Session = Depends(get_db),
):
    address, password = _scoped_credentials(request, token)
    to = [str(v).lower() for v in payload.to]
    cc = [str(v).lower() for v in payload.cc]
    bcc = [str(v).lower() for v in payload.bcc]
    staged = []
    try:
        mailbox, first_contact = prepare_first_contact(
            db,
            sender_address=address,
            visible_recipients=[*to, *cc],
            hidden_recipients=bcc,
        )
        files = [item.model_dump(mode="json") for item in payload.attachments]
        if any(item.get("invoice_ticket") for item in files):
            try:
                staged = imail_archive.stage_invoices(db, mailbox.id, address, files)
            except (ValueError, KeyError, HTTPException, RuntimeError, httpx.HTTPError) as exc:
                db.rollback()
                raise HTTPException(412, "Check invoice reference, saved version, approval and total") from exc
        result = send_rich_message(
            address,
            password,
            to,
            cc,
            bcc,
            payload.subject,
            decorate_first_contact_text(payload.body_text, first_contact),
            decorate_first_contact_html(payload.body_html, first_contact),
            payload.signature_html,
            [{k: item[k] for k in ("filename", "content_type", "content_b64")} for item in files],
            payload.in_reply_to,
            payload.references,
            payload.request_read_receipt,
        )
        if staged:
            if result.get("sent") is not True:
                db.rollback()
                return result
            try:
                db.commit()
                result["tracked_invoices"] = staged
            except Exception:
                db.rollback()
                result["tracking_unconfirmed"] = True
        try:
            record_successful_send(db, mailbox=mailbox, recipients=[*to, *cc, *bcc])
        except Exception:
            if not staged:
                raise
            db.rollback()
        version = payload.draft_version
        if version is not None and result.get("sent") is True:
            result["draft_retired"] = retire_sent_draft(
                address, password, version.uidvalidity, version.uid
            )
        return {**result, "first_contact": first_contact.public_dict()}
    except ValueError as exc:
        if staged:
            db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except WebmailError as exc:
        if staged:
            db.rollback()
        raise _failure(exc) from exc


@router.post("/business-documents/draft")
def draft_business_document(
    request: Request, payload: ithute_docs.Document, response: Response,
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    payload.reference = payload.reference or "DRAFT"
    try:
        return ithute_docs.render(payload, address, draft=True)
    except ValueError as exc:
        raise HTTPException(422, detail="Check logo, payment and deductions") from exc
    except (httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(503, detail="Cannot verify document totals") from exc


@router.post("/business-documents/render")
def render_business_document(
    request: Request, payload: ithute_docs.Document, response: Response, db: Session = Depends(get_db),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
    invoice_id: ArchiveId | None = None, invoice_revision: int = Query(0, ge=0, lt=2147483647),
    draft_key: str | None = Query(None, pattern="^[0-9a-f]{32}$"),
):
    address, _ = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    try:
        allocate = not payload.reference
        if payload.kind == "invoice":
            if bool(invoice_id) != bool(invoice_revision) or (invoice_id and draft_key):
                raise HTTPException(422, "Invalid invoice version")
            mailbox = imail_archive.owner(db, address)
            saved = imail_archive.autosave_invoice(db, mailbox, payload, invoice_id, invoice_revision, draft_key)
        elif allocate:
            mailbox = imail_archive.owner(db, address)
            payload.reference = imail_archive.next_reference(db, mailbox, payload)
        result = ithute_docs.render(payload, address)
        if payload.kind == "invoice":
            result["invoice_ticket"] = imail_archive.invoice_ticket(address, payload, result["pdf_base64"], saved)
            result["saved_invoice"] = saved
        if allocate or payload.kind == "invoice":
            db.commit()
        return result
    except ValueError as exc:
        raise HTTPException(422, detail="Check logo, payment and deductions") from exc
    except (httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(503, detail="Cannot verify document totals") from exc



def _archive_owner(
    request: Request, response: Response, db: Session = Depends(get_db),
    token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None,
):
    address, _ = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    return imail_archive.owner(db, address)


@router.get("/business-documents/branding")
def document_branding(mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return {"profile": imail_archive.default_profile(db, mailbox)}


@router.post("/business-documents/branding")
def choose_document_branding(choice: imail_archive.BrandChoice, mailbox=Depends(_archive_owner),
                             db: Session = Depends(get_db)):
    return imail_archive.choose_brand(db, mailbox, choice)


class ArchiveFilters(BaseModel):
    search: str = Field(default="", max_length=100)
    kind: str = Field(default="", pattern="^(|invoice|quotation|receipt|delivery|payslip)$")


@router.get("/business-documents/archive")
def list_saved_documents(category: imail_archive.Category, filters: ArchiveFilters = Depends(), offset: int = Query(0, ge=0, le=1000000),
                         mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_archive.listing(db, mailbox, category, offset, filters.search, filters.kind)


@router.get("/business-documents/archive/{entry_id}")
def open_saved_document(entry_id: ArchiveId, as_template: bool = False, mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    entry = imail_archive.read(db, mailbox, entry_id)
    if as_template and isinstance(entry["data"], imail_archive.Document):
        entry["data"] = imail_archive.branded_copy(db, mailbox, entry["data"])
    if isinstance(entry["data"], imail_archive.Document) and entry["data"].kind == "quotation":
        profile = imail_archive.default_profile(db, mailbox, entry["data"].company)
        if profile and "invoice" in profile["data"].details_by_kind:
            entry["invoice_details"] = profile["data"].details_by_kind["invoice"]
        if profile and "invoice" in profile["data"].layouts:
            entry["invoice_layout"] = profile["data"].design("invoice")
    return entry


@router.post("/business-documents/archive")
def save_document(payload: imail_archive.Save, mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    try:
        return imail_archive.save(db, mailbox, payload)
    except ValueError as exc:
        raise HTTPException(422, "Check logo, payment and deductions") from exc
    except (httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(503, "Cannot verify document totals") from exc


@router.post("/business-documents/payslips/estimate")
def estimate_payslip(payload: imail_archive.MonthlyPayslip, mailbox=Depends(_archive_owner),
                      db: Session = Depends(get_db)):
    try:
        return imail_archive.monthly_payslip(db, mailbox, payload, preview=True)
    except ValueError as exc:
        raise HTTPException(422, "Check pay items and deductions") from exc


@router.post("/business-documents/payslips", status_code=201)
def create_monthly_payslip(payload: imail_archive.MonthlyPayslip, mailbox=Depends(_archive_owner),
                           db: Session = Depends(get_db)):
    try:
        return imail_archive.monthly_payslip(db, mailbox, payload)
    except ValueError as exc:
        raise HTTPException(422, "Check salary and deductions") from exc
    except (httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(503, "Cannot verify payslip totals") from exc


@router.post("/business-documents/payslips/report")
def payroll_report(payload: imail_payroll_report.Selection, mailbox=Depends(_archive_owner),
                   db: Session = Depends(get_db)):
    return imail_payroll_report.generate(db, mailbox, payload)


@router.post("/business-documents/payslips/roster")
def payroll_roster(payload: imail_archive.PayrollMonth, mailbox=Depends(_archive_owner),
                   db: Session = Depends(get_db)):
    return imail_archive.payroll_roster(db, mailbox, payload.month)


@router.post("/business-documents/payslips/review")
def review_payroll(request: Request, payload: imail_archive.PayrollReview, mailbox=Depends(_archive_owner),
                   db: Session = Depends(get_db),
                   token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    return imail_archive.payroll_review(db, mailbox, payload, address)


@router.post("/business-documents/payslips/send")
def send_payroll(request: Request, payload: imail_archive.PayrollDelivery, mailbox=Depends(_archive_owner),
                 db: Session = Depends(get_db),
                 token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    marker, event, doc, pdf = imail_archive.payroll_review(db, mailbox, payload, address)
    recipient = event["recipient"]
    try:
        sender, plan = prepare_first_contact(db, sender_address=address, visible_recipients=[recipient])
        body = (f"Dear {doc.party},\n\nPlease find your confidential payslip for {doc.detail} attached."
                f"\n\nKind regards,\n{doc.company}")
        result = send_rich_message(
            address, password, [recipient], [], [], f"Confidential payslip for {doc.detail}",
            decorate_first_contact_text(body, plan), decorate_first_contact_html("", plan),
            attachments=[dict(filename=f"{doc.reference}.pdf", content_type="application/pdf",
                              content_b64=pdf["pdf_base64"])])
        if result.get("sent") is True:
            imail_archive.payroll_sent(db, mailbox, marker, event)
            record_successful_send(db, mailbox=sender, recipients=[recipient])
    except Exception:
        db.rollback()
    return {"status": event["status"]}


@router.get("/business-documents/invoices")
def invoice_dashboard(mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return dict(imail_archive.dashboard(db, mailbox), ipay_enabled=imail_ipay.available(mailbox))


@router.post("/business-documents/invoices/{entry_id}/reminders")
def invoice_reminders(entry_id: ArchiveId, payload: imail_reminders.Preference,
                      mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_reminders.configure(db, mailbox, entry_id, payload)


def _deliver_receipt(db, mailbox, entry_id, index, address, password, attempt):
    row, data, payment = imail_archive.receipt_entry(db, mailbox, entry_id, index, lock=True)
    if (payment["receipt_attempt"] != attempt or payment["receipt_status"] == "sent"
            or any(p.get("reverses") == payment["receipt"] for p in data["payments"])):
        raise HTTPException(409, "Receipt already handled or payment reversed")
    if payment["receipt_status"] == "sending":
        elapsed = datetime.now(timezone.utc) - datetime.fromisoformat(payment["receipt_started"])
        if elapsed.total_seconds() < 300:
            raise HTTPException(409, "Receipt delivery in progress")
    source = imail_archive.read(db, mailbox, entry_id)["data"]
    recipient = imail_archive.customer_email(db, mailbox, source)
    number = payment["receipt_number"]
    payment["receipt_attempt"] += 1
    payment["receipt_started"] = datetime.now(timezone.utc).isoformat()
    try:
        pdf = ithute_docs.payment_receipt(source, address, payment)
    except Exception:
        imail_archive.receipt_status(db, row, data, payment, "generation_failed")
        return "generation_failed"
    if not recipient:
        imail_archive.receipt_status(db, row, data, payment, "no_email")
        return "no_email"
    imail_archive.receipt_status(db, row, data, payment, "sending")
    status = "unconfirmed"
    try:
        sender, plan = prepare_first_contact(db, sender_address=address, visible_recipients=[recipient])
        body = (f"Dear {source.party},\n\nThank you for your payment of {source.currency} "
                f"{payment['amount']} towards invoice {source.reference}. "
                f"Your receipt {number} is attached.\n\n"
                f"Balance after this payment: {source.currency} {payment['balance_after']}."
                f"\n\nKind regards,\n{source.company}")
        result = send_rich_message(
            address, password, [recipient], [], [], f"Receipt {number} for invoice {source.reference}",
            decorate_first_contact_text(body, plan), decorate_first_contact_html("", plan),
            attachments=[dict(filename=f"{number}.pdf", content_type="application/pdf",
                              content_b64=pdf["pdf_base64"])])
        if result.get("sent") is True:
            status = "sent"
            record_successful_send(db, mailbox=sender, recipients=[recipient])
    except Exception:
        db.rollback()
    row, data, payment = imail_archive.receipt_entry(db, mailbox, entry_id, index, lock=True)
    if payment["receipt_attempt"] == attempt + 1:
        imail_archive.receipt_status(db, row, data, payment, status)
    return status


@router.post("/business-documents/invoices/{entry_id}/payments")
def record_invoice_payment(request: Request, response: Response, entry_id: ArchiveId,
                           payload: imail_archive.Payment, db: Session = Depends(get_db),
                           token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    mailbox = imail_archive.owner(db, address)
    result = imail_archive.record(db, mailbox, entry_id, payload)
    if "receipt_index" in result:
        try:
            result["receipt_status"] = _deliver_receipt(
                db, mailbox, entry_id, result["receipt_index"], address, password, 0)
        except Exception:
            # The payment is already committed. Never prompt a second payment on a mail error.
            db.rollback()
            result["receipt_status"] = "unconfirmed"
    return result


@router.get("/business-documents/invoices/{entry_id}/receipts/{index}")
def download_payment_receipt(request: Request, response: Response, entry_id: ArchiveId, index: int,
                             db: Session = Depends(get_db),
                             token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, _ = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    mailbox = imail_archive.owner(db, address)
    _, data, payment = imail_archive.receipt_entry(db, mailbox, entry_id, index)
    if any(p.get("reverses") == payment["receipt"] for p in data["payments"]):
        raise HTTPException(409, "Payment reversed")
    source = imail_archive.read(db, mailbox, entry_id)["data"]
    pdf = ithute_docs.payment_receipt(source, address, payment)
    return {"filename": payment["receipt_number"] + ".pdf", "content": pdf["pdf_base64"]}


@router.post("/business-documents/invoices/{entry_id}/receipts/{index}/email")
def retry_payment_receipt(request: Request, response: Response, entry_id: ArchiveId, index: int,
                          attempt: int = Query(ge=0), db: Session = Depends(get_db),
                          token: Annotated[str | None, Cookie(alias=settings.webmail_session_cookie_name)] = None):
    address, password = _scoped_credentials(request, token)
    response.headers["Cache-Control"] = "private, no-store"
    mailbox = imail_archive.owner(db, address)
    return {"receipt_status": _deliver_receipt(db, mailbox, entry_id, index, address, password, attempt)}


@router.post("/business-documents/invoices/{entry_id}/reversals")
def reverse_invoice_payment(entry_id: ArchiveId, payload: imail_archive.Reversal,
                            mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_archive.record(db, mailbox, entry_id, payload)


@router.post("/business-documents/invoices/{entry_id}/repeat")
def repeat_invoice(entry_id: ArchiveId, payload: imail_archive.Repeat,
                   mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_archive.repeat(db, mailbox, entry_id, payload)


@router.post("/business-documents/reports")
def business_report(payload: imail_reports.Selection, mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_reports.generate(db, mailbox, payload)


@router.get("/business-documents/invoices/{entry_id}/credits/{index}")
def invoice_credit_note(entry_id: ArchiveId, index: int, mailbox=Depends(_archive_owner),
                        db: Session = Depends(get_db)):
    return imail_reports.credit_note(db, mailbox, entry_id, index)


@router.get("/business-documents/activity")
def document_activity(offset: int = Query(0, ge=0, le=1000000), mailbox=Depends(_archive_owner),
                      db: Session = Depends(get_db)):
    return imail_archive.history(db, mailbox, offset)


@router.get("/business-documents/reviews")
def document_reviews(mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_archive.review_queue(db, mailbox)


@router.post("/business-documents/reviews/{entry_id}/assign")
def request_document_review(entry_id: ArchiveId, payload: imail_archive.Assignment,
                            mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_archive.assign(db, mailbox, entry_id, payload)


@router.get("/business-documents/reviews/{entry_id}/preview")
def preview_for_review(entry_id: ArchiveId, revision: int, mailbox=Depends(_archive_owner),
                       db: Session = Depends(get_db)):
    try:
        return imail_archive.review_preview(db, mailbox, entry_id, revision)
    except (httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(503, "Cannot verify totals") from exc


@router.post("/business-documents/reviews/{entry_id}/decision")
def document_review_decision(entry_id: ArchiveId, payload: imail_archive.Decision,
                             mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_archive.decide(db, mailbox, entry_id, payload)


@router.post("/business-documents/invoices/{entry_id}/ipay")
def invoice_checkout(entry_id: ArchiveId, payload: imail_ipay.Command,
                     mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_ipay.execute(db, mailbox, entry_id, payload)


@router.get("/business-documents/invoices/{entry_id}/ipay/{file_kind}")
def invoice_checkout_document(entry_id: ArchiveId, file_kind: imail_ipay.FileKind,
                              mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    try:
        return imail_ipay.document(db, mailbox, entry_id, file_kind)
    except (httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(503, "Document totals unavailable") from exc


@router.post("/business-documents/accounts")
def accounts_report(payload: imail_accounting.Period, mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_accounting.generate(db, mailbox, payload)


@router.post("/business-documents/accounts/entries", status_code=201)
def accounts_entry(payload: imail_accounting.Entry, mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_accounting.post(db, mailbox, payload)


@router.get("/business-documents/accounts/orders/{entry_id}")
def order_pdf(entry_id: ArchiveId, mailbox=Depends(_archive_owner), db: Session = Depends(get_db)):
    return imail_accounting.purchase_order(db, mailbox, entry_id)
