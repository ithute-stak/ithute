"""Optional v1 event references. No implicit provider discovery or payload transfer."""

import asyncio
from dataclasses import dataclass
from enum import Enum
from inspect import iscoroutinefunction
from re import fullmatch
from uuid import UUID


def _name(value):
    return (
        type(value) is str and fullmatch(r"[a-z][a-z0-9_.-]{0,95}", value) is not None
    )


def _tenant(value):
    return type(value) is str and fullmatch(r"[A-Za-z0-9_.-]{1,128}", value) is not None


class Result(Enum):
    ACCEPTED = "accepted"
    RETRY = "retry"
    DISABLED = "disabled"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Event:
    product: str
    tenant: str
    destination: str
    topic: str
    identifier: UUID
    version: int = 1

    def __post_init__(self):
        for name in (self.product, self.destination, self.topic):
            if not _name(name):
                raise ValueError("Invalid integration name")
        if (
            not _tenant(self.tenant)
            or type(self.identifier) is not UUID
            or self.identifier.int == 0
            or type(self.version) is not int
            or self.version != 1
        ):
            raise ValueError("Invalid event scope or version")


@dataclass(frozen=True)
class Receipt:
    event: Event
    result: Result


class Integrations:
    """Register trusted async adapters per tenant, destination and topic."""

    def __init__(self, product, *, timeout):
        if type(timeout) not in (int, float) or not 0 < timeout <= 60:
            raise ValueError("Invalid integration timeout")
        if not _name(product):
            raise ValueError("Invalid integration product")
        self.product = product
        self.timeout = timeout
        self._routes = {}

    def register(self, tenant, destination, topic, adapter):
        if not _tenant(tenant) or not _name(destination) or not _name(topic):
            raise ValueError("Invalid integration route")
        if not iscoroutinefunction(adapter):
            raise ValueError("Async adapter required")
        route = (tenant, destination, topic)
        if route in self._routes:
            raise ValueError("Duplicate integration")
        self._routes[route] = adapter

    async def deliver(self, event):
        if type(event) is not Event or event.product != self.product:
            return Result.REJECTED
        adapter = self._routes.get((event.tenant, event.destination, event.topic))
        if adapter is None:
            return Result.DISABLED
        try:
            reply = await asyncio.wait_for(adapter(event), self.timeout)
        except Exception:
            # No secrets or exception details in retry state. Cancellation propagates.
            return Result.RETRY
        if (
            type(reply) is not Receipt
            or type(reply.event) is not Event
            or reply.event != event
            or type(reply.result) is not Result
        ):
            return Result.REJECTED
        return reply.result
