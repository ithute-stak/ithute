from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import ipaddress
import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from app.core.config import settings


class PowerDNSError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class PowerDNSResult:
    status: int
    data: dict | list | None


from app.services.domains_product import (
    normalize_record_name, validate_record, _canonical_hostname, _normalize_mx, _normalize_srv,
    _normalize_txt, _next_soa_serial, _clean_nameservers,
)


class PowerDNSClient:
    """Small, dependency-free client for the PowerDNS Authoritative HTTP API."""

    def __init__(self) -> None:
        self.base = settings.powerdns_api_url.rstrip("/")
        self.server_id = quote(settings.powerdns_server_id, safe="")
        self.api_key = settings.powerdns_api_key
        self.timeout = settings.powerdns_api_timeout_seconds

    def _request(self, method: str, path: str, payload: dict | None = None, ok: tuple[int, ...] = (200,)) -> PowerDNSResult:
        body = None if payload is None else json.dumps(payload).encode()
        req = Request(
            f"{self.base}{path}",
            data=body,
            method=method,
            headers={"X-API-Key": self.api_key, "Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urlopen(req, timeout=self.timeout) as response:
                raw = response.read()
                data = json.loads(raw) if raw else None
                if response.status not in ok:
                    raise PowerDNSError(f"PowerDNS returned HTTP {response.status}", response.status)
                return PowerDNSResult(response.status, data)
        except HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:500]
            raise PowerDNSError(f"PowerDNS HTTP {exc.code}: {detail}", exc.code) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise PowerDNSError(f"PowerDNS unavailable: {exc}") from exc

    def _zone_id(self, name: str) -> str:
        return quote(name.rstrip(".") + ".", safe="")

    def health(self) -> dict:
        return self._request("GET", f"/servers/{self.server_id}").data or {}

    def get_zone(self, name: str) -> dict:
        return self._request("GET", f"/servers/{self.server_id}/zones/{self._zone_id(name)}").data or {}

    def create_zone_with_nameservers(self, name: str, nameservers: list[str]) -> dict:
        fqdn = name.rstrip(".") + "."
        cleaned = _clean_nameservers(nameservers)
        payload = {
            "name": fqdn,
            "kind": "Master",
            "nameservers": [value + "." for value in cleaned],
            "api_rectify": True,
        }
        self._request("POST", f"/servers/{self.server_id}/zones", payload, (201,))
        return self.reconcile_authority(name, cleaned)

    def create_zone(self, name: str) -> dict:
        return self.create_zone_with_nameservers(name, [settings.nameserver_1, settings.nameserver_2])

    def reconcile_authority(self, name: str, nameservers: list[str] | None = None) -> dict:
        """Keep apex NS and SOA authority metadata aligned with platform identity.

        PowerDNS can otherwise create an SOA with its fallback
        `a.misconfigured.dns.server.invalid` MNAME. We explicitly own these
        authority records so every managed zone publishes a valid primary NS
        and hostmaster RNAME. The SOA serial only advances when authority data
        actually changes.
        """
        zone_name = name.rstrip(".").lower()
        apex = zone_name + "."
        cleaned = _clean_nameservers(nameservers or [settings.nameserver_1, settings.nameserver_2])
        zone = self.get_zone(zone_name)
        rrsets = zone.get("rrsets") if isinstance(zone, dict) else None
        rrsets = rrsets if isinstance(rrsets, list) else []

        current_ns: set[str] = set()
        current_soa: str | None = None
        for rrset in rrsets:
            if not isinstance(rrset, dict) or str(rrset.get("name", "")).rstrip(".").lower() != zone_name:
                continue
            rtype = str(rrset.get("type", "")).upper()
            records = rrset.get("records") if isinstance(rrset.get("records"), list) else []
            if rtype == "NS":
                current_ns = {
                    str(record.get("content", "")).strip().rstrip(".").lower()
                    for record in records
                    if isinstance(record, dict) and str(record.get("content", "")).strip()
                }
            elif rtype == "SOA" and records:
                first = records[0]
                if isinstance(first, dict):
                    current_soa = str(first.get("content", "")).strip() or None

        desired_ns = set(cleaned)
        primary = cleaned[0] + "."
        rname = f"hostmaster.{zone_name}."
        soa_parts = current_soa.split() if current_soa else []
        current_serial: int | None = None
        if len(soa_parts) >= 3:
            try:
                current_serial = int(soa_parts[2])
            except ValueError:
                current_serial = None

        soa_identity_ok = (
            len(soa_parts) >= 7
            and soa_parts[0].rstrip(".").lower() == cleaned[0]
            and soa_parts[1].rstrip(".").lower() == f"hostmaster.{zone_name}"
            and soa_parts[3:] == ["10800", "3600", "604800", "3600"]
        )
        ns_changed = current_ns != desired_ns
        soa_changed = not soa_identity_ok
        if not ns_changed and not soa_changed:
            return zone

        serial = _next_soa_serial(current_serial)
        soa_content = f"{primary} {rname} {serial} 10800 3600 604800 3600"
        ttl = settings.powerdns_default_ttl
        if ns_changed:
            self.replace_rrset(zone_name, apex, "NS", ttl, [value + "." for value in cleaned])
        self.replace_rrset(zone_name, apex, "SOA", ttl, [soa_content])
        self.rectify_zone(zone_name)
        return self.get_zone(zone_name)

    def update_zone(self, name: str, payload: dict) -> None:
        self._request("PUT", f"/servers/{self.server_id}/zones/{self._zone_id(name)}", payload, ok=(204,))

    def set_dnssec(self, name: str, enabled: bool) -> dict:
        self.update_zone(name, {"dnssec": enabled, "api_rectify": enabled})
        return self.get_zone(name)

    def list_cryptokeys(self, name: str) -> list[dict]:
        data = self._request("GET", f"/servers/{self.server_id}/zones/{self._zone_id(name)}/cryptokeys").data
        return data if isinstance(data, list) else []

    def create_cryptokey(
        self,
        name: str,
        *,
        keytype: str = "ksk",
        algorithm: str = "rsasha256",
        bits: int = 2048,
        active: bool = True,
        published: bool = True,
    ) -> dict:
        if keytype not in {"ksk", "zsk", "csk"}:
            raise ValueError("DNSSEC keytype must be ksk, zsk or csk")
        if not algorithm.strip():
            raise ValueError("DNSSEC algorithm must be non-empty")
        if not 1024 <= bits <= 8192:
            raise ValueError("DNSSEC key size must be between 1024 and 8192 bits")
        payload = {
            "keytype": keytype,
            "active": active,
            "published": published,
            "algorithm": algorithm,
            "bits": bits,
        }
        data = self._request(
            "POST",
            f"/servers/{self.server_id}/zones/{self._zone_id(name)}/cryptokeys",
            payload,
            ok=(201,),
        ).data
        return data if isinstance(data, dict) else {}


    def rectify_zone(self, name: str) -> None:
        self._request("PUT", f"/servers/{self.server_id}/zones/{self._zone_id(name)}/rectify", ok=(200,))

    def delete_zone(self, name: str) -> None:
        self._request("DELETE", f"/servers/{self.server_id}/zones/{self._zone_id(name)}", ok=(204,))

    def replace_rrset(self, zone: str, name: str, rtype: str, ttl: int, contents: list[str]) -> None:
        payload = {"rrsets": [{"name": name.rstrip(".") + ".", "type": rtype, "ttl": ttl, "changetype": "REPLACE", "records": [{"content": c, "disabled": False} for c in contents]}]}
        self._request("PATCH", f"/servers/{self.server_id}/zones/{self._zone_id(zone)}", payload, ok=(204,))

    def delete_rrset(self, zone: str, name: str, rtype: str) -> None:
        payload = {"rrsets": [{"name": name.rstrip(".") + ".", "type": rtype, "changetype": "DELETE"}]}
        self._request("PATCH", f"/servers/{self.server_id}/zones/{self._zone_id(zone)}", payload, ok=(204,))
