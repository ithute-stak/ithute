"""Encrypted Office documents, scoped by a host-provided owner."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    String,
    Table,
    Text,
    delete,
    func,
    insert,
    select,
)
from sqlalchemy.exc import IntegrityError

KEEP = 5
MAX_DOCUMENTS = 100


def register_versions(metadata):
    return Table(
        "imail_office_versions",
        metadata,
        Column("owner", String(64), primary_key=True),
        Column("document", String(32), primary_key=True),
        Column("revision", Integer, primary_key=True),
        Column("kind", String(4), nullable=False),
        Column("created", DateTime(timezone=True), nullable=False),
        Column("title", Text, nullable=False),
        Column("payload", Text, nullable=False),
    )


@dataclass(frozen=True)
class VersionStore:
    versions: Table
    encrypt_secret: Callable[[str], str]
    decrypt_secret: Callable[[str], str]

    @property
    def c(self):
        return self.versions.c

    def where(self, owner, request):
        if request.scope != owner:
            raise HTTPException(403, "Mailbox changed")
        return (
            (self.c.owner == owner)
            & (self.c.kind == request.kind)
            & (self.c.document == request.document)
        )

    def summary(self, row):
        created = row.created
        if created.tzinfo is None:
            # SQLite drops the offset on our UTC writes.
            created = created.replace(tzinfo=timezone.utc)
        return dict(
            document=row.document,
            revision=row.revision,
            title=self.decrypt_secret(row.title),
            updated=created.astimezone(timezone.utc).isoformat(),
        )

    def listing(self, db, owner, request):
        # The clock may have moved backwards between saves. Use the same
        # head as history and optimistic writes, then sort those heads by time.
        heads = (
            select(self.c.document, func.max(self.c.revision).label("revision"))
            .where(self.c.owner == owner, self.c.kind == request.kind)
            .group_by(self.c.document)
            .subquery()
        )
        query = (
            select(self.c.document, self.c.revision, self.c.created, self.c.title)
            .join(
                heads,
                (self.c.document == heads.c.document)
                & (self.c.revision == heads.c.revision),
            )
            .where(self.c.owner == owner, self.c.kind == request.kind)
            .order_by(self.c.created.desc(), self.c.revision.desc(), self.c.document)
        )
        return dict(scope=owner, items=[self.summary(row) for row in db.execute(query)])

    def history(self, db, owner, request):
        rows = db.execute(
            select(self.c.document, self.c.revision, self.c.created, self.c.title)
            .where(self.where(owner, request))
            .order_by(self.c.revision.desc())
        )
        return {"items": [self.summary(row) for row in rows]}

    def read(self, db, owner, request):
        row = db.execute(
            select(self.versions).where(
                self.where(owner, request), self.c.revision == request.revision
            )
        ).first()
        if row is None:
            raise HTTPException(404, "Version unavailable")
        return dict(
            **self.summary(row), pages=json.loads(self.decrypt_secret(row.payload))
        )

    @staticmethod
    def lock_document(db, owner, document):
        if db.get_bind().dialect.name == "postgresql":
            # PostgreSQL row locks cannot cover a revision that a concurrent
            # writer has not inserted yet. Take a transaction lock first, then
            # read the latest revision in a new READ COMMITTED statement.
            # This two-key namespace is separate from the library quota lock.
            db.execute(
                select(
                    func.pg_advisory_xact_lock(
                        int(owner[:7], 16), int(document[:7], 16)
                    )
                )
            )

    def lock_format(self, db, owner, request):
        self.lock_document(db, owner, request.document)
        # The primary key excludes kind. Once revision one ages out, an
        # insert alone cannot prevent reuse of an ID for a different format.
        if (
            db.scalar(
                select(self.c.kind)
                .where(
                    self.c.owner == owner,
                    self.c.document == request.document,
                    self.c.kind != request.kind,
                )
                .limit(1)
            )
            is not None
        ):
            raise HTTPException(409, "Version changed")

    def write(self, db, owner, request):
        target = self.where(owner, request)
        payload = json.dumps(
            [p.model_dump(exclude_unset=True) for p in request.pages],
            separators=(",", ":"),
            ensure_ascii=False,
            sort_keys=True,
        )
        if len(payload.encode()) > 1500000:
            raise HTTPException(413, "Office document too large")
        if not request.previous and db.get_bind().dialect.name == "postgresql":
            db.execute(select(func.pg_advisory_xact_lock(int(owner[:15], 16))))
        self.lock_format(db, owner, request)
        current = db.execute(
            select(self.versions)
            .where(target)
            .order_by(self.c.revision.desc())
            .limit(1)
            .with_for_update()
        ).first()
        revision = request.previous + 1
        if (
            current
            and current.revision == revision
            and self.decrypt_secret(current.title) == request.title
            and self.decrypt_secret(current.payload) == payload
        ):
            return self.summary(current)  # retry after a lost response
        if request.previous != (current.revision if current else 0):
            raise HTTPException(409, "Version changed")
        if (
            not current
            and db.scalar(
                select(func.count(func.distinct(self.c.document))).where(
                    self.c.owner == owner
                )
            )
            >= MAX_DOCUMENTS
        ):
            raise HTTPException(507, "Office library full")
        now = datetime.now(timezone.utc)
        try:
            db.execute(
                insert(self.versions).values(
                    owner=owner,
                    document=request.document,
                    kind=request.kind,
                    revision=revision,
                    created=now,
                    title=self.encrypt_secret(request.title),
                    payload=self.encrypt_secret(payload),
                )
            )
            db.execute(
                delete(self.versions).where(target, self.c.revision <= revision - KEEP)
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Version changed") from exc
        return dict(
            document=request.document,
            revision=revision,
            title=request.title,
            updated=now.isoformat(),
        )

    def remove(self, db, owner, request):
        target = self.where(owner, request)
        self.lock_format(db, owner, request)
        rows = (
            db.execute(
                select(self.c.revision)
                .where(target)
                .order_by(self.c.revision.desc())
                .with_for_update()
            )
            .scalars()
            .all()
        )
        if not rows or rows[0] != request.revision:
            raise HTTPException(409, "Version changed")
        db.execute(delete(self.versions).where(target))
        db.commit()
        return {"removed": True}
