import json
import unittest
from copy import deepcopy
from scripts.independence.authority_inventory_delta import CORE,CONTROLS,review


class AuthorityInventoryTest(unittest.TestCase):
    def setUp(self):
        def row(**v):return json.dumps(v,sort_keys=True)
        self.row=row
        self.states={"one":True,"paused":False}
        self.before={("product_login",n):[row(evidence=n)] for n in CORE|CONTROLS|{"account_tickets"}}
        for n in ("sessions","flows","security_devices"):
            self.before["product_login",n]=[]
        self.before["product_login","deployment"]=[row(product="identity")]
        self.before["product_login","organisations"]=[row(tenant=t,active=a) for t,a in self.states.items()]
        self.before["product_login","security_factors"]=[row(account="one",reference="fixture",last_step=1,failures=0,retry=0)]
        self.before["product_login","security_events"]=[row(id=1,actor="owner")]
        self.after=deepcopy(self.before)
    def verify(self):
        return review(self.before,self.after,"identity",secured=True,lifecycle=True,tenant_states=self.states)
    def test_exact(self):
        self.assertEqual(self.verify(),11)
    def test_registry_missing(self):
        del self.after["product_login","organisations"]
        with self.assertRaises(ValueError):self.verify()
    def test_paused_reactivated(self):
        self.after["product_login","organisations"][-1]=self.row(tenant="paused",active=True)
        with self.assertRaises(ValueError):self.verify()
    def test_stale_device(self):
        self.after["product_login","security_devices"]=[self.row(id="fixture")]
        with self.assertRaises(ValueError):self.verify()
    def test_stale_flow(self):
        self.after["product_login","flows"]=[self.row(id="fixture")]
        with self.assertRaises(ValueError):self.verify()
    def test_ticket_drift(self):
        self.after["product_login","account_tickets"]=[]
        with self.assertRaises(ValueError):self.verify()
    def test_factor_rewind(self):
        self.after["product_login","security_factors"]=[self.row(account="one",reference="fixture",last_step=0,failures=0,retry=0)]
        with self.assertRaises(ValueError):self.verify()
    def test_event_changed(self):
        self.after["product_login","security_events"]=[self.row(id=1,actor="other")]
        with self.assertRaises(ValueError):self.verify()
