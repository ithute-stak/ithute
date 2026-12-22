from base64 import b64decode
from datetime import date
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1 import webmail
from app.services import imail_archive as store, imail_accounting as acct


def test_income_and_cash_are_distinct():
    invoice = dict(currency="LSL", party="Client", reference="I1", issued="2026-12-01",
                   total="100.00", due="2026-12-15", payments=[
        dict(kind=k, receipt=k, recorded="2026-12-02T14:00:00+00:00", amount=v)
        for k, v in [("payment", "50"), ("credit", "20"), ("reversal", "-10")]])
    t = acct.summarize([invoice], [], date(2026, 12, 1), date(2026, 12, 22))["totals"]["LSL"]
    assert t["Profit or loss"] == "80.00"
    assert t["Net cash flow"] == "40.00"
    assert t["Receivables"] == "40.00"


def test_purchase_cycle(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in [store.archive, store.ledger, store.reviews, store.activity, acct.entries]:
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    base = "/webmail/business-documents"
    url = base + "/accounts"
    first, second = uuid4(), uuid4()
    current = [first]
    with Session(engine) as db:
        db.execute(text("CREATE TABLE mailboxes (id CHAR(32), address TEXT)"))
        db.execute(text("INSERT INTO mailboxes VALUES (:id, 'a@example.org')"), {"id": first.hex})
        db.commit()
        app.dependency_overrides[webmail.get_db] = lambda: db
        assert client.post(url, json={"month": "2026-12-01"}).status_code == 401
        monkeypatch.setattr(webmail, "_scoped_credentials", lambda req, token: ("a@example.org", ""))
        monkeypatch.setattr(store, "owner", lambda db, address: current[0])
        monkeypatch.setattr(store, "local_today", lambda: date(2026, 12, 22))
        supplier = client.post(base + "/archive", json={"data": {"category": "supplier", "name": "Private vendor"}}).json()["id"]

        def post(kind, ref, amount="100", expected=201, day="2026-12-01", currency="LSL", **kw):
            result = client.post(url + "/entries", json=dict(kind=kind, reference=ref, amount=amount,
                description="Private order", day=day, currency=currency, **kw))
            assert result.status_code == expected, result.text
            return result.json().get("id")

        def report(month="2026-12-01", output="screen"):
            result = client.post(url, json=dict(month=month, output=output))
            assert result.status_code == 200, result.text
            return result.json()

        order = post("order", "PO-1", supplier=supplier, day="2026-11-30")
        pdf = url + "/orders/" + order
        assert b64decode(client.get(pdf).json()["content"]).startswith(b"%PDF")
        post("order", "po-1", supplier=supplier, expected=409)
        post("expense", "E1", "0", expected=422)
        post("expense", "E1", day="2026-12-23", expected=422)
        current[0] = second
        assert report()["items"] == []
        assert client.get(pdf).status_code == 404
        post("bill", "B1", parent=order, expected=404)
        post("order", "PO-1", supplier=supplier, expected=404)
        current[0] = first
        bill = post("bill", "B1", parent=order, due="2026-12-02")
        assert client.get(pdf).status_code == 409
        post("bill", "B2", parent=order, expected=409)
        post("cancel", "C1", parent=order, expected=409)
        post("payment", "P1", "25", parent=bill, currency="USD", expected=422)
        paid = post("payment", "P1", "25", parent=bill)
        post("payment", "P2", "76", parent=bill, expected=409)
        post("reverse", "R1", parent=bill, expected=409)
        income = post("income", "I1", "150")
        post("expense", "E1", "15")
        post("expense", "E2", "20", currency="USD")
        prior = report("2026-11-01")["totals"]["LSL"]
        assert prior["Open orders"] == "100.00" and prior["Operating costs"] == "0.00"
        summary = report()
        assert summary["suppliers"][0]["payable"] == "75.00"
        assert summary["totals"]["USD"]["Profit or loss"] == "-20.00"
        t = summary["totals"]["LSL"]
        assert t["Profit or loss"] == "35.00" and t["Net cash flow"] == "110.00"
        assert t["Open orders"] == "0.00" and t["Payables"] == "75.00"
        from io import BytesIO
        from openpyxl import load_workbook
        book = load_workbook(BytesIO(b64decode(report(output="xlsx")["content"])))
        details = list(book["Entries and open items"].values)
        assert any(row[2] == "B1" and "Against PO-1" in row[3] and "Remaining 75.00" in row[3] for row in details)
        book.close()
        assert b64decode(report(output="pdf")["content"]).startswith(b"%PDF")
        post("reverse", "R1", "25", parent=paid)
        post("reverse", "R2", parent=bill)
        post("reverse", "R3", "150", parent=income)
        post("reverse", "R4", "150", parent=income, expected=409)
        post("payment", "P3", parent=bill, expected=409)
        order2 = post("order", "PO-2", supplier=supplier)
        post("cancel", "C2", parent=order2)
        assert report()["suppliers"] == []
        t = report()["totals"]["LSL"]
        assert t["Profit or loss"] == t["Net cash flow"] == "-15.00"
        assert all("Private" not in data for data in db.scalars(select(acct.entries.c.payload)))
