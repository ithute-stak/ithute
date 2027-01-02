"""Manual Accounting journals in generated disposable restored books.

No external URL, credentials, payments, provider, historical source data or
deployment are accepted. The only financial writes are synthetic local ledger
rows under the existing restricted runtime and explicit independent decisions.
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from secrets import token_hex, token_urlsafe
from tempfile import TemporaryDirectory
from threading import Barrier
from time import time
from unittest.mock import patch
from uuid import uuid4

from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr

from ithute_accounting import create_app
from ithute_accounting.access.membership import Grant, Scope
from ithute_accounting.api.manual_journals import PREPARE, READ, REVIEW, ManualEntry
from ithute_accounting.companies.model import Company
from ithute_accounting.configuration.settings import load
from ithute_accounting.ledger.engine import Ledger
from ithute_accounting.persistence.database import connect
from ithute_accounting.persistence.migrate import bootstrap, migrate, provision
from ithute_accounting.persistence.models import Account, Dates
from ithute_accounting.persistence.repository import transaction
from ithute_shared.licensing import ProductLicenses, Subscription
from ithute_shared.login import ProductLogin, initialize

from .accounting_journal_delta import verify_journal_delta
from .browser_controls import activate, enter_field, reply, require_visible_review, run_local, track_compiled_fonts, verify_compiled_fonts
from .fixture_login import configured_fixture_login, fixture_login
from .measure_tenant_sessions import _loopback
from .rehearse import disposable, snapshot
from .reviewed_workload import additions, unchanged_except

ROOT = "/api/v1/accounting"
AUTH = ROOT + "/auth"
BUILD = Path(__file__).resolve().parents[2] / "products/accounting/frontend/build/web"
FIRST = Dates(starts=date(2027, 1, 1), ends=date(2027, 1, 31))
SECOND = Dates(starts=date(2027, 2, 1), ends=date(2027, 2, 28))
ROLES = {"owner": "owner", "clerk": "clerk", "reviewer": "approver",
         "peer": "approver", "viewer": "viewer", "limited": "clerk", "foreign": "approver"}
AMOUNT = "9007199254740993"


def private_url(engine, role, password):
    return SecretStr(engine.url.set(username=role, password=password).render_as_string(hide_password=False))


def fixture(source, restore, auth, pg, directory, *, history=1):
    if type(history) is not int or not 1 <= history <= 128:
        raise ValueError("Expected a bounded disposable journal history")
    owner_password, api_password = token_hex(32), token_hex(32)
    with source.begin() as db:
        raw = db.connection.driver_connection
        for name, password in (("books_owner", owner_password), ("books_api", api_password)):
            raw.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD {}")
                        .format(sql.Identifier(name), sql.Literal(password)))
        for engine in (source, restore):
            raw.execute(sql.SQL("ALTER DATABASE {} OWNER TO books_owner")
                        .format(sql.Identifier(engine.url.database)))
        raw.execute("REVOKE ALL ON DATABASE journal_auth FROM PUBLIC")
    source_owner, source_api = (private_url(source, role, value) for role, value in
                                (("books_owner", owner_password), ("books_api", api_password)))
    restore_api = private_url(restore, "books_api", api_password)
    companies = tuple(Company(id=uuid4(), slug=f"fixture-{n}", name=f"Fixture books {n}",
                              currency="LSL", timezone="Africa/Maseru") for n in range(2))
    first, foreign = companies
    tokens = {name: token_urlsafe(32) for name in ROLES}
    from hashlib import sha256
    scopes = {
        name: Scope(subject=name, company=foreign if name == "foreign" else first,
                    grant=Grant(company_id=(foreign if name == "foreign" else first).id, role=role))
        for name, role in ROLES.items()
    }
    # A separate foreign owner and preparer seed prior records only in the fixture.
    foreign_roles = (("foreign-owner", "owner"), ("foreign-clerk", "clerk"))
    if history > 1:
        foreign_roles += (("foreign-viewer", "viewer"),)
    for name, role in foreign_roles:
        scopes[name] = Scope(subject=name, company=foreign, grant=Grant(company_id=foreign.id, role=role))
        tokens[name] = token_urlsafe(32)
    access = {"members": [
        {"subject": name, "token_sha256": sha256(tokens[name].encode()).hexdigest(),
         "grants": [scope.grant.model_dump()]} for name, scope in scopes.items()
    ]}
    # Exercise the actual standalone configuration parser, with disposable
    # explicit reviewed catalog and directory files. Store only synthetic
    # token digests (not credentials) and never write these to the checkout.
    catalog_path = Path(directory) / "books.toml"
    access_path = Path(directory) / "access.toml"
    quote = lambda value: json.dumps(str(value), ensure_ascii=True)
    catalog_path.write_text("\n".join(
        "[[companies]]\n" + "\n".join(
            f"{field} = {quote(getattr(company, field))}"
            for field in ("id", "slug", "name", "currency", "timezone"))
        for company in companies) + "\n")
    access_path.write_text("\n".join(
        "[[members]]\nsubject = " + quote(member["subject"])
        + "\ntoken_sha256 = " + quote(member["token_sha256"])
        + "\ngrants = [" + ", ".join(
            "{ company_id = " + quote(grant["company_id"])
            + ", role = " + quote(grant["role"]) + " }"
            for grant in member["grants"]) + "]"
        for member in access["members"]) + "\n")
    for file in (catalog_path, access_path):
        file.chmod(0o600)
    values = {
        "ACCOUNTING_COMPANIES_FILE": str(catalog_path),
        "ACCOUNTING_ACCESS_FILE": str(access_path),
        "ACCOUNTING_DATABASE_URL": source_owner.get_secret_value(),
        "AUTH_DATABASE_URL": auth.url.render_as_string(hide_password=False),
    }
    settings = load(values)
    assert settings.catalog.companies == companies
    assert len(settings.access.members) == len(access["members"])
    # Same database under a different role is not an independent product.
    try:
        load({**values, "IMAIL_DATABASE_URL": source_api.get_secret_value()})
    except ValueError as exc:
        assert str(exc) == "Expected a dedicated Accounting PostgreSQL URL"
    else:
        raise AssertionError("Accounting accepted a shared database")
    migrate(settings, "books_api")
    bootstrap(settings)
    provision(settings)
    charts = {}
    for company, owner, clerk, reviewer in (
        (first, "owner", "clerk", "reviewer"),
        (foreign, "foreign-owner", "foreign-clerk", "foreign"),
    ):
        with transaction(source_api, scopes[owner]) as books:
            year = books.add_year(Dates(starts=FIRST.starts, ends=SECOND.ends))
            prior_period = books.add_period(year.id, FIRST)
            books.add_period(year.id, SECOND)
            cash = books.add_account(Account(code="100", name="Cash", kind="asset")).id
            income = books.add_account(Account(code="400", name="Income", kind="income")).id
        charts[str(company.id)] = (str(cash), str(income))
        for index in range(history):
            old = ManualEntry(reference="prior" if index == 0 else f"prior-{index}",
                              description="Retained synthetic journal",
                              posted_on=date(2027, 1, 1 + index % 31).isoformat(),
                              debit_account=cash, credit_account=income,
                              amount_minor=str((100 if company == first else 200) + index))
            with transaction(source_api, scopes[clerk]) as books:
                journal_id = books.ledger.submit(old.journal("LSL"))
            with transaction(source_api, scopes[reviewer]) as books:
                books.ledger.approve(journal_id)
        with transaction(source_api, scopes[owner]) as books:
            assert books.close_period(prior_period.id).closed
    before = snapshot(source)
    archive = str(Path(directory) / "synthetic-books.dump")
    pg("pg_dump", "-Fc", "-f", archive, source.url.database)
    pg("pg_restore", "--exit-on-error", "--single-transaction", "-d", restore.url.database, archive)
    with restore.begin() as db:
        db.exec_driver_sql("REVOKE ALL ON DATABASE journal_restore FROM PUBLIC")
        db.exec_driver_sql("GRANT CONNECT ON DATABASE journal_restore TO books_api")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE journal_source FROM books_api")
        db.exec_driver_sql("REVOKE CONNECT ON DATABASE journal_other_auth FROM PUBLIC")
    assert snapshot(restore) == before
    with connect(restore_api) as conn:
        assert conn.execute("SELECT current_user AS role").fetchone()["role"] == "books_api"
        assert not conn.execute("SELECT has_schema_privilege(current_user,'accounting','CREATE') AS allowed").fetchone()["allowed"]
        for table in ("journals", "journal_lines", "audit"):
            for permission in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert not conn.execute(
                    "SELECT has_table_privilege(current_user,%s,%s) AS allowed",
                    ("accounting." + table, permission)).fetchone()["allowed"]
        for name in ("journal_source", "journal_auth"):
            assert not conn.execute("SELECT has_database_privilege(current_user,%s,'CONNECT') AS allowed",
                                    (name,)).fetchone()["allowed"]
    # The disposable source is read only through the administrative comparator.
    restarted = load({**values, "ACCOUNTING_DATABASE_URL": restore_api.get_secret_value()})
    assert restarted.catalog == settings.catalog and restarted.access == settings.access
    assert restarted.database_url == restore_api
    return restarted, str(first.id), str(foreign.id), charts, tokens, before


def payload(ref, chart, amount=AMOUNT):
    return dict(reference=ref, description="Reviewed synthetic journal", posted_on=SECOND.ends.isoformat(),
                debit_account=chart[0], credit_account=chart[1], amount_minor=amount)


def headers(token):
    return {"Authorization": "Bearer " + token}


def check_delta(before, after, expected):
    changed = {("accounting", name) for name in ("journals", "journal_lines", "audit")}
    unchanged_except(before, after, changed)
    total = len(expected)
    rows = additions(before, after, ("accounting", "journals"), total)
    lines = additions(before, after, ("accounting", "journal_lines"), 2 * total)
    audits = additions(before, after, ("accounting", "audit"), 4 * total)
    assert verify_journal_delta(rows, lines, audits, expected) == total


def expectation(receipt, entry, tenant, clerk, reviewer, decision, reason=None):
    assert receipt["reference"] == entry["reference"]
    assert receipt["status"] == decision and receipt["submitted_by"] == clerk
    assert receipt["decided_by"] == reviewer and receipt["rejection"] == reason
    assert receipt["company_id"] == tenant and receipt["currency"] == "LSL"
    assert all(receipt[k] == v for k, v in entry.items())
    return ((tenant, receipt["id"]), dict(
        header=dict(reference=entry["reference"], description=entry["description"], posted_on=entry["posted_on"],
                    currency="LSL", kind="manual", status=decision, submitted_by=clerk,
                    decided_by=reviewer, rejection=reason),
        lines=[dict(account_id=entry["debit_account"], debit_minor=int(entry["amount_minor"]), credit_minor=0),
               dict(account_id=entry["credit_account"], debit_minor=0, credit_minor=int(entry["amount_minor"]))],
    ))


def run(secured, browser, *, client_factory=TestClient):
    with disposable() as (fresh, pg), ExitStack() as stack:
        source, restore, auth, other_auth = [fresh(name) for name in
            ("journal_source", "journal_restore", "journal_auth", "journal_other_auth")]
        for engine in (source, restore, auth, other_auth):
            stack.callback(engine.dispose)
        work = stack.enter_context(TemporaryDirectory(prefix="accounting-manual-"))
        settings, tenant, foreign, charts, directory_tokens, before = fixture(source, restore, auth, pg, work)
        path = f"{ROOT}/companies/{tenant}/manual-journals"
        foreign_path = path.replace(tenant, foreign)
        passwords = {name: token_urlsafe(24) for name in ROLES}
        initialize(auth, "accounting")
        security = seed = None
        if secured:
            import pyotp
            from ithute_shared.security import ProductSecurity, initialize as init_security
            seed = pyotp.random_base32()
            init_security(auth, "accounting")
            security = ProductSecurity("accounting", auth, secret=lambda *_: seed)
        login = configured_fixture_login("accounting", auth, security=security)
        for name, password in passwords.items():
            org = foreign if name == "foreign" else tenant
            permissions = [READ, PREPARE, REVIEW] if name not in ("limited", "clerk") else (
                [PREPARE] if name == "limited" else [READ, PREPARE])
            login.provision(org, name, name, permissions, password=password)
            if security:
                security.enroll(org, name, "fixture")
        initialize(other_auth, "developer")
        other_login = ProductLogin("developer", other_auth)
        other_password = token_urlsafe(24)
        other_login.provision(tenant, "clerk", "clerk", [READ, PREPARE], password=other_password)
        cross_product = other_login.local(tenant, "clerk", other_password)["token"]

        committed = []
        def app(*, enabled=True, licensed=True, mapped=True, lose=False):
            instance = create_app(settings, login=login, manual_journals=enabled)
            ProductLicenses("accounting", {"fixture": {"accounting": ["read", "prepare", "review"]}}, [
                Subscription(org, "fixture", "active", 0, int(time()) + 1500 if licensed else 1)
                for org in (tenant, foreign)], required={READ: "read", **({PREPARE: "prepare", REVIEW: "review"} if mapped else {})}).install(instance)
            if lose:
                @instance.middleware("http")
                async def unavailable(request, call_next):
                    response = await call_next(request)
                    if request.method == "POST" and request.url.path.startswith(path) and response.status_code in (200, 201):
                        committed.append((request.url.path, response.status_code))
                        return JSONResponse({"detail": "Synthetic committed unavailable reply"}, status_code=503)
                    return response
            return instance

        main = app()
        with client_factory(main, raise_server_exceptions=False) as client:
            tokens = {
                name: fixture_login(client, AUTH + "/login", dict(
                    tenant=foreign if name == "foreign" else tenant, username=name, password=password),
                    seed=seed).json()["token"]
                for name, password in passwords.items()
            }
            def get(name, endpoint=path, ref="prior"):
                return client.get(endpoint, headers=headers(tokens[name]), params={"reference": ref})
            def post(name, body, endpoint=path):
                return client.post(endpoint, headers=headers(tokens[name]), json=body)
            def deny(name, body, status, endpoint=path):
                assert post(name, body, endpoint).status_code == status
            entry = payload("race", charts[tenant])
            assert client.post(path, json=entry).status_code == 401
            for token in (cross_product, directory_tokens["clerk"]):
                assert client.post(path, json=entry, headers=headers(token)).status_code == 401
            assert client.post(path, json=entry, headers=[
                ("Authorization", "Bearer " + tokens["clerk"]),
                ("Authorization", "Bearer " + tokens["viewer"])]).status_code == 401
            deny("viewer", entry, 403)
            deny("limited", entry, 403)
            deny("foreign", entry, 404)
            deny("clerk", entry, 404, foreign_path)
            deny("clerk", {**entry, "debit_account": charts[foreign][0]}, 409)
            deny("clerk", {**entry, "posted_on": FIRST.ends.isoformat()}, 409)
            for bad in (
                {"amount_minor": 4}, {"amount_minor": "0"}, {"amount_minor": "9223372036854775808"},
                {"credit_account": entry["debit_account"]}, {"posted_on": "2027-02-30"},
                {"kind": "opening"}, {"currency": "USD"}, {"submitted_by": "owner"},
            ):
                deny("clerk", {**entry, **bad}, 422)
            assert get("foreign", ref="prior").status_code == 404
            assert get("foreign", foreign_path).json()["amount_minor"] == "200"
            assert get("reviewer").json()["amount_minor"] == "100"
            with client_factory(app(enabled=False)) as disabled:
                assert disabled.post(path, headers=headers(tokens["clerk"]), json=entry).status_code == 404
            with client_factory(app(mapped=False)) as unmapped:
                assert unmapped.post(path, headers=headers(tokens["clerk"]), json=entry).status_code == 403
            with client_factory(app(licensed=False)) as expired:
                assert expired.post(path, headers=headers(tokens["clerk"]), json=entry).status_code == 403
                assert expired.get(path, headers=headers(tokens["reviewer"]), params={"reference": "prior"}).status_code == 403
            original = Ledger.submit
            def late_failure(ledger, journal):
                original(ledger, journal)
                raise RuntimeError("Synthetic late transaction failure")
            with patch.object(Ledger, "submit", late_failure):
                assert post("clerk", entry).status_code == 500
            assert snapshot(restore) == before
            barrier = Barrier(2)
            def create(_):
                barrier.wait(timeout=5)
                return post("clerk", entry)
            with ThreadPoolExecutor(max_workers=2) as pool:
                result = list(pool.map(create, range(2)))
            assert sorted(r.status_code for r in result) == [201, 409]
            pending = next(r.json() for r in result if r.status_code == 201)
            assert pending["status"] == "pending" and pending["amount_minor"] == AMOUNT
            assert all(pending[k] == v for k, v in entry.items())
            decision_path = path + "/" + pending["id"] + "/decision"
            decision = {"reference": "race", "decision": "approve"}
            deny("clerk", decision, 403, decision_path)
            deny("reviewer", {**decision, "reference": "prior"}, 404, decision_path)
            # An approver with both grants cannot approve their own preparation.
            own = post("reviewer", payload("reject", charts[tenant], "17")).json()
            own_path = path + "/" + own["id"] + "/decision"
            deny("reviewer", {"reference": "reject", "decision": "approve"}, 409, own_path)
            reject = {"reference": "reject", "decision": "reject", "reason": "Synthetic correction"}
            before_failure = snapshot(restore)
            original_reject = Ledger.reject
            def late_reject(ledger, jid, reason):
                original_reject(ledger, jid, reason)
                raise RuntimeError("Synthetic late review failure")
            with patch.object(Ledger, "reject", late_reject):
                assert post("peer", reject, own_path).status_code == 500
            assert snapshot(restore) == before_failure
            rejected = post("peer", reject, own_path)
            assert rejected.status_code == 200
            barrier = Barrier(2)
            def decide(name):
                barrier.wait(timeout=5)
                return name, post(name, decision, decision_path)
            with ThreadPoolExecutor(max_workers=2) as pool:
                reviews = list(pool.map(decide, ("reviewer", "peer")))
            assert sorted(r.status_code for _, r in reviews) == [200, 409]
            winner, posted = next((name, r.json()) for name, r in reviews if r.status_code == 200)
            after = snapshot(restore)
            expected = dict([
                expectation(posted, entry, tenant, "clerk", winner, "posted"),
                expectation(rejected.json(), payload("reject", charts[tenant], "17"), tenant,
                            "reviewer", "peer", "rejected", "Synthetic correction"),
            ])
            check_delta(before, after, expected)
            deny("clerk", entry, 409)
            deny("clerk", {**entry, "amount_minor": "18"}, 409)
            deny(winner, decision, 409, decision_path)
            deny(winner, {"reference": "race", "decision": "reject", "reason": "Synthetic conflict"}, 409, decision_path)
            assert get("clerk", ref="race").json() == posted
            assert get("clerk", ref="reject").status_code == 404
            assert get("peer", ref="reject").json() == rejected.json()
            assert snapshot(restore) == after and snapshot(source) == before
            statements = client.get(f"{ROOT}/companies/{tenant}/statements", headers=headers(tokens["viewer"]),
                                    params={"starts": SECOND.starts.isoformat(), "ends": SECOND.ends.isoformat()})
            assert statements.status_code == 200
            assert statements.json()["profit_minor"] == AMOUNT
            assert statements.json()["assets_minor"] == str(int(AMOUNT) + 100)
            # A current local permission withdrawal revokes the actual existing
            # session and immediately blocks both readback and new preparation.
            login.change(tenant, "clerk", permissions=[READ])
            assert get("clerk", ref="race").status_code == 401
            deny("clerk", payload("after-withdrawal", charts[tenant]), 401)
            if not secured:
                read_only = fixture_login(client, AUTH + "/login", dict(
                    tenant=tenant, username="clerk", password=passwords["clerk"])).json()["token"]
                assert client.get(path, headers=headers(read_only), params={"reference": "race"}).status_code == 403
                assert client.post(path, headers=headers(read_only), json=payload(
                    "after-withdrawal", charts[tenant])).status_code == 403
                assert client.post(AUTH + "/logout", headers=headers(read_only)).status_code == 200
            # Restore just the disposable fixture's original permission before
            # the separate browser session. Never revive its old credentials.
            login.change(tenant, "clerk", permissions=[READ, PREPARE])
            assert get("clerk", ref="race").status_code == 401
            for name, token in tokens.items():
                if name != "clerk":
                    assert client.post(AUTH + "/logout", headers=headers(token)).status_code == 200
                assert get(name, ref="race").status_code == 401
            assert snapshot(restore) == after and snapshot(source) == before
        print("Restricted restored manual journal workflow:", {"security": secured, "decided": 2,
              "lines": 4, "audit": 8, "source_unchanged": True})
        if browser:
            instance = app(lose=True)
            instance.mount("/", StaticFiles(directory=BUILD, html=True))
            with _loopback(instance) as origin:
                run_local(ROOT, (origin, path, tenant, charts[tenant], passwords, login, committed, restore, after),
                          exercise_browser, [200, 503, 200, 200, 503, 200, 200, 200])
            assert snapshot(source) == before


def exercise_browser(page, origin, path, tenant, chart, passwords, login, committed, restore, before):
    """The same real compiled UI used by an operator; inspect no password/log body."""
    import re
    from urllib.parse import urlencode
    fonts = track_compiled_fonts(page, origin)
    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def fill(values, *, login_fields=False):
        fields = page.locator("flt-semantics input, flt-semantics textarea")
        fields.nth(len(values)-1).wait_for(state="visible")
        assert fields.count() == (4 if login_fields else len(values))
        for i, value in enumerate(values):
            enter_field(page, fields.nth(i), value, obscured=login_fields and i == 2)

    def enter(name):
        page.goto(origin)
        activate(page, "Sign in with password").click()
        fill((tenant, name, passwords[name]), login_fields=True)
        with reply(page, origin, ROOT + "/companies", "GET") as listing:
            with reply(page, origin, AUTH + "/login", "POST") as signed:
                button("Sign in").click()
            assert signed.value.status == 200
        assert listing.value.status == 200 and [c["id"] for c in listing.value.json()] == [tenant]
        token = signed.value.json()["token"]
        assert login.resolve(token).subject == name
        # The actual ListTile exposes the company name and sometimes its
        # currency in the same semantic label. Verify both on the GET as well.
        company = page.get_by_role("button", name=re.compile(r"^Fixture books 0(?:\s+LSL)?$"))
        company = company.or_(page.locator('flt-semantics[aria-label="Fixture books 0"]')).or_(
            page.locator("flt-semantics").get_by_text("Fixture books 0", exact=True)).first
        with reply(page, origin, ROOT + "/companies/" + tenant, "GET") as selection:
            company.click()
        assert selection.value.status == 200 and selection.value.json()["id"] == tenant
        with reply(page, origin, path + "/capabilities", "GET") as cap:
            button("Open manual journals").click()
        assert cap.value.status == 200 and cap.value.json()["subject"] == name
        assert not page.evaluate(
            "() => [localStorage,sessionStorage].some(store => JSON.stringify(store).includes('local.accounting.'))")
        return token

    def out(token):
        with reply(page, origin, AUTH + "/logout", "POST") as closed:
            button("Sign out").click()
        assert closed.value.status == 200 and login.resolve(token) is None
        button("Sign in").wait_for()

    entry = payload("browser-exact", chart)
    lookup_path = path + "?" + urlencode({"reference": entry["reference"]})
    lines = [
        "Reference · browser-exact", "Description · Reviewed synthetic journal",
        "Posting date · " + entry["posted_on"],
        "Debit · 100 · Cash · " + AMOUNT, "Credit · 400 · Income · " + AMOUNT,
        "Balanced · " + AMOUNT + " debit and credit",
        "LSL · integer minor units",
    ]

    token = enter("clerk")
    button("New manual journal").click()
    fill((entry["reference"], entry["description"], entry["posted_on"], "100", "400", AMOUNT))
    button("Review journal").click()
    require_visible_review(page, button("Submit pending journal"), ["Review pending journal", *lines])
    assert snapshot(restore) == before and not committed
    # A deliberate keyboard-usable correction still preserves the exact
    # previously entered values. Review again before allowing a POST.
    button("Correct journal").click()
    button("Review journal").click()
    require_visible_review(page, button("Submit pending journal"), ["Review pending journal", *lines])
    with reply(page, origin, path, "POST") as unavailable:
        button("Submit pending journal").click()
    assert unavailable.value.status == 503 and unavailable.value.request.post_data_json == entry
    require_visible_review(page, button("Check stored journal"), [
        "Preparation unconfirmed. Check the stored journal before doing anything else. Do not submit again.", *lines])
    assert not button("Submit pending journal").count()
    committed_pending = snapshot(restore)
    with reply(page, origin, lookup_path, "GET") as recovered:
        button("Check stored journal").click()
    pending = recovered.value.json()
    assert recovered.value.status == 200 and pending["status"] == "pending"
    assert pending["submitted_by"] == "clerk" and all(pending[k] == v for k, v in entry.items())
    require_visible_review(page, button("Refresh stored journal"), [
        *lines, "Status · pending", "Prepared by · clerk", "Journal ID · " + pending["id"]])
    assert snapshot(restore) == committed_pending
    out(token)

    token = enter("reviewer")
    fill((entry["reference"],))
    with reply(page, origin, lookup_path, "GET") as reviewed:
        button("Check stored journal").click()
    assert reviewed.value.status == 200 and reviewed.value.json() == pending
    require_visible_review(page, button("Review approval"), [
        *lines, "Status · pending", "Prepared by · clerk", "Journal ID · " + pending["id"]])
    button("Review approval").click()
    require_visible_review(page, button("Confirm approval"), ["Review approval", *lines])
    assert snapshot(restore) == committed_pending
    decision_path = path + "/" + pending["id"] + "/decision"
    with reply(page, origin, decision_path, "POST") as lost_decision:
        button("Confirm approval").click()
    assert lost_decision.value.status == 503
    assert lost_decision.value.request.post_data_json == {"reference": entry["reference"], "decision": "approve"}
    require_visible_review(page, button("Check stored journal"), [
        "Decision unconfirmed. Check the stored journal without deciding again.", *lines])
    assert not button("Confirm approval").count()
    committed_posted = snapshot(restore)
    with reply(page, origin, lookup_path, "GET") as confirmed:
        button("Check stored journal").click()
    assert confirmed.value.status == 200
    posted = confirmed.value.json()
    expected = dict([expectation(posted, entry, tenant, "clerk", "reviewer", "posted")])
    check_delta(before, committed_posted, expected)
    require_visible_review(page, button("Refresh stored journal"), [
        *lines, "Status · posted", "Prepared by · clerk", "Decided by · reviewer",
        "Journal ID · " + pending["id"]])
    assert posted["id"] == pending["id"] and snapshot(restore) == committed_posted
    out(token)

    # Fresh local login, no persistent browser token and no decision replay.
    token = enter("clerk")
    fill((entry["reference"],))
    with reply(page, origin, lookup_path, "GET") as fresh:
        button("Check stored journal").click()
    assert fresh.value.status == 200 and fresh.value.json() == posted
    require_visible_review(page, button("Refresh stored journal"), [
        *lines, "Status · posted", "Prepared by · clerk", "Decided by · reviewer",
    ])
    button("Close manual journals").click()
    button("Financial statements").click()
    fill((SECOND.starts.isoformat(), SECOND.ends.isoformat()))
    statement_path = ROOT + "/companies/" + tenant + "/statements?" + urlencode(
        {"starts": SECOND.starts.isoformat(), "ends": SECOND.ends.isoformat()})
    with reply(page, origin, statement_path, "GET") as statement:
        button("View statements").click()
    assert statement.value.status == 200
    amounts = statement.value.json()
    profit = str(2 * int(AMOUNT))
    assert amounts["profit_minor"] == profit and amounts["assets_minor"] == str(int(profit) + 100)
    require_visible_review(page, button("View statements"), ["Profit · " + profit, "Assets · " + amounts["assets_minor"]])
    assert snapshot(restore) == committed_posted
    assert committed == [(path, 201), (decision_path, 200)]
    out(token)
    fonts()
    print("Compiled Accounting review, exact two-line save, independent approval, both committed 503s, fresh receipt and posted statements passed")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    options = parser.parse_args()
    if not options.http_only:
        verify_compiled_fonts(BUILD)
    run(False, not options.http_only)
    run(True, False)
