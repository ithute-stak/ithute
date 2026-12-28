"""Productivity routes. Bind a fresh instance to the supplied infrastructure."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def bind(
    *,
    ConnectedMailAccount,
    ConnectedMailError,
    MailReadReceiptEvidence,
    Mailbox,
    MailboxRule,
    MailboxStatus,
    ScheduledMail,
    WebmailError,
    config_for_account,
    connected_flags,
    connected_messages,
    connected_move,
    encrypt_secret,
    get_db,
    hash_token,
    hosted_flags,
    hosted_messages,
    hosted_move,
    session_credentials,
    settings,
    start_scheduled_mail_worker,
    webmail_redis,
    seal_job=None,
    call_owner=None,
    call_scheduled_payload=None,
):
    router = APIRouter(prefix="/webmail", tags=["webmail-productivity"])
    HOSTED_COOKIE = settings.webmail_session_cookie_name
    RULE_ACTIONS = {"mark_read", "mark_unread", "star", "unstar", "move_to"}

    class RuleIn(BaseModel):
        name: str = Field(min_length=2, max_length=160)
        enabled: bool = True
        connected_account_id: UUID | None = None
        conditions: dict[str, Any] = Field(default_factory=dict)
        actions: list[dict[str, Any]] = Field(min_length=1, max_length=20)

    class RulePatch(BaseModel):
        name: str | None = Field(default=None, min_length=2, max_length=160)
        enabled: bool | None = None
        conditions: dict[str, Any] | None = None
        actions: list[dict[str, Any]] | None = Field(
            default=None, min_length=1, max_length=20
        )

    class ScheduledAttachment(BaseModel):
        invoice_ticket: str | None = Field(
            default=None, min_length=1, max_length=600000
        )
        invoice_id: UUID | None = None
        invoice_revision: int = Field(default=0, ge=0, lt=2147483647)
        filename: str = Field(min_length=1, max_length=255)
        content_type: str = Field(
            default="application/octet-stream", min_length=1, max_length=255
        )
        content_b64: str = Field(min_length=1, max_length=25_000_000)

    class ScheduledDraftVersion(BaseModel):
        uidvalidity: int = Field(strict=True, ge=1, le=4294967295)
        uid: int = Field(strict=True, ge=1, le=4294967295)

    class ScheduleIn(BaseModel):
        draft_version: ScheduledDraftVersion | None = None
        connected_account_id: UUID | None = None
        to: list[EmailStr] = Field(min_length=1, max_length=100)
        cc: list[EmailStr] = Field(default_factory=list, max_length=100)
        bcc: list[EmailStr] = Field(default_factory=list, max_length=100)
        subject: str = Field(default="", max_length=998)
        body_text: str = Field(default="", max_length=2_000_000)
        body_html: str = Field(default="", max_length=2_000_000)
        attachments: list[ScheduledAttachment] = Field(
            default_factory=list, max_length=20
        )
        scheduled_at: datetime | None = None
        delay_seconds: int | None = Field(default=None, ge=16, le=300)
        request_read_receipt: bool = False

    def _owner(token: str | None, db: Session) -> tuple[Mailbox, str]:
        try:
            address, password = session_credentials(token or "")
        except WebmailError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        mailbox = db.scalar(
            select(Mailbox).where(
                Mailbox.address == address.lower(),
                Mailbox.status == MailboxStatus.active,
            )
        )
        if mailbox is None:
            raise HTTPException(
                status_code=401, detail="Sign in to an active Ithute-hosted mailbox"
            )
        return mailbox, password

    def _owned_account(
        db: Session, mailbox: Mailbox, account_id: UUID
    ) -> ConnectedMailAccount:
        account = db.get(ConnectedMailAccount, account_id)
        if account is None or account.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Connected account not found")
        return account

    def _validate_conditions(value: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "from_contains",
            "to_contains",
            "subject_contains",
            "has_attachment",
            "unread",
        }
        clean = {key: item for key, item in value.items() if key in allowed}
        for key in ("from_contains", "to_contains", "subject_contains"):
            if key in clean:
                clean[key] = str(clean[key]).strip()[:320]
                if not clean[key]:
                    clean.pop(key, None)
        for key in ("has_attachment", "unread"):
            if key in clean:
                clean[key] = bool(clean[key])
        if not clean:
            raise HTTPException(
                status_code=422, detail="Add at least one supported rule condition"
            )
        return clean

    def _validate_actions(value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for raw in value:
            action = str(raw.get("type") or "").strip().lower()
            if action not in RULE_ACTIONS:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unsupported mail rule action: {action or 'missing'}",
                )
            item: dict[str, Any] = {"type": action}
            if action == "move_to":
                folder = str(raw.get("folder") or "").strip()[:255]
                if not folder:
                    raise HTTPException(
                        status_code=422,
                        detail="move_to rules require a destination folder",
                    )
                item["folder"] = folder
            result.append(item)
        if not result:
            raise HTTPException(status_code=422, detail="Add at least one rule action")
        return result

    def _rule_payload(rule: MailboxRule) -> dict:
        return {
            "id": str(rule.id),
            "name": rule.name,
            "enabled": rule.enabled,
            "connected_account_id": str(rule.connected_account_id)
            if rule.connected_account_id
            else None,
            "conditions": rule.conditions_json,
            "actions": rule.actions_json,
            "run_count": rule.run_count,
            "last_run_at": rule.last_run_at.isoformat() if rule.last_run_at else None,
            "last_error": rule.last_error,
        }

    def _matches(row: dict, conditions: dict[str, Any]) -> bool:
        if (
            "from_contains" in conditions
            and conditions["from_contains"].lower()
            not in str(row.get("from") or "").lower()
        ):
            return False
        if (
            "to_contains" in conditions
            and conditions["to_contains"].lower()
            not in str(row.get("to") or "").lower()
        ):
            return False
        if (
            "subject_contains" in conditions
            and conditions["subject_contains"].lower()
            not in str(row.get("subject") or "").lower()
        ):
            return False
        if "has_attachment" in conditions and bool(row.get("attachments")) != bool(
            conditions["has_attachment"]
        ):
            return False
        if "unread" in conditions and (not bool(row.get("seen"))) != bool(
            conditions["unread"]
        ):
            return False
        return True

    def _processed_key(rule: MailboxRule, row: dict) -> str:
        identity = str(row.get("message_id") or row.get("uid") or "")
        return f"webmail:rule-applied:{rule.id}:{hash_token(identity)}"

    def _apply_actions_hosted(
        mailbox: Mailbox, password: str, row: dict, actions: list[dict]
    ) -> None:
        uid = str(row["uid"])
        folder = "INBOX"
        for action in actions:
            kind = action["type"]
            if kind == "mark_read":
                hosted_flags(mailbox.address, password, uid, folder, seen=True)
            elif kind == "mark_unread":
                hosted_flags(mailbox.address, password, uid, folder, seen=False)
            elif kind == "star":
                hosted_flags(mailbox.address, password, uid, folder, flagged=True)
            elif kind == "unstar":
                hosted_flags(mailbox.address, password, uid, folder, flagged=False)
            elif kind == "move_to":
                hosted_move(
                    mailbox.address, password, uid, folder, str(action["folder"])
                )
                break

    def _apply_actions_connected(
        account: ConnectedMailAccount, db: Session, row: dict, actions: list[dict]
    ) -> None:
        config = config_for_account(account, db)
        uid = str(row["uid"])
        folder = "INBOX"
        for action in actions:
            kind = action["type"]
            if kind == "mark_read":
                connected_flags(config, uid, folder, seen=True)
            elif kind == "mark_unread":
                connected_flags(config, uid, folder, seen=False)
            elif kind == "star":
                connected_flags(config, uid, folder, flagged=True)
            elif kind == "unstar":
                connected_flags(config, uid, folder, flagged=False)
            elif kind == "move_to":
                connected_move(config, uid, folder, str(action["folder"]))
                break

    @router.get("/rules")
    def list_rules(
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_owner(token, db)
        rows = db.scalars(
            select(MailboxRule)
            .where(MailboxRule.mailbox_id == mailbox.id)
            .order_by(MailboxRule.name)
        ).all()
        return {"items": [_rule_payload(row) for row in rows]}

    @router.post("/rules", status_code=201)
    def create_rule(
        payload: RuleIn,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_owner(token, db)
        if payload.connected_account_id:
            _owned_account(db, mailbox, payload.connected_account_id)
        rule = MailboxRule(
            mailbox_id=mailbox.id,
            connected_account_id=payload.connected_account_id,
            name=" ".join(payload.name.split()),
            enabled=payload.enabled,
            conditions_json=_validate_conditions(payload.conditions),
            actions_json=_validate_actions(payload.actions),
        )
        db.add(rule)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=409, detail="A rule with this name already exists"
            ) from exc
        db.refresh(rule)
        return _rule_payload(rule)

    @router.patch("/rules/{rule_id}")
    def update_rule(
        rule_id: UUID,
        payload: RulePatch,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_owner(token, db)
        rule = db.get(MailboxRule, rule_id)
        if rule is None or rule.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Mail rule not found")
        if payload.name is not None:
            rule.name = " ".join(payload.name.split())
        if payload.enabled is not None:
            rule.enabled = payload.enabled
        if payload.conditions is not None:
            rule.conditions_json = _validate_conditions(payload.conditions)
        if payload.actions is not None:
            rule.actions_json = _validate_actions(payload.actions)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=409, detail="A rule with this name already exists"
            ) from exc
        return _rule_payload(rule)

    @router.delete("/rules/{rule_id}", status_code=204)
    def delete_rule(
        rule_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_owner(token, db)
        rule = db.get(MailboxRule, rule_id)
        if rule is None or rule.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Mail rule not found")
        db.delete(rule)
        db.commit()

    @router.post("/rules/run")
    def run_rules(
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, password = call_owner(token, db)
        rules = db.scalars(
            select(MailboxRule)
            .where(MailboxRule.mailbox_id == mailbox.id, MailboxRule.enabled.is_(True))
            .order_by(MailboxRule.created_at)
        ).all()
        applied = 0
        checked = 0
        store = webmail_redis()
        for rule in rules:
            try:
                if rule.connected_account_id:
                    account = _owned_account(db, mailbox, rule.connected_account_id)
                    rows = connected_messages(
                        config_for_account(account, db), "INBOX", 100, 0, ""
                    ).get("items", [])
                else:
                    rows = hosted_messages(
                        mailbox.address, password, "INBOX", 100, 0, ""
                    ).get("items", [])
                for row in rows:
                    checked += 1
                    if not _matches(row, dict(rule.conditions_json or {})):
                        continue
                    key = _processed_key(rule, row)
                    if store.get(key):
                        continue
                    if rule.connected_account_id:
                        _apply_actions_connected(
                            account, db, row, list(rule.actions_json or [])
                        )
                    else:
                        _apply_actions_hosted(
                            mailbox, password, row, list(rule.actions_json or [])
                        )
                    store.setex(key, 30 * 86400, "1")
                    applied += 1
                    rule.run_count += 1
                rule.last_run_at = datetime.now(timezone.utc)
                rule.last_error = None
            except (WebmailError, ConnectedMailError, Exception) as exc:
                rule.last_error = str(exc)[:2000]
            db.commit()
        return {
            "rules": len(rules),
            "messages_checked": checked,
            "actions_applied": applied,
        }

    def _scheduled_payload(row: ScheduledMail) -> dict:
        return {
            "id": str(row.id),
            "connected_account_id": str(row.connected_account_id)
            if row.connected_account_id
            else None,
            "source_key": row.source_key if row.connected_account_id else "hosted",
            "to": row.to_json,
            "cc": row.cc_json,
            "bcc": row.bcc_json,
            "subject": row.subject,
            "scheduled_at": row.scheduled_at.isoformat(),
            "status": row.status,
            "error": row.error,
            "sent_at": row.sent_at.isoformat() if row.sent_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }

    @router.get("/scheduled")
    def list_scheduled(
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_owner(token, db)
        rows = db.scalars(
            select(ScheduledMail)
            .where(ScheduledMail.mailbox_id == mailbox.id)
            .order_by(ScheduledMail.scheduled_at.desc())
            .limit(100)
        ).all()
        return {"items": [call_scheduled_payload(row) for row in rows]}

    @router.post("/scheduled", status_code=201)
    def schedule_message(
        payload: ScheduleIn,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, password = call_owner(token, db)
        now = datetime.now(timezone.utc)
        if payload.delay_seconds is not None:
            if payload.scheduled_at is not None:
                raise HTTPException(
                    status_code=422,
                    detail="Use either scheduled_at or delay_seconds, not both",
                )
            scheduled_at = now + timedelta(seconds=payload.delay_seconds)
        else:
            scheduled_at = payload.scheduled_at
            if scheduled_at is None:
                raise HTTPException(
                    status_code=422, detail="scheduled_at or delay_seconds is required"
                )
            if scheduled_at.tzinfo is None:
                raise HTTPException(
                    status_code=422, detail="scheduled_at must include a timezone"
                )
            if scheduled_at <= now + timedelta(seconds=15):
                raise HTTPException(
                    status_code=422,
                    detail="Schedule mail at least 15 seconds in the future",
                )
            if scheduled_at > now + timedelta(days=365):
                raise HTTPException(
                    status_code=422,
                    detail="Scheduled mail cannot be more than one year in the future",
                )

        account = None
        if payload.connected_account_id:
            account = _owned_account(db, mailbox, payload.connected_account_id)
            if account.status not in {"active", "error"}:
                raise HTTPException(
                    status_code=409,
                    detail="Connected account needs attention before scheduling mail",
                )

        attachments = [
            item.model_dump(mode="json", exclude_defaults=True)
            | {"content_type": item.content_type}
            for item in payload.attachments
        ]
        if payload.connected_account_id and any(
            item.get("invoice_ticket") for item in attachments
        ):
            raise HTTPException(422, "Schedule invoices from the issuing mailbox")
        total_b64 = sum(len(item.get("content_b64") or "") for item in attachments)
        if total_b64 > 22_000_000:
            raise HTTPException(
                status_code=413, detail="Scheduled attachments are too large"
            )

        # Keep the draft reference on the durable job across restarts and retries.
        source = str(account.id) if account else "hosted"
        if payload.draft_version and account is None:
            version = payload.draft_version
            source = f"hosted:draft:{version.uidvalidity}:{version.uid}"
        row = ScheduledMail(
            mailbox_id=mailbox.id,
            connected_account_id=account.id if account else None,
            source_key=source,
            to_json=[str(item) for item in payload.to],
            cc_json=[str(item) for item in payload.cc],
            bcc_json=[str(item) for item in payload.bcc],
            subject=payload.subject,
            body_text=payload.body_text,
            body_html=payload.body_html,
            attachments_json=attachments,
            request_read_receipt=payload.request_read_receipt
            if account is None
            else False,
            auth_secret_encrypted=None if account else encrypt_secret(password),
            scheduled_at=scheduled_at,
            status="queued",
        )
        if seal_job:
            seal_job(row, mailbox, password)
        db.add(row)
        db.commit()
        db.refresh(row)
        start_scheduled_mail_worker()
        return call_scheduled_payload(row)

    @router.get("/scheduled/{job_id}")
    def delivery_status(
        job_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_owner(token, db)
        row = db.get(ScheduledMail, job_id)
        if row is None or row.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Scheduled message not found")
        return {"status": row.status}

    @router.post("/scheduled/{job_id}/cancel")
    def cancel_scheduled(
        job_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, _ = call_owner(token, db)
        row = db.get(ScheduledMail, job_id, with_for_update=True)
        if row is None or row.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Scheduled message not found")
        if row.status not in {"queued", "failed"}:
            raise HTTPException(
                status_code=409,
                detail="This scheduled message can no longer be cancelled",
            )
        row.status = "cancelled"
        row.auth_secret_encrypted = None
        db.commit()
        return call_scheduled_payload(row)

    @router.post("/scheduled/{job_id}/retry")
    def retry_scheduled(
        job_id: UUID,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        mailbox, password = call_owner(token, db)
        row = db.get(ScheduledMail, job_id, with_for_update=True)
        if row is None or row.mailbox_id != mailbox.id:
            raise HTTPException(status_code=404, detail="Scheduled message not found")
        if row.status != "failed":
            raise HTTPException(
                status_code=409, detail="Only failed scheduled messages can be retried"
            )
        row.status = "queued"
        row.error = None
        row.scheduled_at = datetime.now(timezone.utc) + timedelta(seconds=20)
        if seal_job:
            seal_job(row, mailbox, password)
        elif row.connected_account_id is None:
            row.auth_secret_encrypted = encrypt_secret(password)
        db.commit()
        start_scheduled_mail_worker()
        return call_scheduled_payload(row)

    @router.get("/read-receipts")
    def read_receipt_evidence(
        message_id: str,
        token: Annotated[str | None, Cookie(alias=HOSTED_COOKIE)] = None,
        db: Session = Depends(get_db),
    ):
        """List unverified evidence only; never imply a message has been read."""
        mailbox, _ = call_owner(token, db)
        if (
            len(message_id) > 998
            or not message_id.startswith("<")
            or not message_id.endswith(">")
            or any(ch in message_id for ch in ("\r", "\n"))
        ):
            raise HTTPException(status_code=422, detail="Invalid Message-ID")
        rows = db.scalars(
            select(MailReadReceiptEvidence)
            .where(
                MailReadReceiptEvidence.mailbox_id == mailbox.id,
                MailReadReceiptEvidence.original_message_id == message_id,
            )
            .order_by(MailReadReceiptEvidence.received_at.desc())
            .limit(100)
        ).all()
        return {
            "message_id": message_id,
            "read_confirmed": False,
            "items": [
                {
                    "recipient": item.recipient,
                    "disposition": item.disposition,
                    "evidence_status": item.evidence_status,
                    "received_at": item.received_at.isoformat(),
                }
                for item in rows
            ],
        }

    if call_owner is None:
        call_owner = _owner
    if call_scheduled_payload is None:
        call_scheduled_payload = _scheduled_payload
    return SimpleNamespace(
        router=router,
        HOSTED_COOKIE=HOSTED_COOKIE,
        RULE_ACTIONS=RULE_ACTIONS,
        RuleIn=RuleIn,
        RulePatch=RulePatch,
        ScheduledAttachment=ScheduledAttachment,
        ScheduledDraftVersion=ScheduledDraftVersion,
        ScheduleIn=ScheduleIn,
        _owner=_owner,
        _owned_account=_owned_account,
        _validate_conditions=_validate_conditions,
        _validate_actions=_validate_actions,
        _rule_payload=_rule_payload,
        _matches=_matches,
        _processed_key=_processed_key,
        _apply_actions_hosted=_apply_actions_hosted,
        _apply_actions_connected=_apply_actions_connected,
        list_rules=list_rules,
        create_rule=create_rule,
        update_rule=update_rule,
        delete_rule=delete_rule,
        run_rules=run_rules,
        _scheduled_payload=_scheduled_payload,
        list_scheduled=list_scheduled,
        schedule_message=schedule_message,
        delivery_status=delivery_status,
        cancel_scheduled=cancel_scheduled,
        retry_scheduled=retry_scheduled,
        read_receipt_evidence=read_receipt_evidence,
    )
