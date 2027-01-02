from passlib.hash import sha512_crypt
from app.services.mail_operations_product import (
    LOCAL_PART_RE,
    normalize_local_part,
    mailbox_address,
    normalize_destination,
    validate_mailbox_password,
    mailbox_home,
    utcnow,
)


def hash_mailbox_password(password: str) -> str:
    validate_mailbox_password(password)
    return "{SHA512-CRYPT}" + sha512_crypt.using(rounds=120000).hash(password)
