"""Fail closed on ambiguous offline Customer Operations v1 sources."""

from sqlalchemy import text

from .source_contract import require_keys

PROFILE = ("customer_profiles", "tenants")
APPLICATION = (*PROFILE, "tenant_memberships", "users")
THREAD = ("support_ticket_messages", "support_tickets")


def require_source(db, tables):
    """Check the declared read set without changing source access policy."""
    if tables is PROFILE:
        db.execute(
            text(
                "LOCK TABLE ONLY public.customer_profiles, ONLY public.tenants IN ACCESS SHARE MODE"
            )
        )
    elif tables is APPLICATION:
        db.execute(
            text(
                "LOCK TABLE ONLY public.customer_profiles, ONLY public.tenant_memberships, ONLY public.tenants, ONLY public.users IN ACCESS SHARE MODE"
            )
        )
    elif tables is THREAD:
        db.execute(
            text(
                "LOCK TABLE ONLY public.support_ticket_messages, ONLY public.support_tickets IN ACCESS SHARE MODE"
            )
        )
    else:
        raise ValueError("Unrecognized customer source contract")

    if tables is THREAD:
        required = {("support_tickets", ("ticket_number",))}
        links = {("support_ticket_messages", "ticket_id", "support_tickets")}
    else:
        required = {("customer_profiles", ("tenant_id",))}
        links = {("customer_profiles", "tenant_id", "tenants")}
        if tables is APPLICATION:
            required.add(("tenant_memberships", ("tenant_id", "user_id")))
            links.add(("tenant_memberships", "tenant_id", "tenants"))
            links.add(("tenant_memberships", "user_id", "users"))
    require_keys(db, tables, required, links)
