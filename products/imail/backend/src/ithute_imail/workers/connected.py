"""Bounded connected-provider synchronization, shared across worker processes."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from ..notifications import events
from ..persistence.identity import Identity
from ..persistence.models import ConnectedMailAccount as Account
from ..persistence.models import Mailbox, MailboxStatus, MailboxStorageType
from ..persistence.repositories import MailboxRepository
from ..standalone.runtime import digest

log = logging.getLogger(__name__)


class ConnectedSync:
    def __init__(self, database, store, config, counts, interval=30):
        self.db = database
        self.store = store
        self.config = config
        self.counts = counts
        self.interval = interval
        self.cursor = None

    def tick(self):
        # Keyset pagination prevents one failing provider from starving the rest.
        query = (
            select(Account.id)
            .join(Mailbox, Mailbox.id == Account.mailbox_id)
            .where(
                Account.status == "active",
                Account.sync_enabled.is_(True),
                Account.tenant_id == Mailbox.tenant_id,
                Mailbox.status == MailboxStatus.active,
                Mailbox.storage_type == MailboxStorageType.internal,
                (Account.last_sync_at.is_(None))
                | (
                    Account.last_sync_at
                    < datetime.now(UTC) - timedelta(seconds=self.interval)
                ),
            )
            .order_by(Account.id)
            .limit(10)
        )
        if self.cursor is not None:
            query = query.where(Account.id > self.cursor)
        with self.db.sessions() as db:
            ids = db.scalars(query).all()
        self.cursor = ids[-1] if len(ids) == 10 else None
        if ids:
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(self._attempt, ids))

    def _attempt(self, account_id):
        try:
            self.check(account_id)
        except Exception:  # noqa: BLE001 - isolate provider failures
            log.warning("Connected sync postponed")

    def check(self, account_id):
        key = "imail:connected:" + str(account_id)
        lock = self.store.lock(key + ":lease", timeout=180, blocking=False)
        if not lock.acquire():
            return
        try:
            self._sample(account_id, key, lock)
        finally:
            if lock.owned():
                lock.release()

    def _sample(self, account_id, key, lock):
        with self.db.sessions() as db:
            account = db.get(Account, account_id)
            if (
                not account
                or not account.sync_enabled
                or (
                    account.last_sync_at
                    and account.last_sync_at
                    >= datetime.now(UTC) - timedelta(seconds=self.interval)
                )
            ):
                return
            owner = db.get(Mailbox, account.mailbox_id)
            if not owner or owner.storage_type != MailboxStorageType.internal:
                return
            MailboxRepository(db, account.tenant_id, owner.id, account_id)
            config = self.config(account, db)
            version = account.updated_at
            db.commit()
            counts = self.counts(config)
            # Re-read after IMAP I/O. A reconnect, pause or deletion invalidates the sample.
            if not lock.owned():
                return
            db.expire_all()
            current = db.get(Account, account_id, with_for_update=True)
            if not current or not current.sync_enabled or current.updated_at != version:
                return
            MailboxRepository(db, current.tenant_id, current.mailbox_id, account_id)
            owner = db.get(Mailbox, current.mailbox_id)
            if owner.storage_type != MailboxStorageType.internal:
                return

            stamp = Identity(
                owner.tenant_id, owner.id, owner.password_changed_at, owner.storage_type
            ).stamp()
            fingerprint = digest(json.dumps(counts, sort_keys=True))
            cache = key + ":" + digest(stamp)
            old = self.store.get(cache)
            with self.store.pipeline() as pipe:
                if old != fingerprint:
                    pipe.xadd(
                        events.stream_key(stamp),
                        events._event_fields(
                            "mailbox.changed", {"reason": "connected"}
                        ),
                        maxlen=events.STREAM_MAXLEN,
                    )
                pipe.set(cache, fingerprint, ex=86400)
                pipe.execute()
            current.last_sync_at = datetime.now(UTC)
            db.commit()
