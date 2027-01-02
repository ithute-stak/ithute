"""Replay reviewed operator workflows from a closed, disposable installed kit.

Only explicitly listed existing synthetic test modules cross the checkout
boundary. No checkout source, credentials, supplied database URL, additional
first-party package, host portal or external provider is used.
"""
from contextlib import contextmanager
from hashlib import sha1, sha256
from importlib import import_module
from importlib.machinery import PathFinder
from importlib.metadata import distributions
import ipaddress
import json
from pathlib import Path
import subprocess
import sys

SUPPORT = {
    "imail": ("measure_imail", "imail_batch_restore", "imail_complete_inventory",
              "imail_queue_delta", "workload_archive", "reviewed_workload"),
    "office": ("office_composite_restore", "office_revision_delta", "workload_archive",
               "office_native_schema", "native_schema_cycle", "native_schema_rehearsal",
               "native_portfolio_schema", "native_billing_schema",
               "office_native_workload", "reviewed_workload"),
    "accounting": ("accounting_manual_browser", "accounting_journal_delta", "reviewed_workload",
                   "accounting_native_workload", "accounting_workload_oracle", "workload_archive",
                   "composite_fixture_login", "composite_login_delta", "composite_native_sessions"),
    "customer_operations": ("customer_request_restore", "customer_claim_browser", "customer_claim_delta",
                            "customer_conversation_restore", "customer_onboarding_restore",
                            "reviewed_business_restore_workload", "reviewed_business_delta",
                            "reviewed_workload", "workload_archive", "composite_fixture_login",
                            "composite_login_delta", "composite_native_sessions"),
    "developer": ("developer_request_restore", "developer_stage_browser", "developer_stage_delta",
                  "developer_webhook_restore", "reviewed_business_restore_workload",
                  "reviewed_business_delta", "reviewed_workload", "workload_archive",
                  "composite_fixture_login", "composite_login_delta", "composite_native_sessions"),
    "billing": ("billing_trial_enrollment", "workload_archive",
                "billing_catalog_acceptance", "billing_catalog_delta",
                "billing_hardware_restore_workload", "reviewed_workload",
                "composite_fixture_login", "composite_login_delta", "composite_native_sessions"),
    "hosting": ("hosting_reservation_browser", "hosting_reservation_delta", "hosting_browser",
                "hosting_project_status_browser", "hosting_project_status_delta",
                "control_plane_restore_workload", "reviewed_control_plane_delta",
                "reviewed_workload", "workload_archive", "composite_fixture_login",
                "composite_login_delta", "composite_native_sessions"),
    "domains": ("domains_order_browser", "domain_order_delta", "domains_certificate_browser",
                "domain_certificate_delta", "domain_address_replacement_browser", "reviewed_http_sessions",
                "control_plane_restore_workload", "reviewed_control_plane_delta",
                "reviewed_workload", "workload_archive", "composite_fixture_login",
                "composite_login_delta", "composite_native_sessions"),
    "hardware": ("hardware_registration_browser", "hardware_registration_delta",
                 "hardware_lifecycle_restore", "hardware_lifecycle_delta", "reviewed_http_sessions",
                 "reviewed_workload", "hardware_maintenance_receipt",
                 "billing_hardware_restore_workload", "hardware_reviewed_workload_delta",
                 "workload_archive", "composite_fixture_login", "composite_login_delta",
                 "composite_native_sessions"),
    "mail_operations": ("mailbox_state_restore", "mailbox_state_delta",
                        "mailbox_review_browser", "workload_archive", "mail_queue_recovery_browser",
                        "mail_queue_review_delta", "reviewed_http_sessions",
                        "mail_queue_restore_workload", "mail_queue_workload_delta",
                        "reviewed_workload", "workload_fixture_login"),
    "operations": ("operations_inventory_browser", "operations_inventory_delta", "operations_browser",
                   "operations_composite_restore", "operations_composite_delta",
                   "composite_fixture_login", "composite_login_delta", "composite_native_sessions", "workload_archive",
                   "operations_restore_workload", "operations_workload_delta", "reviewed_workload"),
    "identity": ("identity_lifecycle_restore", "identity_lifecycle_delta", "identity_withdrawal",
                 "identity_restore_workload", "identity_batch_delta", "reviewed_workload", "workload_archive"),
    "security": ("security_decision_browser", "security_decision_delta", "security_restore_workload",
                 "security_batch_delta", "reviewed_workload", "workload_archive"),
    "business_documents": ("delivery_browser", "documents_composite_restore",
                           "documents_composite_delta", "composite_fixture_login",
                           "composite_login_delta", "composite_native_sessions", "workload_archive", "native_schema_cycle",
                           "native_schema_rehearsal", "native_portfolio_schema", "native_billing_schema",
                           "quotation_browser", "reviewed_workload", "reviewed_http_sessions",
                           "delivery_restore_workload", "measure_delivery_receipt"),
}
SECURITY_PROFILES = {"imail": 0, "office": 2, "accounting": 2, "customer_operations": 2, "developer": 2, "billing": 2, "hosting": 2,
                     "domains": 2, "hardware": 2, "mail_operations": 2, "operations": 2,
                     "identity": 2, "security": 2, "business_documents": 2}
