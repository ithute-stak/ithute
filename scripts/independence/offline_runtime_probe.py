"""Run an unpublished standalone product with only its declared base wheels.

No TestClient/HTTPX dependency is assumed. The default product factory has
no configured external services; the actual HTTP listener is disposable
loopback only. Do not pass a production configuration or an outside origin.
"""

from contextlib import contextmanager
from importlib import import_module
from importlib.machinery import PathFinder
import json
from pathlib import Path
import socket
import sys
from threading import Thread
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@contextmanager
def local_server(app):
    import uvicorn

    # Hold the ephemeral listener from selection until server shutdown.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=port, lifespan="on",
            log_level="warning", access_log=False,
        ))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.02)
            if not server.started or not thread.is_alive():
                raise RuntimeError("Disposable runtime did not start")
            origin = f"http://127.0.0.1:{port}"
            opener = build_opener(ProxyHandler({}), NoRedirect())

            def get(path):
                if not path.startswith("/") or path.startswith("//"):
                    raise ValueError("Only a local absolute path is allowed")
                try:
                    with opener.open(origin + path, timeout=10) as response:
                        return response.status, response.headers, response.read()
                except HTTPError as error:
                    with error:
                        return error.code, error.headers, error.read()

            yield get
        finally:
            server.should_exit = True
            thread.join(timeout=15)
            if thread.is_alive():
                raise RuntimeError("Disposable runtime did not stop")


def probe(product, installed, web):
    assert sys.flags.isolated and sys.prefix != sys.base_prefix

    class KitOnly:
        @staticmethod
        def find_spec(fullname, path, target=None):
            if path is None and (fullname == "ithute" or fullname.startswith("ithute_")):
                found = PathFinder.find_spec(fullname, [str(installed)])
                if found is None:
                    raise ImportError("Product requires an undeclared Ithute package")
                return found

    sys.meta_path.insert(0, KitOnly)
    module = import_module("ithute_" + product)
    assert Path(module.__file__).resolve().is_relative_to(installed.resolve())
    from fastapi.staticfiles import StaticFiles

    app = module.create_app()
    app.mount("/", StaticFiles(directory=web, html=True))
    with local_server(app) as get:
        for name in ("index.html", "flutter_bootstrap.js", "main.dart.js"):
            status, _, body = get("/" if name == "index.html" else "/" + name)
            assert status == 200 and body == (web / name).read_bytes()
        if product == "accounting":
            status, _, body = get("/health")
            assert status == 200 and json.loads(body) == {"status": "ok"}
            assert get("/api/v1/accounting/companies")[0] == 401
        elif product == "imail":
            from cryptography.fernet import Fernet
            from ithute_imail.standalone.runtime import MailboxArchive

            archive = MailboxArchive(Fernet.generate_key())
            assert archive.open("local", archive.seal("local", b"fixture")) == b"fixture"
        elif product == "office":
            from ithute_office.cloud import Snapshot

            for kind in ("docx", "xlsx", "pptx"):
                doc = Snapshot(
                    kind=kind, address="reader@example.invalid", previous=0,
                    scope="a" * 64, document="b" * 32, title="Fixture",
                    pages=[dict(title="Page", text="Local", cells={})],
                )
                assert Snapshot.model_validate_json(doc.model_dump_json()) == doc
        else:
            status, headers, _ = get(f"/api/v1/{product}/session")
            assert status == 401 and "no-store" in headers["cache-control"]
    print(product, "base-wheel-only real loopback API and compiled assets verified", flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise RuntimeError("Assertions and reviewed product, install and web paths required")
    probe(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
