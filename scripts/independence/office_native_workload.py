"""Bounded mixed encrypted Office workload through the native tenant API.

Only called from the disposable composite restore fixture. The source is
populated before its frozen manifest/backup; the timed workload uses the
restored restricted document, login and read-only owner-directory roles.
No fixture credentials, keys, row contents or URLs are reported.
"""
from contextlib import ExitStack
import json
from time import perf_counter
from uuid import uuid4

from .office_revision_delta import verify_revision_delta
from .reviewed_workload import ROUNDS, evidence, measure_batches, reader_indices

KINDS = ("docx", "xlsx", "pptx")
STABLE = 12


def document_plan(reserved=()):
    """Disjoint forward/reverse edit sets and a shared read-only pool."""
    used = set(reserved)
    docs = []
    for index in range(2 * ROUNDS + STABLE):
        key = uuid4().hex
        while key in used:
            key = uuid4().hex
        used.add(key)
        docs.append((KINDS[index % len(KINDS)], index, key))
    return tuple(docs)


def round_plan(docs, reverse):
    if len(docs) != 2 * ROUNDS + STABLE or len({doc[2] for doc in docs}) != len(docs):
        raise ValueError("Incomplete or duplicate Office workload document plan")
    offset = ROUNDS if reverse else 0
    return docs[offset:offset + ROUNDS] + docs[2 * ROUNDS:]


def fields(owner, doc):
    return dict(kind=doc[0], scope=owner.scope, document=doc[2])


def body(owner, doc, revision):
    kind, index, _ = doc
    # Lane content differs even for identical document IDs, local subject
    # and address. All values are generated inside the disposable fixture.
    title = f"Synthetic {owner.scope} {kind} {index} revision {revision}"
    if kind == "docx":
        pages = [dict(title=title, text=title + "\n" + "document text " * 600,
                      cells={})]
    elif kind == "xlsx":
        cells = {f"A{i}": str(int(owner.scope[:6], 16) + index * 100 + revision + i)
                 for i in range(1, 65)}
        cells["B1"] = "=SUM(A1:A64)"
        pages = [dict(title=title, text="", cells=cells, fx={"B1":True})]
    elif kind == "pptx":
        pages = [dict(title=title + f" slide {i}", text=title + " presentation " * 200,
                      cells={}, theme=i, layout=1) for i in (1, 2)]
    else:
        raise ValueError("Unknown Office workload format")
    return dict(**fields(owner, doc), previous=revision - 1, title=title, pages=pages)


def manifest_heads(owners, docs, keep):
    return tuple((owner.scope, doc[2], doc[0], keep)
                 for owner in owners for doc in docs)


def exact_open(operator, owner, doc, revision, root, check):
    actual = check(operator.get(root(owner), params=dict(
        action="open", **fields(owner, doc), revision=revision)))
    expected = body(owner, doc, revision)
    assert actual["pages"] == expected["pages"] and actual["title"] == expected["title"]
    assert actual["revision"] == revision and actual["document"] == doc[2]
    assert actual["scope"] == owner.scope and actual["kind"] == doc[0]
    assert actual["tenant"] == owner.tenant and actual["product"] == "office"
    return actual


def exact_history(operator, owner, doc, head, keep, root, check):
    actual = check(operator.get(root(owner), params=dict(action="history", **fields(owner, doc))))
    assert (actual["tenant"], actual["product"], actual["scope"], actual["kind"]) == (
        owner.tenant, "office", owner.scope, doc[0])
    assert [(row["revision"], row["document"], row["title"]) for row in actual["items"]] == [
        (rev, doc[2], body(owner, doc, rev)["title"])
        for rev in range(head, head - keep, -1)]


def populate(origin, owners, docs, tokens, *, client, root, check, keep):
    receipts = {}
    for lane, owner in enumerate(owners):
        with client(origin, tokens[owner.tenant, owner.subject]) as operator:
            for doc in docs:
                for revision in range(1, keep + 1):
                    saved = check(operator.post(root(owner), json=body(owner, doc, revision)))
                    assert saved["document"] == doc[2] and saved["revision"] == revision
                    receipts[lane, doc, revision] = exact_open(
                        operator, owner, doc, revision, root, check)
                check(operator.get(root(owner), params=dict(
                    action="open", **fields(owners[1-lane], doc), revision=keep)), 403)
    assert len(receipts) == len(owners) * len(docs) * keep
    return receipts


