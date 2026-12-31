# Criterion closure register

Generated from the reviewed matrix, not a second scoring policy. Each cell's next level is a proposed acceptance exercise or required outside evidence, not an automatically awarded point. The 152 milestone and 159/160 per-product completion gate remain unchanged. A local candidate means one next-level point is eligible for review after evidence; mixed means local preparation still requires external review; external means the next point requires evidence unavailable under the current scope. Counts do not promise points or sum to the remaining multi-level gap.

| Product | Current | To 152 | To 159 | Local next-step candidates | Mixed | External next-step cells |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| domains | 120 | 32 | 39 | 14 | 1 | 1 |
| hosting | 120 | 32 | 39 | 14 | 1 | 1 |
| mail_operations | 120 | 32 | 39 | 14 | 1 | 1 |
| hardware | 121 | 31 | 38 | 14 | 1 | 1 |
| identity | 121 | 31 | 38 | 13 | 1 | 2 |
| developer | 122 | 30 | 37 | 14 | 1 | 1 |
| operations | 122 | 30 | 37 | 14 | 1 | 1 |
| billing | 123 | 29 | 36 | 14 | 1 | 1 |
| business_documents | 123 | 29 | 36 | 14 | 1 | 1 |
| customer_operations | 123 | 29 | 36 | 14 | 1 | 1 |
| security | 123 | 29 | 36 | 13 | 1 | 2 |
| office | 127 | 25 | 32 | 11 | 2 | 3 |
| accounting | 131 | 21 | 28 | 6 | 2 | 8 |
| imail | 131 | 21 | 28 | 7 | 2 | 7 |

## Accounting

**Workflow:** Post, reconcile and restore synthetic receivable, payable, cash, stock and journal records through the restricted books role; compare statements.

**External evidence:** Independent chart, approved opening balances, historical journal ownership, real operator authority and database drift.

**First product-specific reviews after red gates and shared candidate packaging:** 13 Performance; 6 Frontend; 3 Security. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 9 → 10 | external | Actual independent product operation and accepted ownership/dependency inventory. |
| 2 | Authentication | 8 → 9 | local candidate | Exercise the native standalone UI with local registration, recovery, sign-in, sign-out, MFA and optional simulated SSO; assert account linking, expiry, revocation and unchanged existing permissions in both modes. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 9 → 10 | external | Approved historical owner/source mappings, real schema drift and grants, independently reconciled records. |
| 5 | Backend | 9 → 10 | external | Independently accepted service behavior and actual provider/operator integration, where required. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 9 → 10 | external | Real business/operator and provider acceptance for remaining external execution or historical authority. |
| 9 | Integration flexibility | 9 → 10 | external | Real optional provider interoperability and independent consumer acceptance. |
| 10 | Commercial readiness | 7 → 8 | mixed | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. Also require Independent commercial, support, contractual and payment/provider acceptance. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 9 → 10 | external | Independent historical provenance, production-scale restore and operator-approved recovery objectives. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 9 → 10 | external | Independent acceptance review of coverage, including scenarios unavailable in non-production. |
| 16 | Documentation | 9 → 10 | external | Signed operator documentation/onboarding and recovery acceptance. |

## Billing

**Workflow:** Administer a local plan and trial, preserve subscription/usage history, handle meter outage and reconcile cancellation using synthetic entitlements.

**External evidence:** Authoritative real subscriptions and usage, financial reconciliation, payment/support/contract acceptance and approved historical plan mappings.

**First product-specific reviews after red gates and shared candidate packaging:** 10 Commercial readiness; 8 Business functionality; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 8 → 9 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Business Documents

**Workflow:** Create and review delivery/quotation records, handle conflicting edits and a committed lost reply, and reopen the exact restored revision and sequence.

**External evidence:** Independently approved issuer, historical numbering, document ownership/linked records and operator document acceptance.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 12 Backup and recovery; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 8 → 9 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Customer Operations

**Workflow:** Claim and process a synthetic ticket or application through separate review, conflicting decisions and restore, preserving attachments and actor history.

**External evidence:** Historical staff authority, approved decision provenance, original attachment ownership and real support/operator acceptance.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 12 Backup and recovery; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 8 → 9 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Developer

**Workflow:** Review and create a disabled scoped client, reconcile changes and restore ownership; simulate integration unavailability without issuing live credentials.

**External evidence:** Complete independent owner inventory, historical grant authority, live integration acceptance and external provider approval.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 12 Backup and recovery; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 7 → 8 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Domains

**Workflow:** Review an order, manage draft zone edits and renewal state in a disconnected fixture, reconcile the exact selected owner and restored record.

