"""Repositories for an authenticated tenant, mailbox and optional connected account."""

from sqlalchemy import select

from . import models as m


class MailboxRepository:
    """Keep this object inside one MailDatabase.mailbox transaction."""

    def __init__(self, session, tenant_id, mailbox_id, account_id=None):
        self._session = session
        self._tenant = tenant_id
        self._owner = session.scalar(
            select(m.Mailbox.id)
            .where(
                m.Mailbox.tenant_id == tenant_id,
                m.Mailbox.id == mailbox_id,
                m.Mailbox.status == m.MailboxStatus.active,
            )
            .with_for_update(read=True)
        )
        if self._owner is None:
            raise PermissionError("Mailbox unavailable")
        self._account = account_id
        if account_id is not None:
            account = session.scalar(
                select(m.ConnectedMailAccount.id)
                .where(
                    m.ConnectedMailAccount.tenant_id == tenant_id,
                    m.ConnectedMailAccount.mailbox_id == self._owner,
                    m.ConnectedMailAccount.id == account_id,
                    m.ConnectedMailAccount.status == "active",
                )
                .with_for_update(read=True)
            )
            if account is None:
                raise PermissionError("Account unavailable")
            self._account = account

    def _hosted(self):
        if self._account is not None:
            raise PermissionError("Hosted mailbox required")
        return self._owner

    def connected_account(self, account_id):
        """Allow the owner to fetch a provider account including one needing re-auth."""
        return self._session.scalar(
            select(m.ConnectedMailAccount).where(
                m.ConnectedMailAccount.tenant_id == self._tenant,
                m.ConnectedMailAccount.mailbox_id == self._hosted(),
                m.ConnectedMailAccount.id == account_id,
            )
        )

    def office_owner(self, hash_token):
        """Preserve Office's hosted owner key. External Office uses its own provider."""
        return hash_token("office:hosted:" + str(self._hosted()))

    def _scoped(self, model):
        query = select(model).where(model.mailbox_id == self._owner)
        if model in (m.ScheduledMail, m.MailSnooze, m.MailboxRule):
            return query.where(model.connected_account_id == self._account)
        self._hosted()
        return query

    def scheduled(self, job_id):
        return self._session.scalar(
            self._scoped(m.ScheduledMail).where(m.ScheduledMail.id == job_id)
        )

    def rules(self):
        return self._session.scalars(
            self._scoped(m.MailboxRule).order_by(m.MailboxRule.id)
        ).all()

    def snoozes(self):
        return self._session.scalars(
            self._scoped(m.MailSnooze).order_by(m.MailSnooze.wake_at)
        ).all()

    def migration(self, job_id):
        return self._session.scalar(
            self._scoped(m.MailMigrationJob).where(m.MailMigrationJob.id == job_id)
        )

    def relationship(self, peer):
        return self._session.scalar(
            self._scoped(m.MailRelationship).where(
                m.MailRelationship.peer_address == peer
            )
        )

    def receipts(self, message_id):
        return self._session.scalars(
            self._scoped(m.MailReadReceiptEvidence).where(
                m.MailReadReceiptEvidence.original_message_id == message_id
            )
        ).all()

    def _record(self, table, key):
        return (
            self._session.execute(
                select(table).where(
                    table.c.mailbox_id == self._hosted(), table.c.id == key
                )
            )
            .mappings()
            .one_or_none()
        )

    def document(self, key):
        return self._record(m.documents, key)

    def receivable(self, key):
        return self._record(m.receivables, key)

    def accounting_entry(self, key):
        return self._record(m.entries, key)

    def add_rule(self, *, name, conditions, actions):
        rule = m.MailboxRule(
            mailbox_id=self._owner,
            connected_account_id=self._account,
            name=name,
            conditions_json=conditions,
            actions_json=actions,
        )
        self._session.add(rule)
        self._session.flush()
        return rule.id
