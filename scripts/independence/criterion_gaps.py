"""Plan criterion closure from the actual review; never assign or change points."""

import argparse
from collections import Counter
import re
import tomllib

from scripts.independence.check_readiness import ROOT, TARGET, _matrix, gap_report

# A fixture path for each product, plus the actual external acceptance boundary.
# This is a work register, not a new score rubric.
PRODUCTS = {
    "imail": (
        "Compose, archive and reopen an owner-bound message with decoded attachments; reconcile an uncertain queued send without dispatch.",
        "Independently approved mailbox, folder, sender and attachment provenance; recipient/transport acceptance and unresolved queue outcomes.",
    ),
    "office": (
        "Create, edit, encrypt and reopen all three supported document kinds across owner switch and disposable restore.",
        "Historical delegation, revision provenance, approved key custody and independent key-rotation and document-owner review.",
    ),
    "accounting": (
        "Post, reconcile and restore synthetic receivable, payable, cash, stock and journal records through the restricted books role; compare statements.",
        "Independent chart, approved opening balances, historical journal ownership, real operator authority and database drift.",
    ),
    "business_documents": (
        "Create and review delivery/quotation records, handle conflicting edits and a committed lost reply, and reopen the exact restored revision and sequence.",
        "Independently approved issuer, historical numbering, document ownership/linked records and operator document acceptance.",
    ),
    "billing": (
        "Administer a local plan and trial, preserve subscription/usage history, handle meter outage and reconcile cancellation using synthetic entitlements.",
        "Authoritative real subscriptions and usage, financial reconciliation, payment/support/contract acceptance and approved historical plan mappings.",
    ),
    "hosting": (
        "Reserve, review and cancel local capacity under contention; reconcile quota after a missing reply and restore with simulated placement only.",
        "Independently approved node and placement ownership, suspended project history, external provisioning and operator/provider reconciliation.",
    ),
    "domains": (
        "Review an order, manage draft zone edits and renewal state in a disconnected fixture, reconcile the exact selected owner and restored record.",
        "Historical claim and creator authority, renewals, registrar and DNS provider acceptance; no public DNS changes.",
    ),
    "mail_operations": (
        "Request and separately approve a local queue decision, recover the same decision after an uncertain response, with transport disconnected.",
        "Trusted original capture, actual transport outcome and routing authority, acceptance of queue operation and restart by independent operators.",
    ),
    "hardware": (
        "Register a synthetic device, review maintenance, acknowledge incident and retire only the selected device; restore owner and history.",
        "Physical device/site authority, telemetry provenance, actual device and operator acceptance; no remote commands.",
    ),
    "customer_operations": (
        "Claim and process a synthetic ticket or application through separate review, conflicting decisions and restore, preserving attachments and actor history.",
        "Historical staff authority, approved decision provenance, original attachment ownership and real support/operator acceptance.",
    ),
    "developer": (
        "Review and create a disabled scoped client, reconcile changes and restore ownership; simulate integration unavailability without issuing live credentials.",
        "Complete independent owner inventory, historical grant authority, live integration acceptance and external provider approval.",
    ),
    "identity": (
        "Register/recover a synthetic account, link an optional simulated issuer, review sessions and revoke only the selected other sessions after a lost reply.",
        "Trusted independent issuer events, historical identity and consent linkage, real account/operator acceptance and issuer availability.",
    ),
    "security": (
        "Request, separately approve and withdraw a role on disposable stores, revoke sessions and compare the full restored authorization history.",
        "Historical policy and decision authority, independently trusted issuer revocations and operator/security acceptance.",
    ),
    "operations": (
        "Review synthetic server thresholds and incident ownership, acknowledge with a lost reply, reconcile restored monitoring without issuing remote actions.",
        "Historical server ownership and incident decisions, external monitoring, representative operations workload and independent operator acceptance.",
    ),
}


# Product-facing priorities after the shared packaging exercise and any red gates.
PRIORITIES = {
    "imail": (12, 2, 13), "office": (12, 6, 13),
    "accounting": (13, 6, 3), "business_documents": (8, 12, 13),
    "billing": (10, 8, 13), "hosting": (8, 13, 12),
    "domains": (8, 13, 12), "mail_operations": (8, 12, 13),
    "hardware": (8, 13, 12), "customer_operations": (8, 12, 13),
    "developer": (8, 12, 13), "identity": (8, 5, 13),
    "security": (8, 3, 12), "operations": (8, 13, 12),
}

CRITERIA = {
    1: ("Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import.", "Actual independent product operation and accepted ownership/dependency inventory."),
    2: ("Exercise the native standalone UI with local registration, recovery, sign-in, sign-out, MFA and optional simulated SSO; assert account linking, expiry, revocation and unchanged existing permissions in both modes.", "Independently validated issuer, enrolment, real operator/account acceptance and consent."),
    3: ("Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore.", "Independent policy/role review, actual central issuer revocations and operational security acceptance."),
    4: ("Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite.", "Approved historical owner/source mappings, real schema drift and grants, independently reconciled records."),
    5: ("Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings.", "Independently accepted service behavior and actual provider/operator integration, where required."),
    6: ("Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal.", "Operator acceptance across supported devices and the complete independent native workflow."),
    7: ("Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path.", "Independently approved provider/transport policies and real operator configuration acceptance."),
    8: ("Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only.", "Real business/operator and provider acceptance for remaining external execution or historical authority."),
    9: ("Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts.", "Real optional provider interoperability and independent consumer acceptance."),
    10: ("Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment.", "Independent commercial, support, contractual and payment/provider acceptance."),
    11: ("Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately.", "Reviewed third-party dependency closure, independently accepted release artifact, version rollback and real operating/cutover evidence."),
    12: ("Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source.", "Independent historical provenance, production-scale restore and operator-approved recovery objectives."),
    13: ("Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner.", "Independent representative workload, capacity objectives and real operating performance acceptance."),
    14: ("Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls.", "Independent screen-reader, physical device and manual operator accessibility review."),
    15: ("Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures.", "Independent acceptance review of coverage, including scenarios unavailable in non-production."),
    16: ("Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions.", "Signed operator documentation/onboarding and recovery acceptance."),
}


