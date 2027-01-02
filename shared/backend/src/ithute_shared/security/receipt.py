"""Match a stored decision to its two append-only audit records.

This establishes a local historical receipt, never a current assignment or
independent proof of the authority that issued the historical request.
"""
import re


def decision_receipt(product, tenant, reviewer, row, history):
    def require(ok):
        if not ok:
            raise ValueError("Decision receipt unavailable")

    require(row["tenant"] == tenant and row["status"] in ("approved", "rejected"))
    require(re.fullmatch(r"[0-9a-f]{32}", row["id"]) is not None)
    require(all(isinstance(row[k], str) and row[k] and row[k].strip() == row[k]
                and row[k].isprintable() for k in ("requester", "target")))
    require(len({reviewer, row["requester"], row["target"]}) == 3)
    require(type(row["version"]) is int and row["version"] >= 0)
    require(type(row["expires"]) is int and row["expires"] > 0)
    rights = row["permissions"]
    require(type(rights) is list and all(isinstance(x, str) and x.startswith(product + ".") and re.fullmatch(r"[a-z][a-z0-9_.-]*", x) for x in rights))
    require(isinstance(row["role"], str))
    require(not row["role"] or re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", row["role"]) is not None)
    require(rights == sorted(set(rights)) and bool(row["role"]) == bool(rights))
    require(not any(p.endswith(".step_up") for p in rights))
    require(len(history) == 2)
    raised, decided = history
    for event in history:
        require(event["tenant"] == tenant and event["reference"] == row["id"] and event["target"] == row["target"])
        require(type(event["id"]) is int and type(event["at"]) is int)
    require(raised["action"] == "role.requested" and raised["actor"] == row["requester"])
    require(decided["action"] == "role." + row["status"] and decided["actor"] == reviewer)
    require(0 < raised["id"] < decided["id"] and 0 < raised["at"] <= decided["at"] < row["expires"])
    return {
        "product": product, "tenant": tenant, "reviewer": reviewer,
        **{k: row[k] for k in ("id", "requester", "target", "role", "permissions", "version", "expires", "status")},
        "decided_at": decided["at"],
    }
