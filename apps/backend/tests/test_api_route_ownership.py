from fastapi.routing import iter_route_contexts


def _matching_routes(app, method: str, path: str):
    return [
        route
        for route in iter_route_contexts(app.routes)
        if route.path == path
        and method.upper() in (route.methods or set())
    ]


def _assert_owner(app, method: str, path: str, module: str):
    matches = _matching_routes(app, method, path)
    assert len(matches) == 1, (
        f"{method} {path} must have exactly one handler; "
        f"found {[getattr(route.endpoint, '__module__', '?') for route in matches]}"
    )
    assert matches[0].endpoint.__module__ == module


def test_canonical_pricing_and_plan_route_ownership(client):
    app = client.app
    _assert_owner(app, "GET", "/api/v1/public/pricing", "app.api.v1.canonical_pricing")
    _assert_owner(app, "GET", "/api/v1/platform/billing/plans", "app.api.v1.plan_admin")
    _assert_owner(app, "POST", "/api/v1/platform/billing/plans", "app.api.v1.plan_admin")
    _assert_owner(app, "PATCH", "/api/v1/platform/billing/plans/{plan_id}", "app.api.v1.plan_admin")


def test_external_webmail_route_ownership(client):
    app = client.app
    _assert_owner(app, "POST", "/api/v1/webmail/external/session", "ithute_imail.external.automatic")
    _assert_owner(app, "GET", "/api/v1/webmail/external/folder-counts", "ithute_imail.external.counts")
    _assert_owner(app, "POST", "/api/v1/webmail/external/send", "ithute_imail.external.aliases")
    _assert_owner(app, "POST", "/api/v1/webmail/external/drafts", "ithute_imail.external.aliases")


def test_office_and_ledger_routes_coexist(client):
    for prefix in ("webmail/office", "webmail/external/office"):
        for action in ("list", "history", "open", "save", "remove"):
            _assert_owner(client.app, "POST", f"/api/v1/{prefix}/{action}", "ithute_office.cloud.routes")
    for method in ("GET", "POST"):
        _assert_owner(client.app, method, "/api/v1/finance/general-ledger/accounts", "app.api.v1.general_ledger")


def test_imail_settings_route_ownership(client):
    for prefix in ("webmail", "webmail/external"):
        for path in ("appearance", "appearance/sidebar", "identity", "signature"):
            for method in ("GET", "PUT"):
                _assert_owner(client.app, method, f"/api/v1/{prefix}/{path}", "ithute_imail.settings.routes")
    owner = "ithute_imail.settings.personalisation"
    for collection, identifier in (("signatures", "signature_id"), ("templates", "template_id")):
        path = f"/api/v1/webmail/compose-{collection}"
        for method in ("GET", "POST"):
            _assert_owner(client.app, method, path, owner)
        for method in ("PUT", "DELETE"):
            _assert_owner(client.app, method, f"{path}/{{{identifier}}}", owner)


def test_mail_workflows_are_product_owned(client):
    routes = [route for route in iter_route_contexts(client.app.routes)
              if route.path.startswith("/api/v1/webmail/") and route.methods]
    assert routes
    for route in routes:
        expected = ("ithute_office." if route.path.startswith((
            "/api/v1/webmail/office/", "/api/v1/webmail/external/office/"
        )) else "ithute_imail.")
        assert route.endpoint.__module__.startswith(expected), route.path