# Both are native products with explicitly injected optional shared
# authority in their established standalone operator acceptance. Stage
# that separately as a test-only root; never install it in the base runtime.
TEST_ONLY_SHARED = frozenset({"office", "accounting"})
SELECTED_WORKFLOWS = {
    "imail": ("measure_imail", "imail_batch_restore"),
    "office": ("office_composite_restore",),
    "accounting": ("accounting_manual_browser",),
    "customer_operations": ("customer_request_restore", "customer_claim_browser",
                            "customer_conversation_restore", "customer_onboarding_restore"),
    "developer": ("developer_request_restore", "developer_stage_browser", "developer_webhook_restore"),
    "billing": ("billing_trial_enrollment", "billing_catalog_acceptance"),
    "hosting": ("hosting_reservation_browser", "hosting_browser", "hosting_project_status_browser"),
    "domains": ("domains_order_browser", "domains_certificate_browser", "domain_address_replacement_browser"),
    "hardware": ("hardware_registration_browser", "hardware_lifecycle_restore", "hardware_maintenance_receipt"),
    "mail_operations": ("mailbox_state_restore", "mail_queue_recovery_browser",
                        "mail_queue_restore_workload"),
    "operations": ("operations_inventory_browser", "operations_browser", "operations_composite_restore"),
    "identity": ("identity_lifecycle_restore", "identity_withdrawal"),
    "security": ("security_decision_browser",),
    "business_documents": ("delivery_browser", "documents_composite_restore", "quotation_browser"),
}
# Additional bounded, representative acceptance on the exact installed wheels.
# Run separately from the unchanged operator capsule so both have their own
# existing 420-second hard limit, rather than lengthening either acceptance.
INSTALLED_REPRESENTATIVE = {
    "billing": ("billing_hardware_restore_workload", "run"),
    "hardware": ("billing_hardware_restore_workload", "run"),
    "hosting": ("control_plane_restore_workload", "exercise"),
    "domains": ("control_plane_restore_workload", "exercise"),
    "customer_operations": ("reviewed_business_restore_workload", "exercise"),
    "developer": ("reviewed_business_restore_workload", "exercise"),
    "operations": ("operations_restore_workload", "exercise"),
    "identity": ("identity_restore_workload", "exercise"),
    "security": ("security_restore_workload", "exercise"),
    "business_documents": ("delivery_restore_workload", "exercise"),
    "accounting": ("accounting_native_workload", "exercise"),
}
COMMON = ("fixture_login", "rehearse", "measure_tenant_sessions", "measure", "browser_controls", "fixture_runtime")


def fixture_paths(product):
    if product not in SUPPORT:
        raise ValueError("No reviewed installed operator fixture for this product")
    # Native iMail has no shared product login dependency. Do not copy
    # unrelated fixtures or make shared authority available in its kit.
    common = ("fixture_runtime",) if product == "imail" else COMMON
    return tuple("scripts/independence/" + name + ".py"
                 for name in (*common, *SUPPORT[product], "offline_operator_capsule"))


def blob_id(data):
    return sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def stage_capsule(root, destination, product, revision):
    """Bind each copied fixture to the actual checkout's existing Git blob."""
    paths = fixture_paths(product)
    inventory = {}
    for path in paths:
        source = root / path
        if source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(root.resolve()):
            raise ValueError("Expected regular operator fixture")
        data = source.read_bytes()
        if len(data) > 500_000:
            raise ValueError("Operator fixture exceeds reviewed size")
        expected = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", revision + ":" + path],
            text=True, timeout=10).strip()
        if blob_id(data) != expected:
            raise ValueError("Operator fixture differs from exact checkout: " + path)
        inventory[path] = (expected, data)
    destination.mkdir()
    for path, (_, data) in inventory.items():
        relative = Path(path).name if path.endswith("/offline_operator_capsule.py") else path
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    blobs = {path: expected for path, (expected, _) in inventory.items()}
    (destination / "manifest.json").write_text(
        json.dumps({"product": product, "checkout": revision, "fixtures": blobs}, sort_keys=True))
    return blobs


