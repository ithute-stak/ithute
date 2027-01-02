import hashlib, uuid
from email.utils import getaddresses
from typing import Any


def sender_identity(
    message: dict[str, Any], *, tenant_id: uuid.UUID | None = None
) -> tuple[str, str, str]:
    addresses = [
        addr.lower()
        for _, addr in getaddresses([str(message.get("from") or "")])
        if addr
    ]
    sender = addresses[0] if addresses else ""
    domain = sender.rsplit("@", 1)[-1].strip(".") if "@" in sender else ""
    scope = str(tenant_id or "unscoped")
    sender_hash = (
        hashlib.sha256(f"{scope}|{sender}".encode("utf-8")).hexdigest()
        if sender
        else ""
    )
    return sender, domain, sender_hash


def _state(score: int, confidence: float) -> str:
    if confidence < 0.35:
        return "unknown"
    if score >= 80:
        return "strong"
    if score >= 65:
        return "good"
    if score >= 45:
        return "neutral"
    if score >= 25:
        return "watch"
    return "poor"


def _confidence(observations: int, verified_total: int) -> float:
    observation_component = min(0.68, observations / 75.0)
    verdict_component = min(0.27, verified_total / 12.0)
    return round(min(0.98, 0.05 + observation_component + verdict_component), 3)


def _score(
    *,
    observations: int,
    authenticated: int,
    failures: int,
    suspicious_links: int,
    legitimate: int,
    phishing: int,
    bec: int,
    trusted_matches: int,
    domain_age_days: int | None = None,
    identity_status: str = "unverified",
) -> tuple[int, dict[str, Any]]:
    score = 50
    evidence: dict[str, Any] = {}
    denominator = max(1, observations)
    auth_rate = authenticated / denominator
    failure_rate = failures / denominator
    suspicious_rate = suspicious_links / denominator

    if observations >= 5 and auth_rate >= 0.95:
        score += 15
        evidence["authentication_consistency"] = "strong"
    elif observations >= 5 and auth_rate >= 0.80:
        score += 7
        evidence["authentication_consistency"] = "good"

    if failures:
        penalty = min(35, 8 + int(failure_rate * 70))
        score -= penalty
        evidence["authentication_failure_penalty"] = penalty

    if suspicious_links:
        penalty = min(25, 5 + int(suspicious_rate * 50))
        score -= penalty
        evidence["suspicious_link_penalty"] = penalty

    if legitimate:
        bonus = min(25, legitimate * 4)
        score += bonus
        evidence["verified_legitimate_bonus"] = bonus

    if phishing:
        penalty = min(55, 25 + phishing * 8)
        score -= penalty
        evidence["verified_phishing_penalty"] = penalty

    if bec:
        penalty = min(65, 35 + bec * 10)
        score -= penalty
        evidence["verified_bec_penalty"] = penalty

    if trusted_matches:
        bonus = min(12, 4 + trusted_matches // 3)
        score += bonus
        evidence["trusted_registry_bonus"] = bonus

    if domain_age_days is not None:
        if domain_age_days < 30:
            score -= 12
            evidence["new_domain_penalty"] = 12
        elif domain_age_days >= 365:
            score += 5
            evidence["established_domain_bonus"] = 5

    normalized_identity = str(identity_status or "unverified").lower()
    if normalized_identity in {
        "verified",
        "known_business",
        "known_government",
        "known_bank",
    }:
        score += 8
        evidence["domain_identity_bonus"] = 8
    elif normalized_identity in {"suspicious", "disposable", "impersonation"}:
        score -= 25
        evidence["domain_identity_penalty"] = 25

    score = max(0, min(100, score))
    evidence["auth_rate"] = round(auth_rate, 3)
    evidence["failure_rate"] = round(failure_rate, 3)
    evidence["suspicious_link_rate"] = round(suspicious_rate, 3)
    return score, evidence
