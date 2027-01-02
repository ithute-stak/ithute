import hashlib
import json
import re
import secrets
from datetime import datetime, timezone

import dns.exception
import dns.flags
import dns.message
import dns.query
import dns.rdatatype
import dns.resolver

from app.core.config import settings
from app.models.domains import Domain, DomainEvent, DomainStatus, DomainVerificationAttempt

from app.services.domains_product import (
    normalize_domain, new_verification_token, token_hash, verification_value,
    record_name, _normalize_nameservers, check_ownership, confirm,
)


def resolve_txt(name: str) -> list[str]:
    resolver = dns.resolver.Resolver()
    resolver.lifetime = 5.0
    answers = resolver.resolve(name, "TXT")
    values: list[str] = []
    for answer in answers:
        chunks = getattr(answer, "strings", None)
        if chunks:
            values.append(b"".join(chunks).decode("utf-8", errors="replace"))
        else:
            values.append(str(answer).strip('"'))
    return values


def resolve_delegated_ns(name: str) -> list[str]:
    """Read a domain's NS delegation from its parent zone.

    A normal recursive NS lookup can fail while a newly delegated domain is still
    a lame delegation (the child zone is not live yet). Ownership verification
    must therefore inspect the parent referral directly. Changing that parent
    delegation requires registrar/registry control and is valid ownership proof.
    """
    target = name.strip().rstrip(".").lower()
    if "." not in target:
        return []
    parent = target.split(".", 1)[1]

    resolver = dns.resolver.Resolver(configure=True)
    resolver.timeout = 3.0
    resolver.lifetime = 5.0
    parent_ns = [str(answer.target).rstrip(".") for answer in resolver.resolve(parent, "NS", search=False)]

    observed: set[str] = set()
    query = dns.message.make_query(target, dns.rdatatype.NS)
    for host in parent_ns:
        addresses: list[str] = []
        for rtype in ("A", "AAAA"):
            try:
                addresses.extend(str(answer) for answer in resolver.resolve(host, rtype, search=False))
            except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, dns.exception.Timeout):
                continue
        for address in addresses:
            try:
                response = dns.query.udp(query, address, timeout=3.0)
                if response.flags & dns.flags.TC:
                    response = dns.query.tcp(query, address, timeout=3.0)
            except (OSError, dns.exception.DNSException):
                continue
            for rrset in [*response.answer, *response.authority]:
                if rrset.rdtype != dns.rdatatype.NS:
                    continue
                if rrset.name.to_text().rstrip(".").lower() != target:
                    continue
                for item in rrset:
                    destination = getattr(item, "target", None)
                    if destination is not None:
                        observed.add(str(destination).rstrip(".").lower())
            if observed:
                return sorted(observed)
    return sorted(observed)


def verify_domain(
    domain: Domain,
    raw_token: str | None,
    actor_user_id,
    db,
    resolver=resolve_txt,
    nameserver_resolver=resolve_delegated_ns,
) -> tuple[bool, list[str], str | None]:
    success, observed, error = check_ownership(
        domain, raw_token, resolver, nameserver_resolver,
        [settings.nameserver_1, settings.nameserver_2],
        (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout),
    )
    db.add(DomainVerificationAttempt(
        domain_id=domain.id,
        actor_user_id=actor_user_id,
        success=success,
        observed_values_json=json.dumps(observed),
        error=error,
    ))
    if success:
        confirm(domain, DomainStatus.verified)
    return success, observed, error


def add_domain_event(db, domain: Domain, actor_user_id, event_type: str, metadata: dict | None = None) -> None:
    db.add(DomainEvent(
        domain_id=domain.id,
        tenant_id=domain.tenant_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    ))
