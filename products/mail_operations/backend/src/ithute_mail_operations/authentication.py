import re

SELECTOR_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_selector(value: str) -> str:
    selector = value.strip().lower()
    if not SELECTOR_RE.fullmatch(selector):
        raise ValueError(
            "DKIM selector must contain only lowercase letters, digits and hyphens"
        )
    return selector


def recommended_records(
    domain: str,
    mail_hostname: str,
    selector: str,
    public_key_b64: str,
    *,
    mta_sts_id: str | None = None,
    mta_sts_ip: str | None = None,
    tls_report_address: str | None = None,
) -> list[dict]:
    records = [
        {
            "name": domain,
            "type": "MX",
            "value": f"10 {mail_hostname}.",
            "purpose": "mail-routing",
        },
        {"name": domain, "type": "TXT", "value": "v=spf1 mx -all", "purpose": "spf"},
        {
            "name": f"{selector}._domainkey.{domain}",
            "type": "TXT",
            "value": f"v=DKIM1; k=rsa; p={public_key_b64}",
            "purpose": "dkim",
        },
        {
            "name": f"_dmarc.{domain}",
            "type": "TXT",
            "value": "v=DMARC1; p=quarantine; adkim=s; aspf=s; pct=100",
            "purpose": "dmarc",
        },
    ]
    if mta_sts_id:
        records.append(
            {
                "name": f"_mta-sts.{domain}",
                "type": "TXT",
                "value": f"v=STSv1; id={mta_sts_id}",
                "purpose": "mta-sts",
            }
        )
    if mta_sts_ip:
        records.append(
            {
                "name": f"mta-sts.{domain}",
                "type": "A",
                "value": mta_sts_ip,
                "purpose": "mta-sts-host",
            }
        )
    if tls_report_address:
        records.append(
            {
                "name": f"_smtp._tls.{domain}",
                "type": "TXT",
                "value": f"v=TLSRPTv1; rua=mailto:{tls_report_address}",
                "purpose": "tls-rpt",
            }
        )
    return records


class MailDNSReconcileError(RuntimeError):
    pass


def next_selector(used):
    for number in range(1, 100):
        candidate = f"s{number}"
        if candidate not in used:
            return candidate
    raise MailDNSReconcileError("No free automatic DKIM selector is available")
