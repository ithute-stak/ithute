"""The product migration must not rename generated client types."""

from app.main import app


def test_business_request_components_keep_public_names():
    schema = app.openapi()
    models = schema["components"]["schemas"]
    prefix = "#/components/schemas/app__services__"
    for route, name in {
        "draft": "ithute_docs__Document",
        "render": "ithute_docs__Document",
        "reports": "imail_reports__Selection",
        "payslips/report": "imail_payroll_report__Selection",
        "accounts/entries": "imail_accounting__Entry",
    }.items():
        operation = schema["paths"]["/api/v1/webmail/business-documents/" + route][
            "post"
        ]
        body = operation["requestBody"]["content"]["application/json"]["schema"]
        assert body["$ref"] == prefix + name
        assert "app__services__" + name in models

    lines = models["app__services__ithute_docs__Document"]["properties"]["items"]
    assert lines["items"]["$ref"] == prefix + "ithute_docs__Line"
    assert "app__services__ithute_docs__Line" in models
    assert app.openapi() == schema
