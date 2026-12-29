"""Local, at-least-once processing of optional integration events."""

import asyncio
from dataclasses import dataclass
from time import time
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.schema import CreateSchema

from .integrations import Event, Result

metadata = MetaData(schema="product_workers")
owner = Table("deployment", metadata, Column("product", String, primary_key=True))
jobs = Table(
    "jobs",
    metadata,
    Column("tenant", String, primary_key=True),
    Column("identifier", String, primary_key=True),
    Column("destination", String, nullable=False),
    Column("topic", String, nullable=False),
    Column("version", Integer, nullable=False),
    Column("state", String, nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("due", BigInteger, nullable=False, index=True),
    Column("lease", String),
)


def initialize(engine, product):
    if engine.dialect.name != "postgresql":
        raise ValueError("PostgreSQL required")
    with engine.begin() as db:
        db.execute(CreateSchema(metadata.schema))
        metadata.create_all(db, checkfirst=False)
        db.execute(owner.insert().values(product=product))


@dataclass(frozen=True)
class Claim:
    event: Event
    token: str
    attempt: int


def _key(event):
    return (jobs.c.tenant == event.tenant, jobs.c.identifier == str(event.identifier))


class Worker:
    """Each invocation claims at most one event. Use a dedicated local store."""

    def __init__(self, engine, routes, *, attempts, lease_seconds, clock=time):
        if (
            type(attempts) is not int
            or not 1 <= attempts <= 16
            or type(lease_seconds) is not int
            or not routes.timeout + 1 < lease_seconds <= 3600
        ):
            raise ValueError("Invalid worker policy")
        with engine.connect() as db:
            if db.execute(select(owner.c.product)).scalar_one() != routes.product:
                raise ValueError("Wrong worker database")
        self.engine = engine
        self.routes = routes
        self.product = routes.product
        self.clock = clock
        self.attempts = attempts
        self.lease = lease_seconds

    def _validate(self, event):
        if type(event) is not Event or event.product != self.product:
            raise ValueError("Invalid event")

    def enqueue(self, event):
        self._validate(event)
        insert = (
            pg_insert if self.engine.dialect.name == "postgresql" else sqlite_insert
        )
        with self.engine.begin() as db:
            created = db.execute(
                insert(jobs)
                .values(
                    tenant=event.tenant,
                    identifier=str(event.identifier),
                    destination=event.destination,
                    topic=event.topic,
                    version=event.version,
                    attempt=0,
                    due=int(self.clock()),
                    state="queued",
                )
                .on_conflict_do_nothing()
                .returning(jobs.c.identifier)
            ).scalar_one_or_none()
            if not created:
                row = db.execute(select(jobs).where(*_key(event))).one()
                if (row.destination, row.topic, row.version) != (
                    event.destination,
                    event.topic,
                    event.version,
                ):
                    raise ValueError("Event key already assigned")
            return bool(created)

    def cancel(self, event):
        self._validate(event)
        with self.engine.begin() as db:
            return bool(
                db.execute(
                    jobs.update()
                    .where(
                        *_key(event),
                        jobs.c.destination == event.destination,
                        jobs.c.topic == event.topic,
                        jobs.c.state.in_(("queued", "running"))
                    )
                    .values(state="cancelled", lease=None)
                ).rowcount
            )

    def claim(self):
        now = int(self.clock())
        with self.engine.begin() as db:
            row = db.execute(
                select(jobs)
                .where(jobs.c.state.in_(("queued", "running")), jobs.c.due <= now)
                .order_by(jobs.c.due, jobs.c.tenant, jobs.c.identifier)
                .limit(1)
                .with_for_update(skip_locked=True)
            ).first()
            if row is None:
                return None
            event = Event(
                self.product,
                row.tenant,
                row.destination,
                row.topic,
                UUID(row.identifier),
                row.version,
            )
            update = jobs.update().where(
                *_key(event), jobs.c.state == row.state, jobs.c.attempt == row.attempt
            )
            if row.attempt >= self.attempts:
                db.execute(update.values(state="failed", lease=None))
                return None
            claim = Claim(event, str(uuid4()), row.attempt + 1)
            if db.execute(
                update.values(
                    state="running",
                    lease=claim.token,
                    attempt=claim.attempt,
                    due=now + self.lease,
                )
            ).rowcount:
                return claim
            return None

    def finish(self, claim, result):
        self._validate(claim.event)
        now = int(self.clock())
        state = "failed"
        if result is Result.ACCEPTED:
            state = "done"
        elif result is Result.RETRY and claim.attempt < self.attempts:
            state = "queued"
        elif result is Result.DISABLED:
            state = "disabled"
        with self.engine.begin() as db:
            return bool(
                db.execute(
                    jobs.update()
                    .where(
                        *_key(claim.event),
                        jobs.c.state == "running",
                        jobs.c.lease == claim.token,
                        jobs.c.attempt == claim.attempt,
                        jobs.c.due > now
                    )
                    .values(
                        state=state, lease=None, due=now + min(300, 2**claim.attempt)
                    )
                ).rowcount
            )

    async def run_once(self):
        claim = await asyncio.to_thread(self.claim)
        if claim is None:
            return False
        result = await self.routes.deliver(claim.event)
        return await asyncio.to_thread(self.finish, claim, result)
