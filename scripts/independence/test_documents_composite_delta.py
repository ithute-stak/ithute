from copy import deepcopy
import json
import unittest
from uuid import UUID,uuid4,uuid5
from scripts.independence.documents_composite_delta import PRODUCT,NAMES,reconcile


def row(**fields):return json.dumps(fields,sort_keys=True)


class DocumentsCompositeDeltaTest(unittest.TestCase):
    def setUp(self):
        owner,req=uuid4(),uuid4()
        self.key=str(uuid5(owner,"delivery:"+req.hex))
        department={"kind":"delivery","party":"Synthetic customer","items":[{"description":"Parcel","quantity":2}]}
        self.receipt=dict(id=self.key,owner_id=str(owner),request_id=str(req),reference="DLV-2026-000002",
                          expected_document=department)
        self.before={(PRODUCT,n):[row(prior=n)] for n in NAMES}
        self.before[PRODUCT,"imail_series"]=[row(mailbox_id=str(owner),series="DLV-2026",number=1)]
        self.after=deepcopy(self.before)
        self.after[PRODUCT,"imail_series"]=[row(mailbox_id=str(owner),series="DLV-2026",number=2)]
        self.after[PRODUCT,"imail_archive"].append(row(id=self.key,mailbox_id=str(owner),category="document",
            revision=1,caption="Delivery note DLV-2026-000002 · Synthetic customer",payload=json.dumps(department)))
        self.after[PRODUCT,"imail_activity"].append(row(mailbox_id=str(owner),event=row(action="Saved document",
            document=self.key,revision=1,actor=str(owner))))
    def verify(self):
        return reconcile(self.before,self.after,[self.receipt],lambda s:s)
    def change(self,table,field,value):
        self.after[PRODUCT,table][-1]=row(**(json.loads(self.after[PRODUCT,table][-1])|{field:value}))
    def test_exact_append(self):
        self.assertEqual(self.verify(),1)
    def test_incomplete_inventory(self):
        del self.after[PRODUCT,"imail_reviews"]
        with self.assertRaises(ValueError):self.verify()
    def test_old_ledger_modified(self):
        self.change("imail_accounting","prior","modified")
        with self.assertRaises(ValueError):self.verify()
    def test_number_consumed_twice(self):
        self.change("imail_series","number",3)
        with self.assertRaises(ValueError):self.verify()
    def test_wrong_owner(self):
        self.change("imail_archive","mailbox_id",str(uuid4()))
        with self.assertRaises(ValueError):self.verify()
    def test_same_size_payload_replaced(self):
        d=deepcopy(self.receipt["expected_document"]);d["items"][0]["quantity"]=3
        self.change("imail_archive","payload",json.dumps(d))
        with self.assertRaises(ValueError):self.verify()
    def test_wrong_event_actor(self):
        event=json.loads(json.loads(self.after[PRODUCT,"imail_activity"][-1])["event"]);event["actor"]=str(uuid4())
        self.change("imail_activity","event",json.dumps(event))
        with self.assertRaises(ValueError):self.verify()
    def test_duplicate_receipt(self):
        with self.assertRaises(ValueError):
            reconcile(self.before,self.after,[self.receipt,self.receipt],lambda s:s)
    def test_skipped_reference(self):
        self.receipt["reference"]="DLV-2026-000003"
        self.change("imail_archive","caption","Delivery note DLV-2026-000003 · Synthetic customer")
        with self.assertRaises(ValueError):self.verify()

    def test_quotation_exact_price_tax_and_reference(self):
        owner=UUID(self.receipt['owner_id'])
        request=UUID(self.receipt['request_id'])
        old_key=self.key; self.key=str(uuid5(owner,"quotation:"+request.hex))
        doc=dict(kind="quotation",party="Synthetic customer",tax="15.00",currency="LSL",
            items=[dict(description="Service",quantity=2,price="12.50")])
        self.receipt.update(id=self.key,reference="QTN-2026-000002",expected_document=doc)
        self.before[PRODUCT,"imail_series"]=[row(mailbox_id=str(owner),series="QTN-2026",number=1)]
        self.after[PRODUCT,"imail_series"]=[row(mailbox_id=str(owner),series="QTN-2026",number=2)]
        self.change("imail_archive","id",self.key)
        self.change("imail_archive","caption","Quotation QTN-2026-000002 · Synthetic customer")
        self.change("imail_archive","payload",json.dumps(doc))
        event=json.loads(json.loads(self.after[PRODUCT,"imail_activity"][-1])["event"])
        self.assertEqual(event["document"],old_key);event["document"]=self.key
        self.change("imail_activity","event",row(**event))
        self.assertEqual(reconcile(self.before,self.after,[self.receipt],lambda s:s,kind="quotation"),1)
        with self.assertRaises(ValueError):self.verify()
        altered=deepcopy(doc);altered["items"][0]["price"]="12.51"
        self.change("imail_archive","payload",json.dumps(altered))
        with self.assertRaises(ValueError):
            reconcile(self.before,self.after,[self.receipt],lambda s:s,kind="quotation")


if __name__=="__main__":unittest.main()
