"""Pure pinned billing V1 source and V2 index contract (no database)."""
import ast
from hashlib import sha256
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2] / "products/billing"
PINS = (('database.py', 'backend/src/ithute_billing/database.py'), ('models.py', 'backend/src/ithute_billing/models.py'))
EXPECTED_COLUMNS = (('billing_invoices', 'tenant_id', 'created_at', 'id'), ('billing_payment_events', 'tenant_id', 'received_at', 'id'), ('catalog_proposals_v1', 'tenant_id', 'created_at', 'proposal_id'))


class PinnedSchemaContract(unittest.TestCase):
    def test_actual_sources_and_ordered_index_columns(self):
        tree=ast.parse((ROOT/"backend/src/ithute_billing/migrations.py").read_text())
        plan=next(n.value for n in tree.body if isinstance(n,ast.Assign)
                  and any(isinstance(t,ast.Name) and t.id=="PLAN" for t in n.targets))
        values={k.arg:k.value for k in plan.keywords}
        digest=sha256(b"".join(name.encode()+b"\0"+sha256((ROOT/path).read_bytes()).digest() for name,path in PINS)).hexdigest()
        self.assertEqual(ast.literal_eval(values["baseline_source"]),digest)
        self.assertEqual(ast.literal_eval(values["schema"]),"billing")
        self.assertEqual(tuple((ast.literal_eval(i.args[1]),*ast.literal_eval(i.args[2])) for i in values["indexes"].elts),EXPECTED_COLUMNS)
        changed=sha256(b"".join(name.encode()+b"\0"+sha256((ROOT/path).read_bytes()+(b"drift" if index==0 else b"")).digest() for index,(name,path) in enumerate(PINS))).hexdigest()
        self.assertNotEqual(changed,digest)
        self.assertEqual(tuple(tuple(ast.literal_eval(arg) for arg in call.args)
            for call in values["varchar_checks"].elts), (
            ("catalog_proposal_decisions_v1", "catalog_proposal_outcome", "outcome", ("approved", "rejected")),
            ("local_trial_history_v1", "local_trial_operation", "operation", ("start", "cancel")),
        ))
        # Both aliases are tied to the actual, pinned native SQL definitions.
        source=(ROOT/"backend/src/ithute_billing/database.py").read_text()
        self.assertIn("outcome IN ('approved', 'rejected')", source)
        self.assertIn("operation IN ('start','cancel')", source)


if __name__ == "__main__":
    unittest.main()
