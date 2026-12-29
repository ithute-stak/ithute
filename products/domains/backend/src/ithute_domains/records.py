from datetime import datetime, timezone
import ipaddress


def _clean_nameservers(nameservers: list[str]) -> list[str]:
    cleaned: list[str] = []
    for nameserver in nameservers:
        value = nameserver.strip().rstrip(".").lower()
        if not value or "." not in value:
            raise ValueError(
                "Authoritative nameservers must be fully-qualified hostnames"
            )
        if value not in cleaned:
            cleaned.append(value)
    if len(cleaned) < 2:
        raise ValueError("At least two distinct authoritative nameservers are required")
    return cleaned


def _next_soa_serial(current: int | None) -> int:
    daily_floor = int(datetime.now(timezone.utc).strftime("%Y%m%d00"))
    return max(daily_floor, (current or 0) + 1)


def normalize_record_name(zone: str, name: str) -> str:
    zone = zone.rstrip(".").lower()
    value = name.strip().rstrip(".").lower()
    if value in {"", "@"}:
        return zone
    if value == zone or value.endswith("." + zone):
        return value
    return f"{value}.{zone}"


def _canonical_hostname(zone: str, value: str, *, allow_root: bool = False) -> str:
    """Convert a customer-friendly hostname into canonical PowerDNS RDATA form."""
    raw = value.strip()
    if raw == ".":
        if allow_root:
            return raw
        raise ValueError("Record target must be a hostname")
    target = raw.rstrip(".").lower()
    if not target:
        raise ValueError("Record target must be a hostname")
    if target == "@":
        target = zone.rstrip(".").lower()
    elif "." not in target:
        target = f"{target}.{zone.rstrip('.').lower()}"
    if (
        any(not label or len(label) > 63 for label in target.split("."))
        or len(target) > 253
    ):
        raise ValueError("Record target must be a valid hostname")
    return target + "."


def _normalize_mx(zone: str, value: str) -> str:
    parts = value.split()
    if len(parts) != 2:
        raise ValueError("MX values must use: priority hostname")
    try:
        priority = int(parts[0])
    except ValueError as exc:
        raise ValueError("MX priority must be a number between 0 and 65535") from exc
    if not 0 <= priority <= 65535:
        raise ValueError("MX priority must be a number between 0 and 65535")
    return f"{priority} {_canonical_hostname(zone, parts[1], allow_root=True)}"


def _normalize_srv(zone: str, value: str) -> str:
    parts = value.split()
    if len(parts) != 4:
        raise ValueError("SRV values must use: priority weight port target")
    try:
        priority, weight, port = (int(parts[index]) for index in range(3))
    except ValueError as exc:
        raise ValueError("SRV priority, weight and port must be numbers") from exc
    if not all(0 <= number <= 65535 for number in (priority, weight, port)):
        raise ValueError("SRV priority, weight and port must be between 0 and 65535")
    return f"{priority} {weight} {port} {_canonical_hostname(zone, parts[3], allow_root=True)}"


def _normalize_txt(value: str) -> str:
    raw = value.strip()
    if len(raw) >= 2 and raw.startswith('"') and raw.endswith('"'):
        return raw
    escaped = raw.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def validate_record(
    zone: str, name: str, rtype: str, contents: list[str]
) -> tuple[str, str, list[str]]:
    fqdn = normalize_record_name(zone, name)
    zone = zone.rstrip(".").lower()
    if fqdn != zone and not fqdn.endswith("." + zone):
        raise ValueError("Record name must be inside the managed zone")
    rtype = rtype.upper()
    allowed = {"A", "AAAA", "CNAME", "MX", "TXT", "CAA", "SRV"}
    if rtype not in allowed:
        raise ValueError(f"Unsupported record type: {rtype}")
    if not contents or len(contents) > 100:
        raise ValueError("Record set must contain between 1 and 100 values")
    cleaned = [str(value).strip() for value in contents]
    if any(not value or len(value) > 4096 for value in cleaned):
        raise ValueError("Invalid DNS record value")
    if rtype == "A":
        for value in cleaned:
            if ipaddress.ip_address(value).version != 4:
                raise ValueError("A records require IPv4 addresses")
    if rtype == "AAAA":
        for value in cleaned:
            if ipaddress.ip_address(value).version != 6:
                raise ValueError("AAAA records require IPv6 addresses")
    if rtype == "CNAME":
        if len(cleaned) != 1 or fqdn == zone:
            raise ValueError(
                "CNAME requires one value and cannot be used at the zone apex"
            )
        cleaned = [_canonical_hostname(zone, cleaned[0])]
    elif rtype == "MX":
        cleaned = [_normalize_mx(zone, value) for value in cleaned]
    elif rtype == "SRV":
        cleaned = [_normalize_srv(zone, value) for value in cleaned]
    elif rtype == "TXT":
        cleaned = [_normalize_txt(value) for value in cleaned]
    return fqdn, rtype, cleaned
