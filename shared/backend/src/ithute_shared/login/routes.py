from threading import BoundedSemaphore
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.concurrency import run_in_threadpool
from . import ProductLogin
from ..security import device_type


def install(app, access, login: ProductLogin):
    if access.product != login.product:
        raise ValueError("Wrong product login")
    prefix = f"/api/v1/{access.product}/auth"
    headers = {"Cache-Control": "private, no-store"}
    capacity = BoundedSemaphore(2)

    from .profile import install as install_profile

    install_profile(app, access, login)

    if login.security:
        from ..security.routes import install as install_controls

        install_controls(app, access, login)

    @app.get(prefix + "/methods")
    def methods():
        return JSONResponse(
            {
                "local": True,
                **(
                    {"lifecycle": True}
                    if getattr(app.state, "account_lifecycle", {}).get(login.product)
                    is login
                    else {}
                ),
                "security": login.security is not None,
                "sso": login.identity is not None,
            },
            headers=headers,
        )

    @app.post(prefix + "/login")
    async def local(request: Request):
        # Parse manually so validation responses never echo passwords.
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "JSON required", headers=headers)
        if not capacity.acquire(blocking=False):
            raise HTTPException(429, "Sign-in busy", headers=headers)
        try:
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 4096:
                    raise ValueError()
                raw.extend(chunk)
            import json

            data = json.loads(raw)
            if (
                not isinstance(data, dict)
                or (set(data) - {"code"}) != {"tenant", "username", "password"}
                or not all(
                    isinstance(v, str) and 0 < len(v) <= 256 and "\x00" not in v
                    for v in data.values()
                )
            ):
                raise ValueError()
            result = await run_in_threadpool(
                login.local,
                data["tenant"],
                data["username"],
                data["password"],
                code=data.get("code"),
                device=device_type(request),
            )
        except (ValueError, TypeError, RecursionError):
            result = None
        finally:
            capacity.release()
        if not result:
            raise HTTPException(401, "Sign-in failed", headers=headers)
        return JSONResponse(result, headers=headers)

    @app.post(prefix + "/logout")
    def logout(request: Request, session=Depends(access.authenticate)):
        token = request.headers["authorization"].partition(" ")[2]
        if not token.startswith(login.prefix):
            raise HTTPException(403, "Use the original provider", headers=headers)
        login.logout(token)
        return JSONResponse({"revoked": True}, headers=headers)

    if login.identity:
        from .oidc import install as install_identity

        install_identity(app, login, prefix + "/sso")
