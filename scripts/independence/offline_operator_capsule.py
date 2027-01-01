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
    "customer_operations": ("customer_request_restore", "customer_claim_browser", "customer_claim_delta"),
    "developer": ("developer_request_restore", "developer_stage_browser", "developer_stage_delta"),
    "billing": ("billing_trial_enrollment", "workload_archive"),
    "hosting": ("hosting_reservation_browser", "hosting_reservation_delta", "hosting_browser"),
}
SECURITY_PROFILES = {"customer_operations": 2, "developer": 2, "billing": 2, "hosting": 1}
SELECTED_WORKFLOWS = {
    "customer_operations": ("customer_request_restore", "customer_claim_browser"),
    "developer": ("developer_request_restore", "developer_stage_browser"),
    "billing": ("billing_trial_enrollment",),
    "hosting": ("hosting_reservation_browser", "hosting_browser"),
}
COMMON = ("fixture_login", "rehearse", "measure_tenant_sessions", "measure", "browser_controls")


def fixture_paths(product):
    if product not in SUPPORT:
        raise ValueError("No reviewed installed operator fixture for this product")
    return tuple("scripts/independence/" + name + ".py"
                 for name in (*COMMON, *SUPPORT[product], "offline_operator_capsule"))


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


class InstalledOnly:
    def __init__(self, installed, product):
        self.installed = installed
        self.allowed = {"ithute_" + product, "ithute_shared"}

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
    from httpx import Client
    from scripts.independence.measure_tenant_sessions import _loopback

    with _loopback(app) as origin:
        with Client(base_url=origin, trust_env=False, follow_redirects=False, timeout=30) as client:
            yield client


def verify_loaded_modules(modules, installed, root, product):
    """Ensure all first-party and copied support modules came from the kit."""
    allowed = {"ithute_" + product, "ithute_shared"}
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


def run(product, installed, revision, expected_manifest):
    root = Path(__file__).resolve().parent
    installed = installed.resolve()
    if not sys.flags.isolated or sys.prefix == sys.base_prefix or not installed.is_relative_to(Path(sys.prefix).resolve()):
        raise RuntimeError("Expected an isolated wheel-only interpreter")
    verify_capsule(root, product, revision, expected_manifest)
    expected = {"ithute-" + product.replace("_", "-"), "ithute-shared"}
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

    selected = SELECTED_WORKFLOWS[product]
    # Run complete existing workflows, with their prior non-browser
    # assertions intact. Same installed product only; no sibling package.
    if product in {"customer_operations", "developer", "billing"}:
        fixture = sealed_module(selected[0])
        for secured in (False, True):
            fixture.run(secured, client_factory=actual_loopback)
        if product == "customer_operations":
            sealed_module(selected[1]).run(browser=False, client_factory=actual_loopback)
        elif product == "developer":
            # The disabled-stage fixture already uses actual loopback HTTP.
            sealed_module(selected[1]).run(browser=False)
    else:
        # Both disconnected reservation and cancellation already use actual
        # loopback HTTP and the same synthetic placement/plan contracts.
        for name in selected:
            sealed_module(name).run(browser=False)
    verify_loaded_modules(sys.modules, installed, root, product)
    print(json.dumps({"product": product, "security_modes": SECURITY_PROFILES[product],
                      "loopback_operator_workflow": True, "selected_workflows": selected,
                      "external_providers": 0,
                      "first_party": sorted(expected)}, sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise RuntimeError("Assertions and reviewed product, installation and revision required")
    run(sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4])
