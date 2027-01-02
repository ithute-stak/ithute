"""Bind one worker-local watch registry to the hosted mailbox and event bus."""

from app.services.mail_events import publish_mail_event
from app.services.webmail import _close_imap, _imap, _read_page
from app.services.mail_inbox import watch


def _snapshot(client, address, summaries, folders, folder="INBOX"):
    return watch.snapshot(_read_page, client, address, summaries, folders, folder)


_registry = watch.InboxWatch(
    imap=lambda *args: _imap(*args),
    close_imap=lambda *args: _close_imap(*args),
    publish_mail_event=lambda *args: publish_mail_event(*args),
    snapshot=lambda *args: _snapshot(*args),
)
_status = watch._status
_sent_status = watch._sent_status
_offer = watch._offer
_watch = _registry._watch
_watches = _registry.watches
_watch_key = _registry.watch_key
watch_inbox = _registry.watch_inbox
