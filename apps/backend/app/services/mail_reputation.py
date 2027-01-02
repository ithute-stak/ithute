from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DomainIntelligenceProfile, SenderReputationProfile
from app.services.mail_operations_product import sender_identity, _state, _confidence, _score

MAX_RECENT_MESSAGE_REFS = 100


def _recent_refs(profile: SenderReputationProfile | DomainIntelligenceProfile) -> list[str]:
    evidence = profile.evidence_json if isinstance(profile.evidence_json, dict) else {}
    refs = evidence.get("recent_message_refs")
    return [str(item) for item in refs] if isinstance(refs, list) else []


def _set_recent_refs(profile: SenderReputationProfile | DomainIntelligenceProfile, refs: list[str], score_evidence: dict[str, Any]) -> None:
    existing = profile.evidence_json if isinstance(profile.evidence_json, dict) else {}
    profile.evidence_json = {
        **existing,
        **score_evidence,
        "recent_message_refs": refs[-MAX_RECENT_MESSAGE_REFS:],
        "raw_message_content_stored": False,
    }


def reputation_context(db: Session, *, tenant_id: uuid.UUID, message: dict[str, Any]) -> dict[str, Any]:
    _sender, domain, sender_hash = sender_identity(message, tenant_id=tenant_id)
    if not sender_hash or not domain:
        return {"available": False, "sender": None, "domain": None, "risk_adjustment": 0}

    sender_profile = db.scalar(
        select(SenderReputationProfile).where(
            SenderReputationProfile.tenant_id == tenant_id,
            SenderReputationProfile.sender_hash == sender_hash,
        )
    )
    domain_profile = db.scalar(
        select(DomainIntelligenceProfile).where(
            DomainIntelligenceProfile.tenant_id == tenant_id,
            DomainIntelligenceProfile.domain == domain,
        )
    )

    sender_score = sender_profile.score if sender_profile is not None else 50
    sender_confidence = sender_profile.confidence if sender_profile is not None else 0.0
    domain_score = domain_profile.score if domain_profile is not None else 50
    domain_confidence = domain_profile.confidence if domain_profile is not None else 0.0
    confidence = max(sender_confidence, domain_confidence)
    combined_score = round(sender_score * 0.65 + domain_score * 0.35)

    adjustment = 0
    if confidence >= 0.45:
        if combined_score < 25:
            adjustment = 20
        elif combined_score < 40:
            adjustment = 12
        elif combined_score >= 85 and confidence >= 0.70:
            adjustment = -10
        elif combined_score >= 70 and confidence >= 0.60:
            adjustment = -5

    return {
        "available": sender_profile is not None or domain_profile is not None,
        "sender": {
            "score": sender_score,
            "state": sender_profile.state if sender_profile is not None else "unknown",
            "confidence": sender_confidence,
            "observations": sender_profile.observations if sender_profile is not None else 0,
        },
        "domain": {
            "name": domain,
            "score": domain_score,
            "state": domain_profile.state if domain_profile is not None else "unknown",
            "confidence": domain_confidence,
            "observations": domain_profile.observations if domain_profile is not None else 0,
            "domain_age_days": domain_profile.domain_age_days if domain_profile is not None else None,
            "identity_status": domain_profile.identity_status if domain_profile is not None else "unverified",
            "enrichment_source": domain_profile.enrichment_source if domain_profile is not None else None,
            "enrichment_checked_at": domain_profile.enrichment_checked_at.isoformat() if domain_profile is not None and domain_profile.enrichment_checked_at else None,
        },
        "combined_score": combined_score,
        "confidence": round(confidence, 3),
        "risk_adjustment": adjustment,
        "privacy": {
            "sender_address_stored": False,
            "sender_hash_algorithm": "sha256",
            "raw_message_content_stored": False,
        },
    }


