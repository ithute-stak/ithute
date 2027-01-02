# A reseller may operate customer service resources, but reseller delegation is
# deliberately narrower than becoming an actual member of the customer's
# organization. Identity administration, API keys, audit history and customer
# billing mutations remain customer/platform-owner responsibilities.
RESELLER_DELEGATED_PERMISSIONS = frozenset(
    {
        "dns.read",
        "dns.manage",
        "mail.read",
        "mail.manage",
        "hosting.read",
        "hosting.manage",
        "billing.read",
    }
)

# Commercial suspension is intentionally applied only to service-changing
# operations. Customers keep read access plus billing/payment access so they
# can inspect their account, export data where supported, and recover service
# without administrator intervention.
COMMERCIAL_SERVICE_MUTATIONS = frozenset(
    {
        "dns.manage",
        "mail.manage",
        "hosting.manage",
        "api_keys.manage",
    }
)


def finance_required_role(method: str, path: str) -> str:
    method = method.upper()
    path = path.rstrip("/")

    if method in {"GET", "HEAD", "OPTIONS"}:
        return "viewer"
    if method == "DELETE":
        return "admin"

    admin_prefixes = (
        "/api/v1/finance/general-ledger",
        "/api/v1/finance/sender",
        "/api/v1/finance/control/tax-rates",
        "/api/v1/finance/governance/settings",
    )
    if path.startswith(admin_prefixes):
        return "admin"
    if "/finance/control/periods/" in path and (
        path.endswith("/lock") or path.endswith("/reopen")
    ):
        return "admin"

    approver_paths = (
        "/api/v1/finance/control/refunds",
        "/api/v1/finance/completion/delivery-events",
    )
    if path.startswith(approver_paths):
        return "approver"
    if "/finance/governance/approvals/" in path and path.endswith("/decision"):
        return "approver"
    if "/finance/invoices/" in path and (
        path.endswith("/credit-notes") or path.endswith("/cancel")
    ):
        return "approver"

    return "clerk"


def permits_finance(role: str | None, required: str) -> bool:
    rank = {"viewer": 1, "clerk": 2, "approver": 3, "admin": 4}
    return required in rank and rank.get(role, 0) >= rank[required]
