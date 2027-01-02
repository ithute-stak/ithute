"""Pure pinned business_documents V1 source and V2 index contract (no database)."""
import ast
from hashlib import sha256
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2] / "products/business_documents"
PINS = (('storage.py', 'backend/src/ithute_business_documents/storage.py'), ('archive.py', 'engine/src/ithute_document_engine/archive.py'), ('accounting.py', 'engine/src/ithute_document_engine/accounting.py'))
EXPECTED_COLUMNS = (('imail_archive', 'mailbox_id', 'category', 'updated', 'id'), ('imail_activity', 'mailbox_id', 'recorded', 'id'), ('imail_reviews', 'reviewer', 'status'))


class PinnedSchemaContract(unittest.TestCase):
    def test_actual_sources_and_ordered_index_columns(self):
        tree=ast.parse((ROOT/"backend/src/ithute_business_documents/migrations.py").read_text())
        plan=next(n.value for n in tree.body if isinstance(n,ast.Assign)
                  and any(isinstance(t,ast.Name) and t.id=="PLAN" for t in n.targets))
        values={k.arg:k.value for k in plan.keywords}
        digest=sha256(b"".join(name.encode()+b"\0"+sha256((ROOT/path).read_bytes()).digest() for name,path in PINS)).hexdigest()
        self.assertEqual(ast.literal_eval(values["baseline_source"]),digest)
        self.assertEqual(ast.literal_eval(values["schema"]),"business_documents")
        self.assertEqual(tuple((ast.literal_eval(i.args[1]),*ast.literal_eval(i.args[2])) for i in values["indexes"].elts),EXPECTED_COLUMNS)
        changed=sha256(b"".join(name.encode()+b"\0"+sha256((ROOT/path).read_bytes()+(b"drift" if index==0 else b"")).digest() for index,(name,path) in enumerate(PINS))).hexdigest()
        self.assertNotEqual(changed,digest)


if __name__ == "__main__":
    unittest.main()
