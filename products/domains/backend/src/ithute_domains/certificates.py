from datetime import datetime, timezone
import ssl


def _certificate_issuer(cert: dict) -> str | None:
    parts: list[str] = []
    for group in cert.get("issuer", ()):  # CPython ssl certificate tuple format
        for key, value in group:
            parts.append(f"{key}={value}")
    return ", ".join(parts) or None


def _certificate_expiry(cert: dict) -> tuple[datetime | None, int | None]:
    value = cert.get("notAfter")
    if not value:
        return None, None
    try:
        timestamp = ssl.cert_time_to_seconds(value)
    except (ValueError, TypeError, OverflowError):
        return None, None
    expiry = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    return expiry, int((expiry - datetime.now(timezone.utc)).total_seconds() // 86400)
