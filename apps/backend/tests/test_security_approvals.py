import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.security_governance import SecurityApprovalRequest
from app.services.security_approvals import (
    SecurityApprovalError,
    consume_security_approval,
    now,
)


class FakeDb:
    def __init__(self, row):
        self.row = row

    def flush(self):
        assert self.row.status == "consumed"

    def get(self, model, key, *, with_for_update, populate_existing):
        assert with_for_update and populate_existing
        if model is SecurityApprovalRequest and self.row.id == key:
            return self.row
        return None


def approval(**overrides):
    values = {
        "id": uuid4(),
        "action": "mail_node.failover",
        "resource_type": "mail_node",
        "resource_id": str(uuid4()),
        "payload_json": json.dumps(
            {"target_node_id": "target", "snapshot_id": "snapshot"}
        ),
        "status": "approved",
        "approved_at": now(),
        "expires_at": now() + timedelta(minutes=30),
        "consumed_at": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_security_approval_is_single_use_and_payload_bound():
    row = approval()
    db = FakeDb(row)
    consume_security_approval(
        db,
        approval_id=row.id,
        action=row.action,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        payload_match={"target_node_id": "target", "snapshot_id": "snapshot"},
    )
    assert row.status == "consumed"
    assert row.consumed_at is not None

    with pytest.raises(SecurityApprovalError, match="not approved|already consumed"):
        consume_security_approval(
            db,
            approval_id=row.id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
        )


def test_security_approval_rejects_payload_mismatch():
    row = approval()
    with pytest.raises(SecurityApprovalError, match="payload"):
        consume_security_approval(
            FakeDb(row),
            approval_id=row.id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            payload_match={"target_node_id": "wrong"},
        )


def test_parallel_consumption_and_rollback(db, platform_owner):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.db.session import SessionLocal

    if db.get_bind().dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")

    record = SecurityApprovalRequest(
        **vars(approval()), requested_by_user_id=platform_owner.id
    )
    db.add(record)
    db.commit()
    params = dict(
        approval_id=record.id,
        action=record.action,
        resource_type=record.resource_type,
        resource_id=record.resource_id,
    )
    start = Barrier(2)

    def attempt():
        with SessionLocal() as session:
            # Both workers cache an approved row before either can use it.
            cached = session.get(SecurityApprovalRequest, params["approval_id"])
            assert cached.status == "approved"
            start.wait(timeout=15)
            try:
                consume_security_approval(session, **params)
            except SecurityApprovalError:
                return False
            session.commit()
            return True

    try:
        with SessionLocal() as session:
            consume_security_approval(session, **params)
            with pytest.raises(SecurityApprovalError):
                consume_security_approval(session, **params)
            session.rollback()
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sum(pool.map(lambda _: attempt(), range(2))) == 1
        db.refresh(record)
        assert record.status == "consumed"
    finally:
        db.delete(record)
        db.commit()
