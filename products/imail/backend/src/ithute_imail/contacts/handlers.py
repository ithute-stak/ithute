"""Business contact handlers. The HTTP layer authenticates and scopes each request."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from .store import ContactStore


@dataclass(frozen=True)
class ContactHandlers:
    store: ContactStore
    folders: Callable
    messages: Callable

    def business_contacts(self, address: str, limit: int) -> dict:
        rows = self.store.contacts(address)
        presence = self.store.contact_presence(
            [str(row.get("email") or "") for row in rows]
        )
        enriched = []
        for row in rows:
            email_address = str(row.get("email") or "").lower()
            interactions = int(row.get("interactions") or 0)
            last_seen = str(row.get("last_seen") or "")
            source_set = {str(item) for item in row.get("sources", [])}
            enriched.append(
                {
                    **row,
                    "online": bool(presence.get(email_address, False)),
                    "business": bool(
                        "incoming" in source_set or "outgoing" in source_set
                    ),
                    "score": interactions * 10
                    + (100000 if presence.get(email_address, False) else 0)
                    + (1000000 if row.get("pinned") else 0),
                    "last_seen": last_seen,
                    "company": email_address.rsplit("@", 1)[-1]
                    if "@" in email_address
                    else "",
                }
            )
        enriched.sort(
            key=lambda row: (
                bool(row.get("pinned")),
                bool(row["online"]),
                int(row["score"]),
                str(row["last_seen"]),
                str(row.get("name") or "").lower(),
                str(row.get("email") or "").lower(),
            ),
            reverse=True,
        )
        return {"items": enriched[:limit]}

    def conversation(self, address: str, password: str, email: str, limit: int) -> dict:
        rows = self.conversation_rows(address, password, email, limit, directions=False)
        return {"items": rows, "email": email}

    def conversation_rows(
        self,
        address: str,
        password: str,
        email_address: str,
        limit: int = 50,
        *,
        directions: bool = True,
    ) -> list[dict]:
        available = self.folders(address, password)
        names = [str(item.get("name") or "") for item in available]
        inbox_name = next((name for name in names if name.lower() == "inbox"), "INBOX")
        sent_name = next((name for name in names if "sent" in name.lower()), "")
        inbox = self.messages(
            address,
            password,
            folder=inbox_name,
            limit=limit,
            offset=0,
            query=email_address,
        )
        sent = (
            self.messages(
                address,
                password,
                folder=sent_name,
                limit=limit,
                offset=0,
                query=email_address,
            )
            if sent_name
            else {"items": []}
        )
        rows = []
        for page, folder, direction in (
            (inbox, inbox_name, "incoming"),
            (sent, sent_name, "outgoing"),
        ):
            for row in page.get("items", []):
                item = {**row, "folder": folder}
                if directions:
                    item["direction"] = direction
                rows.append(item)
        rows.sort(key=lambda row: str(row.get("date") or ""), reverse=True)
        return rows[:limit]

    def workspace(
        self,
        address: str,
        email: str,
        rows: list[dict],
        *,
        shared: Callable | None = None,
    ) -> dict:
        contact = next(
            (
                item
                for item in self.store.contacts(address)
                if str(item.get("email") or "").lower() == email.lower()
            ),
            None,
        ) or {
            "email": email,
            "name": "",
            "interactions": len(rows),
            "last_seen": "",
            "pinned": False,
            "domain": email.rsplit("@", 1)[-1] if "@" in email else "",
        }
        domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""
        company_people = [
            item
            for item in self.store.contacts(address)
            if str(item.get("email") or "").lower().endswith(f"@{domain}")
        ][:50]
        documents = []
        for row in rows:
            for item in row.get("attachments") or []:
                documents.append(
                    {
                        **item,
                        "message_uid": row.get("uid"),
                        "folder": row.get("folder"),
                        "subject": row.get("subject") or "",
                        "date": row.get("date") or "",
                        "direction": row.get("direction"),
                    }
                )
        latest = rows[0] if rows else {}
        unread_from_them = sum(
            1
            for row in rows
            if row.get("direction") == "incoming" and not row.get("seen", True)
        )
        status = "No conversation yet"
        stale = False
        last_seen = str(contact.get("last_seen") or "")
        if last_seen:
            try:
                seen_at = datetime.fromisoformat(last_seen.replace("Z", "+00:00"))  # noqa: FURB162 - keep legacy date parsing
                if seen_at.tzinfo is None:
                    seen_at = seen_at.replace(tzinfo=UTC)
                stale = (datetime.now(UTC) - seen_at).days >= 30
            except ValueError:
                stale = False
        if unread_from_them:
            status = "You owe a reply"
        elif latest and latest.get("direction") == "outgoing":
            status = "Waiting for reply"
        elif stale:
            status = "No contact for 30+ days"
        elif latest:
            status = "Conversation active"
        timeline = [
            {
                "type": "email",
                "direction": row.get("direction"),
                "subject": row.get("subject") or "(no subject)",
                "date": row.get("date") or "",
                "uid": row.get("uid"),
                "folder": row.get("folder"),
                "attachments": len(row.get("attachments") or []),
            }
            for row in rows
        ]
        owner_domain = address.rsplit("@", 1)[-1].lower() if "@" in address else ""
        internal = bool(domain and domain == owner_domain)
        return {
            "contact": contact,
            "company": {"domain": domain, "people": company_people},
            "overview": {
                "emails": len(rows),
                "documents": len(documents),
                "status": status,
                "online": bool(
                    self.store.contact_presence([email]).get(email.lower(), False)
                ),
                "internal_chat": internal,
                "unread_from_them": unread_from_them,
                "stale": stale,
            },
            "emails": rows,
            "documents": documents,
            "notes": self.store.relationship_notes(address, email),
            "tasks": self.store.relationship_tasks(address, email),
            "timeline": timeline,
            "shared_contacts": (shared or self.store.shared_contacts)(address),
            "chat": self.store.internal_chat_messages(address, email)
            if internal
            else [],
        }
