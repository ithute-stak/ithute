"""Compose iMail with an optional Office provider. No platform imports."""

import os

from cryptography.fernet import Fernet
from ithute_imail.identity import create_app as mail_app
from sqlalchemy.engine import make_url


def create_app():
    if not os.getenv("OFFICE_DATABASE_URL") and not os.getenv("OFFICE_STORAGE_KEY"):
        return mail_app()

    from ithute_office.cloud.database import OfficeDatabase

    url = os.environ["OFFICE_DATABASE_URL"]
    key = os.environ["OFFICE_STORAGE_KEY"]
    for name in ("IMAIL_DATABASE_URL", "DATABASE_URL"):
        if (
            os.getenv(name)
            and make_url(url).database == make_url(os.environ[name]).database
        ):
            raise ValueError("Office needs its own database")
    if key in {
        os.getenv(k)
        for k in ("IMAIL_CREDENTIAL_KEY", "IMAIL_SESSION_KEY", "IMAIL_BUSINESS_KEY")
    }:
        raise ValueError("Office needs its own encryption key")
    box = Fernet(key)
    target = make_url(url)
    # Bound a default optional-provider connection attempt without changing
    # explicitly configured timeouts or the standalone Office factory.
    if "connect_timeout" not in target.query:
        target = target.update_query_dict({"connect_timeout": "5"})
    office = OfficeDatabase(
        target,
        lambda value: box.encrypt(value.encode()).decode(),
        lambda value: box.decrypt(value.encode()).decode(),
    )
    return mail_app(office=office)
