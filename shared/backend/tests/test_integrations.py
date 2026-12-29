import asyncio
import unittest
from dataclasses import replace
from uuid import uuid4
from ithute_shared.integrations import Event, Integrations, Receipt, Result


class Contracts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.event = Event("office", "one", "imail", "document.saved", uuid4())
        self.routes = Integrations("office", timeout=0.1)

    async def test_opt_in(self):
        seen = []

        async def receive(event):
            seen.append(event)
            return Receipt(event, Result.ACCEPTED)

        self.assertIs(await self.routes.deliver(self.event), Result.DISABLED)
        self.routes.register("one", "imail", "document.saved", receive)
        with self.assertRaises(ValueError):
            self.routes.register("one", "imail", "document.saved", receive)
        for change in (
            dict(tenant="two"),
            dict(destination="other"),
            dict(topic="other"),
        ):
            self.assertIs(
                await self.routes.deliver(replace(self.event, **change)),
                Result.DISABLED,
            )
        self.assertIs(
            await self.routes.deliver(replace(self.event, product="other")),
            Result.REJECTED,
        )
        self.assertIs(await self.routes.deliver(self.event), Result.ACCEPTED)
        self.assertEqual(seen, [self.event])

    async def test_failures(self):
        async def receive(event):
            if mode == "timeout":
                await asyncio.sleep(10)
            if mode == "error":
                raise ConnectionError("private")
            if mode == "cancel":
                raise asyncio.CancelledError
            return Receipt(replace(event, identifier=uuid4()), Result.ACCEPTED)

        self.routes.register("one", "imail", "document.saved", receive)
        for mode in ("timeout", "error", "mismatch"):
            self.assertIs(
                await self.routes.deliver(self.event),
                Result.REJECTED if mode == "mismatch" else Result.RETRY,
            )
        mode = "cancel"
        with self.assertRaises(asyncio.CancelledError):
            await self.routes.deliver(self.event)

    def test_schema(self):
        for change in (
            dict(version=2),
            dict(version=True),
            dict(topic="../"),
            dict(tenant=""),
            dict(identifier="x"),
        ):
            with self.assertRaises(ValueError):
                replace(self.event, **change)

    def test_route_validation(self):
        async def receive(event):
            return Receipt(event, Result.ACCEPTED)

        for route in (
            ("", "imail", "ok"),
            ("one", "bad/name", "ok"),
            ("one", "imail", ""),
        ):
            with self.assertRaises(ValueError):
                self.routes.register(*route, receive)
        with self.assertRaises(ValueError):
            Integrations("", timeout=1)
