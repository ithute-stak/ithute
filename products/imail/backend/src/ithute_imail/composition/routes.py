"""Keep the wire-compatible route order in one place."""

from fastapi import APIRouter


def install(
    target: APIRouter,
    *,
    webmail: APIRouter,
    webmail_connected_accounts: APIRouter,
    webmail_productivity: APIRouter,
    webmail_compose_tools: APIRouter,
    webmail_migration_center: APIRouter,
    external_webmail_counts: APIRouter,
    external_webmail_rich_alias: APIRouter,
    external_webmail_smart: APIRouter,
    external_webmail: APIRouter,
    external_webmail_rich: APIRouter,
    external_webmail_known: APIRouter,
    external_webmail_register: APIRouter,
    external_webmail_preferences: APIRouter,
    webmail_drafts_plus: APIRouter,
    webmail_content: APIRouter,
    external_webmail_events: APIRouter,
    webmail_events: APIRouter,
    office_cloud: APIRouter | None = None,
) -> None:
    # Counts, rich aliases and automatic setup must win over legacy duplicates.
    for router in (
        webmail,
        webmail_connected_accounts,
        webmail_productivity,
        office_cloud,
        webmail_compose_tools,
        webmail_migration_center,
        external_webmail_counts,
        external_webmail_rich_alias,
        external_webmail_smart,
        external_webmail,
        external_webmail_rich,
        external_webmail_known,
        external_webmail_register,
        external_webmail_preferences,
        webmail_drafts_plus,
        webmail_content,
        external_webmail_events,
        webmail_events,
    ):
        if router is not None:
            target.include_router(router)
