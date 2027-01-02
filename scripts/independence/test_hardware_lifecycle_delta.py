"""Pure negative/positive complete synthetic row reconciliation."""
import copy
import json
import unittest

from scripts.independence.hardware_lifecycle_delta import exact_state


def row(**values):
    return json.dumps(values, sort_keys=True)


class HardwareLifecycleDeltaTests(unittest.TestCase):
    def setUp(self):
        self.before = {
            ("hardware","accounts"):[row(tenant_id="tenant"),row(tenant_id="foreign")],
            ("hardware","equipment"):[
                row(id="main",tenant_id="tenant",retired=False,maintenance_until=None,name="Main"),
                row(id="idle",tenant_id="tenant",retired=False,maintenance_until=None,name="Idle"),
                row(id="sibling",tenant_id="foreign",retired=False,maintenance_until=None,name="Peer")],
            ("hardware","incidents"):[row(id="alert",equipment_id="main",acknowledged_by=None,
                                            suppressed=False,severity="critical",opened=10,resolved=None)],
            ("hardware","readings"):[row(id="reading",equipment_id="main",payload={"temp":91})],
            ("hardware","audit"):[row(id="prior",action="collect",equipment_id="main",
                                       reference="reading",actor="operator")],
        }
        self.after=copy.deepcopy(self.before)
        self.after["hardware","equipment"][1]=row(id="idle",tenant_id="tenant",retired=True,
                                                   maintenance_until=None,name="Idle")
        self.after["hardware","incidents"][0]=row(id="alert",equipment_id="main",
                    acknowledged_by="reviewer",suppressed=False,severity="critical",opened=10,resolved=None)
        self.after["hardware","audit"] += [
            row(id="start",action="maintenance",equipment_id="main",reference="main",actor="operator"),
            row(id="clear",action="maintenance",equipment_id="main",reference="main",actor="operator"),
            row(id="ack",action="acknowledge",equipment_id="main",reference="alert",actor="reviewer"),
            row(id="retire",action="retire",equipment_id="idle",reference="idle",actor="reviewer")]

    def check(self, after):
        return exact_state(self.before,after,"main","idle","alert","reviewer","operator","reviewer")

    def test_exact_lifecycle(self):
        self.assertEqual({r["id"] for r in self.check(self.after)},{"start","clear","ack","retire"})

    def test_unrelated_rows_or_audit_drift_rejected(self):
        mutations=(
            (("hardware","equipment"),2,row(id="sibling",tenant_id="foreign",retired=True,
                                             maintenance_until=None,name="Peer")),
            (("hardware","readings"),0,row(id="reading",equipment_id="main",payload={"temp":90})),
            (("hardware","incidents"),0,row(id="alert",equipment_id="main",acknowledged_by="operator",
                                             suppressed=False,severity="critical",opened=10,resolved=None)),
            (("hardware","audit"),0,row(id="prior",action="collect",equipment_id="main",
                                         reference="reading",actor="reviewer")),
            (("hardware","audit"),4,row(id="retire",action="retire",equipment_id="idle",
                                         reference="main",actor="reviewer")),
        )
        for table,index,value in mutations:
            with self.subTest(table=table,index=index):
                after=copy.deepcopy(self.after);after[table][index]=value
                with self.assertRaises((AssertionError,ValueError)):
                    self.check(after)
        after=copy.deepcopy(self.after);after["hardware","audit"].append(after["hardware","audit"][-1])
        with self.assertRaises(ValueError):
            self.check(after)
