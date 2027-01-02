"""Offline owner evidence shared by iMail and Office rehearsals."""

from contextlib import contextmanager
from sqlalchemy import inspect, text

from .source_contract import freeze_source, require_keys


@contextmanager
def checked_directory(engine, reviewed):
    """Only an eight-column identity projection, never a full mail store."""
    if engine.dialect.name != "postgresql" or not engine.hide_parameters:
        raise ValueError("Private PostgreSQL snapshot required")
    with engine.connect() as db, db.begin():
        freeze_source(db)
        db.execute(text("SET LOCAL search_path = pg_catalog"))
        db.execute(text("LOCK TABLE ONLY public.mailboxes IN ACCESS SHARE MODE NOWAIT"))
        catalog = inspect(db)
        fields = {
            "id",
            "tenant_id",
            "domain_id",
            "created_by_user_id",
            "local_part",
            "address",
            "status",
            "storage_type",
        }
        columns = catalog.get_columns("mailboxes", schema="public")
        if (
            catalog.get_table_names(schema="public") != ["mailboxes"]
            or {c["name"] for c in columns} != fields
            or any(
                c["nullable"] or c.get("computed") or c.get("identity") for c in columns
            )
        ):
            raise ValueError("Dedicated mailbox projection required")
        require_keys(
            db,
            {"mailboxes"},
            {
                ("mailboxes", ("address",)),
                ("mailboxes", ("domain_id", "local_part")),
            },
            set(),
        )
        remaining = reviewed.copy()
        with db.execute(text("""
            SELECT id, tenant_id, domain_id, created_by_user_id, address,
                   local_part, status, storage_type
            FROM public.mailboxes
        """).execution_options(yield_per=128)) as rows:
            for row in rows:
                item = remaining.pop(row.id, None)
                if item is None or tuple(row) != (
                    item.mailbox,
                    item.tenant,
                    item.domain,
                    item.creator,
                    item.address,
                    item.address.split("@")[0],
                    "active",
                    "internal",
                ):
                    raise ValueError("Unapproved hosted mailbox relationship")
        if remaining:
            raise ValueError("Missing hosted mailbox")
        yield db.scalar(text("SELECT current_database()"))
