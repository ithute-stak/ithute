"""Merge hosted and connected pages without sharing a database session with workers."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from ..search import message_timestamp
from ..compose.markup import WebmailError
from .providers import ConnectedMailError
from .threads import annotate_thread


def unified_inbox(
    mailbox,
    password,
    accounts,
    q,
    limit,
    *,
    hosted_messages,
    connected_messages,
    resolve_config,
    commit,
    snoozed_at,
):
    items: list[dict] = []
    errors: list[dict] = []
    try:
        hosted = hosted_messages(
            mailbox.address,
            password,
            folder="INBOX",
            limit=min(limit, 60),
            offset=0,
            query=q,
        )
        for row in hosted.get("items", []):
            items.append(
                annotate_thread(
                    {
                        **row,
                        "source_key": "hosted",
                        "source_type": "hosted",
                        "account_id": None,
                        "account_address": mailbox.address,
                        "account_label": mailbox.display_name or mailbox.address,
                        "provider": "ithute",
                        "folder": "INBOX",
                    }
                )
            )
    except WebmailError as exc:
        errors.append(
            {"source_key": "hosted", "address": mailbox.address, "error": str(exc)}
        )

    configs: list[tuple[object, object]] = []
    for account in accounts[:8]:
        try:
            configs.append((account, resolve_config(account)))
        except ConnectedMailError as exc:
            errors.append(
                {
                    "source_key": str(account.id),
                    "address": account.address,
                    "error": str(exc),
                }
            )

    def load_connected(pair):
        account, config = pair
        result = connected_messages(config, "INBOX", min(30, limit), 0, q)
        return account, result

    if configs:
        with ThreadPoolExecutor(max_workers=min(4, len(configs))) as pool:
            future_map = {
                pool.submit(load_connected, pair): pair[0] for pair in configs
            }
            for future in as_completed(future_map):
                account = future_map[future]
                try:
                    _, result = future.result()
                    account.last_sync_at = datetime.now(timezone.utc)
                    account.last_error = None
                    for row in result.get("items", []):
                        items.append(
                            annotate_thread(
                                {
                                    **row,
                                    "source_key": str(account.id),
                                    "source_type": "connected",
                                    "account_id": str(account.id),
                                    "account_address": account.address,
                                    "account_label": account.display_name
                                    or account.address,
                                    "provider": account.provider,
                                    "folder": "INBOX",
                                }
                            )
                        )
                except Exception as exc:
                    account.last_error = str(exc)[:2000]
                    errors.append(
                        {
                            "source_key": str(account.id),
                            "address": account.address,
                            "error": str(exc),
                        }
                    )
        commit()

    now = datetime.now(timezone.utc)
    snoozed = snoozed_at(now)
    items = [
        row
        for row in items
        if (str(row["source_key"]), str(row.get("folder") or "INBOX"), str(row["uid"]))
        not in snoozed
    ]
    items.sort(
        key=lambda row: message_timestamp(str(row.get("date") or "")), reverse=True
    )
    return {
        "items": items[:limit],
        "errors": errors,
        "query": q,
        "sources": 1 + len(accounts),
    }
