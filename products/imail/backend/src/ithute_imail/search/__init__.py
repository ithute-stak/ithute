"""Public iMail search API. IMAP sessions are owned by the caller."""

from .criteria import (
    MailSearchPlan,
    filter_attachment_rows,
    literal_search_args,
    parse_mail_search,
    search_args,
)
from .timestamps import message_timestamp

__all__ = [
    "MailSearchPlan",
    "filter_attachment_rows",
    "literal_search_args",
    "message_timestamp",
    "parse_mail_search",
    "search_args",
]
