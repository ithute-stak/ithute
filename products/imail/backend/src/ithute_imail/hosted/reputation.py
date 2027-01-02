"""Mailbox-scoped sender reputation and shadow prediction policy."""

from datetime import datetime, timezone
from time import perf_counter
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session


def bind(
    *,
    MailThreatModelVersion,
    MailThreatShadowPrediction,
    Mailbox,
    MailboxStatus,
    TrustedSenderProfile,
    analyze_mail_message,
    automatic_rollback,
    baseline_floor,
    baseline_probabilities,
    deterministic_canary_member,
    feature_snapshot,
    observe_reputation,
    predict,
    serving_source,
):
    def _trusted_sender_registry(
        db: Session, address: str
    ) -> tuple[Mailbox | None, list[dict]]:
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
            start_at = (
                model.canary_started_at
                if model.lifecycle_state == "canary"
                else model.activated_at
            )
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
                if (
                    model.lifecycle_state == "canary"
                    and not deterministic_canary_member(
                        model_id=str(model.id),
                        mailbox_id=str(row.mailbox_id),
                        message_ref=row.message_ref,
                    )
                ):
                    continue
                rows.append(
                    {
                        "verified_label": row.verified_label,
                        "candidate_probabilities": row.probabilities_json,
                        "baseline_probabilities": row.baseline_json,
                        "latency_ms": row.latency_ms,
                    }
                )
            decision = automatic_rollback(rows)
            if not decision["rollback"]:
                continue
            model.lifecycle_state = "retired_or_rolled_back"
            model.retired_at = now
            model.rollback_reason = "Automatic rollback: " + ", ".join(
                decision["reasons"]
            )
            model.shadow_metrics_json = (
                decision.get("validation") or model.shadow_metrics_json
            )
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
                MailThreatModelVersion.lifecycle_state.in_(
                    ["shadow", "qualified", "canary"]
                ),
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
            .order_by(
                MailThreatModelVersion.activated_at.desc(),
                MailThreatModelVersion.created_at.desc(),
            )
            .limit(1)
        )
        if challenger is None and active is None:
            return None

        message_ref = str(
            message_payload.get("message_id")
            or f"uid:{message_payload.get('uid') or ''}"
        )[:512]
        features = feature_snapshot(message_payload, intelligence)
        security = (
            intelligence.get("security")
            if isinstance(intelligence.get("security"), dict)
            else {}
        )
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
            challenger_state=challenger.lifecycle_state
            if challenger is not None
            else None,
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
            "serving_model_id": serving_result.get("model_id")
            if serving_result
            else None,
            "active_champion": (
                {
                    "model_id": active_result["model_id"],
                    "version": active_result["version"],
                    "probabilities": active_result["probabilities"],
                    "latency_ms": active_result["latency_ms"],
                }
                if active_result is not None
                and primary.get("model_id") != active_result.get("model_id")
                else None
            ),
        }

    return SimpleNamespace(
        _trusted_sender_registry=_trusted_sender_registry,
        _analyze_with_reputation=_analyze_with_reputation,
        _resolve_shadow_predictions=_resolve_shadow_predictions,
        _automatic_rollback_models=_automatic_rollback_models,
        _prediction_for_model=_prediction_for_model,
        _shadow_score_message=_shadow_score_message,
    )
