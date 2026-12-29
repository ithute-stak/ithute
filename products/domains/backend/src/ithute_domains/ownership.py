import hashlib
import re
import secrets
from datetime import datetime, timezone

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_VERIFICATION_PREFIX = "mailbox-dns-verification="


def normalize_domain(value: str) -> tuple[str, str]:
    raw = value.strip().rstrip(".")
    lowered = raw.lower()
    if "://" in lowered or "/" in lowered or "@" in lowered or lowered.startswith("*."):
        raise ValueError(
            "Enter a bare domain name without scheme, path, email, or wildcard"
        )
    try:
        ascii_name = lowered.encode("idna").decode("ascii")
        unicode_name = ascii_name.encode("ascii").decode("idna")
    except UnicodeError as exc:
        raise ValueError("Invalid internationalized domain name") from exc
    if len(ascii_name) > 253 or "." not in ascii_name:
        raise ValueError("A registrable domain name is required")
    labels = ascii_name.split(".")
    if any(
        not label or len(label) > 63 or not _LABEL.fullmatch(label) for label in labels
    ):
        raise ValueError("Invalid domain label")
    if labels[-1].isdigit() or len(labels[-1]) < 2:
        raise ValueError("Invalid top-level domain")
    return ascii_name, unicode_name


def new_verification_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verification_value(token: str) -> str:
    return f"{_VERIFICATION_PREFIX}{token}"


def record_name(ascii_name: str) -> str:
    return f"_mailbox-dns-verification.{ascii_name}"


def _normalize_nameservers(values) -> list[str]:
    return sorted(
        {
            str(value).strip().rstrip(".").lower()
            for value in values
            if str(value).strip()
        }
    )


def _verification_candidates(
    observed: list[str], raw_token: str | None = None
) -> list[str]:
    candidates: list[str] = []
    if raw_token:
        candidates.append(raw_token)
    for value in observed:
        if not value.startswith(_VERIFICATION_PREFIX):
            continue
        candidate = value[len(_VERIFICATION_PREFIX) :].strip()
        if 20 <= len(candidate) <= 200:
            candidates.append(candidate)
    return candidates


def check_ownership(
    domain,
    raw_token,
    resolver,
    nameserver_resolver,
    expected_nameservers,
    lookup_errors=(),
):
    observed: list[str] = []
    error: str | None = None
    success = False

    method = str(getattr(domain, "verification_method", "txt") or "txt").lower()
    dns_mode = getattr(domain, "dns_mode", None)
    dns_mode_value = getattr(dns_mode, "value", dns_mode)
    ascii_name = (
        str(getattr(domain, "ascii_name", "") or "").strip().rstrip(".").lower()
    )

    if method == "txt":
        # Existing/external DNS migrations prove control at the DNS provider
        # that is currently authoritative. A registrar NS cutover must not bypass
        # this migration proof because existing records may still need preserving.
        try:
            observed = resolver(domain.verification_record_name)
            for candidate in _verification_candidates(observed, raw_token):
                if not secrets.compare_digest(
                    token_hash(candidate), domain.verification_token_hash
                ):
                    continue
                if verification_value(candidate) in observed:
                    success = True
                    break
        except lookup_errors as exc:
            error = exc.__class__.__name__
        except Exception as exc:
            error = f"resolver_error:{exc.__class__.__name__}"
        # A domain originally on external DNS can alternatively prove control
        # after an intentional registrar cutover to BOTH Ithute nameservers.
        # Never treat Zeecom/external delegation or DNS-zone preparation as proof.
        if not success and dns_mode_value == "platform":
            expected_ns = _normalize_nameservers(expected_nameservers)
            if ascii_name and len(set(expected_ns)) >= 2:
                try:
                    delegated_ns = _normalize_nameservers(
                        nameserver_resolver(ascii_name)
                    )
                    observed.extend(f"NS:{value}" for value in delegated_ns)
                    if set(expected_ns).issubset(set(delegated_ns)):
                        success = True
                        error = None
                except lookup_errors:
                    pass
                except Exception:
                    pass
    elif method == "nameserver":
        # New registrar/reseller domains have no existing external DNS record set
        # to preserve. Ownership is proved only by controlling the parent-zone
        # delegation and assigning BOTH configured Ithute nameservers.
        if dns_mode_value != "platform":
            error = "nameserver_verification_requires_platform_dns"
        else:
            expected_ns = _normalize_nameservers(expected_nameservers)
            if ascii_name and len(set(expected_ns)) >= 2:
                try:
                    delegated_ns = _normalize_nameservers(
                        nameserver_resolver(ascii_name)
                    )
                    observed.extend(f"NS:{value}" for value in delegated_ns)
                    if set(expected_ns).issubset(set(delegated_ns)):
                        success = True
                    else:
                        error = "delegation_not_ready"
                except lookup_errors as exc:
                    error = f"delegation_{exc.__class__.__name__}"
                except Exception as exc:
                    error = f"delegation_resolver_error:{exc.__class__.__name__}"
            else:
                error = "platform_nameservers_not_configured"
    else:
        error = "unsupported_verification_method"

    return success, observed, error


def confirm(domain, verified_status):
    domain.status = verified_status
    domain.ownership_verified_at = datetime.now(timezone.utc)
    # Invalidate any historical TXT challenge immediately.
    domain.verification_token_hash = token_hash(new_verification_token())
    domain.verification_token_hint = "verified"
