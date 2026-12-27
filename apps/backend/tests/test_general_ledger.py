from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import require_platform_owner
from app.api.v1.general_ledger import router
from app.db.session import Base, get_db
from app.models import AuditLog, FinanceAccountingPeriod
from app.models.general_ledger import Account, Journal, Posting

PATH = "/finance/general-ledger"
ENTRY = {
    "description": "Service",
    "reference": "order:01",
    "posted_on": "2025-01-30",
    "currency": "EUR",
    "lines": [
        {"account": "RECV", "debit_minor": 101},
        {"account": "SERVICE", "credit_minor": 101},
    ],
}
REV = {
    "reference": "reverse:01",
    "posted_on": "2025-02-03",
    "description": "Duplicate sale",
}


def account(code, kind="asset", currency="EUR"):
    return {"code": code, "name": code, "kind": kind, "currency": currency}


@pytest.fixture
def books():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(
        engine,
        tables=[
            m.__table__
            for m in (Account, Journal, Posting, FinanceAccountingPeriod, AuditLog)
        ],
    )
    api = FastAPI()
    api.include_router(router)
    actor = SimpleNamespace(id=uuid4())
    with Session(engine, autoflush=False) as session:
        api.dependency_overrides[get_db] = lambda: session
        api.dependency_overrides[require_platform_owner] = lambda: actor
        with TestClient(api) as client:
            result = client.post(
                PATH + "/accounts",
                json={
                    "accounts": [
                        account("RECV"),
                        account("SERVICE", "income"),
                        account("USD-BANK", currency="USD"),
                    ]
                },
            )
            assert result.status_code == 200, result.text
            yield client, session
    engine.dispose()


def test_post_retry_reversal_and_running_balances(books):
    client, db = books
    url = PATH + "/journals"
    key = client.post(url, json=ENTRY).json()["id"]
    assert client.post(url, json=ENTRY).json()["id"] == key
    assert client.post(url, json={**ENTRY, "description": "Changed"}).status_code == 409
    assert len(client.get(url).json()) == 1
    assert client.get(url + "/" + key).json()["lines"][0]["debit_minor"] == 101
    reverse = url + "/" + key + "/reverse"
    assert (
        client.post(reverse, json={**REV, "posted_on": "2025-01-29"}).status_code == 409
    )
    assert (
        client.put(
            PATH + "/accounts/RECV", json={"name": "Clients", "active": False}
        ).status_code
        == 200
    )
    assert client.post(url, json={**ENTRY, "reference": "next"}).status_code == 422
    rid = client.post(reverse, json=REV).json()["id"]
    assert client.post(reverse, json=REV).json()["id"] == rid
    assert client.post(reverse, json={**REV, "reference": "again"}).status_code == 409
    assert (
        client.post(
            url + "/" + rid + "/reverse", json={**REV, "reference": "again"}
        ).status_code
        == 409
    )
    assert (
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.resource_type == "gl_journal")
        )
        == 2
    )
    ledger = PATH + "/accounts/RECV/ledger?end=2025-02-28&start="
    result = client.get(ledger + "2025-02-01").json()
    assert (result["opening_minor"], result["closing_minor"]) == (101, 0)
    assert (
        client.get(ledger + "2025-01-01&offset=1").json()["items"][0]["balance_minor"]
        == 0
    )
    assert client.get(ledger + "2025-02-01&offset=2").json()["opening_minor"] == 101
    assert client.get(ledger + "2025-03-01").status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"credit_minor": 102},
        {"credit_minor": 0},
        {"credit_minor": -1},
        {"credit_minor": True},
        {"credit_minor": 101.0},
        {"debit_minor": 101},
        {"account": "RECV"},
        {"account": "USD-BANK"},
        {"account": "UNKNOWN"},
        {"credit_minor": 2**63},
    ],
)
def test_invalid_post_is_atomic(books, change):
    client, db = books
    a, b = ENTRY["lines"]
    assert (
        client.post(
            PATH + "/journals", json={**ENTRY, "lines": [a, {**b, **change}]}
        ).status_code
        == 422
    )
    assert not db.scalar(select(Journal))
    assert not db.scalar(select(Posting))


def test_locked_period_and_duplicate_chart(books):
    client, db = books
    assert (
        client.post(
            PATH + "/accounts", json={"accounts": [account("NEW"), account("RECV")]}
        ).status_code
        == 409
    )
    assert db.get(Account, "NEW") is None
    db.add(FinanceAccountingPeriod(year=2025, month=1, status="locked"))
    db.commit()
    assert client.post(PATH + "/journals", json=ENTRY).status_code == 409
    assert not db.scalar(select(Journal))


def test_compound_post_and_locked_reversal(books):
    client, db = books
    url = PATH + "/journals"
    lines = [
        {"account": "RECV", "debit_minor": 51},
        {"account": "RECV", "debit_minor": 50},
        {"account": "SERVICE", "credit_minor": 101},
    ]
    key = client.post(url, json={**ENTRY, "lines": lines}).json()["id"]
    ledger = PATH + "/accounts/RECV/ledger?start=2025-01-01&end=2025-01-31"
    assert [r["balance_minor"] for r in client.get(ledger).json()["items"]] == [51, 101]
    db.add(FinanceAccountingPeriod(year=2025, month=2, status="locked"))
    db.commit()
    assert client.post(url + "/" + key + "/reverse", json=REV).status_code == 409
    assert len(client.get(url).json()) == 1
