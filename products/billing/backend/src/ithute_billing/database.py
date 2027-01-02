"""Explicit standalone storage. The host adapter never uses this metadata."""

from contextlib import contextmanager
from sqlalchemy import (
    CheckConstraint,
    JSON,
    ForeignKeyConstraint,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    func,
    select,
    create_engine,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PgUUID, insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema

from .models import Base, BillingPlan, BillingInvoice, BillingPaymentEvent, TenantSubscription, SubscriptionStatus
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


# Separate from the legacy schema and explicit even on a fresh installation.
draft_history = Table(
    "plan_draft_history_v1",
    MetaData(schema="billing"),
    Column("tenant_id", PgUUID, primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("actor", String, nullable=False),
    Column("plan_id", PgUUID),
    Column("terms", String(64)),
    Column("review", String(64), nullable=False),
    Column(
        "saved_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint("revision > 0", name="positive_draft_revision"),
    CheckConstraint("(plan_id IS NULL) = (terms IS NULL)", name="draft_plan_and_terms"),
)


def provision_drafts(engine):
    """Explicit one-time addition to an initialized standalone Billing store."""
    with engine.begin() as db:
        if db.dialect.name != "postgresql":
            raise ValueError("Dedicated PostgreSQL Billing store required")
        db.execute(select(BillingPlan.id).limit(0))
        draft_history.create(db, checkfirst=False)


class DraftStorageError(Exception):
    """A draft transaction failed before a durable result could be confirmed."""


@contextmanager
def draft_transaction(sessions):
    try:
        with sessions() as db, db.begin():
            yield db
    except SQLAlchemyError as error:
        raise DraftStorageError() from error


def latest_draft(db, tenant):
    return db.execute(
        select(draft_history)
        .where(draft_history.c.tenant_id == tenant)
        .order_by(draft_history.c.revision.desc())
        .limit(1)
    ).first()


def plan_fields(plan):
    """Capture every persisted term without exposing relationships."""
    return {col.key: getattr(plan, col.key) for col in BillingPlan.__table__.columns}


def candidate_plans(service, db, *, lock):
    query = service.public_plan_query().where(BillingPlan.retired_at.is_(None))
    if lock:
        query = query.with_for_update(read=True)
    return db.scalars(query)


def append_draft(db, tenant, revision, actor, plan_id, terms, review):
    """One tenant revision can have at most one winner, including the first save."""
    return db.execute(
        insert(draft_history)
        .values(
            tenant_id=tenant,
            revision=revision,
            actor=actor,
            plan_id=plan_id,
            terms=terms,
            review=review,
        )
        .on_conflict_do_nothing(
            index_elements=[draft_history.c.tenant_id, draft_history.c.revision]
        )
        .returning(draft_history.c.revision)
    ).scalar_one_or_none()


# Explicit tenant-private catalog proposal storage.
catalog_metadata = MetaData(schema="billing")
proposals = Table(
    "catalog_proposals_v1", catalog_metadata,
    Column("tenant_id", PgUUID, primary_key=True),
    Column("proposal_id", PgUUID, primary_key=True),
    Column("snapshot", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
decisions = Table(
    "catalog_proposal_decisions_v1", catalog_metadata,
    Column("tenant_id", PgUUID, primary_key=True),
    Column("proposal_id", PgUUID, primary_key=True),
    Column("reviewer", String, nullable=False),
    Column("outcome", String(8), nullable=False),
    Column("review", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(["tenant_id", "proposal_id"],
                         ["billing.catalog_proposals_v1.tenant_id",
                          "billing.catalog_proposals_v1.proposal_id"]),
    CheckConstraint("outcome IN ('approved', 'rejected')", name="catalog_proposal_outcome"),
)


def provision_catalog_proposals(engine):
    """Explicit optional one-time addition; never called at server startup."""
    with engine.begin() as db:
        if db.dialect.name != "postgresql":
            raise ValueError("Dedicated PostgreSQL store required")
        db.execute(select(BillingPlan.id).limit(0))
        catalog_metadata.create_all(db, checkfirst=False)


def catalog_scope(table, tenant, proposal_id):
    return (table.c.tenant_id == tenant, table.c.proposal_id == proposal_id)


def catalog_proposal(db, tenant, proposal_id):
    return db.execute(select(proposals).where(*catalog_scope(proposals, tenant, proposal_id))).first()


def catalog_decision(db, tenant, proposal_id):
    return db.execute(select(decisions).where(*catalog_scope(decisions, tenant, proposal_id))).first()


def recent_catalog_proposals(db, tenant):
    return db.execute(select(proposals).where(proposals.c.tenant_id == tenant)
        .order_by(proposals.c.created_at.desc(), proposals.c.proposal_id.desc()).limit(50)).all()


def catalog_decisions_for(db, tenant, ids):
    if not ids:
        return {}
    return {row.proposal_id: row for row in db.execute(select(decisions).where(
        decisions.c.tenant_id == tenant, decisions.c.proposal_id.in_(ids)))}


def append_catalog_proposal(db, tenant, ident, checked):
    db.execute(insert(proposals).values(tenant_id=tenant, proposal_id=ident,
        snapshot=checked).on_conflict_do_nothing(
            index_elements=[proposals.c.tenant_id, proposals.c.proposal_id]))


def append_catalog_decision(db, tenant, ident, actor, outcome, review):
    db.execute(insert(decisions).values(tenant_id=tenant, proposal_id=ident,
        reviewer=actor, outcome=outcome, review=review)
        .on_conflict_do_nothing(index_elements=[decisions.c.tenant_id, decisions.c.proposal_id]))

# Optional, explicitly provisioned evaluation history. Keep ORM access inside
# the existing standalone Billing database boundary, not in HTTP handlers.
trial_metadata = MetaData(schema="billing")
trial_history = Table(
    "local_trial_history_v1", trial_metadata,
    Column("tenant_id", PgUUID(as_uuid=True), primary_key=True),
    Column("operation", String(6), primary_key=True),
    Column("snapshot", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    CheckConstraint("operation IN ('start','cancel')", name="local_trial_operation"),
)


def provision_trials(engine):
    """Explicit one-time setup; never called at startup or against host storage."""
    with engine.begin() as db:
        if db.dialect.name != "postgresql":
            raise ValueError("Dedicated PostgreSQL Billing store required")
        db.execute(select(TenantSubscription.id).limit(0))
        trial_metadata.create_all(db, checkfirst=False)


class TrialStorageError(Exception):
    """A trial read or transaction failed without a confirmed result."""


class TrialConflict(Exception):
    """A trial transaction failed an integrity constraint."""


@contextmanager
def trial_reader(sessions):
    try:
        with sessions() as db:
            yield db
    except SQLAlchemyError as error:
        raise TrialStorageError() from error


@contextmanager
def trial_transaction(sessions):
    try:
        with sessions() as db, db.begin():
            yield db
    except IntegrityError as error:
        raise TrialConflict() from error
    except SQLAlchemyError as error:
        raise TrialStorageError() from error


def trial_record(db, tenant, operation):
    try:
        return db.scalar(select(trial_history.c.snapshot).where(
            trial_history.c.tenant_id == tenant, trial_history.c.operation == operation))
    except SQLAlchemyError as error:
        raise TrialStorageError() from error


def append_trial(db, tenant, recorded):
    dialect = db.get_bind().dialect.name
    if dialect not in ("postgresql", "sqlite"):
        raise ValueError("Unsupported trial store")
    statement = insert(trial_history) if dialect == "postgresql" else sqlite_insert(trial_history)
    return db.execute(statement.values(
        tenant_id=tenant, operation=recorded["operation"], snapshot=recorded,
    ).on_conflict_do_nothing(index_elements=[trial_history.c.tenant_id, trial_history.c.operation])
        .returning(trial_history.c.operation)).scalar_one_or_none() is not None


def trial_subscription(db, tenant, *, lock=False):
    query = select(TenantSubscription).where(TenantSubscription.tenant_id == tenant)
    return db.scalar(query.with_for_update() if lock else query)


def insert_trial_subscription(db, ident, tenant, plan_id, now, end, provider):
    db.add(TenantSubscription(
        id=ident, tenant_id=tenant, plan_id=plan_id,
        status=SubscriptionStatus.trialing, provider=provider,
        current_period_start=now, current_period_end=end,
        cancel_at_period_end=False,
    ))
    db.flush()


def refresh_trial_plan(db, plan_id):
    return db.get(BillingPlan, plan_id, populate_existing=True)


def cancel_trial_subscription(db, subscription):
    subscription.status = SubscriptionStatus.canceled
    db.flush()