def read_plan(review, catalog):
    # Reuse the same validated score matrix; do not copy scores into this file.
    totals, scores = _matrix(review, catalog)
    gap_report(review, catalog)  # also validates all names and product tasks
    if (set(PRODUCTS) != set(catalog) or set(PRIORITIES) != set(catalog)
            or set(CRITERIA) != set(range(1, 17))):
        raise ValueError("Incomplete criterion closure coverage")
    rubric = {}
    section = ""
    for line in review.splitlines():
        if line.startswith("## "):
            section = line[3:]
        if section == "How each score was assigned":
            match = re.match(r"^(\d+)\. \*\*([^*]+)\*\*", line)
            if match:
                rubric[int(match[1])] = match[2]
    cells = {}
    for product in sorted(scores):
        workflow, external = PRODUCTS[product]
        for number in range(1, 17):
            score = scores[product][number]
            local, external_criterion = CRITERIA[number]
            if score == 10:
                status, acceptance = "complete", "Retain existing evidence; rerun regressions."
            elif score == 9:
                status, acceptance = "external", external_criterion
            elif number == 11 and score == 8:
                # The first-party compiled installation exercise is already
                # earned at 8; do not propose repeating it as another point.
                status = "mixed"
                acceptance = (
                    "Verify the full base wheel closure in a fresh offline environment, "
                    "actual compiled asset and runtime checks, and repeatable version "
                    "rollback in disposable targets. Also require " + external_criterion
                )
            elif number == 14 or (number == 10 and score >= 7):
                status, acceptance = "mixed", local + " Also require " + external_criterion
            else:
                status, acceptance = "local candidate", local
                if number == 13 and score == 5:
                    acceptance = (
                        "First reproduce the flagged password-login contention on a "
                        "separate runner and demonstrate the reviewed small-fixture "
                        "session latency without that flag. " + local
                    )
            cells[product, number] = {
                "criterion": rubric[number],
                "score": score,
                "next": min(score + 1, 10),
                "status": status,
                "acceptance": acceptance,
            }
    return totals, cells


def render(review, catalog):
    totals, cells = read_plan(review, catalog)
    lines = [
        "# Criterion closure register",
        "",
        "Generated from the reviewed matrix, not a second scoring policy. Each cell's next "
        "level is a proposed acceptance exercise or required outside evidence, not an "
        "automatically awarded point. The 152 milestone and 159/160 per-product completion "
        "gate remain unchanged. A local candidate means one next-level point is eligible "
        "for review after evidence; mixed means local preparation still requires external "
        "review; external means the next point requires evidence unavailable under the "
        "current scope. Counts do not promise points or sum to the remaining multi-level gap.",
        "",
        "| Product | Current | To 152 | To 159 | Local next-step candidates | Mixed | External next-step cells |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for product, total in sorted(totals.items(), key=lambda item: (item[1], item[0])):
        counts = Counter(cells[product, n]["status"] for n in range(1, 17))
        lines.append(f"| {product} | {total} | {max(0, 152-total)} | {max(0, TARGET-total)} | "
                     f"{counts['local candidate']} | {counts['mixed']} | {counts['external']} |")
    for product in sorted(totals):
        workflow, external = PRODUCTS[product]
        lines += ["", f"## {catalog[product]}", "", f"**Workflow:** {workflow}", "",
                  f"**External evidence:** {external}", "",
                  "**First product-specific reviews after red gates and shared candidate packaging:** "
                  + "; ".join(str(n) + " " + cells[product, n]["criterion"] for n in PRIORITIES[product])
                  + ". Re-evaluate against the current score before coding.", "",
                  "| # | Criterion | Reviewed → next | Status | Next acceptance exercise |",
                  "| ---: | --- | --- | --- | --- |"]
        for n in range(1, 17):
            cell = cells[product, n]
            lines.append(f"| {n} | {cell['criterion']} | {cell['score']} → {cell['next']} | "
                         f"{cell['status']} | {cell['acceptance']} |")
    lines += ["", "After each gate, review evidence independently, record criterion, old/new "
              "value, exact tested SHA, commands, failures/skips and remaining limitations. "
              "Do not change a score before review. Keep external evidence open without "
              "contacting live systems.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate the checked-in register matches the current evidence matrix")
    args = parser.parse_args()
    catalog = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
    review = (ROOT / "docs/product-independence/READINESS.md").read_text()
    report = render(review, catalog)
    if args.check:
        expected = ROOT / "docs/product-independence/GAP_REGISTER.md"
        if expected.read_text() != report:
            raise SystemExit("Criterion closure register does not match the current reviewed matrix")
        print("Verified 224 next-step entries; no scores assigned")
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
