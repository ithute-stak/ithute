"""Connection-free reviewed conversation contract; does not stand in for PostgreSQL."""
import importlib.util
from pathlib import Path
import unittest
from uuid import uuid4


def load_module():
    path = Path(__file__).resolve().parents[2] / "products/customer_operations/backend/src/ithute_customer_operations/ticket_conversation.py"
    spec = importlib.util.spec_from_file_location("ticket_conversation_identity", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m = load_module()


class ConversationIdentity(unittest.TestCase):
    def test_only_requester_or_licensed_assigned_staff(self):
        customer, staff, other = uuid4(), uuid4(), uuid4()
        self.assertEqual(m.role_for(customer, staff, customer, False), "customer")
        self.assertEqual(m.role_for(customer, customer, customer, True), "customer")
        self.assertEqual(m.role_for(customer, staff, staff, True), "platform")
        self.assertIsNone(m.role_for(customer, staff, staff, False))
        self.assertIsNone(m.role_for(customer, staff, other, True))
        self.assertIsNone(m.role_for(customer, None, staff, True))

    def test_allowed_transitions(self):
        for state in ("open","pending_customer","in_progress"):
            self.assertEqual(m.permitted_actions("customer",state),("reply",))
            self.assertEqual(m.permitted_actions("platform",state),("reply","resolve"))
        self.assertEqual(m.permitted_actions("customer","resolved"),("reopen",))
        for role in ("customer","platform",None):
            self.assertEqual(m.permitted_actions(role,"closed"),())
        self.assertEqual(m.permitted_actions("platform","resolved"),())
        for role, action, status in (("customer","reply","open"),("platform","reply","pending_customer"),
                ("platform","resolve","resolved"),("customer","reopen","open")):
            self.assertEqual(m.result_status(role,action),status)
        for role, action in (("customer","resolve"),("platform","reopen"),("unknown","reply")):
            with self.assertRaises(ValueError):
                m.result_status(role,action)

    def test_reference_scopes_and_exact_audit_content(self):
        ticket, tenant, actor, ref = [uuid4() for _ in range(4)]
        key=m.message_identity(ticket,tenant,actor,ref)
        self.assertEqual(key,m.message_identity(ticket,tenant,actor,ref))
        for i in range(4):
            changed=[ticket,tenant,actor,ref]
            changed[i]=uuid4()
            self.assertNotEqual(key,m.message_identity(*changed))
        self.assertEqual(key.version,5)
        audit=m.audit_identity(key,"platform","reply","Réponse synthétique")
        for role, action, body in (("customer","reply","Réponse synthétique"),("platform","resolve","Réponse synthétique"),
                                   ("platform","reply","Réponse synthétique!")):
            self.assertNotEqual(audit,m.audit_identity(key,role,action,body))
        self.assertEqual(audit,m.audit_identity(key,"platform","reply","Réponse synthétique"))

    def test_review_digest_canonical_and_every_dimension_changes(self):
        actor=uuid4()
        ticket={"id":"fixture","status":"open"}
        info={"latest":[{"body":"exact"}],"count":1}
        digest=m.review_token(ticket,"customer",actor,3,info)
        self.assertEqual(digest,m.review_token(dict(reversed(list(ticket.items()))),"customer",actor,3,
                                              dict(reversed(list(info.items())))))
        self.assertRegex(digest,r"^[a-f0-9]{64}$")
        for args in ((dict(ticket,status="resolved"),"customer",actor,3,info),
                     (ticket,"platform",actor,3,info),(ticket,"customer",uuid4(),3,info),
                     (ticket,"customer",actor,4,info),(ticket,"customer",actor,3,dict(info,count=2)),
                     (ticket,"customer",actor,3,dict(info,latest=[{"body":"different"}]))):
            self.assertNotEqual(digest,m.review_token(*args))


if __name__ == "__main__":
    unittest.main()