**External evidence:** Historical claim and creator authority, renewals, registrar and DNS provider acceptance; no public DNS changes.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 13 Performance; 12 Backup and recovery. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 6 → 7 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 5 → 6 | local candidate | First reproduce the flagged password-login contention on a separate runner and demonstrate the reviewed small-fixture session latency without that flag. Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Hardware

**Workflow:** Register a synthetic device, review maintenance, acknowledge incident and retire only the selected device; restore owner and history.

**External evidence:** Physical device/site authority, telemetry provenance, actual device and operator acceptance; no remote commands.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 13 Performance; 12 Backup and recovery. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 7 → 8 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 5 → 6 | local candidate | First reproduce the flagged password-login contention on a separate runner and demonstrate the reviewed small-fixture session latency without that flag. Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Hosting

**Workflow:** Reserve, review and cancel local capacity under contention; reconcile quota after a missing reply and restore with simulated placement only.

**External evidence:** Independently approved node and placement ownership, suspended project history, external provisioning and operator/provider reconciliation.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 13 Performance; 12 Backup and recovery. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 6 → 7 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 5 → 6 | local candidate | First reproduce the flagged password-login contention on a separate runner and demonstrate the reviewed small-fixture session latency without that flag. Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Identity

**Workflow:** Register/recover a synthetic account, link an optional simulated issuer, review sessions and revoke only the selected other sessions after a lost reply.

**External evidence:** Trusted independent issuer events, historical identity and consent linkage, real account/operator acceptance and issuer availability.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 5 Backend; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 7 → 8 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 6 → 7 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 9 → 10 | external | Signed operator documentation/onboarding and recovery acceptance. |

## iMail

**Workflow:** Compose, archive and reopen an owner-bound message with decoded attachments; reconcile an uncertain queued send without dispatch.

**External evidence:** Independently approved mailbox, folder, sender and attachment provenance; recipient/transport acceptance and unresolved queue outcomes.

**First product-specific reviews after red gates and shared candidate packaging:** 12 Backup and recovery; 2 Authentication; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 9 → 10 | external | Actual independent product operation and accepted ownership/dependency inventory. |
| 2 | Authentication | 8 → 9 | local candidate | Exercise the native standalone UI with local registration, recovery, sign-in, sign-out, MFA and optional simulated SSO; assert account linking, expiry, revocation and unchanged existing permissions in both modes. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 9 → 10 | external | Approved historical owner/source mappings, real schema drift and grants, independently reconciled records. |
| 5 | Backend | 9 → 10 | external | Independently accepted service behavior and actual provider/operator integration, where required. |
| 6 | Frontend | 9 → 10 | external | Operator acceptance across supported devices and the complete independent native workflow. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 9 → 10 | external | Real business/operator and provider acceptance for remaining external execution or historical authority. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 7 → 8 | mixed | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. Also require Independent commercial, support, contractual and payment/provider acceptance. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 9 → 10 | external | Independent acceptance review of coverage, including scenarios unavailable in non-production. |
| 16 | Documentation | 9 → 10 | external | Signed operator documentation/onboarding and recovery acceptance. |

## Mail Operations

**Workflow:** Request and separately approve a local queue decision, recover the same decision after an uncertain response, with transport disconnected.

**External evidence:** Trusted original capture, actual transport outcome and routing authority, acceptance of queue operation and restart by independent operators.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 12 Backup and recovery; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 6 → 7 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 5 → 6 | local candidate | First reproduce the flagged password-login contention on a separate runner and demonstrate the reviewed small-fixture session latency without that flag. Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Office

**Workflow:** Create, edit, encrypt and reopen all three supported document kinds across owner switch and disposable restore.

**External evidence:** Historical delegation, revision provenance, approved key custody and independent key-rotation and document-owner review.

**First product-specific reviews after red gates and shared candidate packaging:** 12 Backup and recovery; 6 Frontend; 13 Performance. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 9 → 10 | external | Actual independent product operation and accepted ownership/dependency inventory. |
| 2 | Authentication | 8 → 9 | local candidate | Exercise the native standalone UI with local registration, recovery, sign-in, sign-out, MFA and optional simulated SSO; assert account linking, expiry, revocation and unchanged existing permissions in both modes. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 8 → 9 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 8 → 9 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 9 → 10 | external | Real optional provider interoperability and independent consumer acceptance. |
| 10 | Commercial readiness | 7 → 8 | mixed | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. Also require Independent commercial, support, contractual and payment/provider acceptance. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 9 → 10 | external | Independent acceptance review of coverage, including scenarios unavailable in non-production. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Operations

**Workflow:** Review synthetic server thresholds and incident ownership, acknowledge with a lost reply, reconcile restored monitoring without issuing remote actions.

