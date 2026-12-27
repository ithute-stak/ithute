"""Encrypted snapshots of editable Office models, never mail content or credentials."""
from datetime import datetime, timezone
import json
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import Column, DateTime, Integer, String, Table, Text, delete, func, insert, select
from sqlalchemy.exc import IntegrityError

from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import Base

versions = Table(
    "imail_office_versions", Base.metadata,
    Column("owner", String(64), primary_key=True),
    Column("document", String(32), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("kind", String(4), nullable=False),
    Column("created", DateTime(timezone=True), nullable=False),
    Column("title", Text, nullable=False),
    Column("payload", Text, nullable=False),
)
c = versions.c
KEEP = 5
MAX_DOCUMENTS = 100
Cell = Annotated[str, StringConstraints(pattern=r"^[A-Z](?:[1-9]\d?|1\d\d|2[0-4]\d|250)$")]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Style(Model):
    bold: bool = False
    italic: bool = False
    underline: bool = False
    highlight: bool = False
    size: int = Field(default=12, ge=8, le=48)
    color: str = Field(default="172D29", pattern="^[0-9A-F]{6}$")


class Page(Model):
    title: str = Field(max_length=4000)
    text: str = Field(max_length=240000)
    cells: dict[Cell, Annotated[str, StringConstraints(max_length=512)]] = Field(max_length=6500)
    fx: dict[Cell, bool] = Field(default_factory=dict, max_length=6500)
    formats: list[Style] = Field(default_factory=list, max_length=1200)
    align: Literal["left", "center", "right", "both"] = "left"
    theme: int = Field(default=0, ge=0, le=3)
    layout: int = Field(default=0, ge=0, le=2)


class Library(Model):
    address: str = Field(min_length=1, max_length=320)
    kind: Literal["docx", "xlsx", "pptx"]


class Document(Library):
    scope: str = Field(pattern="^[0-9a-f]{64}$")
    document: str = Field(pattern="^[0-9a-f]{32}$")


class Revision(Document):
    revision: int = Field(ge=1, le=2147483646)


class Snapshot(Document):
    previous: int = Field(ge=0, le=2147483645)
    title: str = Field(min_length=1, max_length=140, pattern=r'^[^\\/:*?"<>|\x00-\x1f\x7f]+$')
    pages: list[Page] = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def check_shape(self):
        if not self.title.strip() or len(self.pages) > {"docx": 1, "xlsx": 20, "pptx": 80}[self.kind]:
            raise ValueError("Invalid Office document")
        for page in self.pages:
            if page.formats and (self.kind != "docx" or len(page.formats) != page.text.count("\n")+1):
                raise ValueError("Invalid paragraph data")
            if (page.cells or page.fx) and self.kind != "xlsx":
                raise ValueError("Unexpected cells")
            if any(not page.cells.get(k, "").startswith("=") for k, enabled in page.fx.items() if enabled):
                raise ValueError("Invalid formula flag")
        return self


def where(owner, request):
    if request.scope != owner:
        raise HTTPException(403, "Mailbox changed")
    return (c.owner == owner) & (c.kind == request.kind) & (c.document == request.document)


def summary(row):
    return dict(document=row.document, revision=row.revision, title=decrypt_secret(row.title),
                updated=row.created.replace(tzinfo=timezone.utc).isoformat())


def listing(db, owner, request):
    # Select only the encrypted captions for each latest revision.
    query = select(c.document, c.revision, c.created, c.title).where(
        c.owner == owner, c.kind == request.kind).order_by(c.created.desc(), c.revision.desc())
    seen = set()
    items = []
    for row in db.execute(query):
        if row.document not in seen:
            seen.add(row.document)
            items.append(summary(row))
    return dict(scope=owner, items=items)


def history(db, owner, request):
    rows = db.execute(select(c.document, c.revision, c.created, c.title)
                      .where(where(owner, request)).order_by(c.revision.desc()))
    return {"items": [summary(row) for row in rows]}


def read(db, owner, request):
    row = db.execute(select(versions).where(where(owner, request), c.revision == request.revision)).first()
    if row is None:
        raise HTTPException(404, "Version unavailable")
    return dict(**summary(row), pages=json.loads(decrypt_secret(row.payload)))


def write(db, owner, request):
    target = where(owner, request)
    payload = json.dumps([p.model_dump(exclude_unset=True) for p in request.pages],
                         separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    if len(payload.encode()) > 1500000:
        raise HTTPException(413, "Office document too large")
    if not request.previous and db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(int(owner[:15], 16))))
    current = db.execute(select(versions).where(target).order_by(c.revision.desc()).limit(1)
                         .with_for_update()).first()
    revision = request.previous + 1
    if current and current.revision == revision and decrypt_secret(current.title) == request.title \
            and decrypt_secret(current.payload) == payload:
        return summary(current)  # retry after a lost response
    if request.previous != (current.revision if current else 0):
        raise HTTPException(409, "Version changed")
    if not current and db.scalar(select(func.count(func.distinct(c.document))).where(c.owner == owner)) >= MAX_DOCUMENTS:
        raise HTTPException(507, "Office library full")
    now = datetime.now(timezone.utc)
    try:
        db.execute(insert(versions).values(owner=owner, document=request.document, kind=request.kind,
            revision=revision, created=now, title=encrypt_secret(request.title), payload=encrypt_secret(payload)))
        db.execute(delete(versions).where(target, c.revision <= revision-KEEP))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Version changed") from exc
    return dict(document=request.document, revision=revision, title=request.title, updated=now.isoformat())


def remove(db, owner, request):
    target = where(owner, request)
    rows = db.execute(select(c.revision).where(target).order_by(c.revision.desc()).with_for_update()).scalars().all()
    if not rows or rows[0] != request.revision:
        raise HTTPException(409, "Version changed")
    db.execute(delete(versions).where(target))
    db.commit()
    return {"removed": True}
