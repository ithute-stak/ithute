"""Reconcile the full stored journal/line/audit transition of retained books.

Inputs contain only the new rows of an isolated test fixture. Existing rows
and unrelated tables must already have been compared byte-for-byte.
"""


def verify_journal_delta(journals, lines, audits, expected):
    """Expected maps (company_id, journal_id) to the explicit reviewed record."""
    def index(rows, key):
        result = {key(row): row for row in rows}
        if len(result) != len(rows):
            raise ValueError("Duplicate new Accounting row")
        return result

    heads = index(journals, lambda r: (r["company_id"], r["id"]))
    details = index(lines, lambda r: (r["company_id"], r["journal_id"], r["position"]))
    if heads.keys() != expected.keys():
        raise ValueError("Unexpected committed journal")
    expected_lines = {}
    expected_events = {}
    for key, reviewed in expected.items():
        head = heads[key]
        if any(head.get(k) != v for k, v in reviewed["header"].items()):
            raise ValueError("Posted journal does not match review")
        for number, line in enumerate(reviewed["lines"], 1):
            expected_lines[(*key, number)] = {
                "company_id": key[0], "journal_id": key[1], "position": number, **line}
        expected_events[(*key, "journals", "INSERT", 0)] = reviewed["header"]["submitted_by"]
        expected_events[(*key, "journals", "UPDATE", 0)] = reviewed["header"]["decided_by"]
        for position in range(1, len(reviewed["lines"]) + 1):
            expected_events[(*key, "journal_lines", "INSERT", position)] = reviewed["header"]["submitted_by"]
    if expected_lines != details:
        raise ValueError("Unexpected committed journal line")

    def event_key(row):
        state = row["state"]
        return (row["company_id"], state.get("journal_id", state.get("id")),
                row["entity"], row["operation"], state.get("position", 0))

    events = index(audits, event_key)
    if events.keys() != expected_events.keys():
        raise ValueError("Unexpected journal audit events")
    for event, row in events.items():
        if row["actor"] != expected_events[event] or row["db_actor"] != "books_api":
            raise ValueError("Unexpected audit actor")
        if row["entity"] == "journal_lines":
            if row["previous"] is not None or row["state"] != details[(*event[:2], event[-1])]:
                raise ValueError("Journal line audit does not match stored line")
        elif row["operation"] == "UPDATE":
            previous = events[(*event[:2], "journals", "INSERT", 0)]
            if row["state"] != heads[event[:2]] or row["previous"] != previous["state"]:
                raise ValueError("Posted audit does not preserve submitted state")
        else:
            posted = heads[event[:2]]
            pending = {**posted, "status": "pending", "decided_by": None, "decided_at": None}
            # Rejected entries have a reason only after the separate decision.
            if "rejection" in posted:
                pending["rejection"] = None
            if row["state"] != pending or row["previous"] is not None:
                raise ValueError("Pending audit does not match journal")
    return len(heads)