def observe_reputation(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    message: dict[str, Any],
    intelligence: dict[str, Any],
) -> dict[str, Any]:
    _sender, domain, sender_hash = sender_identity(message, tenant_id=tenant_id)
    if not sender_hash or not domain:
        return reputation_context(db, tenant_id=tenant_id, message=message)

    message_ref = str(message.get("message_id") or f"uid:{message.get('uid') or ''}")[:512]
    message_ref_hash = hashlib.sha256(message_ref.encode("utf-8")).hexdigest()
    trust = intelligence.get("trust") if isinstance(intelligence.get("trust"), dict) else {}
    auth = trust.get("authentication") if isinstance(trust.get("authentication"), dict) else {}
    urls = trust.get("url_intelligence") if isinstance(trust.get("url_intelligence"), dict) else {}
    authenticated = bool(auth.get("authenticated"))
    auth_failure = bool(auth.get("any_failure"))
    suspicious_links = int(urls.get("suspicious_count") or 0) > 0
    registry_verified = bool(trust.get("verified"))

    sender_profile = db.scalar(
        select(SenderReputationProfile).where(
            SenderReputationProfile.tenant_id == tenant_id,
            SenderReputationProfile.sender_hash == sender_hash,
        )
    )
    if sender_profile is None:
        sender_profile = SenderReputationProfile(tenant_id=tenant_id, sender_hash=sender_hash, sender_domain=domain)
        db.add(sender_profile)
        db.flush()

    domain_profile = db.scalar(
        select(DomainIntelligenceProfile).where(
            DomainIntelligenceProfile.tenant_id == tenant_id,
            DomainIntelligenceProfile.domain == domain,
        )
    )
    if domain_profile is None:
        domain_profile = DomainIntelligenceProfile(tenant_id=tenant_id, domain=domain)
        db.add(domain_profile)
        db.flush()

    now = datetime.now(timezone.utc)
    for profile in (sender_profile, domain_profile):
        refs = _recent_refs(profile)
        if message_ref_hash in refs:
            continue
        refs.append(message_ref_hash)
        profile.observations += 1
        profile.authenticated_messages += int(authenticated)
        profile.authentication_failures += int(auth_failure)
        profile.suspicious_link_messages += int(suspicious_links)
        profile.last_seen_at = now

        if isinstance(profile, SenderReputationProfile):
            profile.registry_verified_messages += int(registry_verified)
            trusted_matches = profile.registry_verified_messages
            domain_age = None
            identity_status = "unverified"
        else:
            profile.trusted_registry_matches += int(registry_verified)
            trusted_matches = profile.trusted_registry_matches
            domain_age = profile.domain_age_days
            identity_status = profile.identity_status

        score, score_evidence = _score(
            observations=profile.observations,
            authenticated=profile.authenticated_messages,
            failures=profile.authentication_failures,
            suspicious_links=profile.suspicious_link_messages,
            legitimate=profile.verified_legitimate,
            phishing=profile.verified_phishing,
            bec=profile.verified_bec,
            trusted_matches=trusted_matches,
            domain_age_days=domain_age,
            identity_status=identity_status,
        )
        verified_total = profile.verified_legitimate + profile.verified_phishing + profile.verified_bec
        profile.confidence = _confidence(profile.observations, verified_total)
        profile.score = score
        profile.state = _state(score, profile.confidence)
        _set_recent_refs(profile, refs, score_evidence)

    db.flush()
    return reputation_context(db, tenant_id=tenant_id, message=message)


