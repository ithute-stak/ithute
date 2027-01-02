"""Reviewed, credential-free inventory for the optional signed logout extension."""

from dataclasses import dataclass
import re

from sqlalchemy import select, text

from ithute_shared.login.logout_events import receipts


@dataclass(frozen=True, repr=False)
class LogoutReceiptsV1:
    product: str
    issuer: str
    cutoff: int
    # Issuer/event digest, canonical claims digest, retention deadline.
    rows: tuple[tuple[str, str, int], ...]

    def validate(self, history):
        if (
            self.product != history.product
            or self.issuer != history.issuer
            or type(self.cutoff) is not int
            or self.cutoff != history.cutoff
            or type(self.rows) is not tuple
        ):
            raise ValueError("Mismatched logout inventory")
        seen = set()
        for row in self.rows:
            if type(row) is not tuple or len(row) != 3:
                raise ValueError("Malformed logout receipt")
            key, content, expires = row
            if (
                any(
                    type(v) is not str or not re.fullmatch("[0-9a-f]{64}", v)
                    for v in (key, content)
                )
                or key in seen
                or type(expires) is not int
                or not 300 < expires <= self.cutoff + 300
            ):
                raise ValueError("Invalid or duplicate logout receipt")
            seen.add(key)


def missing_receipts(db, reviewed, *, target=False):
    """Check the complete retained inventory, including any cleanup backlog."""
    present = db.scalar(
        text("SELECT to_regclass('product_login.logout_receipts') IS NOT NULL")
    )
    if reviewed is None:
        if present:
            raise ValueError("Separate signed logout review required")
        return ()
    if not present:
        raise ValueError("Missing logout extension")
    if target:
        db.execute(
            text(
                "LOCK TABLE ONLY product_login.logout_receipts IN SHARE ROW EXCLUSIVE MODE NOWAIT"
            )
        )
    else:
        db.execute(
            text(
                "LOCK TABLE ONLY product_login.logout_receipts IN ACCESS SHARE MODE NOWAIT"
            )
        )
    # An unexpected trigger or inherited/filtered table could hide or redirect inserts.
    if not db.scalar(text("""
        SELECT c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity
          AND NOT c.relhasrules AND NOT c.relhastriggers
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits
            WHERE inhparent=c.oid OR inhrelid=c.oid)
          AND EXISTS (
            SELECT FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=i.indkey[0]
            WHERE i.indrelid=c.oid AND i.indisprimary AND i.indisvalid AND i.indisready
              AND i.indimmediate AND i.indnkeyatts=1 AND a.attname='digest')
          AND (SELECT count(*) FROM pg_catalog.pg_attribute a
              WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped) = 3
          AND (SELECT count(*) FROM pg_catalog.pg_attribute a
              WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
                AND a.attnotnull AND a.attgenerated='' AND a.attidentity=''
                AND ((a.attname IN ('digest','content') AND a.atttypid='varchar'::regtype AND a.atttypmod=-1)
                  OR (a.attname='expires' AND a.atttypid='integer'::regtype))) = 3
        FROM pg_catalog.pg_class c WHERE c.oid='product_login.logout_receipts'::regclass
    """)):
        raise ValueError("Unexpected logout receipt schema")
    pending = {row[0]: row for row in reviewed.rows}
    with db.execute(select(receipts).execution_options(yield_per=128)) as rows:
        for row in rows:
            if pending.pop(row.digest, None) != tuple(row):
                raise ValueError("Unexpected or conflicting logout receipt")
    if pending and not target:
        raise ValueError("Missing reviewed logout receipt")
    return tuple(pending.values())
