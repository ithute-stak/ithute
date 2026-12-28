"""Reuse the existing document and Accounting services against product metadata."""

from ..business import accounting, archive
from . import models as m


class BusinessStore(archive.Archive):
    local_today = staticmethod(archive.local_today)


def bind(*, encrypt_secret, decrypt_secret, hash_token, render, totals, reports):
    store = BusinessStore(
        archive=m.documents,
        series=m.series,
        ledger=m.receivables,
        activity=m.activity,
        reviews=m.reviews,
        Mailbox=m.Mailbox,
        MailboxStatus=m.MailboxStatus,
        encrypt_secret=encrypt_secret,
        decrypt_secret=decrypt_secret,
        hash_token=hash_token,
        render=render,
        totals=totals,
        today=archive.local_today,
    )
    return store, accounting.MailboxAccounting(
        entries=m.entries,
        decrypt_secret=decrypt_secret,
        encrypt_secret=encrypt_secret,
        hash_token=hash_token,
        reports=reports,
        store=store,
    )
