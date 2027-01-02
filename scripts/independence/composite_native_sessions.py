"""Native HTTP lifecycle assertions for disposable independently restored actors.

No passwords/tokens are included in reports. The client is created by the
fixture with numeric loopback only, no proxies or redirects; the actual
authority, clock and actor inventory remain owned by that fixture.
"""
from urllib.parse import urlsplit


def require_loopback_origin(origin):
    parsed = urlsplit(origin)
    if ((parsed.scheme, parsed.hostname) != ("http", "127.0.0.1")
            or not parsed.port or parsed.username is not None
            or parsed.password is not None or parsed.path
            or parsed.query or parsed.fragment):
        raise ValueError("Disposable numeric loopback origin required")


class NativeRestoredSessions:
    def __init__(self, product, client, resolve, event):
        self.root = "/api/v1/" + product
        self.product, self.client = product, client
        self.resolve, self.event = resolve, event

    def _headers(self, token):
        return {"Authorization": "Bearer " + token}

    def logout(self, actor):
        token = actor.token
        headers = self._headers(token)
        reply = self.client.post(self.root + "/auth/logout", headers=headers)
        assert reply.status_code == 200 and reply.json() == {"revoked": True}
        assert "no-store" in reply.headers["Cache-Control"]
        assert self.resolve(token) is None
        denied = self.client.get(self.root + "/session", headers=headers)
        assert denied.status_code == 401 and "no-store" in denied.headers["Cache-Control"]
        self.event(actor, "session.logout")

    def sign_in(self, actor, *, code=None):
        payload = {"tenant": actor.tenant, "username": actor.username,
                   "password": actor.password}
        url = self.root + "/auth/login"
        if code is not None:
            assert self.client.post(url, json=payload).status_code == 401
            payload["code"] = code
        reply = self.client.post(url, json=payload)
        assert reply.status_code == 200, reply.status_code
        assert "no-store" in reply.headers["Cache-Control"]
        body = reply.json()
        token = body["token"]
        assert isinstance(token, str) and token and token != actor.token
        # Register immediately so the owning fixture can retire even an
        # unexpectedly malformed session during exception cleanup.
        actor.token = token
        grant = self.resolve(token)
        assert grant and (grant.product, grant.tenant, grant.subject, grant.permissions) == (
            self.product, actor.tenant, actor.subject, actor.rights)
        assert body["expires_at"] == grant.expires_at
        self.event(actor, "login.password")
        if code is not None:
            assert self.client.post(url, json=payload).status_code == 401
            assert self.resolve(token) == grant
            self.event(actor, "factor.failed")
        state = self.client.get(self.root + "/session", headers=self._headers(token))
        assert state.status_code == 200 and "no-store" in state.headers["Cache-Control"]
        data = state.json()
        assert (data["product"], data["tenant"], data["subject"], data["permissions"],
                data["expires_at"]) == (
            self.product, actor.tenant, actor.subject, sorted(actor.rights), grant.expires_at)
        return token
