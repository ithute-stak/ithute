"""Bind the same settings endpoints to the appropriate mailbox resolver."""

from typing import Annotated

from fastapi import Cookie, Request, Response
from pydantic import BaseModel, Field

from ..errors import WebmailError
from .appearance import SidebarChange, ThemeChange


class WebmailSignature(BaseModel):
    html: str = Field(default="", max_length=20000)


class WebmailIdentity(BaseModel):
    display_name: str = Field(default="", max_length=255)


class ExternalSignature(BaseModel):
    html: str = Field(default="", max_length=20000)


class ExternalIdentity(BaseModel):
    display_name: str = Field(default="", max_length=255)


def register_hosted(
    router,
    *,
    cookie,
    appearance,
    sidebar,
    signature,
    save_signature,
    save_display_name,
    _failure,
    _scoped_credentials,
    display_name,
):
    @router.get("/appearance")
    def get_appearance(
        request: Request,
        response: Response,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = _scoped_credentials(request, token)
        return appearance(response, address, "hosted")

    @router.put("/appearance")
    def put_appearance(
        request: Request,
        response: Response,
        payload: ThemeChange,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = _scoped_credentials(request, token)
        return appearance(response, address, "hosted", payload)

    @router.get("/appearance/sidebar")
    def get_sidebar(
        request: Request,
        response: Response,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = _scoped_credentials(request, token)
        return sidebar(response, address, "hosted")

    @router.put("/appearance/sidebar")
    def put_sidebar(
        request: Request,
        response: Response,
        payload: SidebarChange,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = _scoped_credentials(request, token)
        return sidebar(response, address, "hosted", payload)

    @router.get("/identity")
    def get_identity(
        request: Request, token: Annotated[str | None, Cookie(alias=cookie)] = None
    ):
        address, _ = _scoped_credentials(request, token)
        try:
            return {"address": address, "display_name": display_name(address)}
        except WebmailError as exc:
            raise _failure(exc) from exc

    @router.put("/identity")
    def put_identity(
        request: Request,
        payload: WebmailIdentity,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = _scoped_credentials(request, token)
        try:
            result = save_display_name(address, payload.display_name)
            return {"address": address, **result}
        except WebmailError as exc:
            raise _failure(exc) from exc

    @router.get("/signature")
    def get_signature(
        request: Request, token: Annotated[str | None, Cookie(alias=cookie)] = None
    ):
        address, _ = _scoped_credentials(request, token)
        try:
            return {"html": signature(address)}
        except WebmailError as exc:
            raise _failure(exc) from exc

    @router.put("/signature")
    def put_signature(
        request: Request,
        payload: WebmailSignature,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address, _ = _scoped_credentials(request, token)
        try:
            return save_signature(address, payload.html)
        except WebmailError as exc:
            raise _failure(exc) from exc

    return (
        get_appearance,
        put_appearance,
        get_sidebar,
        put_sidebar,
        get_identity,
        put_identity,
        get_signature,
        put_signature,
    )


def register_external(
    router,
    *,
    cookie,
    appearance,
    sidebar,
    signature,
    save_signature,
    save_display_name,
    _failure,
    _address,
    _update_external_display_name,
):
    @router.put("/identity")
    def put_identity(
        payload: ExternalIdentity,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        token_value = token or ""
        address = _address(token_value)
        value = " ".join(payload.display_name.split())[:255]
        try:
            result = save_display_name(address, value)
            _update_external_display_name(token_value, address, value)
            return {"address": address, **result}
        except WebmailError as exc:
            raise _failure(exc) from exc

    @router.get("/appearance")
    def get_appearance(
        response: Response,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = _address(token)
        return appearance(response, address, "external")

    @router.put("/appearance")
    def put_appearance(
        response: Response,
        payload: ThemeChange,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = _address(token)
        return appearance(response, address, "external", payload)

    @router.get("/appearance/sidebar")
    def get_sidebar(
        response: Response,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = _address(token)
        return sidebar(response, address, "external")

    @router.put("/appearance/sidebar")
    def put_sidebar(
        response: Response,
        payload: SidebarChange,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = _address(token)
        return sidebar(response, address, "external", payload)

    @router.get("/signature")
    def get_signature(
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = _address(token)
        try:
            return {"html": signature(address)}
        except WebmailError as exc:
            raise _failure(exc) from exc

    @router.put("/signature")
    def put_signature(
        payload: ExternalSignature,
        token: Annotated[str | None, Cookie(alias=cookie)] = None,
    ):
        address = _address(token)
        try:
            return save_signature(address, payload.html)
        except WebmailError as exc:
            raise _failure(exc) from exc

    return (
        put_identity,
        get_appearance,
        put_appearance,
        get_sidebar,
        put_sidebar,
        get_signature,
        put_signature,
    )


def register_external_identity(router, *, cookie, config_for):
    @router.get("/identity")
    def identity(token: Annotated[str | None, Cookie(alias=cookie)] = None):
        config = config_for(token)
        return {
            "address": config.address,
            "display_name": config.display_name,
            "provider": "external",
            "imap_host": config.imap_host,
            "smtp_host": config.smtp_host,
        }

    return identity
