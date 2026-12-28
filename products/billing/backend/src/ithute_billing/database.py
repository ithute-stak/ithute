"""Explicit standalone storage. The host adapter never uses this metadata."""

from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema

from .models import Base, BillingInvoice, BillingPaymentEvent
from .invoices import invoice_out


def connect(url: str):
    target = make_url(url)
    if (
        target.drivername not in {"postgresql", "postgresql+psycopg"}
        or not target.database
        or not target.host
        or set(target.query) - {"sslmode", "sslrootcert", "application_name"}
    ):
        raise ValueError("A dedicated PostgreSQL URL is required")
    return create_engine(
        target.set(drivername="postgresql+psycopg"),
        pool_pre_ping=True,
        hide_parameters=True,
    )


def initialize(engine):
    """Initial provisioning only. Never modify an existing schema."""
    with engine.begin() as connection:
        connection.execute(CreateSchema("billing"))
        Base.metadata.create_all(connection, checkfirst=False)


def sessions(url: str):
    return sessionmaker(connect(url), expire_on_commit=False)


def invoices(db, tenant):
    rows = db.scalars(
        select(BillingInvoice)
        .where(BillingInvoice.tenant_id == tenant)
        .order_by(BillingInvoice.created_at.desc(), BillingInvoice.id.desc())
        .limit(100)
    )
    return [invoice_out(row) for row in rows]


def payments(db, tenant):
    rows = db.scalars(
        select(BillingPaymentEvent)
        .where(BillingPaymentEvent.tenant_id == tenant)
        .order_by(BillingPaymentEvent.received_at.desc(), BillingPaymentEvent.id.desc())
        .limit(100)
    )
    return [
        dict(
            id=str(row.id),
            provider=row.provider,
            event_type=row.event_type,
            invoice_id=str(row.invoice_id) if row.invoice_id else None,
            processed=row.processed,
            received_at=row.received_at,
        )
        for row in rows
    ]
