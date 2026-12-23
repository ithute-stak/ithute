"""Durable mailbox appearance. Browser sessions and account selectors can rotate."""

from typing import Literal

import redis
from fastapi import HTTPException, Response
from pydantic import BaseModel, ConfigDict, StrictBool

from app.services.webmail import _redis


class ThemeChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str
    theme: Literal["light", "dark", "system", "ithute"]
    initialize: bool = False


def appearance(
    response: Response,
    address: str,
    source: Literal["hosted", "external"],
    change: ThemeChange | None = None,
):
    response.headers["Cache-Control"] = "private, no-store"
    address = address.strip().lower()
    # Only the authenticated mailbox determines the key. Reject stale tabs.
    if change and change.address.strip().lower() != address:
        raise HTTPException(status_code=409, detail="Active mailbox changed")
    key = f"webmail:appearance:v1:{source}:{address}"
    try:
        store = _redis()
        if change:
            # A first-device import must never replace another device's choice.
            store.set(key, change.theme, nx=change.initialize)
        return {"address": address, "theme": store.get(key)}
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail="Theme sync unavailable") from exc


class SidebarChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str
    collapsed: StrictBool


def sidebar(
    response: Response,
    address: str,
    source: Literal["hosted", "external"],
    change: SidebarChange | None = None,
):
    response.headers["Cache-Control"] = "private, no-store"
    address = address.strip().lower()
    if change and change.address.strip().lower() != address:
        raise HTTPException(status_code=409, detail="Active mailbox changed")
    # Separate keys let older clients update the theme without resetting navigation.
    key = f"webmail:sidebar:v1:{source}:{address}"
    try:
        store = _redis()
        if change is not None:
            store.set(key, "1" if change.collapsed else "0")
            collapsed = change.collapsed
        else:
            value = store.get(key)
            collapsed = None if value is None else value == "1"
        return {"address": address, "collapsed": collapsed}
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail="Sidebar sync unavailable") from exc
