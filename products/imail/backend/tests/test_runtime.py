"""Lifecycle and account-scoped events without an Ithute application."""

import asyncio
import unittest
from unittest.mock import Mock

from fastapi import HTTPException, Request, Response
from ithute_imail.workflows import MailEvents, lifespan_for


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.resolve = Mock(return_value=("selected@example.test", "secret"))
        self.publish = Mock()
        self.events = MailEvents("mail", self.resolve, self.publish)
        self.request = Request(dict(
            type="http", method="PATCH", path="/api/v1/webmail/messages/42",
            headers=[(b"cookie", b"mail=primary"), (b"x-imail-account-id", b"other")],
        ))

    async def test_only_selected_address_receives_change(self):
        await self.events.after_response(self.request, Response())
        self.resolve.assert_called_once_with(self.request, "primary")
        self.publish.assert_called_once_with(
            "selected@example.test", "mailbox.changed",
            {"source": "webmail", "method": "PATCH", "path": "/messages/42"},
        )

    async def test_rejected_selection_never_publishes_to_primary(self):
        self.resolve.side_effect = HTTPException(403)
        await self.events.after_response(self.request, Response())
        self.resolve.assert_called_once()
        self.publish.assert_not_called()

    async def test_errors_and_reads_skip_resolution(self):
        await self.events.after_response(self.request, Response(status_code=400))
        self.request.scope["method"] = "GET"
        await self.events.after_response(self.request, Response())
        self.resolve.assert_not_called()

    async def test_optional_checkout_disabled(self):
        worker = Mock()
        async with lifespan_for(checkout_worker=worker, checkout_enabled=lambda: False)(None):
            worker.assert_not_called()

    async def test_shutdown_on_application_error(self):
        ready = asyncio.Event()
        stopped = []

        async def worker():
            try:
                ready.set()
                await asyncio.Future()
            finally:
                stopped.append("checkout")

        lifespan = lifespan_for(
            checkout_worker=worker, checkout_enabled=lambda: True,
            start_scheduler=lambda: lambda: stopped.append("scheduler"),
        )
        with self.assertRaisesRegex(RuntimeError, "shutdown"):
            async with lifespan(None):
                await asyncio.wait_for(ready.wait(), timeout=2)
                raise RuntimeError("shutdown")
        self.assertEqual(stopped, ["checkout", "scheduler"])


class OptionalProductTests(unittest.TestCase):
    def test_documents_register_without_accounting_or_checkout(self):
        from types import SimpleNamespace

        from fastapi import APIRouter
        from ithute_imail.business import archive, documents, payroll, reminders, reports
        from ithute_imail.workflows import bind_business_routes

        router = APIRouter()
        routes = bind_business_routes(
            router=router,
            settings=SimpleNamespace(webmail_session_cookie_name="mail"),
            _scoped_credentials=Mock(),
            decorate_first_contact_html=Mock(),
            decorate_first_contact_text=Mock(),
            get_db=lambda: None,
            imail_archive=archive,
            imail_payroll_report=payroll,
            imail_reminders=reminders,
            imail_reports=reports,
            ithute_docs=documents,
            prepare_first_contact=Mock(),
            record_successful_send=Mock(),
            send_rich_message=Mock(),
        )
        self.assertIsNone(routes.invoice_checkout)
        self.assertIsNone(routes.accounts_report)
        paths = {route.path for route in router.routes}
        self.assertIn("/business-documents/draft", paths)
        self.assertFalse(any("/ipay" in p or "/accounts" in p for p in paths))
