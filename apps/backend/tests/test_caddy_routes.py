import pytest

from app.services import caddy_routes
from app.services.caddy_routes import CaddyRouteError


def test_render_route_accepts_public_http_origin():
    rendered = caddy_routes.render_route("app.example.com", "http://203.0.113.10:8080")
    assert "app.example.com {" in rendered
    assert "reverse_proxy http://203.0.113.10:8080" in rendered
    assert "Strict-Transport-Security" in rendered


def test_render_route_rejects_direct_private_origin():
    with pytest.raises(CaddyRouteError):
        caddy_routes.render_route("app.example.com", "http://127.0.0.1:8080")
    with pytest.raises(CaddyRouteError):
        caddy_routes.render_route("app.example.com", "http://169.254.169.254:80")


def test_render_route_rejects_caddy_injection_hostname():
    with pytest.raises(CaddyRouteError):
        caddy_routes.render_route("example.com { respond hacked }", "https://203.0.113.10")


def test_propagation_requires_expected_edge_ip(monkeypatch):
    monkeypatch.setattr(caddy_routes, "expected_edge_ips", lambda: {"203.0.113.20"})
    monkeypatch.setattr(caddy_routes, "resolve_hostname_ips", lambda _hostname: {"203.0.113.9"})
    pending = caddy_routes.propagation_state("app.example.com")
    assert pending["propagated"] is False

    monkeypatch.setattr(caddy_routes, "resolve_hostname_ips", lambda _hostname: {"203.0.113.9", "203.0.113.20"})
    ready = caddy_routes.propagation_state("app.example.com")
    assert ready["propagated"] is True
    assert ready["expected_ips"] == ["203.0.113.20"]


@pytest.mark.parametrize("wrapped", [True, False])
def test_load_only_native_caddy_config(monkeypatch, wrapped):
    config = {"apps": {"http": {"servers": {"srv0": {"listen": [":443"]}}}}}
    submitted = []
    def post(url, **kwargs):
        if "/adapt?" in url:
            body = {"result": config, "warnings": [{"message": "format"}]} if wrapped else config
            return caddy_routes.httpx.Response(200, json=body, request=caddy_routes.httpx.Request("POST", url))
        assert url.endswith("/load")
        submitted.append(kwargs["json"])
        return caddy_routes.httpx.Response(200, request=caddy_routes.httpx.Request("POST", url))
    monkeypatch.setattr(caddy_routes, "_base_caddyfile", lambda: "example.org {}")
    monkeypatch.setattr(caddy_routes.httpx, "post", post)
    caddy_routes.reload_caddy()
    assert submitted == [config]


def test_reject_empty_adaptation_before_load(monkeypatch):
    def post(url, **kwargs):
        assert "/adapt?" in url
        return caddy_routes.httpx.Response(200, json={"result": {}}, request=caddy_routes.httpx.Request("POST", url))
    monkeypatch.setattr(caddy_routes, "_base_caddyfile", lambda: "example.org {}")
    monkeypatch.setattr(caddy_routes.httpx, "post", post)
    with pytest.raises(CaddyRouteError):
        caddy_routes.reload_caddy()
