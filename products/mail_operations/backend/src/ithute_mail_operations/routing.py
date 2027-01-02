from datetime import datetime, timezone


class MailRoutingSyncError(RuntimeError):
    pass


def _safe_host(value: str) -> str:
    host = value.strip().lower().rstrip(".")
    if (
        not host
        or any(ch.isspace() for ch in host)
        or any(ch in host for ch in "[]:/\\")
    ):
        raise MailRoutingSyncError(f"Invalid mail node hostname: {value!r}")
    return host


def route_tables(
    domains, node_rows, mailboxes, alias_rows, groups, stale_seconds, gateway
):
    domain_names = {
        domain.id: domain.ascii_name.lower().rstrip(".") for domain in domains
    }

    nodes = {row.id: row for row in node_rows}
    relay_domains = {name: "OK" for name in domain_names.values()}
    relay_recipients: dict[str, str] = {}
    transport: dict[str, str] = {}
    aliases: dict[str, str] = {}

    for mailbox in mailboxes:
        if mailbox.domain_id not in domain_names:
            continue
        address = mailbox.address.lower()
        relay_recipients[address] = "OK"
        if mailbox.storage_type == "external":
            if mailbox.mail_node_id is None:
                raise MailRoutingSyncError(
                    f"External mailbox {address} has no mail node"
                )
            node = nodes.get(mailbox.mail_node_id)
            fresh = bool(
                node
                and node.last_heartbeat_at
                and (
                    datetime.now(timezone.utc) - node.last_heartbeat_at
                ).total_seconds()
                <= stale_seconds
            )
            if (
                node is None
                or node.status != "active"
                or not fresh
                or not node.smtp_ready
            ):
                raise MailRoutingSyncError(
                    f"External mailbox {address} is assigned to an unavailable or stale mail node"
                )
            if node.tenant_id is not None and node.tenant_id != mailbox.tenant_id:
                raise MailRoutingSyncError(
                    f"External mailbox {address} is assigned to another tenant's dedicated mail node"
                )
            transport[address] = f"smtp:[{_safe_host(node.hostname)}]:25"
        else:
            transport[address] = f"smtp:[{_safe_host(gateway)}]:25"

    for alias in alias_rows():
        if alias.domain_id not in domain_names:
            continue
        source = alias.source_address.lower()
        relay_recipients[source] = "OK"
        aliases[source] = alias.destination_address.lower()

    for group in groups():
        if group.domain_id not in domain_names:
            continue
        source = group.address.lower()
        destinations = sorted(
            {member.destination_address.lower() for member in group.members}
        )
        if not destinations:
            continue
        relay_recipients[source] = "OK"
        aliases[source] = ", ".join(destinations)

    return {
        "relay_domains": relay_domains,
        "relay_recipients": relay_recipients,
        "transport": transport,
        "virtual_aliases": aliases,
    }