def record_verified_verdict(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    message: dict[str, Any],
    label: str,
) -> None:
    normalized = str(label or "").lower()
    if normalized not in {"legitimate", "phishing", "bec"}:
        return
    _sender, domain, sender_hash = sender_identity(message, tenant_id=tenant_id)
    if not sender_hash or not domain:
        return

    sender_profile = db.scalar(
        select(SenderReputationProfile).where(
            SenderReputationProfile.tenant_id == tenant_id,
            SenderReputationProfile.sender_hash == sender_hash,
        )
    )
    domain_profile = db.scalar(
        select(DomainIntelligenceProfile).where(
            DomainIntelligenceProfile.tenant_id == tenant_id,
            DomainIntelligenceProfile.domain == domain,
        )
    )
    if sender_profile is None or domain_profile is None:
        observe_reputation(db, tenant_id=tenant_id, message=message, intelligence={})
        sender_profile = db.scalar(select(SenderReputationProfile).where(SenderReputationProfile.tenant_id == tenant_id, SenderReputationProfile.sender_hash == sender_hash))
        domain_profile = db.scalar(select(DomainIntelligenceProfile).where(DomainIntelligenceProfile.tenant_id == tenant_id, DomainIntelligenceProfile.domain == domain))

    for profile in (sender_profile, domain_profile):
        if profile is None:
            continue
        field = "verified_legitimate" if normalized == "legitimate" else "verified_phishing" if normalized == "phishing" else "verified_bec"
        setattr(profile, field, int(getattr(profile, field) or 0) + 1)
        if isinstance(profile, SenderReputationProfile):
            trusted_matches = profile.registry_verified_messages
            domain_age = None
            identity_status = "unverified"
        else:
            trusted_matches = profile.trusted_registry_matches
            domain_age = profile.domain_age_days
            identity_status = profile.identity_status
        score, evidence = _score(
            observations=profile.observations,
            authenticated=profile.authenticated_messages,
            failures=profile.authentication_failures,
            suspicious_links=profile.suspicious_link_messages,
            legitimate=profile.verified_legitimate,
            phishing=profile.verified_phishing,
            bec=profile.verified_bec,
            trusted_matches=trusted_matches,
            domain_age_days=domain_age,
            identity_status=identity_status,
        )
        verified_total = profile.verified_legitimate + profile.verified_phishing + profile.verified_bec
        profile.confidence = _confidence(profile.observations, verified_total)
        profile.score = score
        profile.state = _state(score, profile.confidence)
        _set_recent_refs(profile, _recent_refs(profile), evidence)


def refresh_domain_profile(profile: DomainIntelligenceProfile) -> None:
    score, evidence = _score(
        observations=profile.observations,
        authenticated=profile.authenticated_messages,
        failures=profile.authentication_failures,
        suspicious_links=profile.suspicious_link_messages,
        legitimate=profile.verified_legitimate,
        phishing=profile.verified_phishing,
        bec=profile.verified_bec,
        trusted_matches=profile.trusted_registry_matches,
        domain_age_days=profile.domain_age_days,
        identity_status=profile.identity_status,
    )
    verified_total = profile.verified_legitimate + profile.verified_phishing + profile.verified_bec
    profile.confidence = _confidence(profile.observations, verified_total)
    profile.score = score
    profile.state = _state(score, profile.confidence)
    _set_recent_refs(profile, _recent_refs(profile), evidence)


def reputation_profile_payload(profile: SenderReputationProfile | DomainIntelligenceProfile) -> dict[str, Any]:
    base = {
        "id": str(profile.id),
        "score": profile.score,
        "state": profile.state,
        "confidence": profile.confidence,
        "observations": profile.observations,
        "authenticated_messages": profile.authenticated_messages,
        "authentication_failures": profile.authentication_failures,
        "suspicious_link_messages": profile.suspicious_link_messages,
        "verified_legitimate": profile.verified_legitimate,
        "verified_phishing": profile.verified_phishing,
        "verified_bec": profile.verified_bec,
        "first_seen_at": profile.first_seen_at.isoformat(),
        "last_seen_at": profile.last_seen_at.isoformat(),
        "updated_at": profile.updated_at.isoformat(),
    }
    if isinstance(profile, SenderReputationProfile):
        return {
            **base,
            "kind": "sender",
            "sender_domain": profile.sender_domain,
            "registry_verified_messages": profile.registry_verified_messages,
        }
    return {
        **base,
        "kind": "domain",
        "domain": profile.domain,
        "trusted_registry_matches": profile.trusted_registry_matches,
        "domain_age_days": profile.domain_age_days,
        "identity_status": profile.identity_status,
        "enrichment_source": profile.enrichment_source,
        "enrichment_checked_at": profile.enrichment_checked_at.isoformat() if profile.enrichment_checked_at else None,
    }
