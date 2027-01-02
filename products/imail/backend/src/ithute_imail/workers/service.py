"""Independent lanes prevent a slow provider from delaying scheduled delivery."""

import asyncio
import logging

from ..business.reminders import activation_date
from ..errors import WebmailError
from ..inbox.providers import ConnectedMailError
from ..persistence import models
from ..productivity import routes, scheduler
from ..standalone.runtime import digest
from .connected import ConnectedSync
from .delivery import Authority

log = logging.getLogger(__name__)


def reject_invoice(db, owner, address, files):
    if any(item.get("invoice_ticket") or item.get("invoice_id") for item in files):
        raise PermissionError


class Workers:
    def __init__(
        self,
        api,
        settings,
        database,
        store,
        sessions,
        mail,
        connected,
        credentials,
        realtime,
        browser,
        encrypt,
        decrypt,
        business=None,
    ):
        self.business = business
        box = connected.mailbox
        self.realtime = realtime
        self.browser = browser
        self.sync = ConnectedSync(
            database, store, credentials.config_for_account, box.folder_counts
        )
        authority = Authority(encrypt, decrypt, invoices=business is not None)
        common = {
            "ConnectedMailAccount": models.ConnectedMailAccount,
            "ConnectedMailError": ConnectedMailError,
            "Mailbox": models.Mailbox,
            "MailboxStatus": models.MailboxStatus,
            "ScheduledMail": models.ScheduledMail,
            "config_for_account": credentials.config_for_account,
        }
        self.delivery = scheduler.bind(
            **common,
            SessionLocal=database.sessions,
            decrypt_secret=decrypt,
            retire_sent_draft=realtime.retire,
            send_connected=connected.outgoing.send,
            send_rich_message=realtime.send,
            stage_invoices=business.store.stage_invoices
            if business
            else reject_invoice,
            start_worker=lambda: None,
            authority=authority,
        )
        handlers = routes.bind(
            **common,
            MailReadReceiptEvidence=models.MailReadReceiptEvidence,
            MailboxRule=models.MailboxRule,
            WebmailError=WebmailError,
            connected_flags=box.set_flags,
            connected_messages=box.messages,
            connected_move=box.move_message,
            encrypt_secret=encrypt,
            get_db=database.get_db,
            hash_token=digest,
            hosted_flags=mail.set_flags,
            hosted_messages=mail.messages,
            hosted_move=mail.move_message,
            session_credentials=sessions.selected,
            settings=settings,
            start_scheduled_mail_worker=lambda: None,
            webmail_redis=lambda: store,
            seal_job=authority.seal,
        )
        api.include_router(handlers.router)

    async def run(self, lanes, stop):
        tasks = {
            "push": (self.browser.tick, 5),
            "sync": (self.sync.tick, 3),
            "delivery": (self.delivery.process_due_scheduled_mail, 1),
        }

        if "reminders" in lanes:
            start = activation_date()
            if (
                not self.business
                or not self.business.reminders.transactional_mail
                or not start
            ):
                raise ValueError(
                    "Reminders require Business, a relay and IMAIL_REMINDERS_START"
                )
            tasks["reminders"] = (
                lambda: self.business.reminders.process_reminders(start),
                60,
            )

        async def poll(name, tick, seconds):
            while not stop.is_set():
                try:
                    await asyncio.to_thread(tick)
                except Exception:  # noqa: BLE001 - keep other worker loops running
                    log.warning("iMail %s worker postponed", name)
                try:
                    await asyncio.wait_for(stop.wait(), seconds)
                except TimeoutError:
                    pass

        await asyncio.gather(*(poll(name, *tasks[name]) for name in set(lanes)))
