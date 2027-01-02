"""Strict disposable authority inventory review, without token or credential output."""
from collections import Counter
import json

SCHEMA="product_login"
CORE={"deployment","accounts","sessions","flows","organisations"}
CONTROLS={"security_devices","security_events","security_factors","security_members","security_requests"}
TRANSIENT={"sessions","flows","security_devices"}


def review(before, after, product, *, secured, lifecycle, tenant_states):
    required=CORE | (CONTROLS if secured else set()) | ({"account_tickets"} if lifecycle else set())
    keys={(SCHEMA,name) for name in required}
    if set(before)!=keys or set(after)!=keys:
        raise ValueError("Incomplete authority inventory")
    def rows(store,name):return list(map(json.loads,store[SCHEMA,name]))
    if rows(before,"deployment")!=[{"product":product}]:
        raise ValueError("Incorrect product")
    organisations={r["tenant"]:r["active"] for r in rows(before,"organisations")}
    if organisations!=tenant_states or len(organisations)!=len(rows(before,"organisations")):
        raise ValueError("Organisation drift")
    for name in required:
        if name in TRANSIENT:
            if before[SCHEMA,name] or after[SCHEMA,name]:
                raise ValueError("Active session or unfinished flow")
        elif not before[SCHEMA,name]:
            raise ValueError("Missing durable synthetic evidence")
        if name not in {"security_factors","security_events"} and Counter(before[SCHEMA,name])!=Counter(after[SCHEMA,name]):
            raise ValueError("Durable authority drift")
    if secured:
        old={r["account"]:r for r in rows(before,"security_factors")}
        new={r["account"]:r for r in rows(after,"security_factors")}
        if old.keys()!=new.keys():
            raise ValueError("Factor owner drift")
        for k,v in old.items():
            r=new[k]
            if r["reference"]!=v["reference"] or r["last_step"]<v["last_step"]:
                raise ValueError("Factor reference or counter drift")
        prior={r["id"]:r for r in rows(before,"security_events")}
        final={r["id"]:r for r in rows(after,"security_events")}
        if any(final.get(k)!=v for k,v in prior.items()):
            raise ValueError("Historical audit drift")
        if set(final)-set(prior) and min(set(final)-set(prior))<=max(prior):
            raise ValueError("Audit sequence rewound")
    return len(required)
