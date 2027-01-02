"""Independently reconcile exact first reviewed delivery or quotation inserts on a complete encrypted store."""
from collections import Counter
import json
from uuid import UUID, uuid5

PRODUCT = "business_documents"
NAMES = {"mailboxes", "imail_archive", "imail_series", "imail_receivables",
         "imail_reviews", "imail_activity", "imail_accounting"}


def reconcile(before, after, receipts, decrypt, *, kind="delivery"):
    kinds = {"delivery": ("DLV", "Delivery note"), "quotation": ("QTN", "Quotation")}
    if kind not in kinds:
        raise ValueError("Unreviewed document kind")
    prefix, caption = kinds[kind]
    if any(r["expected_document"].get("kind") != kind or
           not r["reference"].startswith(prefix + "-") for r in receipts):
        raise ValueError("Wrong document kind or series")
    if set(before) != set(after) or set(before) != {(PRODUCT, n) for n in NAMES}:
        raise ValueError("Unexpected inventory")
    if not all(before.values()) or not receipts:
        raise ValueError("Unpopulated fixture")
    expected = {r["id"]: r for r in receipts}
    if len(expected) != len(receipts):
        raise ValueError("Duplicate receipt")
    increments = Counter((r["owner_id"], r["reference"].rsplit("-", 1)[0]) for r in receipts)
    additions = {}
    for table in NAMES - {"imail_series"}:
        old, new = Counter(before[PRODUCT, table]), Counter(after[PRODUCT, table])
        if old - new:
            raise ValueError("Historical rows changed")
        diff = list((new - old).elements())
        if len(diff) != (len(receipts) if table in {"imail_archive", "imail_activity"} else 0):
            raise ValueError("Unexpected row count")
        additions[table] = list(map(json.loads, diff))
    records = {r["id"]: r for r in additions["imail_archive"]}
    if set(records) != set(expected):
        raise ValueError("Wrong delivery identity")
    for key, r in expected.items():
        row = records[key]
        if key != str(uuid5(UUID(r["owner_id"]), kind + ":" + UUID(r["request_id"]).hex)):
            raise ValueError("Wrong request identity")
        if (row["mailbox_id"], row["revision"], row["category"]) != (r["owner_id"],1,"document"):
            raise ValueError("Wrong archived owner or revision")
        doc = json.loads(decrypt(row["payload"]))
        # Compare the complete canonical document, supplied independently by
        # the caller's validated model rather than by decrypting the source.
        if doc != r["expected_document"]:
            raise ValueError("Wrong encrypted contents")
        if decrypt(row["caption"]) != f'{caption} {r["reference"]} · {doc["party"]}':
            raise ValueError("Wrong encrypted caption")
    events = Counter((e["mailbox_id"], json.dumps(json.loads(decrypt(e["event"])), sort_keys=True))
                     for e in additions["imail_activity"])
    wanted = Counter((r["owner_id"], json.dumps(dict(action="Saved document",document=key,
                     revision=1,actor=r["owner_id"]),sort_keys=True)) for key,r in expected.items())
    if events != wanted:
        raise ValueError("Unexpected activity")
    def counters(s):
        rows = list(map(json.loads, s[PRODUCT,"imail_series"]))
        result = {(r["mailbox_id"],r["series"]): r["number"] for r in rows}
        if len(result) != len(rows):
            raise ValueError("Unexpected duplicate series")
        return result
    old, new = counters(before), counters(after)
    if set(old) != set(new) or not set(increments) <= set(old):
        raise ValueError("Unexpected series")
    if new != {key: n + increments[key] for key,n in old.items()}:
        raise ValueError("Contradictory series number")
    for (owner, series), count in increments.items():
        wanted_refs = {f"{series}-{i:06d}" for i in range(old[owner,series]+1,old[owner,series]+count+1)}
        got = {r["reference"] for r in receipts if r["owner_id"]==owner and r["reference"].rsplit("-",1)[0]==series}
        if got != wanted_refs:
            raise ValueError("Number continuity changed")
    return len(expected)
