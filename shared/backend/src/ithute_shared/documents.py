"""Optional, private product document versions in a separately provisioned store."""

from time import time
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy import (
    Column,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    func,
    select,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.schema import CreateSchema

metadata = MetaData(schema="product_documents")
owner = Table("deployment", metadata, Column("product", String, primary_key=True))
versions = Table(
    "versions",
    metadata,
    Column("tenant", String, primary_key=True),
    Column("subject", String, primary_key=True),
    Column("document", String, primary_key=True),
    Column("revision", Integer, primary_key=True, autoincrement=False),
    Column("size", Integer, nullable=False),
    Column("saved_at", Integer, nullable=False),
    Column("protected_data", LargeBinary, nullable=False),
)
HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def initialize(engine, product):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    with engine.begin() as db:
        db.execute(CreateSchema(metadata.schema))
        metadata.create_all(db, checkfirst=False)
        db.execute(owner.insert().values(product=product))


class ProductDocuments:
    """The product supplies an authenticated storage codec and a dedicated database."""

    def __init__(self, engine, product, *, seal, unseal, max_bytes, quota_bytes):
        if (
            type(max_bytes) is not int
            or type(quota_bytes) is not int
            or not 0 < max_bytes <= quota_bytes
            or max_bytes > 2**31 - 1
            or not callable(seal)
            or not callable(unseal)
        ):
            raise ValueError("Invalid document storage settings")
        with engine.connect() as db:
            if db.execute(select(owner.c.product)).scalar_one() != product:
                raise ValueError("Wrong document store")
        self.engine = engine
        self.product = product
        self.seal = seal
        self.unseal = unseal
        self.max_bytes = max_bytes
        self.quota_bytes = quota_bytes

    def _scope(self, grant):
        if grant.product != self.product:
            raise HTTPException(403, "Wrong product", headers=HEADERS)
        return (versions.c.tenant == grant.tenant, versions.c.subject == grant.subject)

    def _append(self, grant, document, condition, body):
        scope = self._scope(grant)
        with self.engine.begin() as db:
            if db.dialect.name == "postgresql":
                from sqlalchemy import text

                db.execute(
                    text(
                        "SELECT pg_advisory_xact_lock(hashtext(:tenant), hashtext(:subject))"
                    ),
                    {"tenant": grant.tenant, "subject": grant.subject},
                )
            latest = (
                db.scalar(
                    select(func.max(versions.c.revision)).where(
                        *scope, versions.c.document == document
                    )
                )
                or 0
            )
            if condition != latest:
                raise HTTPException(412, "Document version changed", headers=HEADERS)
            used = db.scalar(select(func.sum(versions.c.size)).where(*scope)) or 0
            if used + len(body) > self.quota_bytes:
                raise HTTPException(413, "Document quota exceeded", headers=HEADERS)
            revision = latest + 1
            context = (self.product, grant.tenant, grant.subject, document, revision)
            payload = self.seal(context, body)
            if not isinstance(payload, bytes) or not payload or payload == body:
                raise ValueError("Storage protection failed")
            db.execute(
                versions.insert().values(
                    tenant=grant.tenant,
                    subject=grant.subject,
                    document=document,
                    revision=revision,
                    saved_at=int(time()),
                    size=len(body),
                    protected_data=payload,
                )
            )
            return revision

    def install(self, app):
        access = app.state.access
        if access.product != self.product:
            raise ValueError("Wrong application")
        base = f"/api/v1/{self.product}/tenants/{{tenant_id}}/private-files"
        read = Depends(access.require(self.product + ".files.read"))
        write = Depends(access.require(self.product + ".files.write"))

        @app.put(base + "/{document}")
        async def save(document: UUID, request: Request, grant=write):
            if (
                sum(
                    len(request.headers.getlist(key))
                    for key in ("if-match", "if-none-match")
                )
                != 1
            ):
                raise HTTPException(
                    428, "Specify a single document precondition", headers=HEADERS
                )
            previous = request.headers.get("if-match")
            fresh = request.headers.get("if-none-match")
            if fresh == "*" and previous is None:
                revision = 0
            elif (
                fresh is None
                and previous
                and len(previous) <= 12
                and previous[0] == previous[-1] == '"'
                and previous[1:-1].isascii()
                and previous[1:-1].isdecimal()
                and not previous[1:-1].startswith("0")
            ):
                revision = int(previous[1:-1])
            else:
                raise HTTPException(
                    428, "Specify a single document precondition", headers=HEADERS
                )
            if request.headers.get("content-type") != "application/octet-stream":
                raise HTTPException(415, "Binary content required", headers=HEADERS)
            body = bytearray()
            async for part in request.stream():
                if len(body) + len(part) > self.max_bytes:
                    raise HTTPException(413, "File too large", headers=HEADERS)
                body.extend(part)
            if not body:
                raise HTTPException(400, "Empty document", headers=HEADERS)
            try:
                version = await run_in_threadpool(
                    self._append, grant, str(document), revision, bytes(body)
                )
            except IntegrityError:
                raise HTTPException(
                    412, "Document version changed", headers=HEADERS
                ) from None
            except (OSError, ValueError, SQLAlchemyError):
                raise HTTPException(
                    503, "Document store unavailable", headers=HEADERS
                ) from None
            return JSONResponse(
                {"revision": version},
                status_code=201,
                headers={**HEADERS, "ETag": f'"{version}"'},
            )

        @app.get(base + "/{document}")
        def download(document: UUID, revision: int | None = None, grant=read):
            query = select(versions).where(
                *self._scope(grant), versions.c.document == str(document)
            )
            if revision is not None:
                query = query.where(versions.c.revision == revision)
            try:
                with self.engine.connect() as db:
                    row = db.execute(
                        query.order_by(versions.c.revision.desc()).limit(1)
                    ).first()
                if row is None:
                    raise HTTPException(404, "Document unavailable", headers=HEADERS)
                context = (
                    self.product,
                    grant.tenant,
                    grant.subject,
                    str(document),
                    row.revision,
                )
                data = self.unseal(context, row.protected_data)
                if not isinstance(data, bytes) or len(data) != row.size:
                    raise ValueError("Invalid stored data")
            except (OSError, ValueError, SQLAlchemyError):
                raise HTTPException(
                    503, "Document store unavailable", headers=HEADERS
                ) from None
            return Response(
                data,
                media_type="application/octet-stream",
                headers={
                    **HEADERS,
                    "ETag": f'"{row.revision}"',
                    "Content-Disposition": f'attachment; filename="{document}.bin"',
                },
            )

        @app.get(base)
        def listing(grant=read):
            try:
                with self.engine.connect() as db:
                    items = (
                        db.execute(
                            select(
                                versions.c.document,
                                func.max(versions.c.revision).label("latest"),
                                func.max(versions.c.saved_at).label("saved_at"),
                            )
                            .where(*self._scope(grant))
                            .group_by(versions.c.document)
                            .order_by(
                                func.max(versions.c.saved_at).desc(),
                                versions.c.document,
                            )
                            .limit(51)
                        )
                        .mappings()
                        .all()
                    )
            except SQLAlchemyError:
                raise HTTPException(
                    503, "Document store unavailable", headers=HEADERS
                ) from None
            return JSONResponse(
                {"items": [dict(r) for r in items[:50]], "more": len(items) > 50},
                headers=HEADERS,
            )