def exercise(origin, owners, docs, tokens, receipts, *, client, root, check,
             keep, cipher, raw_snapshot, source_snapshot, source_before, secured, lost,
             original_ids):
    """Run both orders against separate restored document sets, no data reset."""
    moved = set()
    for reverse in (False, True):
        selected = round_plan(docs, reverse)
        before = raw_snapshot()
        lost_before = len(lost)
        with ExitStack() as stack:
            clients = [stack.enter_context(client(origin, tokens[owners[i % 2].tenant,
                                                                 owners[i % 2].subject]))
                       for i in range(4)]

            def write(lane, index):
                owner, operator, doc = owners[lane], clients[lane], selected[index]
                proposal = body(owner, doc, keep + 1)
                started = perf_counter()
                assert exact_open(operator, owner, doc, keep, root, check) == receipts[lane, doc, keep]
                check(operator.post(root(owner), json=proposal,
                                    headers={"x-office-lost-reply": "1"}), 503)
                receipt = exact_open(operator, owner, doc, keep + 1, root, check)
                exact_history(operator, owner, doc, keep + 1, keep, root, check)
                elapsed = (perf_counter() - started) * 1000
                # Receipt is read first; an explicit exact replay proves no
                # extra write, a different payload must conflict.
                saved = check(operator.post(root(owner), json=proposal))
                assert saved["revision"] == keep + 1
                assert exact_open(operator, owner, doc, keep + 1, root, check) == receipt
                check(operator.post(root(owner), json={**proposal, "title": "Conflicting synthetic edit"}), 409)
                check(operator.get(root(owner), params=dict(action="open", **fields(owner, doc),
                                                          revision=1)), 404)
                check(operator.post(root(owner), json=body(owners[1-lane], doc, keep + 1)), 403)
                return elapsed

            def read(lane, index):
                owner, operator = owners[lane], clients[lane + 2]
                times = []
                for offset in reader_indices(index, lane, len(selected)):
                    doc = selected[offset]
                    revision = 1 + (index + offset) % keep
                    started = perf_counter()
                    assert exact_open(operator, owner, doc, revision, root, check) == receipts[lane, doc, revision]
                    exact_history(operator, owner, doc, keep, keep, root, check)
                    times.append((perf_counter() - started) * 1000)
                    check(operator.get(root(owner), params=dict(action="open",
                        **fields(owners[1-lane], doc), revision=revision)), 403)
                return times

            writes, reads = measure_batches(write, read, reverse=reverse)
            assert len(lost) - lost_before == 2 * ROUNDS
            expected = {(owner.scope, doc[2]): doc[0] for owner in owners for doc in selected[:ROUNDS]}
            changed = verify_revision_delta(before, raw_snapshot(), expected, keep=keep)
            assert len(changed) == 2 * ROUNDS
            assert not moved.intersection(selected[:ROUNDS])
            moved.update(selected[:ROUNDS])
            # Compare newly encrypted values to independent fixture bodies,
            # re-open every retained byte, and verify native library heads.
            for lane, owner in enumerate(owners):
                operator = clients[lane]
                for doc in docs:
                    head = keep + (doc in moved)
                    exact_history(operator, owner, doc, head, keep, root, check)
                    for revision in range(head - keep + 1, head + 1):
                        actual = exact_open(operator, owner, doc, revision, root, check)
                        if revision <= keep:
                            assert actual == receipts[lane, doc, revision]
                        elif (owner.scope, doc[2], revision) in changed:
                            row = changed[owner.scope, doc[2], revision]
                            assert cipher.decrypt(row[-2].encode()).decode() == actual["title"]
                            assert json.loads(cipher.decrypt(row[-1].encode())) == actual["pages"]
                for kind in KINDS:
                    listing = check(operator.get(root(owner), params=dict(action="list", kind=kind)))
                    # The existing composite docs are verified separately;
                    # none can disappear while validating exact workload heads.
                    expected_heads = {doc[2]: keep + (doc in moved) for doc in docs if doc[0] == kind}
                    expected_heads[original_ids[kind]] = keep + (kind in ("docx", "xlsx"))
                    assert {row["document"]: row["revision"] for row in listing["items"]} == expected_heads
            assert source_snapshot() == source_before
            report = evidence(writes, reads, reverse=reverse, secured=secured)
            report.update(product="office", native_tenant_api=True, restricted_restored_roles=True,
                          owners=len(owners), documents=len(owners)*len(docs),
                          prior_ciphertext_rows=len(before), exact_new_revisions=len(changed),
                          historical_lost_replies=len(lost)-lost_before,
                          exact_replay_conflicts=2*ROUNDS, source_unchanged=True)
            print("Office installed native mixed restore workload", json.dumps(report), flush=True)
            assert report["within_bounds"], "Installed Office mixed workload exceeded existing bounds"
    assert len(moved) == 2 * ROUNDS
