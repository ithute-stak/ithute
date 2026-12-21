"""Mailbox-owned editable sources. The list never loads logos or item details."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Table, Text, Uuid, select, update

from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import Base
from app.models.mail import Mailbox, MailboxStatus
from app.services.ithute_docs import Document, KINDS, Label, logo_image, totals

archive = Table(
    "imail_archive", Base.metadata,
    Column("id", Uuid, primary_key=True),
    Column("mailbox_id", Uuid, ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False),
    Column("category", String(12), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("updated", DateTime(timezone=True), nullable=False),
    Column("caption", Text, nullable=False),
    Column("payload", Text, nullable=False),
    Index("ix_imail_archive_owner", "mailbox_id", "category", "updated"),
)
Category = Literal["document", "profile"]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    company: Label
    contact: str = Field(default="", max_length=110, pattern=r"^[^\x00-\x1f\x7f]*$")
    logo: str = Field(default="", max_length=350000)
    accent: Literal["jade", "navy", "plum"]
    currency: Literal["LSL", "ZAR", "USD", "EUR", "GBP"]


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: Document | Profile
    id: UUID | None = None
    revision: int = Field(default=0, ge=0, lt=2147483647)

    @model_validator(mode="after")
    def valid_request(self):
        if (self.id is None) != (self.revision == 0):
            raise ValueError("Provide both ID and revision for updates")
        if isinstance(self.data, Document) and not self.data.reference:
            raise ValueError("Preview first to assign a reference")
        return self


def owner(db, address):
    mailbox = db.scalar(select(Mailbox.id).where(
        Mailbox.address == address.lower(), Mailbox.status == MailboxStatus.active))
    if mailbox is None:
        raise HTTPException(403, "An active mailbox is required")
    return mailbox


def listing(db, mailbox, category, offset):
    c = archive.c
    query = select(c.id, c.revision, c.updated, c.caption).where(
        c.mailbox_id == mailbox, c.category == category
    ).order_by(c.updated.desc(), c.id.desc()).offset(offset).limit(26)
    rows = db.execute(query).all()
    return {"more": len(rows) > 25, "items": [
        {"id": row.id, "revision": row.revision, "updated": row.updated,
         "caption": decrypt_secret(row.caption)} for row in rows[:25]
    ]}


def read(db, mailbox, entry_id):
    c = archive.c
    row = db.execute(select(c.revision, c.category, c.payload).where(
        c.id == entry_id, c.mailbox_id == mailbox)).one_or_none()
    if row is None:
        raise HTTPException(404, "Saved item unavailable")
    model = Document if row.category == "document" else Profile
    return {"id": entry_id, "revision": row.revision,
            "data": model.model_validate_json(decrypt_secret(row.payload))}


def save(db, mailbox, request):
    data = request.data
    logo_image(data.logo)
    if isinstance(data, Document):
        totals(data)
        category = "document"
        caption = f"{KINDS[data.kind][0]} {data.reference} · {data.party}"
    else:
        category = "profile"
        caption = data.company
    values = dict(revision=request.revision + 1, updated=datetime.now(timezone.utc),
                  caption=encrypt_secret(caption), payload=encrypt_secret(data.model_dump_json()))
    entry_id = request.id or uuid4()
    if request.id is None:
        db.execute(archive.insert().values(id=entry_id, mailbox_id=mailbox, category=category, **values))
    else:
        c = archive.c
        result = db.execute(update(archive).where(
            c.id == entry_id, c.mailbox_id == mailbox, c.category == category,
            c.revision == request.revision).values(**values))
        if result.rowcount != 1:
            raise HTTPException(409, "Saved item changed or unavailable")
    db.commit()
    return {"id": entry_id, "revision": values["revision"]}
