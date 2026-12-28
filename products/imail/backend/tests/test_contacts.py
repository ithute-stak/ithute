import unittest
from unittest.mock import Mock

from ithute_imail.contacts import ContactHandlers, ContactStore


class ContactTests(unittest.TestCase):
    def test_learning_and_mailbox_isolation(self):
        db = Mock()
        hashes = {}
        db.hget.side_effect = lambda key, field: hashes.get(key, {}).get(field)
        db.hset.side_effect = lambda key, field, value: hashes.setdefault(
            key, {}
        ).update({field: value})
        db.hgetall.side_effect = lambda key: hashes.get(key, {})
        service = ContactStore(lambda: db)
        owner = "owner@gmail.com"
        service.save_contact(owner, "client@example.org", "Manual")
        service.learn_contacts_from_headers(
            owner, ["Changed <client@example.org>", owner], "incoming"
        )
        (result,) = service.contacts(owner, "MANUAL")
        self.assertEqual(result["name"], "Manual")
        self.assertEqual(result["sources"], ["incoming", "manual"])
        self.assertEqual(result["interactions"], 2)
        self.assertEqual(service.contacts("other@gmail.com"), [])
        self.assertEqual(service.shared_contacts(owner), [])
        with self.assertRaises(RuntimeError):
            service.send_internal_chat(owner, "client@example.org", "private")

    def test_order(self):
        store = Mock()
        store.contacts.return_value = [
            {"email": "frequent@example.org", "interactions": 12},
            {"email": "active@example.org"},
            {"email": "pinned@example.org", "pinned": True},
        ]
        store.contact_presence.return_value = {"active@example.org": True}
        handlers = ContactHandlers(store, Mock(), Mock())
        items = handlers.business_contacts("owner@example.org", 2)["items"]
        self.assertEqual(
            [item["email"] for item in items],
            ["pinned@example.org", "active@example.org"],
        )

    def test_history_and_document_navigation(self):
        store = Mock()
        store.contacts.return_value = []
        store.contact_presence.return_value = {}
        folders = Mock(return_value=[{"name": "Inbox"}, {"name": "Sent Items"}])
        messages = Mock(
            side_effect=lambda *_, folder, **kwargs: {
                "items": [
                    {
                        "uid": "1",
                        "date": "2026-12-01" if folder == "Inbox" else "2026-12-02",
                        "attachments": [{"filename": "test.pdf"}],
                    }
                ]
            }
        )
        handlers = ContactHandlers(store, folders, messages)
        owner, peer = "owner@example.org", "client@example.net"
        page = handlers.conversation(owner, "test", peer, 1)
        self.assertEqual(page["items"][0]["folder"], "Sent Items")
        self.assertNotIn("direction", page["items"][0])
        rows = handlers.conversation_rows(owner, "test", peer)
        result = handlers.workspace(owner, peer, rows)
        self.assertEqual(result["documents"][0]["message_uid"], "1")
        self.assertEqual(result["documents"][0]["direction"], "outgoing")
        self.assertFalse(result["overview"]["internal_chat"])
        store.internal_chat_messages.assert_not_called()

    def test_standalone_router_contract(self):
        from fastapi import APIRouter
        from ithute_imail import create_app
        from ithute_imail.contacts import (
            register_external_contacts,
            register_hosted_contacts,
        )

        app = create_app()
        hosted = APIRouter(prefix="/webmail")
        external = APIRouter(prefix="/webmail/external")
        db = Mock()
        db.hgetall.return_value = {}
        store = ContactStore(lambda: db)
        identity = Mock(return_value=("me@example.org", "test"))
        routes = register_hosted_contacts(
            hosted,
            contact_handlers=ContactHandlers(store, Mock(), Mock()),
            cookie="example_session",
            credentials=identity,
            address_type=str,
            failure=Mock(),
        )
        register_external_contacts(
            external,
            store=store,
            cookie="external_session",
            address_for=Mock(),
            failure=Mock(),
        )
        app.include_router(hosted)
        app.include_router(external)
        self.assertEqual(routes.get_contacts(None, "peer", "test"), {"items": []})
        identity.assert_called_once_with(None, "test")
        paths = app.openapi()["paths"]
        self.assertEqual(sum(len(methods) for methods in paths.values()), 13)
        self.assertIn("post", paths["/webmail/external/contacts"])
        self.assertIn("get", paths["/webmail/business-workspace"])
