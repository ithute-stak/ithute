"""Compare both assemblies without starting any services."""

from dataclasses import replace

from app.main import app
from app.services.mail_runtime import mail_backend


def test_dedicated_mail_preserves_the_integrated_contract():
    reference = app.openapi()
    dedicated = mail_backend.create_app(configure_security=lambda _: None).openapi()
    assert dedicated["paths"] == {
        path: operations
        for path, operations in reference["paths"].items()
        if path.startswith("/api/v1/webmail/")
    }
    for name, schema in dedicated["components"]["schemas"].items():
        assert schema == reference["components"]["schemas"][name]


def test_without_office_only_office_routes_are_removed():
    backend = replace(
        mail_backend, routers=replace(mail_backend.routers, office_cloud=None)
    )
    dedicated = backend.create_app(configure_security=lambda _: None).openapi()
    reference = app.openapi()
    assert dedicated["paths"] == {
        path: operations
        for path, operations in reference["paths"].items()
        if path.startswith("/api/v1/webmail/")
        and "/office/" not in path
        and not path.endswith("/office")
    }
    for name, schema in dedicated["components"]["schemas"].items():
        assert schema == reference["components"]["schemas"][name]