def verify_capsule(root, product, revision, expected_manifest):
    manifest_path = root / "manifest.json"
    payload = manifest_path.read_bytes()
    if manifest_path.is_symlink() or sha256(payload).hexdigest() != expected_manifest:
        raise ValueError("Operator fixture manifest integrity mismatch")
    manifest = json.loads(payload)
    if (set(manifest) != {"product", "checkout", "fixtures"} or
            (manifest["product"], manifest["checkout"]) != (product, revision) or
            set(manifest["fixtures"]) != set(fixture_paths(product))):
        raise ValueError("Unexpected operator fixture manifest")
    expected_files = {"manifest.json"}
    for path, wanted in manifest["fixtures"].items():
        name = Path(path).name if path.endswith("/offline_operator_capsule.py") else path
        target = root / name
        if (target.is_symlink() or not target.is_file()
                or not target.resolve().is_relative_to(root.resolve())
                or blob_id(target.read_bytes()) != wanted):
            raise ValueError("Operator fixture integrity mismatch")
        expected_files.add(name)
    entries = tuple(root.rglob("*"))
    if any(path.is_symlink() for path in entries):
        raise ValueError("Unexpected symbolic link in operator capsule")
    found = {str(path.relative_to(root)) for path in entries if path.is_file()}
    if expected_files != found:
        raise ValueError("Unreviewed source in operator capsule")


def allowed_packages(product):
    # iMail owns a native hosted session and explicitly declares the
    # Business Documents library dependency, not its standalone application.
    # No implicit shared authority or sibling implementation is permitted.
    if product == "imail":
        return {"ithute_imail", "ithute_document_engine"}
    packages = {"ithute_" + product, "ithute_shared"}
    if product == "business_documents":
        packages.add("ithute_document_engine")
    return packages


class InstalledOnly:
    def __init__(self, installed, product):
        self.installed = installed
        self.allowed = allowed_packages(product)

    def find_spec(self, fullname, path=None, target=None):
        if path is None and (fullname == "ithute" or fullname.startswith("ithute_")):
            if fullname not in self.allowed:
                raise ImportError("Unexpected Ithute package in installed operator workflow")
            spec = PathFinder.find_spec(fullname, [str(self.installed)])
            if spec is None or spec.origin is None or not Path(spec.origin).resolve().is_relative_to(self.installed):
                raise ImportError("Missing installed product dependency")
            return spec
        return None


def loopback_address(address):
    try:
        return isinstance(address, str) and ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def restrict_network(event, args):
    # A fixture guard, not a general OS network sandbox. libpq/subprocesses
    # are independently confined by the existing disposable cluster helper.
    if event in ("socket.connect", "socket.connect_ex", "socket.bind"):
        address = args[1]
        if not isinstance(address, tuple) or not loopback_address(address[0]):
            raise RuntimeError("Operator fixture accepts only numeric loopback sockets")
    elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex", "socket.gethostbyaddr"):
        if not loopback_address(args[0]):
            raise RuntimeError("Operator fixture accepts only numeric loopback lookups")


@contextmanager
def actual_loopback(app, **options):
    """Use real HTTP instead of replacing the previous TestClient checks."""
    if set(options) - {"raise_server_exceptions"}:
        raise ValueError("Unexpected fixture client options")
    from httpx import Client, Limits
    from scripts.independence.measure_tenant_sessions import _loopback

    # These fixtures deliberately produce unhandled server exceptions to
    # verify transaction rollback and then immediately perform a separate
    # read. Uvicorn can close the connection after writing its 500 response;
    # a pooled socket may race that close on the next request. Use a fresh
    # connection for each operation instead of retrying a read or a write.
    # Real HTTP status, body, ordering and database assertions are unchanged.
    with _loopback(app) as origin:
        with Client(base_url=origin, trust_env=False, follow_redirects=False,
                    timeout=30, limits=Limits(max_keepalive_connections=0)) as client:
            yield client


