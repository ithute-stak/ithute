"""Read-only public DNS and aggregate sender signals for the hosted inventory."""
import asyncio
import re
from datetime import datetime, timezone
from ipaddress import ip_address

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx
from sqlalchemy import and_, select

from app.core.config import settings
from app.models import DkimKey
from app.models.domains import Domain, DomainStatus
from app.services import postmaster_stats


def inventory(db):
    query = (
        select(Domain.id, Domain.ascii_name, Domain.status, DkimKey.selector, DkimKey.public_key_b64)
        .outerjoin(DkimKey, and_(DkimKey.domain_id == Domain.id, DkimKey.tenant_id == Domain.tenant_id,
                                DkimKey.active.is_(True)))
        .where(Domain.mail_enabled.is_(True), Domain.status != DomainStatus.archived)
        .order_by(Domain.ascii_name, DkimKey.created_at.desc())
    )
    domains = {}
    for identifier, name, status, selector, key in db.execute(query):
        domains.setdefault(identifier, (name, status.value, selector or "mail", key))
    return list(domains.values())


async def lookup(name, kind="TXT"):
    try:
        answer = await dns.asyncresolver.resolve(name, kind, lifetime=2, search=False)
        if kind == "TXT":
            return [b"".join(item.strings).decode("ascii", "replace") for item in answer]
        return [item.to_text() for item in answer]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except (dns.exception.DNSException, OSError, ValueError):
        return None


async def reputation(address):
    if not address or ip_address(address).version != 4 or not ip_address(address).is_global:
        return "Unavailable"
    reverse = ".".join(reversed(address.split(".")))
    positive, negative, result = await asyncio.gather(*(
        lookup(f"{host}.bl.spamcop.net", "A") for host in ("2.0.0.127", "1.0.0.127", reverse)
    ))
    expected = ["127.0.0.2"]
    if positive != expected or negative != [] or result not in ([], expected):
        return "Inconclusive"
    return "Listed" if result else "Not listed"


def publication(kind, records, key=None):
    if records is None:
        return "Unknown"
    patterns = {"spf": r"v=spf1(?:\s|$)", "dkim": r"(?:v=DKIM1(?:\s*;|$)|(?:[kp])\s*=)",
                "dmarc": r"v=DMARC1(?:\s*;|$)"}
    matches = [value.strip() for value in records if re.match(patterns[kind], value.strip(), re.I)]
    if not matches:
        return "Missing"
    if len(matches) > 1:
        return "Multiple"
    if kind == "spf":
        return "Published" if len(matches[0].split()) > 1 else "Review"
    tags = {}
    for part in matches[0].split(";"):
        if not part.strip():
            continue
        name, sep, value = part.partition("=")
        name = name.strip().lower()
        if not sep or name in tags:
            return "Review"
        tags[name] = value.strip()
    if kind == "dmarc":
        policy = tags.get("p", "").lower()
        return policy if policy in ("none", "quarantine", "reject") else "Review"
    published = "".join(tags.get("p", "").split())
    if not published:
        return "Review"
    if not key:
        return "Unmanaged"
    return "Matched" if key == published else "Mismatch"


async def dashboard(domains):
    address = settings.mail_public_ip
    today = datetime.now(timezone.utc).date()
    dns_limit = asyncio.Semaphore(18)
    google_limit = asyncio.Semaphore(5)

    async def txt(name):
        async with dns_limit:
            return await lookup(name)

    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
        (token, connection), listing = await asyncio.gather(
            postmaster_stats.authorize(client), reputation(address)
        )

        async def stats(name, status):
            if not token:
                return {"status": connection}
            if status != "verified":
                return {"status": "Domain inactive"}
            async with google_limit:
                return await postmaster_stats.traffic(client, token, name, today)

        async def check(name, status, selector, key):
            spf, dkim, dmarc, gmail = await asyncio.gather(
                txt(name), txt(f"{selector}._domainkey.{name}"), txt(f"_dmarc.{name}"), stats(name, status)
            )
            return dict(domain=name, status=status, selector=selector, gmail=gmail,
                        spf=publication("spf", spf), dkim=publication("dkim", dkim, key),
                        dmarc=publication("dmarc", dmarc))

        rows = await asyncio.gather(*(check(*domain) for domain in domains))
    return dict(domains=rows, ip=address, spamcop=listing, postmaster=connection,
                checked_at=datetime.now(timezone.utc))
