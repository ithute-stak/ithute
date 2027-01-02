"""Connection-free canonical profile review contract; not DB evidence."""
import importlib.util
from pathlib import Path
from unittest import TestCase
from uuid import uuid4

path = Path(__file__).resolve().parents[2]/"products/customer_operations/backend/src/ithute_customer_operations/profile_review_identity.py"
spec = importlib.util.spec_from_file_location("profile_review_identity",path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class ProfileReviewIdentity(TestCase):
    def test_exact_profile_state_and_null_are_bound(self):
        state = {"tenant_id":str(uuid4()), "actor_id":str(uuid4()), "profile_id":str(uuid4()),
                 "revision":2,"profile":{"city":"Maseru","phone":None}}
        token = m.review_token(state)
        self.assertEqual(token,m.review_token(dict(reversed(list(state.items())))))
        for key,value in (("tenant_id",str(uuid4())),("actor_id",str(uuid4())),("profile_id",None),
                          ("revision",3),("profile",{"city":"Maseru","phone":""})):
            self.assertNotEqual(token,m.review_token(dict(state,**{key:value})))
        self.assertNotEqual(m.request_digest(token,{"phone":None}),m.request_digest(token,{}))
        self.assertNotEqual(m.request_digest(token,{"phone":None}),m.request_digest(token,{"phone":""}))

    def test_record_reference_binds_actor_and_exact_result(self):
        tenant,actor,ref = [uuid4() for _ in range(3)]
        state = {"revision":1,"profile":{"city":"Hlotse"}}
        digest = m.request_digest("old",{"city":"Hlotse"})
        event = m.event_identity(tenant,actor,ref,digest,state)
        self.assertEqual(event,m.event_identity(tenant,actor,ref,digest,state))
        for args in ((uuid4(),actor,ref,digest,state),(tenant,uuid4(),ref,digest,state),
                     (tenant,actor,uuid4(),digest,state),(tenant,actor,ref,"changed",state),
                     (tenant,actor,ref,digest,dict(state,revision=2))):
            self.assertNotEqual(event,m.event_identity(*args))
