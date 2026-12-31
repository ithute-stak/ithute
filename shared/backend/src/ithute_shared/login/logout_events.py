"""Optional signed, tenant-bound subject logout. No listener or startup hooks."""

from json import dumps
from time import time

from sqlalchemy import Column, Integer, MetaData, String, Table, select
from sqlalchemy.dialects.postgresql import insert

from .storage import deployment, expire_batch

receipts = Table(
    "logout_receipts",
    MetaData(schema="product_login"),
    Column("digest", String, primary_key=True),
    Column("content", String, nullable=False),
    Column("expires", Integer, nullable=False, index=True),
)
_EVENT = "http://schemas.openid.net/event/backchannel-logout"
_WINDOW = 300


def _claims(provider, token, tenant, product):
    if type(token) is not str or not token.isascii() or not 1 <= len(token) <= 8192:
        raise ValueError("Invalid logout event")
    decoded = provider.verify_logout_signature(token)
    data = decoded["payload"]
    if (
        decoded["header"] != {"typ": "logout+jwt", "alg": "RS256"}
        or set(data)
        != {"iss", "aud", "sub", "jti", "iat", "exp", "tenant", "product", "events"}
        or data["iss"] != provider.issuer
        or data["aud"] != provider.client_id
        or data["events"] != {_EVENT: {}}
        or data["product"] != product
        or data["tenant"] != tenant
        or type(data["iat"]) is not int
        or type(data["exp"]) is not int
        or not data["iat"] <= time() < data["exp"] <= data["iat"] + _WINDOW
    ):
        raise ValueError("Invalid logout event")
    for value in (tenant, data["sub"], data["jti"]):
        if (
            type(value) is not str
            or not 1 <= len(value) <= 256
            or value.strip() != value
            or not value.isprintable()
        ):
            raise ValueError("Invalid logout event")
    return data


def consume(login, tenant, token):
    """Accept one signed event for a trusted product and expected tenant.

    True means first receipt, including when there were no matching sessions.
    False means replay. Invalid events and database errors must not be acknowledged.
    """
    from . import fingerprint
    from .oidc import Identity

    provider = login.identity
    if not isinstance(provider, Identity) or login.engine.dialect.name != "postgresql":
        raise ValueError("Configured Identity and PostgreSQL required")
    data = _claims(provider, token, tenant, login.product)
    digest = fingerprint(provider.issuer + "\n" + data["jti"])
    content = fingerprint(dumps(data, sort_keys=True, separators=(",", ":")))
    with login.engine.begin() as db:
        if (
            db.get_execution_options().get("isolation_level") == "AUTOCOMMIT"
            or db.connection.driver_connection.autocommit
            or db.execute(select(deployment.c.product)).scalar_one() != login.product
        ):
            raise ValueError("Product transaction required")
        expire_batch(db, receipts.c.digest, int(time()))
        claimed = db.scalar(
            insert(receipts)
            .values(digest=digest, content=content, expires=data["iat"] + _WINDOW)
            .on_conflict_do_nothing(index_elements=[receipts.c.digest])
            .returning(receipts.c.digest)
        )
        if claimed is not None:
            login._apply_federation_end(db, tenant, provider.issuer, data["sub"], None)
        else:
            original = db.scalar(
                select(receipts.c.content).where(receipts.c.digest == digest)
            )
            if original != content:
                raise ValueError("Conflicting logout receipt")
        # Lock waits can outlast the token. Abort the whole transaction in that case.
        if not data["iat"] <= time() < data["exp"]:
            raise ValueError("Expired logout event")
        return claimed is not None
