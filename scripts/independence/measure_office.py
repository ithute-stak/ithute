"""Measure two full encrypted libraries in disposable PostgreSQL using local actors."""

from contextlib import ExitStack
import json
import secrets
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

from ithute_office.cloud.store import KEEP, MAX_DOCUMENTS
from ithute_shared.login import ProductLogin, initialize

from .measure import summarize
from .measure_workflows import office_fixture, sample
from .rehearse import disposable, elapsed


def exercise(engine):
    tenants = (uuid4(), uuid4())
    subject = str(uuid4())
    initialize(engine, "office")
    login = ProductLogin("office", engine)
    app, bodies = office_fixture(login, engine, *tenants, subject)
    root = "/api/v1/office/documents/"
    library = dict(address=bodies[0]["address"], kind="docx")
    documents = [bodies[0]["document"]] + [
        uuid4().hex for _ in range(MAX_DOCUMENTS - 1)
    ]
    tokens = []
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app)) for _ in range(4)]
        for index, tenant in enumerate(tenants):
            name = "reader@example.invalid"
            password = secrets.token_urlsafe(28)
            login.provision(
                str(tenant), subject, name, ["office.documents"], password=password
            )
            token = login.local(str(tenant), name, password)["token"]
            tokens.append(token)
            for client in clients[index::2]:
                client.headers["Authorization"] = "Bearer " + token

        def save(index, document, previous, expected=200):
            result = clients[index].post(
                root + "save",
                json=dict(
                    **library,
                    document=document,
                    scope=bodies[index]["scope"],
                    previous=previous,
                    title=f"Owner {index} revision {previous + 1}",
                    pages=[dict(title="Fixture", text=document, cells={})],
                ),
            )
            assert result.status_code == expected
            if expected == 200:
                assert result.json()["revision"] == previous + 1

        for index, body in enumerate(bodies):
            for document in documents:
                start = body["revision"] if document == body["document"] else 0
                for previous in range(start, KEEP):
                    save(index, document, previous)
            save(index, uuid4().hex, 0, 507)
            save(index, documents[-1], KEEP - 1)  # replay at quota
            assert (
                clients[index].post(root + "open", json=bodies[1 - index]).status_code
                == 403
            )

        expected = set(documents)

        def read(lane):
            start = perf_counter()
            response = clients[lane].post(root + "list", json=library)
            duration = elapsed(start)
            index = lane % 2
            assert response.status_code == 200
            assert "no-store" in response.headers["cache-control"]
            data = response.json()
            assert data["scope"] == bodies[index]["scope"] and data["kind"] == "docx"
            rows = data["items"]
            assert len(rows) == MAX_DOCUMENTS
            assert {item["document"] for item in rows} == expected
            assert all(
                item["revision"] == KEEP
                and item["title"] == f"Owner {index} revision {KEEP}"
                and "pages" not in item
                for item in rows
            )
            return duration

        serial, parallel = sample(read, sustained=True)
        login.logout(tokens[0])
        assert clients[0].post(root + "list", json=library).status_code == 401
        read(1)
        login.logout(tokens[1])
        assert clients[1].post(root + "list", json=library).status_code == 401
        return dict(
            product="office",
            resource="documents/list",
            owners=len(tenants),
            documents_per_owner=MAX_DOCUMENTS,
            revisions_per_document=KEEP,
            serial=summarize(serial),
            parallel=summarize(parallel),
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with disposable() as (fresh, _):
        engine = fresh("office_libraries")
        try:
            print(json.dumps(exercise(engine)))
        finally:
            engine.dispose()