def verify_loaded_modules(modules, installed, root, product):
    """Ensure all first-party and copied support modules came from the kit."""
    allowed = allowed_packages(product)
    fixture_files = {root / path for path in fixture_paths(product)
                     if not path.endswith("/offline_operator_capsule.py")}
    for name, module in list(modules.items()):
        first = name.split(".", 1)[0]
        if first == "ithute" or first.startswith("ithute_"):
            location = getattr(module, "__file__", None)
            if first not in allowed or not location or not Path(location).resolve().is_relative_to(installed):
                raise RuntimeError("Non-installed first-party module loaded")
        elif name.startswith("scripts.independence."):
            location = getattr(module, "__file__", None)
            if not location or Path(location).resolve() not in fixture_files:
                raise RuntimeError("Unexpected fixture module outside sealed capsule")
        elif name in {"scripts", "scripts.independence"}:
            # Namespace packages must not add other source roots.
            location = getattr(module, "__file__", None)
            expected = root / Path(*name.split("."))
            if location is not None or {Path(p).resolve() for p in getattr(module, "__path__", ())} != {expected}:
                raise RuntimeError("Unexpected fixture package search path")


def verify_explicit_configuration(product):
    """Actual installed application on a fresh, product-labelled local store.

    The separate real business workflows below use the same explicit
    ProductSettings loader. This small isolated startup test verifies
    rejection, lifecycle setup, configured expiry and compatibility using
    two ephemeral stores and a synthetic local session file. No external
    address, caller credentials or configured database is accepted.
    """
    from contextlib import ExitStack
    from hashlib import sha256
    from os import environ
    from secrets import token_urlsafe
    from tempfile import TemporaryDirectory
    from time import time
    from unittest.mock import patch
    from sqlalchemy import select
    from ithute_shared.login import initialize
    from ithute_shared.login.lifecycle import initialize as initialize_tickets, tickets
    from ithute_shared.login.storage import accounts
    from ithute_shared.settings import ProductSettings
    from scripts.independence.rehearse import disposable, snapshot

    if product not in SUPPORT:
        raise ValueError("Unreviewed product configuration")
    other = "billing" if product == "hardware" else "hardware"
    prefix = "ITHUTE_" + product.upper() + "_PRODUCT_"
    values = {
        prefix + "SESSION_SECONDS": "120",
        prefix + "TICKET_SECONDS": "240",
        prefix + "ACCOUNT_TICKETS": "true",
        prefix + "SECURITY": "false",
        prefix + "SSO": "false",
        prefix + "ORGANISATIONS": "false",
        prefix + "LEGACY_SESSIONS_FILE": "false",
        "ITHUTE_" + other.upper() + "_PRODUCT_SECURITY": "invalid-other-setting",
        "DATABASE_URL": "ignored-host-setting",
    }
    settings = ProductSettings.load(product, values)
    assert settings == ProductSettings(product, session_seconds=120, ticket_seconds=240,
                                       account_tickets=True, legacy_sessions_file=False)
    assert ProductSettings.load(product, dict(values)) == settings
    assert ProductSettings.load(product, {}).legacy_sessions_file is True
    for key, invalid in (("SESSION_SECONDS", "59"), ("TICKET_SECONDS", "3601"),
            ("LEGACY_SESSIONS_FILE", "off"), ("SECURITY", "1"), ("UNKNOWN", "false")):
        try:
            ProductSettings.load(product, {**values, prefix + key: invalid})
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid local configuration accepted")
    for kwargs in ({"identity": object()}, {"security": object()}, {"organisations": object()}):
        try:
            settings.login(None, **kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError("Disabled provider accepted")

    for option in ("SECURITY", "SSO", "ORGANISATIONS"):
        required = ProductSettings.load(product, {**values, prefix + option: "true"})
        try:
            required.login(None)
        except ValueError as exc:
            assert str(exc) == "Product configuration and providers disagree"
        else:
            raise AssertionError("Explicit enabled provider was missing")

    with disposable() as (fresh, _), TemporaryDirectory(prefix="ithute-config-") as space, ExitStack() as stack:
        engine, foreign = fresh("configured_login"), fresh("foreign_config")
        stack.callback(engine.dispose)
        stack.callback(foreign.dispose)
        initialize(engine, product)
        initialize(foreign, other)
        original, foreign_original = snapshot(engine), snapshot(foreign)
        try:
            settings.login(foreign)
        except ValueError:
            pass
        else:
            raise AssertionError("Wrong product database accepted by settings")

        factory = import_module("ithute_" + product).create_app
        session_path = f"/api/v1/{product}/session"
        auth = f"/api/v1/{product}/auth"
        local_name, tenant = "configuration-fixture", "synthetic-local"
        password = token_urlsafe(24)
        old_token = product + "." + token_urlsafe(32)
        old_grant = {"product": product, "subject": "fixture-legacy", "tenant": tenant,
                     "permissions": [], "expires_at": int(time()) + 600}
        file = Path(space) / "compatibility.json"
        file.write_text(json.dumps([{
            **old_grant, "active": True, "token_sha256": sha256(old_token.encode("ascii")).hexdigest()
        }]))
        env_name = f"ITHUTE_{product.upper()}_SESSIONS_FILE"
        with patch.dict(environ, {env_name: str(file),
                                 f"ITHUTE_{other.upper()}_SESSIONS_FILE": str(file)}):
            login = settings.login(engine)
            strict = factory(verify=login)
            try:
                settings.install_accounts(strict, login)
            except ValueError as exc:
                assert str(exc) == "Account tickets have not been provisioned"
            else:
                raise AssertionError("Account tickets created implicitly")
            assert snapshot(engine) == original and snapshot(foreign) == foreign_original

            # Retain existing old-file behavior for the default setting; the
            # new opt-out denies the same real file without reading it.
            compatibility = ProductSettings(product).login(engine)
            with actual_loopback(factory(verify=compatibility)) as old_client:
                old = old_client.get(session_path, headers={"Authorization": "Bearer " + old_token})
                assert old.status_code == 200 and old.json() == old_grant
            with actual_loopback(strict) as client:
                assert client.get(auth + "/methods").json() == {"local": True, "security": False, "sso": False}
                assert client.get(session_path, headers={"Authorization": "Bearer " + old_token}).status_code == 401
                assert client.get(auth + "/sso/start", params={"tenant": tenant}).status_code == 404
                assert client.post(auth + "/account/redeem", json={}).status_code == 404
                file.write_text("invalid synthetic file")
                assert client.get(session_path, headers={"Authorization": "Bearer " + old_token}).status_code == 401
            assert snapshot(engine) == original and snapshot(foreign) == foreign_original
            initialize_tickets(engine, product)
            try:
                ProductSettings(product, session_seconds=120, ticket_seconds=240, account_tickets=True).install_accounts(
                    strict, login)
            except ValueError as exc:
                assert str(exc) == "Mismatched product application"
            else:
                raise AssertionError("Mismatched file policy was installed")
            lifecycle = settings.install_accounts(strict, login)
            assert lifecycle.lifetime == 240
            # Explicit trusted operator issuance; no network communication,
            # no entitlement, no pre-existing user and no automatic seeding.
            before = int(time())
            invite = lifecycle.invite(tenant, local_name)
            with engine.connect() as db:
                assert db.execute(select(accounts)).all() == []
                row = db.execute(select(tickets)).one()
                assert row.tenant == tenant and row.purpose == "register"
                assert before + 240 <= row.expires <= int(time()) + 240
                subject = row.subject
            payload = {"tenant": tenant, "purpose": "register", "token": invite, "password": password}
            with actual_loopback(strict) as client:
                assert client.get(auth + "/methods").json() == {
                    "local": True, "security": False, "sso": False, "lifecycle": True}
                assert client.post(auth + "/account/redeem", json={**payload, "tenant": "wrong"}).status_code == 400
                assert client.post(auth + "/account/redeem", json=payload).status_code == 204
                assert client.post(auth + "/account/redeem", json=payload).status_code == 400
                start = int(time())
                issued = client.post(auth + "/login", json={"tenant": tenant, "username": local_name, "password": password})
                assert issued.status_code == 200
                info = issued.json()
                assert start + 120 <= info["expires_at"] <= int(time()) + 120
                headers = {"Authorization": "Bearer " + info["token"]}
                expected = {"product": product, "tenant": tenant, "subject": subject,
                            "permissions": [], "expires_at": info["expires_at"]}
                current = client.get(session_path, headers=headers)
                assert current.status_code == 200 and current.json() == expected
                assert "no-store" in current.headers["cache-control"]
            # A separately recreated application with the same configuration
            # resumes only the existing local account and session, then logout.
            login_again = ProductSettings.load(product, dict(values)).login(engine)
            restarted = factory(verify=login_again)
            ProductSettings.load(product, dict(values)).install_accounts(restarted, login_again)
            with actual_loopback(restarted) as client:
                assert client.get(session_path, headers=headers).json() == expected
                assert client.post(auth + "/logout", headers=headers).status_code == 200
                assert client.get(session_path, headers=headers).status_code == 401
            with engine.connect() as db:
                assert db.execute(select(tickets)).all() == []
                row = db.execute(select(accounts)).one()
                assert (row.tenant, row.subject, row.permissions) == (tenant, subject, [])
            assert snapshot(foreign) == foreign_original
    return {"explicit_settings": True, "local_session_seconds": 120,
            "local_ticket_seconds": 240, "disabled_provider_rejected": True,
            "missing_enabled_provider_rejected": True,
            "legacy_default_preserved": True, "strict_legacy_file_refusal": True,
            "no_implicit_schema": True, "registration_restart_logout": True,
            "foreign_database_unchanged": True}


def native_tls_loopback(app):
    # Lazy import so the seal inventory and dispatch metadata can also be
    # validated without importing any product or requiring fixture extras.
    from scripts.independence.fixture_runtime import tls_loopback_client
    return tls_loopback_client(app)


def run_selected_workflows(product, sealed_module, *, office_security=None):
    if office_security is not None and (product != "office" or type(office_security) is not bool):
        raise ValueError("An explicit Office Security profile is only valid for Office")
    selected = SELECTED_WORKFLOWS[product]
    # Run complete existing workflows, with their prior non-browser
    # assertions intact. Same installed product only; no sibling package.
    if product == "imail":
        # Real Secure cookie transport, simulated provider and actual
        # disposable Redis; then separate restricted native SQL restoration.
        sealed_module(selected[0]).run(pages=True, mixed=True, client_factory=native_tls_loopback)
        sealed_module(selected[1]).run()
    elif product == "office":
        # Each profile retains the complete composite restore and both
        # measured orders. CI can run the independent profiles in their own
        # sealed bounded processes without extending either timeout.
        for secured in ((False, True) if office_security is None else (office_security,)):
            sealed_module(selected[0]).exercise(secured, native_workload=True)
    elif product == "accounting":
        for secured in (False, True):
            sealed_module(selected[0]).run(secured, browser=False, client_factory=actual_loopback)
    elif product in {"customer_operations", "developer", "billing"}:
        fixture = sealed_module(selected[0])
        for secured in (False, True):
            fixture.run(secured, client_factory=actual_loopback)
        if product == "customer_operations":
            sealed_module(selected[1]).run(browser=False, client_factory=actual_loopback)
            # Retain the prior request/claim flow. The two remaining reviewed
            # local operator workflows use the same exact installed runtime,
            # with no source checkout, host portal or activation.
            for name in selected[2:]:
                for secured in (False, True):
                    sealed_module(name).run(secured, browser=False, client_factory=actual_loopback)
        elif product == "developer":
            # Both the client-stage and webhook fixtures already use actual
            # loopback HTTP. Keep the original client fixture and prove the
            # new disabled metadata workflow from the installed wheels in
            # both optional Security profiles, not from checkout imports.
            sealed_module(selected[1]).run(browser=False)
            for secured in (False, True):
                sealed_module(selected[2]).run(secured=secured, browser=False)
        elif product == "billing":
            # Independent catalog proposal and decision receipts, with no
            # commercial activation or payment provider, in both profiles.
            sealed_module(selected[1]).run(browser=False, client_factory=actual_loopback)
    elif product == "hosting":
        # Retain disconnected reservation and cancellation, then exercise
        # the complete reviewed local status lifecycle in both profiles.
        for name in selected[:2]:
            sealed_module(name).run(browser=False)
        for secured in (False, True):
            sealed_module(selected[2]).exercise(secured=secured, browser=False,
                                                client_factory=actual_loopback)
    elif product == "domains":
        sealed_module(selected[0]).run(browser=False)
        for secured in (False, True):
            sealed_module(selected[1]).run(browser=False, secured=secured)
            sealed_module(selected[2]).run(secured, browser=False)
    elif product == "hardware":
        sealed_module(selected[0]).run(browser=False)
        for secured in (False, True):
            sealed_module(selected[1]).exercise(secured)
            sealed_module(selected[2]).run(secured, browser=False)
    elif product == "mail_operations":
        for secured in (False, True):
            sealed_module(selected[0]).exercise(secured, browser=False)
            sealed_module(selected[1]).run(browser=False, secured=secured)
        # Repeat the independently reviewed representative restored workload
        # on installed wheels, using real native HTTP session lifecycle,
        # not merely a preissued direct service token.
        for secured in (False, True):
            for reverse in (False, True):
                sealed_module(selected[2]).exercise(secured=secured, reverse=reverse,
                                                     native_http_login=True)
    elif product == "operations":
        fixture = sealed_module(selected[0])
        for secured in (False, True):
            fixture.exercise(secured=secured, browser=False, client_factory=actual_loopback)
        sealed_module(selected[1]).run(browser=False)
        # The existing composite restore also exercises independently
        # recovered authentication, six-table state, and actual HTTP
        # incident acknowledgement and threshold/history receipts.
        for secured in (False, True):
            sealed_module(selected[2]).exercise(secured)
    elif product == "identity":
        # Restore pre-issued local account registration/recovery and scoped
        # local withdrawal, including the explicit unavailable issuer guard.
        for secured in (False, True):
            sealed_module(selected[0]).exercise(secured, client_factory=actual_loopback)
            sealed_module(selected[1]).exercise(secured, browser=False, client_factory=actual_loopback)
    elif product == "security":
        # The real decision workflow contains both the configured Security
        # path and the negative, extension-disabled profile.
        sealed_module(selected[0]).run(browser=False, client_factory=actual_loopback)
    elif product == "business_documents":
        # Exact local delivery receipt and the complete two-profile encrypted
        # document/ownership fixture already use actual loopback HTTP.
        sealed_module(selected[0]).run(browser=False)
        for secured in (False, True):
            sealed_module(selected[1]).exercise(secured)
            sealed_module(selected[2]).run(browser=False, secured=secured)
    else:
        raise ValueError("No reviewed installed operator workflow")
    return selected

def run_representative_workload(product, sealed_module, *, identity_security=None, accounting_security=None):
    if identity_security is not None and (product != "identity" or type(identity_security) is not bool):
        raise ValueError("Explicit Identity profile is only valid for Identity representative acceptance")
    if accounting_security is not None and (product != "accounting" or type(accounting_security) is not bool):
        raise ValueError("Explicit Accounting profile is only valid for Accounting representative acceptance")
    if product not in INSTALLED_REPRESENTATIVE:
        raise ValueError("No reviewed installed representative workload")
    name, entry = INSTALLED_REPRESENTATIVE[product]
    workload = getattr(sealed_module(name), entry)
    if product == "security":
        # Role mutations require the optional Security implementation. Both
        # orders run its true restored workload, each explicitly checking
        # that the disabled profile authenticates but refuses role decisions.
        for reverse in (False, True):
            workload(reverse, client_factory=actual_loopback)
    elif product == "identity":
        # Registration/recovery uses native lifecycle HTTP and fresh signed-in
        # accounts; the source fixture also verifies both optional profiles.
        for secured in ((False, True) if identity_security is None else (identity_security,)):
            for reverse in (False, True):
                workload(secured, reverse)
    elif product in {"operations", "business_documents", "accounting"}:
        for secured in ((False, True) if accounting_security is None else (accounting_security,)):
            for reverse in (False, True):
                workload(secured=secured, reverse=reverse)
    else:
        for secured in (False, True):
            for reverse in (False, True):
                workload(product, secured=secured, reverse=reverse, native_http_login=True)
    return name


def run(product, installed, revision, expected_manifest, *, representative=False,
        office_security=None, identity_security=None, accounting_security=None):
    if identity_security is not None and (not representative or product != "identity" or type(identity_security) is not bool):
        raise ValueError("Explicit Identity profile is only valid for Identity representative acceptance")
    if accounting_security is not None and (not representative or product != "accounting" or type(accounting_security) is not bool):
        raise ValueError("Explicit Accounting profile is only valid for Accounting representative acceptance")
    if office_security is not None and (representative or product != "office" or type(office_security) is not bool):
        raise ValueError("Explicit Office profile is only valid for Office operator acceptance")
    root = Path(__file__).resolve().parent
    installed = installed.resolve()
    if not sys.flags.isolated or sys.prefix == sys.base_prefix or not installed.is_relative_to(Path(sys.prefix).resolve()):
        raise RuntimeError("Expected an isolated wheel-only interpreter")
    verify_capsule(root, product, revision, expected_manifest)
    expected = {name.replace("_", "-") for name in allowed_packages(product)}
    found = {d.metadata["Name"].lower().replace("_", "-") for d in distributions()
             if d.metadata["Name"].lower().replace("_", "-").startswith("ithute-")}
    if found != expected:
        raise RuntimeError("Additional or missing first-party distributions")
    # Only the copied review fixture root is added, not its source checkout.
    sys.path.insert(0, str(root))
    sys.dont_write_bytecode = True
    sys.meta_path.insert(0, InstalledOnly(installed, product))
    sys.addaudithook(restrict_network)
    def sealed_module(name):
        fixture = import_module("scripts.independence." + name)
        if Path(fixture.__file__).resolve() != root / ("scripts/independence/" + name + ".py"):
            raise RuntimeError("Operator fixture escaped its sealed capsule")
        return fixture

    if representative:
        workload = run_representative_workload(product, sealed_module,
            identity_security=identity_security, accounting_security=accounting_security)
        split_profile = identity_security is not None or accounting_security is not None
        verify_loaded_modules(sys.modules, installed, root, product)
        print(json.dumps({"product": product, "checkout": revision,
                          "installed_representative_workload": workload,
                          "actual_native_http_login": True,
                          "native_login_scope": ("fresh_recovered_accounts" if product == "identity" else
                              "approved_targets" if product == "security" else "all_workload_actors"),
                          "explicit_identity_security": identity_security,
                          **({"explicit_accounting_security": accounting_security} if product == "accounting" else {}),
                          "security_modes": 1 if split_profile else 2,
                          "ordered_workload_modes": 2 if product == "security" or split_profile else 4,
                          "unsecured_control_mutation_denied": product == "security",
                          "external_providers": 0,
                          "first_party": sorted(expected)}, sort_keys=True), flush=True)
        return

    if product == "imail":
        # The native hosted Config is exercised by the real cookie workload;
        # shared ProductSettings and optional Security are not iMail gates.
        selected = run_selected_workflows(product, sealed_module, office_security=office_security)
        configuration = {"native_explicit_fixture": True, "shared_product_settings": False}
    elif product in TEST_ONLY_SHARED:
        # The real native Accounting/Office acceptance exercises their own
        # provisioned storage settings and explicit optional login injection.
        # They are not shared ProductSettings product factories.
        selected = run_selected_workflows(product, sealed_module, office_security=office_security)
        configuration = {"native_explicit_fixture": True, "test_only_shared_authority": True}
    else:
        configuration = verify_explicit_configuration(product)
        selected = run_selected_workflows(product, sealed_module, office_security=office_security)
    verify_loaded_modules(sys.modules, installed, root, product)
    print(json.dumps({"product": product, "security_modes": SECURITY_PROFILES[product] if office_security is None else 1,
                      "explicit_office_security": office_security,
                      "loopback_operator_workflow": True, "selected_workflows": selected,
                      "external_providers": 0, "configuration": configuration,
                      "native_cookie_profiles": int(product == "imail"),
                      "first_party": sorted(expected)}, sort_keys=True), flush=True)


if __name__ == "__main__":
    if (not __debug__ or len(sys.argv) not in (5, 6)
            or sys.argv[5:] not in ([], ["--representative"],
                                  ["--office-security-disabled"], ["--office-security-enabled"],
                                  ["--identity-security-disabled"], ["--identity-security-enabled"],
                                  ["--accounting-security-disabled"], ["--accounting-security-enabled"])):
        raise RuntimeError("Assertions and reviewed product, installation and revision required")
    run(sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4],
        representative=sys.argv[5:] in (["--representative"],
                                        ["--identity-security-disabled"], ["--identity-security-enabled"],
                                        ["--accounting-security-disabled"], ["--accounting-security-enabled"]),
        office_security={"--office-security-disabled":False,
                         "--office-security-enabled":True}.get(sys.argv[5] if len(sys.argv)==6 else ""),
        identity_security={"--identity-security-disabled":False,
                           "--identity-security-enabled":True}.get(sys.argv[5] if len(sys.argv)==6 else ""),
        accounting_security={"--accounting-security-disabled":False,
                             "--accounting-security-enabled":True}.get(sys.argv[5] if len(sys.argv)==6 else ""))
