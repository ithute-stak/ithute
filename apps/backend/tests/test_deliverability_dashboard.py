import asyncio
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.v1.deliverability_dashboard import router
from app.db.session import get_db
from app.models.domains import DomainStatus
from app.services import deliverability_dashboard as health
from app.services import postmaster_stats as google


@pytest.mark.parametrize("kind,records,key,result", [
    ("dkim", ["v=DKIM1; p=abc"], "abc", "Matched"),
    ("dkim", ["v=DKIM1; p=abc"], "xyz", "Mismatch"),
    ("dkim", ["v=DKIM1; p="], "abc", "Review"),
    ("dkim", ["p=abc"], None, "Unmanaged"),
    ("spf", ["v=spf1 mx -all", "V=SPF1 -all"], None, "Multiple"),
    ("spf", ["v=spf10 mx -all"], None, "Missing"),
    ("spf", None, None, "Unknown"),
    ("spf", ["v=spf1 include:example.org ~all"], None, "Published"),
    ("dmarc", ["v=DMARC1; p=quarantine"], None, "quarantine"),
    ("dmarc", ["v=DMARC1; p=none"], None, "none"),
    ("dmarc", ["v=DMARC1; p=foo"], None, "Review"),
])
def test_publication(kind, records, key, result):
    assert health.publication(kind, records, key) == result


@pytest.mark.parametrize("responses,expected", [
    ([[], [], []], "Inconclusive"),
    ([["127.0.0.2"], [], None], "Inconclusive"),
    ([["127.0.0.2"], [], ["127.0.0.2"]], "Listed"),
    ([["127.0.0.2"], [], []], "Not listed"),
])
def test_blocklist_controls(monkeypatch, responses, expected):
    monkeypatch.setattr(health, "lookup", AsyncMock(side_effect=responses))
    assert asyncio.run(health.reputation("8.8.8.8")) == expected


def test_daily_postmaster_stats():
    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/v2/domains/alpha.example/domainStats:query"
        assert body["timeQuery"]["dateRanges"]["dateRanges"][0]["end"]["day"] == 20
        day = dict(year=2026, month=12, day=18)
        if body.get("pageToken"):
            return httpx.Response(200, json={"domainStats": [
                dict(metric="spam", date=day, value={"doubleValue": 0}),
                dict(metric="errors", date=day, value={"intValue": "12"}),
            ]})
        return httpx.Response(200, json={"nextPageToken": "second", "domainStats": [
            dict(metric="spam", date={**day, "day": 15}, value={"doubleValue": 0.01}),
        ]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await google.traffic(client, "test", "alpha.example", date(2026, 12, 21))

    assert asyncio.run(run()) == {"status": "Reported", "spam": {"day": "2026-12-18", "value": 0},
                                   "errors": {"day": "2026-12-18", "value": 12}}
    assert google.latest([]) == {"status": "No data"}


def test_only_owner_can_read_public_inventory(monkeypatch):
    app = FastAPI()
    app.include_router(router)
    db = MagicMock()
    db.execute.return_value = [(1, "alpha.example", DomainStatus.verified, "active", "publicmaterial"),
                               (1, "alpha.example", DomainStatus.verified, "old", "oldkey"),
                               (2, "beta.example", DomainStatus.verified, None, None)]
    app.dependency_overrides[get_db] = lambda: db
    user = SimpleNamespace(is_platform_owner=False)
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(health.settings, "postmaster_refresh_token", "")
    monkeypatch.setattr(health, "reputation", AsyncMock(return_value="Unavailable"))
    monkeypatch.setattr(health, "lookup", AsyncMock(return_value=[]))
    with TestClient(app) as client:
        assert client.get("/imail/deliverability").status_code == 403
        db.execute.assert_not_called()
        user.is_platform_owner = True
        response = client.get("/imail/deliverability")
        assert response.status_code == 200
        assert "no-store" in response.headers["cache-control"]
        data = response.json()
        assert data["postmaster"] == "Disconnected"
        assert [d["selector"] for d in data["domains"]] == ["active", "mail"]
        assert "publicmaterial" not in response.text
        sql = str(db.execute.call_args.args[0]).lower()
        assert "mail_enabled is true" in sql and "domains.status !=" in sql
        assert "private_key" not in sql and "mailbox" not in sql
        db.execute.assert_called_once()
