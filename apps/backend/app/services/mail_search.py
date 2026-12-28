"""Compatibility imports for existing webmail callers."""

from ithute_imail.search import (
    MailSearchPlan,
    filter_attachment_rows,
    literal_search_args,
    message_timestamp,
    parse_mail_search,
    search_args,
)

__all__ = [
    "MailSearchPlan",
    "filter_attachment_rows",
    "literal_search_args",
    "message_timestamp",
    "parse_mail_search",
    "search_args",
]
