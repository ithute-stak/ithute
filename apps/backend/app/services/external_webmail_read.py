from app.services.mail_inbox import providers

from app.services.external_webmail import (
    ExternalMailboxConfig,
    ExternalWebmailError as ExternalWebmailError,
    _fetch_raw,
    _imap,
    _message_json,
    _select,
)


def message(config: ExternalMailboxConfig, uid: str, folder: str = "INBOX") -> dict:
    return providers.read_message(
        config,
        uid,
        folder,
        connect=_imap,
        select=_select,
        fetch_raw=_fetch_raw,
        message_json=_message_json,
    )
