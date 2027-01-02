"""Hosted intelligence. Bind a fresh instance to the supplied infrastructure."""

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..inbox import routes as inbox_routes


def bind(
    *,
    MailIntelligenceVerdict,
    Mailbox,
    MailboxStatus,
    PhishingFinding,
    WebmailError,
    _analyze_with_reputation,
    _automatic_rollback_models,
    _failure,
    _resolve_shadow_predictions,
    _scoped_credentials,
    _shadow_score_message,
    _trusted_sender_registry,
    _uid,
    conversation_messages,
    feature_snapshot,
    folder_counts,
    folders,
    get_db,
    message,
    messages,
    messages_with_bodies,
    observe_sender_behavior,
    record_verified_verdict,
    router,
    settings,
    training_readiness,
):
    list_folders, counts, list_messages, related_messages, get_message = (
        inbox_routes.register_reads(
            router,
            Session=Session,
            get_db=get_db,
            cookie=settings.webmail_session_cookie_name,
            folders=lambda *args, **kwargs: folders(*args, **kwargs),
            folder_counts=lambda *args, **kwargs: folder_counts(*args, **kwargs),
            messages=lambda *args, **kwargs: messages(*args, **kwargs),
            conversation_messages=lambda *args, **kwargs: conversation_messages(
                *args, **kwargs
            ),
            message=lambda *args, **kwargs: message(*args, **kwargs),
            trusted_sender_registry=lambda *args, **kwargs: _trusted_sender_registry(
                *args, **kwargs
            ),
            analyze_with_reputation=lambda *args, **kwargs: _analyze_with_reputation(
                *args, **kwargs
            ),
            observe_sender_behavior=lambda *args, **kwargs: observe_sender_behavior(
                *args, **kwargs
            ),
            shadow_score_message=lambda *args, **kwargs: _shadow_score_message(
                *args, **kwargs
            ),
            scoped_credentials=lambda *args, **kwargs: _scoped_credentials(
                *args, **kwargs
            ),
            failure=lambda *args, **kwargs: _failure(*args, **kwargs),
            parse_uid=lambda *args, **kwargs: _uid(*args, **kwargs),
        )
    )

    @router.get("/messages/{uid}/intelligence")
    def get_message_intelligence(
        request: Request,
        uid: str,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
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
    def analyze_message_batch(
        request: Request,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        limit: int = Query(default=20, ge=1, le=25),
        offset: int = Query(default=0, ge=0, le=100000),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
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
    def save_message_intelligence_verdict(
        request: Request,
        uid: str,
        payload: MailIntelligenceVerdict,
        folder: str = Query(default="INBOX", min_length=1, max_length=255),
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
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
            existing_label = str(
                (existing.metadata_json or {}).get("verified_label")
                or existing.action_taken
                or ""
            )
            if existing_label != payload.label:
                raise HTTPException(
                    status_code=409,
                    detail="Verified mail intelligence verdict is immutable",
                )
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
                "confidence": float(
                    (existing.metadata_json or {}).get("label_confidence")
                    or payload.confidence
                ),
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
    def mail_intelligence_training_status(
        request: Request,
        token: Annotated[
            str | None, Cookie(alias=settings.webmail_session_cookie_name)
        ] = None,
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
                "label": str(
                    (finding.metadata_json or {}).get("verified_label")
                    or finding.action_taken
                    or ""
                ),
                "confidence": float(
                    (finding.metadata_json or {}).get("label_confidence") or 0.0
                ),
            }
            for finding in findings
        ]
        return training_readiness(rows)

    return SimpleNamespace(
        list_folders=list_folders,
        counts=counts,
        list_messages=list_messages,
        related_messages=related_messages,
        get_message=get_message,
        get_message_intelligence=get_message_intelligence,
        analyze_message_batch=analyze_message_batch,
        save_message_intelligence_verdict=save_message_intelligence_verdict,
        mail_intelligence_training_status=mail_intelligence_training_status,
    )