**External evidence:** Historical server ownership and incident decisions, external monitoring, representative operations workload and independent operator acceptance.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 13 Performance; 12 Backup and recovery. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 7 → 8 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 8 → 9 | local candidate | Reproduce the selected workflow, installation, configuration, isolation, failure recovery and rollback from product-specific instructions on an empty disposable runner; have a separate reader verify steps, outputs and restrictions. |

## Security

**Workflow:** Request, separately approve and withdraw a role on disposable stores, revoke sessions and compare the full restored authorization history.

**External evidence:** Historical policy and decision authority, independently trusted issuer revocations and operator/security acceptance.

**First product-specific reviews after red gates and shared candidate packaging:** 8 Business functionality; 3 Security; 12 Backup and recovery. Re-evaluate against the current score before coding.

| # | Criterion | Reviewed → next | Status | Next acceptance exercise |
| ---: | --- | --- | --- | --- |
| 1 | Independent architecture | 8 → 9 | local candidate | Run the selected core workflow from only this product's installed packages, database and explicit contracts. Stop all host/suite adapters; prove no mandatory host dependency or sibling package import. |
| 2 | Authentication | 9 → 10 | external | Independently validated issuer, enrolment, real operator/account acceptance and consent. |
| 3 | Security | 8 → 9 | local candidate | Use product-owned roles and scoped controllers for the chosen workflow; assert separate approvals, session revocation, immutable audit history, provider failure and unchanged other-tenant permissions, including after restore. |
| 4 | Database | 8 → 9 | local candidate | Upgrade a prior versioned disposable schema with preserved identifiers and constraints, run under restricted runtime grants, compare all declared dependencies, reject conflicts, rehearse rollback and replay without destructive overwrite. |
| 5 | Backend | 8 → 9 | local candidate | Complete the selected business workflow through a standalone API, including validation, licensing, transaction ownership, duplicate/replay and concurrent updates; verify exact resulting records and unchanged siblings. |
| 6 | Frontend | 7 → 8 | local candidate | Complete the same workflow from a standalone compiled browser or native client beyond read-only summaries, with edit/review, correction, recoverable errors and persisted readback; no host portal. |
| 7 | Configuration | 8 → 9 | local candidate | Start from a clean disposable product-specific configuration, load validated settings and optional simulated adapters, reject missing or conflicting settings without host defaults; repeat setup and disabled-provider path. |
| 8 | Business functionality | 7 → 8 | local candidate | Deliver the selected product-owned business workflow end to end including validation, authorization, failure/recovery, owner-visible results and durable audit history; simulate external execution only. |
| 9 | Integration flexibility | 8 → 9 | local candidate | Exercise the selected core workflow with central components unavailable, then optional simulated composition; verify fault containment, idempotent recovery, no cross-product token or data dependence, and explicit contracts. |
| 10 | Commercial readiness | 6 → 7 | local candidate | Rehearse standalone offering selection, product-specific onboarding, entitlements/trial, plan changes and simulated support/billing lifecycle; demonstrate user-visible failure and cancellation without a real payment. |
| 11 | Deployment | 7 → 8 | local candidate | Build an exact-SHA unpublished package containing the selected first-party wheels and compiled web assets, verify manifest/hash and product/version, install into an empty disposable target, serve the compiled entry/assets with the installed API, and reject mismatches without altering a previous target. Verify actual runtime/workflow separately. |
| 12 | Backup and recovery | 8 → 9 | local candidate | Capture a complete disposable product store, restore under restricted credentials, compare table/content/keys/counters and ownership, execute the same core workflow after restart and reject an incomplete or mismatched recovery without touching the source. |
| 13 | Performance | 6 → 7 | local candidate | Run the chosen workflow with bounded repeatable multi-tenant fixtures and concurrent readers/writers; predeclare latency/error/memory bounds, report p50/p95/max and repeat in both orders with exact fixture sizes on a separate disposable runner. |
| 14 | UI and UX | 8 → 9 | mixed | Exercise the compiled workflow using keyboard-only focus traversal, status and error announcements, narrow and wide viewports, zoom and contrast checks; verify real control actions and no hidden/obstructed critical controls. Also require Independent screen-reader, physical device and manual operator accessibility review. |
| 15 | Automated testing | 8 → 9 | local candidate | Run the real standalone and optional suite workflow regressions with negative, outage, replay, concurrency and restore cases; demonstrate all child cases ran on the exact SHA in all required checks, preserving skips and failures. |
| 16 | Documentation | 9 → 10 | external | Signed operator documentation/onboarding and recovery acceptance. |

After each gate, review evidence independently, record criterion, old/new value, exact tested SHA, commands, failures/skips and remaining limitations. Do not change a score before review. Keep external evidence open without contacting live systems.
