# Isolated product operations

These are non-production exercises for a clean, disposable Linux workspace. Use synthetic identities and local adapters only. No script in this guide performs release, deployment or live delivery.

## Optional version 1 integrations

Create one `ithute_shared.integrations.Integrations(product, timeout=...)` instance for each product. Register an async adapter only for an approved tuple of tenant, destination and topic. Set timeouts in seconds at application startup. Adapters must use bounded, cancellable I/O. A blocking adapter cannot be preempted by asyncio. No network adapter is supplied. Route selection is local and never uses a URL supplied in an event.

Use a trusted producer after its own authorisation check. Provide an immutable Event containing the source product, tenant, destination, topic and a stable UUID. Send a reference only. The adapter must authorize any follow-up access with the destination service separately. Return a Receipt with that same Event and Result. Missing routes are disabled. Mismatched receipts are rejected. Timeouts and provider exceptions yield a retry without exposing error bodies. A caller may explicitly re-enable integration by configuring an adapter and creating a new authorised event.

## Local background processing

Use `ithute_shared.workers.initialize(engine, product)` once in a new disposable PostgreSQL store. Configure Worker with matching routes, an attempt budget (1 through 16) and a lease longer than the provider timeout plus one second. Use synchronized clocks. Only local trusted code should enqueue or cancel. A tenant and UUID identify one immutable job, even after completion. The caller supplies the same UUID when replaying a request.

The process supervisor calls `await worker.run_once()` for one claim at a time, with idle backoff. Claims use PostgreSQL row locks with SKIP LOCKED. No transaction remains open across provider calls. Retries use exponential delays capped at five minutes. Rejected, disabled, failed and cancelled items do not run again. A crashed process leaves a lease until expiry. An obsolete completion cannot overwrite a newer claim or cancellation. Cancellation cannot recall a completed external effect. Delivery is at least once, so the receiver must deduplicate on source, tenant and UUID. Producers must reconcile gaps between a business transaction and enqueue when the two stores differ. This is not a transactional outbox.

No native mail transport or scheduler changes are required. For rollback, stop intake, stop claiming, wait for leases and inspect outstanding work. Keep tables and identifiers. Avoid replay of real operations.

## Source packaging

Run `python scripts/independence/package_product.py billing /tmp/billing-kit.zip` from a clean, reviewed local checkout. Choose an absent output path and replace billing with a catalog key. The script reads committed Git objects at HEAD, excludes untracked material, rejects links and unsupported file names, and packages only the product backend, Flutter frontend, product contracts, common libraries and the document engine where explicitly required. The JSON manifest records the commit and SHA-256 hashes. Review the source for embedded secrets before any distribution. Hashes support local integrity checks only.

Run `python -m unittest discover -s scripts/independence` for packaging regressions. Build wheels inside an extracted disposable kit with an approved offline build environment. For Billing use `python -m pip wheel --no-index --no-deps --no-build-isolation shared/backend products/billing/backend -w wheels`. Include the engine for packages that require it. Run the selected product tests with the resulting wheels and compatible locally available dependencies. Use the product frontend's standalone build steps from Product architecture. The kit excludes platform deployment settings and desktop wrappers. It does not bundle third-party dependencies, images or compiled web assets.

## Offline installed backend verification

Use a clean, reviewed checkout and a disposable Python 3.12 test environment containing pip, setuptools 68 or later, wheel, the backend test dependencies and the required third-party runtime libraries. Run `python -I scripts/independence/verify_backend_wheels.py`. Use no live settings. The verifier copies Python, SQL and TOML package inputs to a temporary build tree. It builds without index access or dependency installation. Each backend and only its declared first-party dependencies install in a fresh temporary directory.

The isolated Python probe starts in an empty directory and restricts Ithute imports to that installation. It compares distribution names, versions and every installed payload byte, including the Accounting configuration and SQL migrations. The tests reject a missing or changed migration, a foreign payload and the wrong version. Keep the deployment unconfigured. The eleven shared-session factories reject anonymous access. Accounting checks local health and unauthenticated company denial. Office round-trips three document formats. iMail opens a locally encrypted synthetic archive entry without starting a mail provider.

| Product | Installed wheels | Files compared including declared dependencies |
| --- | ---: | ---: |
| hosting | 2 | 39 |
| hardware | 2 | 42 |
| domains | 2 | 40 |
| office | 1 | 8 |
| security | 2 | 36 |
| operations | 2 | 37 |
| billing | 2 | 39 |
| identity | 2 | 30 |
| customer_operations | 2 | 37 |
| business_documents | 3 | 42 |
| accounting | 1 | 57 |
| developer | 2 | 37 |
| imail | 2 | 156 |
| mail_operations | 2 | 42 |

The local run used preinstalled dependencies. A reporting error after extracting the file comparison into a separate function was corrected and all fourteen installations were rerun. No release was built for publication. Package discovery and these offline probes do not verify complete configured products, third-party dependency closure, frontend installation, upgrades or live operations. All temporary artifacts are discarded.

## Private monitoring

Use `ithute_shared.health.management` on a separate restricted management listener. The product app does not publish these routes. Supply mandatory probes for local services and optional probes only for nonessential capabilities. Use `database(engine, deployment, accounts, sessions)` for a login schema and `worker_health(engine, max_delay=...)` for delayed or failed jobs. Configure connection, pool and statement timeouts on engines. Liveness checks only the process. Readiness returns 503 on mandatory failure. Metrics include only readiness and optional degradation flags. A missing provider must not disable independent login.

## Disposable recovery and timing

Use a non-root test environment with PostgreSQL 16 tools on PATH, Python 3.12, psycopg 3 and the current shared backend installed. Run `python -I scripts/independence/rehearse.py`. The drill creates its own temporary cluster on a loopback port with a fresh random password. No database URL is accepted. For each catalog key it provisions a new source database, seeds a local user, permissions, a revoked session, notice, document handle and queued event, then restores a custom dump to a separate new database in a single transaction. It checks login and permissions, the revoked token, message and document summaries, handle equality, queue deduplication and cancellation. The fixture does not perform delivery. The cluster stops on exit.

Measure dump and restore separately. The login sample is one post-restore password login. Session measurements cover thirty repeated local resolutions of the same valid token. The median and nearest-rank 95th percentile use milliseconds. Record runtime load and repeat in a dedicated environment before setting thresholds. These timings exclude networking beyond loopback, real application workloads, large datasets and frontend rendering.

This drill covers common product services only. It does not establish recovery of every native business schema, external blob or encryption key. A full rehearsal must include those dependencies, prove data consistency and invalidate stale access before reopening service. No recovery time or recovery point objective is inferred from fixture timings.

### First local result

PostgreSQL 16.2, Python 3.12.16, shared cloud executor with other regressions active. Each row covers the common services instantiated for that catalog key. All 14 restore assertions passed. Single login samples vary substantially under contention and should not be used to rank products.

| Product | Dump ms | Restore ms | Login ms | Session median ms | Session p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| imail | 474.43 | 117.14 | 1384.8 | 6.08 | 14.25 |
| office | 276.7 | 177.76 | 955.33 | 4.03 | 10.23 |
| accounting | 267.75 | 217.07 | 1156.54 | 4.26 | 9.91 |
| business_documents | 329.96 | 221.89 | 1347.37 | 4.99 | 12.29 |
| billing | 370.57 | 270.79 | 1509 | 7.46 | 12.02 |
| hosting | 628.43 | 280.67 | 4380.84 | 7.08 | 14.42 |
| domains | 224.71 | 275.32 | 2971.84 | 9.13 | 13.86 |
| mail_operations | 220.46 | 271.12 | 3028.05 | 10.76 | 21.46 |
| hardware | 479.53 | 321.89 | 2139.11 | 11.06 | 23.82 |
| customer_operations | 322.67 | 419.29 | 1527.67 | 8.48 | 13.08 |
| developer | 422.19 | 266.7 | 1841.69 | 9.54 | 20.94 |
| identity | 428.55 | 269.37 | 1422.23 | 4.38 | 7.71 |
| security | 524.26 | 268.22 | 1860.05 | 12.64 | 30.82 |
| operations | 167.55 | 170.09 | 1641.26 | 2.69 | 4.99 |

## Native table recovery checks

With PostgreSQL's btree_gist extension available, each backend's dependencies and the shared security/test extras installed, run `python -I scripts/independence/rehearse.py --native` in a disposable test environment. The optional mode creates new source and recovery databases and compares every synthetic row in non-system tables using sorted PostgreSQL JSONB. Only counts are printed. The dump is private to the temporary cluster. This compares table contents, without testing every grant, sequence, function, index or external dependency.

| Local exercise | Tables | Rows | Coverage |
| --- | ---: | ---: | --- |
| Billing | 5 | 9 | Concurrency and replay fixture |
| Business Documents | 7 | 30 | Numbering, permissions, quotation race, five encrypted formats and PDF regeneration |
| Customer Operations | 10 | 19 | Profile, pending application and review fixture |
| Developer | 6 | 11 | Quota, independent review and revocation fixture |
| Domains | 8 | 23 | Ownership, quota, competing draft TTL edits and package outage |
| Hardware | 5 | 12 | Equipment, telemetry, maintenance, incident acknowledgement and retirement |
| Hosting | 5 | 13 | Project, cancellation, quota release and competing database receipts |
| Mail Operations | 9 | 14 | Mail routing, concurrent requests and independent review |
| Operations | 6 | 15 | Incidents, thresholds and audit records |
| iMail | 15 | 9 | Two mailboxes, a provider account and six scheduled jobs |
| Office | 1 | 9 | Encrypted revisions, concurrent edits and owner isolation |
| Identity | 9 | 117 | MFA, local login, scoped audit pagination and revocation |
| Security | 9 | 129 | MFA, audit pagination, pending request recovery and independent reviewer race |

The table records the latest successful local fixtures for each product. To exercise a subset, supply distinct catalog names after --native. The Office drill uses a disposable Fernet key retained outside the dump and reopens every revision through the native VersionStore. A different owner and an unrelated key are rejected. This does not demonstrate recovery from an external key service. 

The local PostgreSQL distribution lacked btree_gist. The native check failed at Accounting's first migration, as required. Keep the extension prerequisite. The Accounting standalone CI script additionally snapshots each accounting table after its database regressions, restores the dump to a fresh database and compares both snapshots. The comparison passed at 999388e in the standalone Accounting job.

## Source kit verification

Run `python scripts/independence/verify_kits.py` in a full Git checkout. It builds each catalog kit in memory, compares the manifest and hashes to its contents and requires a product backend. The integrated iMail host configuration is excluded. The check complements the separate Flutter and backend build matrix. It does not prove the server can run without the operating system libraries or provider configuration documented per product.

## Checking recovered access

Run the Accounting standalone test script only in its disposable PostgreSQL cluster. The test uses a new recovery database and restores database-level connection policy separately from the schema and data. As books_api it checks the revision role, active row security, no access before setting scope, one viewer membership in one company, no audit visibility and no membership update grant. A rollback must clear scope on the same connection. The success message is "Accounting restored runtime privileges and viewer isolation passed". This drill reuses sandbox roles. Recreating external credentials and key material is outside this check.

## Business document recovery

Use `python -I scripts/independence/rehearse.py --native business_documents` in the isolated regression environment. Run the Python interpreter with the shared backend and dependencies installed and local PostgreSQL utilities on PATH. The drill creates its own cluster. It preserves concurrent numbering and ownership checks. Two quotation editors must produce one saved revision, one conflict and no change to other fields. A separate in-memory key protects a delivery note, quotation, invoice, receipt and payslip. After restore, compare every decrypted model and revision. Check PDF boundaries, filename and summary. Reject a foreign owner or wrong key for each record. For each priced record, simulate an incorrect total by one cent and require rejection before re-rendering with the correct totals. The delivery note must never call the totals provider. No relay is installed. Exact PDF bytes, visual equivalence, external totals and operational key recovery remain unverified.

Run `python -I scripts/regression/business_documents.py` only in the repository's disposable PostgreSQL regression harness. The dedicated backend tests also check unreadable totals responses and both delivery routes. A failed preview or update must return 503 without disclosing provider content or advancing the revision. Reopen after ambiguous responses. Never infer acceptance from an HTTP timeout.

Run `python -I scripts/independence/check_readiness.py` to check catalog coverage, score ranges, sums, rounding and gaps. Add `--require-target` to return a nonzero status while any product is below 159 points (the minimum for 99%). The original 152-point milestone remains in the historical record. Run `python -m unittest discover -s scripts/independence -p test_readiness.py` to check the boundary and matrix integrity separately. This command checks the review's arithmetic. Human judgement is still required to assess the evidence.

## Identity and Security recovery

Run `python -I scripts/independence/rehearse.py --native identity security` in the same sandbox. The Linux test runner pipes a random password to initdb through /dev/stdin. No password file is created. Both exercises restore two synthetic tenants, check that an earlier revoked token stays invalid, authenticate an enrolled operator with an ephemeral TOTP seed kept outside the backup, read a pre-backup logout event, page through 102 fixture events, and reject an ordinary account, an auditor without MFA and cross-tenant access. A fresh logout must invalidate the auditor token. The fixture covers each product's own security records. It does not restore a central identity service or propagate a real provider logout.

## Restored iMail queue

Run `python -I scripts/independence/rehearse.py --native imail` in the disposable environment. The synthetic mailbox and connected account use a test encryption key that stays outside the dump. The restored repository must enforce tenant, mailbox and account ownership, and reject the wrong key. The native scheduler receives in-memory functions in place of both transports. Each authorized fixture must reach its matching function once with the expected text, markup and binary attachment. A copied authorization must fail. A job already marked sending remains unresolved even when stale. Review ambiguous delivery evidence before retrying such jobs. The test never contacts SMTP, IMAP, OAuth, push or a real mail store. It does not prove recovery of external mailbox content.

## Identity links after restore

Run `python -m scripts.independence.test_identity_recovery` in the isolated PostgreSQL environment with the shared backend installed. The exercise uses 14 product namespaces, a simulated issuer and two synthetic tenants per product. It runs alongside the separate role and policy checks. It never writes an account to a running service or contacts an issuer.

1. Keep both dedicated snapshots offline. This check requires the optional security schema and its append-only audit trigger. Use the original schema names, distinct databases, parameter hiding and explicit read-only transactions. An unexpected session, device or pending login flow blocks review. Never clear these records to make a mismatch disappear.
2. Assemble a private `IdentityHistoryV1` independently of the suspect stores. Include the product, approved HTTPS issuer origin, capture cutoff in epoch seconds, complete account inventory and ordered logout and unlink events. Match each `BindingV1` by product-local account ID, tenant, subject and active state. Include an external subject only for a current link. Use `local` for a never-linked account and `withdrawn` for one with a reviewed terminal unlink. An issuer logout ends sessions but does not itself withdraw the link.
3. Include each local event ID, tenant, local subject, action and timestamp in order. Only `identity.logout` and `identity.unlinked` are covered. This version refuses an additional decision following withdrawal. The local unlink record omits the former remote subject. Verify the original consent, issuer subject, policy and withdrawal authority separately. The projection cannot prove these.
4. If the signed logout extension is present, follow the [receipt review](#recover-signed-logout-receipts) below. Otherwise call `identity_recovery.reconcile(source, restored, approved)`. Reconcile both against the retained evidence, even when the two stores agree. Record counts only. Isolate any discrepancy for investigation. The checker never imports credentials, replays a grant or changes a link. Keep the prior verified copy until independent acceptance. Run the role and policy comparison separately.
5. In the synthetic test the same issuer subject is bound in two tenants. A stale copy, matching unwanted links, a conflicting event, a filtered table and pending session material must all fail. A separate clean restored copy rejects SSO for the withdrawn owner, preserves the other tenant's link and denies a different issuer. Password sign-in is checked on the original fixture only. The restored fixture intentionally contains no password credential.

Security-disabled deployments, old records without events, relinking, issuer changes and external consent verification remain outside this procedure.

## Optional Identity logout and unlinking

Each product owns its sessions. After a trusted integration authenticates and validates an issuer logout event, it may call `ProductLogin.revoke_federated(tenant, issuer, external_id)` on the matching product. The identifiers alone are not proof of authorization. Do not expose this method as an unauthenticated endpoint. Verify issuer, audience, freshness, client binding and replay protection at the integration boundary. This hook invalidates current and pending SSO grants for the exact binding and removes their session device entries when security is installed. It preserves local password sessions. A later independent login at Identity can create a new session.

A trusted operator can use `unlink_identity(tenant, subject, issuer, external_id)` after validating the request and confirming the customer can use product-local credentials and required MFA. The method compares the local and remote subjects, requires a local password credential and detaches only that binding. It does not change roles or erase audit history. A successful operation returns true. A mismatched or absent binding returns false. An Identity-only account must first establish local credentials through the authorized lifecycle procedure.

The plain hooks require a trusted caller. The optional receiver below checks a signed event before applying the same revocation. It has no subscription or public route. Without a configured delivery channel, use local product revocation or wait for expiry.

## Verify signed Identity logout in isolation

Run `python -m scripts.independence.test_logout_events` for the receiver or `python -m scripts.independence.test_identity_recovery` for both the existing restore matrix and signed logout. Use PostgreSQL tools, the shared package with SSO, test and security extras and the offline rehearsal environment. The fixtures generate an ephemeral signing key. No issuer, HTTP listener, provider subscription or live account is needed.

1. Keep the receiving product and expected tenant in trusted local configuration. Never choose a database from the incoming message. For disposable rehearsals only, explicitly request the `logout_receipts` extension through the existing upgrade planner and apply it in a PostgreSQL transaction. Verify the rollback and repeated plan. The extension is optional. Login and startup perform no upgrade.
2. Call `ithute_shared.login.logout_events.consume(login, expected_tenant, token)` from an authenticated integration only. This is a narrow subject-wide profile. Use the configured Identity key, issuer and single client audience. Require exactly the RS256 and `logout+jwt` header fields, a subject, unique issuer event ID (`jti`), exact `product` and `tenant`, integer issuance and expiration at most 300 seconds apart, and only the empty back-channel logout event. Reject session-specific events, ID tokens, nonce claims, extra fields and expired messages. Do not convert a narrower event into a subject-wide request.
3. A first valid receipt returns true even without a matching session. An identical redelivery returns false without revoking a later session. A conflicting event ID raises an error. Treat invalid input and transaction failures as unacknowledged. The product stores only a digest of the issuer and event ID, a digest of the claims and a cleanup time. Each issuer must assign a unique event ID to every product and tenant notification. Expired receipts are removed in bounded batches on later calls.
4. Verify the local password session and the second tenant stay signed in. The selected tenant's completed and pending SSO sessions must both fail. If security is enabled verify device cleanup and one logout event. Concurrent delivery must consume the event once. A failed audit or expired transaction must roll back the claim and session changes together.
5. This invalidates matching grants at processing time, including a newer login if the first delivery was delayed. It cannot revoke an exchange that creates a session later. After a restore, withhold event processing until the receipt history and newer session decisions have been reconciled. Never log the token, persist signing material, or expose the trusted hook publicly.

Automated coverage uses a simulated issuer and local clients. Delivery authentication, key rotation, older restored receipt histories, provider ordering and end-to-end propagation still require independent review. Keep local sign-out available during an outage.

## Recover signed logout receipts

Run `python -m scripts.independence.test_identity_recovery` using the same disposable environment as the [signed logout exercise](#verify-signed-identity-logout-in-isolation). The test captures a copy after one accepted event and delivers a second event with no active session. Account links and audit events still match. A stale copy would accept a redelivery and revoke a subsequent sign-in.

For stores with the extension, supply the [reviewed receipt inventory](PHASE_71_SEEDS.md#signed-logout-receipts-v1) and call `identity_recovery.reconcile(source, restored, history, logout=review)`. Require exact receipt, link and event counts against the independent inventory. Without that extension on either store, the existing three-argument review is unchanged. Use counts only in reports.

Keep both copies offline on mismatch. The fixture exercises a missing row, changed content, filtered tables, competing writers, rollback, source changes during insertion and a repeated import. After successful reconciliation it verifies that a redelivery leaves both a pending exchange and a completed new session intact. A fresh deliberate revocation must still work.

Recovery requires the security audit schema. Retain independent evidence of later authorizations, session invalidation and provider decisions. No check establishes that a provider delivered all prior events.

## Repeatable local measurements

[Performance results](PERFORMANCE.md) cover in-process login and account access, including four-client reads. They supplement the original database restore measurements. Use a quiet disposable runner and preserve the supplied test account and hashing configuration when comparing environments. Do not relax password hashing to improve timings.

## Role review checks

The shared session interface only offers review to a session reporting the guard.review permission. Every list and decision still requires a matching local tenant session and MFA verification in the service. The reviewer must be independent of both parties. The server rechecks pending status, expiry, roles and the target version before granting a change. Repeat the Hardware fixture in `scripts/regression/product_security.py` with a disposable security_tmp database as in the architecture job. It tests competing decisions, rejection and removal, including the pending list after each decision. Use the shared Flutter tests to verify selection, cancellation and confirmation.

## Scoped provider rehearsals

With the shared package, PostgreSQL tools and product dependencies installed, run `python -I scripts/independence/rehearse.py --native hosting domains mail_operations`. Only the built-in disposable cluster and synthetic fixtures are used.

- Hosting requires a verified adapter to supply an initial database provision result. Match tenant, database, project, node, engine and name before accepting an outcome. Replaying the same result produces no additional audit. A different result, including a different host, is a conflict. A failed placement leaves the reservation untouched. No agent runs.
- Domains records a scoped registrar result independently of ownership. Only a matching order in the expected tenant can advance. A final decision cannot be reopened. Confirm the ownership challenge separately with a simulated resolver. The API continues to report unpublished DNS drafts. No registration, renewal or payment occurs.
- Both receipt functions are internal to trusted callers. Call them inside a transaction after authenticating the operator, provider and receipt. The tests exercise rollback and concurrent duplicate delivery. Neither function fetches provider data, verifies a signature or accepts public requests.
- Mail Operations needs a fresh tenant queue snapshot. A user with `mail.queue.review` can request an action. Another user with `mail.queue.approve` lists pending requests at `GET /queue/reviews` under the tenant prefix and posts the exact snapshot, queue ID, action and decision (approved or rejected) to `/queue/reviews/decision`. The tenant account lock serializes decisions. The audit entry is the decision record. Retain audit history with the requests. The service never dispatches from an approval. A separate fixture simulates a lost transport reply. Treat an uncertain outcome as unresolved and reconcile before retrying.

The placement, package and queue callbacks translate operating system connectivity failures to 503. Restore checks compare native table contents, including the resulting audit records. They do not restore provider state.

## Review interface checks

Run `flutter test` inside `shared/frontend` and each of the Hosting, Domains and Mail Operations frontend directories after installing their declared dependencies. Check provider outages, inconsistent revisions, project placement, ambiguous database names, stale queue snapshots, narrow screens, pending-list pagination, cancellation and expired sessions. The Mail Operations editor uses a fixed tenant route with no redirects. Its client grant check controls visibility. The server independently checks permission, tenant and reviewer identity.

The Hosting lookup suppresses hostnames, usernames and raw provider messages in the view. The underlying authenticated listing API still carries connection metadata for compatibility. Domains compares the claimed revision with an unpublished local draft. It does not inspect authoritative public DNS.

## Accounting statement checks

In products/accounting/backend, run the unit suite with the package installed and then run `bash tests/postgres.sh` in a fresh isolated PostgreSQL development environment with btree_gist. The latter creates its own loopback cluster. Confirm it compares all restored tables, rejects elevated runtime privileges and compares the same viewer's period and closing results in source and restore. The script also compares statement fields with the existing ledger reports. Run Flutter tests from products/accounting/frontend.

Only an existing authenticated company grant can read the new GET operation at `/api/v1/accounting/companies/{company_id}/statements`. Both starts and ends are required dates. A single aggregate query reads posted entries for the company and rejects inconsistent currencies or unbalanced results. Values ending in _minor are signed decimal integer strings. Do not convert them to floating point. Missing data access does not imply a zero balance.

## Separate Office recovery material

Run `python -I scripts/independence/rehearse.py --native office` in a disposable environment. The fixture generates a fresh content key and a separate recovery key in memory. The restore path receives a wrapped content key and the recovery material outside the database archive. It opens both owners' content under overlapping document IDs, validates all six primary revisions and three secondary copies, and rejects unrelated keys or owner scopes. This simulates key recovery in one process. No real escrow service, key custodian or browser has been tested.

### Check encrypted history against a retained digest

Keep an independently authenticated, private copy of the original owner scopes, document IDs, kinds, latest revisions and encrypted history digest for each backup. For the stronger check, pass a `SealedLibraryV1` containing the expected `LibraryV1` and a SHA-256 digest to `verify_restore`. Do not generate the expected digest from either suspect copy during recovery. The digest provides an integrity check. It cannot authenticate the approver or establish mailbox ownership.

The native fixture captures the digest from the synthetic library before the backup. The comparison checks the complete source before opening a second cursor in the same read-only, repeatable-read transaction. It compares every retained source row with the restored copy before the separate recovery key is used. Stop on missing evidence, an unreviewed key change or any difference. Do not replace a missing digest with the earlier heads-only check. After an approved edit or retention change, the old digest must fail. Keep the original backup and evidence together under independent custody.

Run `python -m unittest discover -s products/office/backend/tests` and the separate [Office seed rehearsal](PHASE_71_SEEDS.md#office-retained-versions-v1). The seed test deliberately substitutes a second owner's valid encrypted title and payload in both disposable copies. The earlier comparison still sees identical records. The digest must reject both before any decoder call. A simultaneous update between verification and reading must stay outside the approved snapshot.

## Check independent inbox storage

Run iMail backend test discovery with the package installed. The local in-memory recovery case simulates two owners and confirms that a read-only reopen preserves UIDs, flags, text and attachment bytes. In backend-regression, use the existing network-disabled Dovecot fixture and temporary Redis. Run `python -m unittest discover -s products/imail/backend/tests -p test_standalone.py -v` with the workflow's disposable wrapper. Confirm that both the round trip and offline Maildir restore run without skips. The latter closes every connection, encrypts the synthetic files in memory, rejects an unrelated key, reopens a new temporary directory and compares UID validity, UID, unseen counts and raw content. No live data, external archive or key service is involved.

A failed or incomplete folder probe must leave the earlier fingerprint intact. An ambiguous stream append is accepted only if the exact event can be read back. If the tail has moved, treat a repeated change event as a prompt to refresh state. Never use that event as authority to deliver mail.

## Recover disabled Developer clients

Follow the [disabled inventory procedure](../../products/developer/README.md#rehearse-recovery-of-disabled-client-registrations) on a clean disposable cluster. Preview the complete inventory before replay. An exact replay must leave the tenant without active clients, keys, requests or webhooks. Quarantine partial inventories and compare the separate evidence for every owner. Do not use registration or disable endpoints to manufacture missing history.

## Check client status after a lost response

Use a fresh disposable developer_tmp on loopback and the same isolated install as the Developer decisions rehearsal. Run `python -I scripts/regression/developer.py` from the repository root. Follow the [operator procedure](../../products/developer/README.md#review-and-disable-a-local-client) using synthetic accounts only. Use `flutter test --no-pub` and `flutter test --no-pub --platform chrome` in products/developer/frontend after installing dependencies.

Verify that a second tenant with the same public client ID is unaffected. Reject a changed owner, scope, client ID, webhook or review. Simulate a late audit failure and require the original state to survive. Two operators submitting the same review under one identity must produce exactly one success and one conflict. Check the status again after a lost receipt. Keep all outbound hooks, providers and key issuance disconnected.

## Rehearse Developer decisions

With the disposable PostgreSQL tools and product dependencies installed, run `python -I scripts/independence/rehearse.py --native developer`. The owner review requires developer.review, developer.step_up and platform.owner. The requesting account cannot decide. Approval checks the current product entitlement under the tenant lock. A policy outage leaves the request pending. Compare the one decision audit, reviewer and status before accepting a retry. The legacy request route remains available.

## Verify Office ownership and retention before opening a restore

Use the [Office recovery contract](../../products/office/README.md) and the native Office command below. The rehearsal constructs its expected heads from synthetic fixture inputs before writing revisions. Verify two owners, six documents and nine versions in read-only transactions before unwrapping the document key. The library audit checks the latest five revisions or the entire history for a younger document. The same document ID under a different owner is a separate document. A missing approval, wrong owner or stale head must stop verification. The original manifest must fail after the post-restore save.

Keep the independently approved list and keys separate from both frozen stores. A match only covers retained records, including encrypted content. Older versions already outside retention, deleted documents, independently authenticated ownership and service key custody are outside this proof.

## Check Office concurrency after recovery

Run `python -I scripts/independence/rehearse.py --native office` with the disposable PostgreSQL toolchain. After the nine-row comparison and decryption checks, two connections on the restored fixture contend for the same owner and document. The test waits for PostgreSQL to report the waiting session before allowing the save to finish. The older removal must fail with 409. Both revisions must reopen and replaying the identical save must return the same revision. A timeout is a failure. The lock uses the default READ COMMITTED isolation and requires no schema migration.

Run `flutter test --platform chrome test/editor_web_test.dart` from products/office/frontend. A delayed open must never reach the editor after switching accounts. New responses carry owner scope and file kind. Legacy responses without these fields still require a matching document ID and revision on open. Browser tests use simulated responses. Do not treat them as evidence of external key custody.

## Verify queued mail after interruption

Run `python -I scripts/independence/rehearse.py --native imail`. After comparing the restored tables, the rehearsal processes the valid synthetic jobs, blocks copied authority and leaves ambiguous sends alone. An extra disposable job stops after simulated acceptance while a competing worker polls. The test ages the interrupted job beyond the legacy retry period, closes the database pool and binds another scheduler. The independent worker must leave it in sending state and retain the attachment bytes. Compare the recorded attempts with the queue state. No external transport is used. Never automatically replay unresolved sends. An older backup can contain a queued job already accepted after the snapshot. Reconcile such jobs with separately trusted transport receipts before any future restart.

## Check reviews and maintenance

Use `python -I scripts/independence/rehearse.py --native customer_operations hardware` for the disposable concurrency runs. The Customer Operations tests cover both the existing decision route and a separate tenant on the reviewed route. A provider timeout cannot create an approval audit or trial. A changed period invalidates prior confirmation. Plan adapters may provide a positive integer trial_days. Existing adapters default to 14 days. Staging a pending application does not initiate this workflow. See [the source and rollback contract](PHASE_71_SEEDS.md).

The Hardware test races four attempts to start a window and four attempts to clear it. Exactly one audit record must exist per successful transition. A changed server, tag or previous deadline invalidates the request. The existing integer column limits the latest deadline to 2038-01-19 03:14:07 UTC. Open incident detail computes suppression at read time. Historical resolved incidents retain their recorded suppression. A collector outage must not extend the indication beyond the deadline.

## Verify Accounting revocation during recovery

Run `tests/postgres.sh` from the installed Accounting backend with PostgreSQL client and server programs, the btree_gist extension and a free loopback port 55457. The script creates its own short-lived cluster. It stages a synthetic active clerk and an inactive viewer for a company with posted journals. Check that the inactive record survives the archive comparison and that the restricted books_api role denies that viewer, a mismatched owner grant and the clerk at a different company. The valid clerk must reproduce the same statements as the original viewer without audit access. After revoking only that test clerk on the restored copy, the previous grant must fail there while the source clerk and restored viewer still succeed. A historical snapshot cannot reveal revocations made after that snapshot. Reconcile current authorisations separately before any future release.

## Review Operations policy edits

Run `python -I scripts/independence/rehearse.py --native operations` with the installed packages. Two copies of a review must produce one successful response, one conflict and a single thresholds.update audit event. The management transaction uses the tenant account lock shared with legacy PATCH. The read combines the server values with the count of its update and threshold audit events, so even a change followed by a reversal invalidates the review. Preserve the audit history with the inventory. A database rollback or out-of-band administrative edit requires discarding all outstanding reviews. Incident history must remain untouched until a successful observation. The rehearsal uses a simulated provider and sends no remote commands.

## Verify the Identity session review

Install the shared security dependencies and the Identity and Security backends. Run `python -I scripts/independence/rehearse.py --native identity security` using only the disposable cluster. Both copies must preserve local audit history, MFA enrolment and a revoked token. In the restored Identity copy two simultaneous attempts to revoke the same two other sessions must produce one success and one conflict. Verify exactly one audit event per reviewed ID, both revoked tokens denied, the reviewing session still usable and the second tenant unaffected. This opt-in operation is limited to active tracked product sessions with security enabled. It refuses a missing current device, an incomplete set or more than 256 other sessions. Use the existing single-session view for larger sets. Unfinished SSO handshakes, external issuer logout, untracked credentials and other products require separate handling. No provider is contacted.

The Identity page allows a selection when more than one other session is active. No device starts checked in that case. Compare device, method and issue time in UTC. Identical labels form a group with an explicit count. Cancel when the group cannot be identified safely. Confirm only the intended devices and verify that the response names exactly the selected IDs. On an uncertain result fetch a fresh list before making another decision.

For `POST sign-out-others` always supply the complete reviewed list of other sessions in `sessions`. The optional `selected` list limits revocation to a distinct, nonempty subset. Omitting it retains the original all-other-sessions action. Never retry a rejected subset by dropping that field. The server rechecks the full list under the account lock. An absent device or a new session requires a new review. A simultaneous request based on the old list receives a conflict, even when it selects a different device. Audit writes and revocations commit together.

Run `python -m unittest discover -s shared/backend/tests -p test_other_sessions.py` with the shared test dependencies. Check rollback when the second audit write fails, duplicate and foreign IDs, stale reviews, and security disabled. In the restored Identity database check that competing choices leave one selected device signed out, the other device signed in and exactly one new audit reference. Use the Identity Flutter tests for small screens, indistinguishable devices and an unexpected sign-out receipt.

### Check Identity sign-out after an interrupted reply

Use **Check sign-out status** after an uncertain response. The panel retains selected device IDs and display labels only in memory for that review. The read-only `GET security/session-status` on the current tenant checks the authenticated account under lock. It returns the reviewing device and at most 256 other active local session IDs. It fails closed on missing device mappings or an oversized list. The reviewing ID must still match. Duplicate IDs, a changed product or tenant, or the current ID listed as another session invalidate the result.

Check the count and device descriptions of the selected sessions still active. An absent session could have expired or ended elsewhere. Only the original confirmed receipt and an independent audit can attribute the action. Rechecking never sends another sign-out. Starting a new review discards the comparison. Use individual session controls for larger inventories. Pending exchanges and other products remain separate.

Exercise a dropped response with two devices in a narrow viewport. Keep one selected session active. Navigate by keyboard to the status control and check the announced count and UTC details. Repeat after switching accounts and confirm no old selection carries over. Automated coverage uses `flutter test test/app_test.dart` and `flutter test --platform chrome test/app_test.dart` in products/identity/frontend. Recheck assistive technology and physical devices separately.

## Reopen placed reservations and domain orders

The Hosting race now adds a reservation and two audit rows to the original 13-row sample. Check the restored five tables and 16 rows. During the [usage review](PERFORMANCE.md#hosting-usage-during-reservation-cancellation), a cancellation commits after the first read starts. Require a consistent count and storage pair on both reads, with the cancelled reservation excluded on the second. The default adapter retains its existing counting policy.

Run `python -m scripts.independence.rehearse --native hosting domains` with the shared backend, local product packages and disposable PostgreSQL tools. The fixtures use synthetic actors, simulated placements and registrar responses. No DNS changes or infrastructure requests are required.

1. For Hosting, compare the reservation with its creation audit and current tenant placement under lock. Before replaying a completed result, require the recorded outcome, completion time and node evidence. A moved project or incomplete history requires reconciliation. The drill replays two matching receipts concurrently on a separate restore, rejects a canceled database and a different host, changes placement behind a cached object and checks that a damaged outcome audit blocks replay. All changes used to model drift are rolled back.
2. For Domains, verify the original requester, name, operation and duration. New receipt audits record the previous status. A missing intermediate event must block a terminal receipt that names that transition. Older events can only attest the visible states. The drill tests a direct terminal result, processing followed by completion, legacy replay, duplicate decisions and damaged history. It compares the local unpublished zone and order through a read-only session after restore. A second tenant and a session without read rights cannot see the draft.
3. Review discrepancies without rewriting audit history. Keep provisioning and publication disabled. The exercises do not authenticate external receipts, prove placement, establish current ownership or detect every coordinated change to multiple copies. Retain independently authenticated evidence for future review.

## Hosting cancellation and Billing failure containment

Run `python -I scripts/independence/rehearse.py --native hosting billing` with the installed standalone products. Use only local synthetic requests. Confirm that two competing cancellations produce a single transition and one audit event. A late receipt must fail. When a valid receipt and a cancellation race, exactly one may commit and the other must return a conflict. Check that the existing ready reservation is unchanged. Only standalone cancelled reservations release count and storage. The old adapter retains the existing metering formula. The retained row keeps the unique name, audit trail and existing encrypted field. No remote deprovisioning or deletion occurs. This exercise covers only the local, unclaimed queue. A future worker must claim under the same row lock before starting an external action.

The Billing regression simulates a meter timeout, no reading, the wrong tenant, a negative count and a partial response. Each must block summary and entitlement calculations with a private 503. A caller without permission must still receive 403. Invoices and payment history use existing local records. They must remain readable for authorised users even during the outage. After service recovery the summary must match the original. The simulated adapter and existing payment fixture never contact a provider.

## Mail Operations requester separation

Include mail_operations in the native restore run. The queue snapshot provider is simulated. Two operators concurrently request review of one snapshot and queue ID. Verify one pending record, one conflict and a denial if the requester attempts approval. Duplicate IDs after normalization or a provider error must prevent a new approval. Check the shared editor tests for the tenant path, distinct permission checks and denial after sign-out. Preserve the existing HTTP 202 endpoint for old clients. The new request route returns a receipt with the tenant, snapshot, item, action and dispatched flag. No delivery service is required.

## Verify isolated Domains draft revisions

Run `python -I scripts/independence/rehearse.py --native domains` with the disposable prerequisites above. The simulated resolver verifies the synthetic claim. A package outage must leave the zone unchanged. Two cache lifetime edits for one revision must yield one success and one conflict. A stale full-zone update must fail too. Check that the address stays unchanged, publication remains false and the audit excludes record contents. Then compare all tables after restore.

In products/domains/frontend run `flutter test test/app_test.dart` with the locked dependencies. Check the narrow layout, invalid input, cancellation, conflict, unavailable package, uncertain response, wrong domain ID and incorrect publication flag. Verify permissions with the backend suite as well. The metadata endpoint pages 25 records at a time. Refresh from the first page if another editor changes the list. Never apply these fixtures to a public zone.

## Verify a restored role request

Run `python -I scripts/independence/rehearse.py --native security identity` in the disposable harness. Security creates an MFA-protected requester and two independent reviewers. Restore a pending change after requester logout. Reject the obsolete session, requester, target, tenant mismatch and simulated expiry. In the valid window, race two different verified reviewers. Confirm one approval, one conflict, correct audit attribution, unchanged direct grants and invalidation of the old target session. Verify the assigned permission only after signing in again. A restored decision queue is a snapshot. Reconcile newer decisions, revocations and MFA events before considering any future operational use.

## Compare an older iMail queue with newer acceptance records

Keep all workers offline. The internal `ithute_imail.workers.recovery.reconcile_acceptance` function has no route, scheduler or startup binding. An independently authorized caller must first verify the transport acceptance, original tenant, mailbox, optional provider account, job UUID and exact sent timestamp against a trusted newer snapshot. The function cannot authenticate the receipt issuer. A read notification or an ambiguous timeout is insufficient.

Run `python -I scripts/independence/rehearse.py --native imail` with disposable fixtures. The two new cases simulate a queued hosted job and an in-flight connected job already accepted after backup. Compare exact message bodies, recipients, sender scope, attachments and schedule. Preview inside a caller-owned transaction. Only the explicit apply rehearsal marks a matching restored row sent and clears its transient delivery secret. Roll back on discrepancies. Repeated or competing application must reconcile once. No message should reach a transport for these jobs. The original ambiguous job must remain unresolved. A matching local sent row records acceptance, without proving recipient delivery.

Keep mismatches, invoices, draft-linked sends, copied credentials, missing receipts, post-snapshot changes and unsupported sources offline for separate review. Do not restart workers on the strength of one receipt. Reconcile the complete queue and verify external evidence independently. No external provider, key service or production data was used.

## Recover an interrupted Mail Operations decision

Run `python -m scripts.independence.test_queue_recovery` from the repository root with the shared and Mail Operations backend packages, FastAPI TestClient dependencies, psycopg 3 and PostgreSQL tools. This is a separate synthetic exercise. It takes no connection arguments. The temporary cluster contains a frozen post-decision database and an earlier restore with two pending requests.

1. Keep writers, transports, retry and deletion disabled. Authenticate the source and restore separately and verify the product, tenant, cutoff and operator grants outside the database. An audit UUID alone cannot authenticate evidence.
2. Require an independently reviewed tuple of DecisionV1 records for one tenant. Pin snapshot and canonical queue ID, requested action, requester and distinct reviewer, both audit IDs, both timestamps and the decision. Keep this private evidence outside Git and logs. The fixture synthesizes this list from known actions and generated identifiers.
3. The offline `ithute_mail_operations.recovery.reconcile` function uses a read-only repeatable-read source snapshot. Use distinct database names. Pass the target connection inside a caller-owned transaction with autocommit off. The source and target require unfiltered ordinary account, review and audit tables, complete primary keys and validated tenant links. Reject row filtering even for privileged rehearsal roles. The offline comparison holds table locks on these three relations to prevent competing target writes and uses a bounded lock wait. It locks the tenant account, requires identical requests and request audit history and inserts only missing decision audit rows. Existing identical evidence is a no-op. Dry-run by rolling back the outer transaction. A conflict, ambiguous request, absent actor evidence, duplicate history or key collision requires investigation. Never delete an audit event to make a replay pass. Legacy request events omit the snapshot ID. In each database, require exactly one review at the event's tenant, queue ID and timestamp before comparing the approved snapshot, actor and action. If two snapshots share that key, keep the item offline and obtain independent evidence. The rehearsal challenges each side separately, including an extra isolated copy of the newer database.
4. Compare every restored table with the expected snapshot. Read the stored approval and rejection during the outage before testing any replay. Check separate operators, denial on contradictory decisions, idempotent replay during an outage, an empty pending list for these two items and no dispatch. Two restorers must collectively insert exactly two events. Roll back and isolate the target on discrepancies.

This exercise covers explicit decision records for existing requests only. Account and request creation, historical permission proof, host-to-product migration, completeness of the selected set and actual transport outcomes remain separate. An approved record cannot establish whether a mail node acted. Keep unknown outcomes on hold until separately reconciled.

## Complete Mail Operations queue review history

Run `python -m scripts.independence.test_queue_recovery` in the isolated environment described above. The existing v1 check compares individual decisions. To reconcile a complete tenant history across snapshots, use `ithute_mail_operations.recovery.QueueHistoryV2` and `reconcile_history(source, target, approved)`. Keep the provider and queue disconnected throughout.

1. Review the original tenant, capture time, every terminal `DecisionV1` and every still-pending `PendingV2`. Retain the original actor, request audit ID, action, snapshot, queue ID and timestamp for pending requests. Authenticate the snapshot, cutoff and reviewer authority independently. Keep this evidence private.
2. Preview inside a caller-owned read-committed transaction on a separate disposable restore. The source must support a read-only repeatable snapshot. Preview takes the same target table locks as apply and writes nothing. Compare decision, pending and missing counts. Stop on any unlisted review, stray receipt, changed actor, duplicate audit, late event or missing original request. A legacy request audit omits the snapshot ID. Require the queue ID and instant to identify a unique request in that tenant.
3. Only a separately reviewed `apply=True` on the disconnected fixture may add missing decision audits. Verify counts before committing. A conflict must leave no partial inserts. Compare the restored tables and retry after another backup and restore. Check that the pending item still reads as pending with dispatch disabled.
4. Rehearse two simultaneous restorers. Across both sessions only two decisions should be added in the three-request fixture. One item reuses a queue ID in a later snapshot. It must stay pending. No message has been retried, deleted or delivered. Uncertain external outcomes still need separate reconciliation.

## Verify Developer registration and suspended Hosting records

Install the shared, Developer and Hosting backends in an isolated test environment. Run the following from the repository root with PostgreSQL tools available.

```sh
python -m unittest discover -s products/developer/backend/tests
python -m unittest discover -s products/hosting/backend/tests
python -I scripts/independence/rehearse.py --native developer hosting
python -m scripts.independence.test_hosting_project_seed
```

The Developer drill checks a simulated policy outage and concurrent registration after an independent review. Expect one client, one registration audit, no webhook and no additional key. The unrelated synthetic key used earlier in the regression must remain revoked. Run Flutter tests in products/developer/frontend to check the 320px approval and registration flow, cancellation, stale data and uncertain receipts. A missing or inconsistent approval must never yield a new record.

The Hosting rehearsal separately verifies an unplaced suspended project and its metered usage after restore. A synthetic manager attempts to change its health path, resume it, request a database and preview a fixture image. Each operation must return 409 without changing any restored table. The service must refresh a stale cached assignment and hold the project lock against another writer. For placed projects repeat the disabled plan, package downgrade, unavailable domain and exact quota tests in the Hosting backend. Keep the import offline pending independent ownership and placement review. Read PHASE_71_SEEDS.md before interpreting its narrow coverage. Neither exercise contacts a provider.

## Compare scheduled mail before applying any receipt

Keep workers stopped. Use authenticated frozen copies, complete unfiltered tables and an independently reviewed tenant and mailbox inventory. Invoke `ithute_imail.workers.inventory.queue_inventory(restored, newer, tenant)` with the two separate PostgreSQL engines and one tenant UUID. Verify database identities and chronology independently. Never point this rehearsal at live mail. The function opens read-only repeatable-read snapshots and merges scheduled job UUIDs in order. Its output contains only aggregate counts. Content is compared in memory. No passwords, delivery secrets or OAuth credentials are selected.

- Sum all categories for the union of job IDs. Subtract newer_only for the restored count and restore_only for the newer count. Missing keys represent zero. Compare with independently verified totals for each tenant. An unknown tenant fails. An empty result cannot prove that a snapshot is complete.
- Investigate owner_changed, content_changed, state_changed, unsupported and one-sided records individually. Address, mailbox creation and creator, password epoch, connected account identity, authentication method and SMTP route changes require separate review. Attachments and recipients are compared as typed JSON.
- needs_receipt is a discrepancy requiring independent acceptance evidence. Only an authorized operator can verify a receipt. matching_sent means matching local records. Neither is delivery proof. Secret presence cannot validate an encrypted authority. A copied secret remains unresolved even when message fields match.
- unresolved_queued and unresolved_sending must stay on hold. Never treat equal queues as restart authorization. There is no automatic repair, dispatch or new API route.

Run `python -I scripts/independence/rehearse.py --native imail` in the disposable setup. The synthetic inventory has six jobs. Two need receipts before reconciliation and match sent records afterwards. Three queued rows and one in-flight row remain unresolved at the comparison point. The separate persistence suite tests missing and changed jobs across ten IDs and preserves the database constraint preventing foreign mailbox links.

## Cross-check independent mail inventories

Use the same disposable setup as above. Run `python -m scripts.independence.rehearse --native imail` and the PostgreSQL persistence suite. The read-only function `checked_queue_inventory(restored, newer, tenant, before=..., after=...)` takes two reviewed MailScopeV1 objects. Prepare each separately from trusted snapshot metadata. Do not infer completeness by generating the expected list from the database under test.

- Include the tenant UUID, a tuple of (mailbox, domain, creator) UUID triples even for idle mailboxes, (connected account, mailbox) pairs and (scheduled job, mailbox, optional connected account) triples. Only hosted jobs use None. Keep identifiers outside the repository and logs.
- The comparison verifies each list in the same read-only transaction as its payload stream. Duplicate IDs, missing records, extra records, conflicting tenant or mailbox links and changed ownership against the supplied scope abort the comparison. An empty queue is valid only with verified mailbox coverage. The original queue_inventory remains available for exploratory counts without this completeness check.
- This rehearsal uses one synthetic manifest twice because the restore must preserve every ID. Two receipts reconcile, three jobs are queued and one is in flight. Keep all four on hold. Independent manifest provenance, content completeness, verified authority and delivery decisions remain external prerequisites. Never use a matching count to start workers.

## Verify an Operations acknowledgement after restore

Run `python -m scripts.independence.test_operations_session` from the repository root with the local Operations package, shared security dependencies and PostgreSQL tools available. This uses synthetic local accounts on a separate disposable database. Only the Operations schema enters the temporary restore. The same isolated login service remains available during that restore. Expect two passes, one with enrolled MFA and one without security enabled. The drill checks licence denial, a discarded reply, wrong-tenant access, replay, one audit event, restored status and sign-out. It makes one simulated observation and tests no external agent.

In the standalone client select **Check incident status** after a lost confirmation. Use Enter to repeat a read. Expect the same incident ID through acknowledgement, escalation and resolution. A later incident on the same server must never substitute for the first. The screen must reject a different tenant, server, hostname, code, ID or stale revision. On unavailable status preserve the original receipt if present and reconcile local audit history. A status alone cannot attribute a write. The transition counts detect some inconsistent histories and do not establish historical completeness.

Run `python -m unittest discover -s products/operations/backend/tests` and `python -m scripts.independence.rehearse --native operations` from the repository root with the installed shared package and local PostgreSQL tools. Use only the included synthetic observer and an empty disposable cluster. Run `flutter test` from products/operations/frontend for the narrow-screen checks.

1. Confirm that the legacy concurrent acknowledgement remains idempotent. The second synthetic alert has a different incident ID. Two reviewed confirmations race for it. Expect one success, one conflict and one audit event for the authenticated actor.
2. The restore compares all tables with the source. The active acknowledged alert stays in history. It is excluded from the open review list. A reader cannot acknowledge it. The old confirmation and wrong-tenant replay must fail without modifying the restored tables.
3. Require a new authenticated review after an escalation. If a confirmation is interrupted, inspect history before retrying. No observation is sent to a server. Reconciliation of newer events outside the frozen snapshot remains a separate prerequisite.

## Review an open Hardware incident

Run `python -m scripts.independence.test_hardware_session` with the shared and Hardware backends installed and disposable PostgreSQL tools on PATH. The test signs in two synthetic local users and switches between two licence snapshots. A manager without licensed read access must be denied both reviewed writes. A reader must see the stored incident but cannot acknowledge it. Check that the manager's sign-out leaves the reader's session intact and that only one simulated reading and one acknowledgement exist.

Use **Check incident status** with Enter after losing a reply. Confirm the equipment, tenant, server, tag, incident ID and original opening time remain fixed. Expect a different severity to require a fresh review and an older revision to be rejected. A resolved timestamp must be later than opening. Confirm that a failed read leaves the original receipt visible, with no new write. Inspect audit history separately if the state is ambiguous. A stored status is not evidence of live directory ownership.

Use a disposable Hardware service and synthetic directory. In the standalone Hardware view enter a tag in Open incident, review the server and incident identifiers, severity, opening time and any maintenance deadline. Cancel or Escape abandons the review. Acknowledgement records the actor and leaves the incident open. Review the inventory again after an uncertain response. Never automatically resubmit a write.

The tenant-scoped `incident-review` endpoint requires an owner with read access. Confirmation also requires management access. Supply the exact preview including tenant, equipment, server, tag, name, audit revision, incident, severity, opening time, summary and maintenance deadline. New readings and even a window set then cleared invalidate the review. Existing direct acknowledgement remains available with its original contract.

Run `python -m scripts.independence.rehearse --native hardware` with disposable PostgreSQL. A simulated directory outage must prevent confirmation. Four simultaneous confirmations must leave one acknowledgement audit linked to the original incident and three conflicts. Check actor and incident after restoring the retired equipment. Replaying the earlier review must not alter the restored database or contact a provider.

## Verify Hardware retirement after recovery

Run `python -I scripts/independence/rehearse.py --native hardware` with the installed shared package and local PostgreSQL tools. The synthetic regression resolves a critical incident, refuses a directory outage, then races four copies of the same review. Require one receipt matching the recorded actor and asset, three conflicts and identical table contents after restore. Confirm a reader can still see both readings and the resolved incident. A reader cannot retire equipment. A manager cannot replay retirement, collect another reading or cross tenants. The restored adapters raise if contacted. Do not use a live server directory.

## Check scheduled message content before reconciling a receipt

Run the iMail persistence tests with two fresh local PostgreSQL databases, plus `python -m unittest discover -s products/imail/backend/tests -p test_recovery_content.py`. The same incomplete attachment in two copies used to satisfy equality. The scoped inventory and receipt reconciliation now check recipient lists, message lengths, the plain scheduled attachment fields, aggregate encoded size and canonical Base64. Invalid content in either copy stops review without clearing local authority or recording acceptance. A valid Base64 string can still encode incomplete or incorrect bytes. Compare with a separately trusted source and authenticate the receipt independently.

Use the scoped inventory for this check. The legacy unscoped count comparison remains diagnostic. Keep invoice and draft-linked jobs on hold for independent review. No SMTP call, dispatch, automatic retry or worker restart belongs to this drill.

## Check a correction after a lost reply

For an untracked delivery note or quotation with an uncertain correction, use **Check saved revision**. The comparison stays in the current signed-in panel. It reads the same document through the scoped account API. It never reserves a new number, resubmits the change or sends a message.

- Require the original ID, document kind, issuer, recipient, issue date and reference. Only the immediately following revision with the proposed detail or deadline is a match. This describes the stored value without asserting who wrote it.
- If the original revision and value remain, check again before editing. A slow request might still finish. If another revision appeared, reopen and review it. Never replace a newer revision automatically.
- Close the check to discard the in-memory comparison. A denied or missing document ends the check. A malformed or unavailable response leaves the check unresolved. After changing accounts or closing the page, reopen the document under the authorised account.
- In products/business_documents/frontend run `flutter test test/app_test.dart` and repeat with `--platform chrome`. Use a 320-pixel viewport. Verify keyboard focus moves to the read-only button and Enter issues one read. Check identity mismatch, changed issuer, tracking, outage and later revisions. Repeat with a screen reader separately.
- In the disposable native restore below, verify both revision-two records after disregarding the write replies. Expect two matching reads each, denial for an unrelated owner and tenant, read-only write denial and conflict on a stale revision. Compare all seven tables with the pre-read snapshot.

## Verify first delivery saves across a restore

In the standalone Business Documents app use a synthetic delivery note at 320 pixels wide. Review and press Escape to return to the form with all quantities intact. Press Enter on Review, then Tab from Edit details to Save. After an uncertain response, focus must remain on the warning. Enter and Escape there must neither replay nor discard the note. Retry only with the same request. Run `flutter test --no-pub test/create_delivery_test.dart` in the product frontend and `python -m scripts.independence.test_delivery_seed` from the repository root with the shared backend and document engine installed.

Use `python -I scripts/independence/rehearse.py --native business_documents` with local PostgreSQL tools and the installed shared backend. Run the product backend tests separately. The concurrency fixture starts four writers with one owner and request ID. Verify one annual series increment, one activity and identical receipts. The isolated recovery fixture reuses the request after restoring an encrypted note. Require the original receipt, no changes on replay and rejection of a changed address, read-only session or wrong tenant. Archive and audit errors must leave no note or series increment. After a lost response outside the current form, inspect the list before starting a new note. The test uses no real transport.

## Independently check scheduled message bytes

Run the iMail backend tests, the persistence suite with two disposable PostgreSQL databases and `python -m scripts.independence.rehearse --native imail`. Keep all real transport and workers stopped. The plain scheduled-message rehearsal checks six jobs and 256 decoded attachment bytes per job. One synthetic source intentionally contains copied authority. A successful content comparison cannot authorize that job.

1. Obtain independent, reviewed source records for each frozen tenant and snapshot. Do not derive expected values from the two stores under comparison. Keep approvals, addresses, digests, identifiers and messages out of Git and logs. Verify their provenance separately. The fixture uses the original synthetic inputs.
2. Use `measure_content(tenant, fields)` to build a private immutable `ContentV1` for each expected job. Supply a tuple per snapshot to `reviewed_queue_inventory` as prior_content and later_content alongside the separate MailScopeV1 relationships. Both content sets must exactly cover their respective jobs, including one-sided jobs. The check streams the scheduled records inside the same read-only transactions as the relationship checks. Any mismatch aborts the comparison. Only aggregate counts are returned.
3. The digest covers a compact ASCII-escaped JSON array in this order. Use `imail.content.v1`, tenant UUID, job UUID, mailbox UUID, connected account UUID or null, scheduled UTC timestamp with six fractional digits and +00:00, ordered To, Cc and Bcc lists, subject, plain body, HTML body, read-receipt flag and ordered attachments. Each attachment is an array of filename, media type, decoded byte length and lowercase SHA-256 of decoded bytes. Use standard UUID strings and SHA-256 over the whole array. Preserve the separate tuple of decoded lengths. The fixed binary vector in test_recovery_content.py checks compatibility.
4. For an independently authenticated acceptance, supply the expected ContentV1 to `reconcile_reviewed_acceptance`. Dry-run first. The helper rechecks the newer source and the locked restored record before matching or applying, including retries. Roll back the isolated transaction on any conflict. Keep the older comparison and receipt interfaces for compatibility. They do not require external content evidence.
5. Identical truncation, byte substitution and body drift in both copies must fail against the original evidence. Changed data after review must leave the job queued with authority intact. The native rehearsal races two reconcilers for each of two synthetic acceptances and checks one change plus one exact match per receipt. Three queued jobs and one in-flight job remain unresolved. Independently verify actual owners, sender authority, source completeness, receipts, transport outcomes and linked invoices or drafts before considering any restart.

## Compare Accounting access at two recovery points

Run `bash tests/postgres.sh` from the Accounting backend in its disposable environment with btree_gist. The new database test uses three companies for one synthetic subject. Confirm that the database owner cannot run the restricted check. The original active grant and a replacement role must both fail a later revocation review. Only the two other companies retain access.

Build a private `GrantReviewV1` with two immutable tuples of active Scope records, one from capture and one from the latest independent approval. Include every relevant company and subject, including removals. Supply the restricted disposable runtime URL to `verify_grants`. It checks the union under row security in one read-only snapshot. A removed grant must have no visible active role. Active entries require the exact role and approved company details. Results contain counts only. No grant is changed.

The restricted role cannot discover unlisted subjects. Empty evidence, duplicates, inconsistent records, missing current access or unexpected active roles require review. Check both lists against independent audit history and reconcile post-snapshot financial activity separately before any recovery decision.

## Exercise Hardware and Operations keyboard reviews

Use only a disposable product session with synthetic incidents or equipment. Run `flutter test --no-pub` in each installed product frontend and the shared frontend. The product panel fixtures use in-memory data. The shared fixture checks editor permissions and simulated session rejection separately.

1. With a keyboard at 320 pixels wide, submit a tag or hostname. For Operations, verify that the first incident review button receives focus and open it with Enter. Confirm the correct incident code or equipment tag and identifier before continuing.
2. Verify that Cancel receives focus first. Escape must return focus to the lookup field and leave history unchanged. Repeat the lookup and review. Tab to Confirm and activate it once. Check the returned audit reference and the exact reviewed identity. Acknowledgement leaves the incident unresolved.
3. Delay the directory reply and move to another editor before it arrives. Verify focus remains in that editor. Check that a grant for a different product does not expose the action. A rejected session must clear the editor and token.
4. Repeat manually in a signed-in standalone build with a screen reader, keyboard-only navigation, zoom and high contrast. Record focus visibility, reading order, notices and any clipped controls separately. Widget tests cannot replace this step.

## Review restored grants, journals and queue visibility

Use frozen, disposable stores and the same PostgreSQL and schema versions. Keep evidence private and separate from the restore. Do not log subjects, account data, digests or URLs.

1. Run `tests/postgres.sh` from the installed Accounting backend in a clean local environment with PostgreSQL and btree_gist. Its synthetic source stands in for an independently reviewed list. Supply every active company, subject and role in the current set of `GrantReviewV1`. Compare with `verify_grant_inventory` using the restored database's unprivileged owner in a read-only snapshot. An incomplete list, restrictive policy or different owner blocks verification.
2. Separately run `verify_grants` as the restricted runtime to check known active and revoked grants. Never give the runtime the owner connection. Compare `review_journals` evidence retained at capture with `verify_journals` on the restored copy under an authorised scope for each company. The script exercises one posted company through viewer and clerk access, then revokes the restored clerk. Ordered header and line contents must agree even when totals match.
3. For iMail run the disposable imail-persistence job's `test_persistence.py` suite. A checked empty queue requires visible ordinary tables, primary keys and validated ownership links on both sides. Investigate any filtered schema or missing dependency before comparing messages. Never disable row security to obtain a pass.

These comparisons cannot establish source authority, prove delivery, or reconcile activity after capture. Keep workers offline until separate reconciliation and approval.

## Verify all Accounting companies and iMail senders

On the frozen synthetic source, capture `review_journal_portfolio` with the dedicated Accounting maintenance role. Keep its immutable result separate from the restore. Compare with `verify_journal_portfolio` as restored owner. Run `verify_grant_inventory` and `verify_grants` with their respective roles. Then use `verify_runtime_portfolio` with the restricted runtime and the same approved grants. Treat any mismatch as a failed recovery. Record the count without a reader as an unresolved access gap. Never create a grant to satisfy this check. Run `bash products/accounting/backend/tests/postgres.sh` in the disposable PostgreSQL environment with btree_gist.

For iMail use `reconcile_approved_delivery` with independent `DeliveryReviewV1` evidence for the receipt, sender, relay where applicable and message content. Start with the default dry run. In disposable stores only, repeat with `apply=True` and verify replay. Stop for unexpected triggers, row filtering or sender drift even when both copies agree. Never transfer credentials with the evidence. Keep delivery workers stopped. Exercise the two synthetic cases with `python -m scripts.independence.rehearse --native imail`.

## Distinguish unavailable Accounting readers from excess access

Use `classify_reader_gaps` with the separately approved portfolio and grants on both frozen stores. Compare both counts. No membership rows and exclusively inactive memberships are different conditions. Neither authorises provisioning. Compare individual grant and company evidence separately since matching aggregate counts can hide substitutions. Require the sum to equal `without_reader`. Review every unresolved company privately.

The restricted portfolio check also looks for rows visible outside the selected company and membership, including before any company selection. An excess row is a failed recovery even when scoped totals match. The PostgreSQL fixture exercises a permissive policy only in the disposable recovery database, removes it and repeats the check. Its elapsed time includes reader selection and journal comparisons. It is a synthetic sample, not a service target.

## Verify the entire iMail queue before reviewing individual receipts

Run `python -m scripts.independence.rehearse --native imail` with synthetic fixtures. Keep all schedulers stopped. In `ithute_imail.workers.recovery`, supply `verify_queue_reviews` with two separately named, frozen stores, one tenant UUID and two private `QueueReviewV1` values in capture order. For each capture retain an independent MailScopeV1, an aware timestamp and one JobReviewV1 per approved job. Each job needs ContentV1, SenderV1, expected state and the exact acceptance time for sent items only. Never derive approvals by copying values from the restore.

The check compares metadata, recipient and content evidence, decoded attachments, sender route, status and timing in read-only snapshots. It rejects incomplete coverage and identical state drift across copies. Keep all unresolved jobs quarantined, even if both stores agree. A matching envelope or encrypted credential field cannot prove current send authority. Verify individual provider acceptance separately. Never use this inventory to send or restart anything.

## Inspect long standalone lists

Use Previous records and Next records on an authenticated product overview. Each page contains at most 20 rows from the current validated response. Paging stays local and requires no new request. A service reporting more results than it returned still needs its product-specific continuation contract. A changed session, product configuration or tenant discards the old view. Test with `flutter test test/product_overview_test.dart` in shared/frontend including the 320-pixel keyboard and delayed-response cases.

## Read earlier product notifications

Use a disposable product with its existing ProductLogin and ProductInbox installed together. The authenticated session response advertises `X-Ithute-Inbox: v1` only for a local product token on that application. The session JSON is unchanged. Without the capability the shared view makes no notification requests and shows no notification controls. No inbox, account or message delivery is provisioned at startup.

In the shared Flutter session view choose **Open notifications**. When more than 50 notices are visible, choose **Older notifications** for the next page. **Latest notifications** refreshes from the start. Reading the list leaves the status unchanged. **Mark as read** updates one visible item after server acknowledgement. Refresh after an uncertain response. **Close notifications** clears the displayed items. Signing out, changing scope or expiry discards the view and any late reply.

Choose **Mute new notifications** to discard future in-product notices for the verified account. Existing history stays readable. **Enable new notifications** allows later events. Events suppressed while muted stay suppressed even on retry. If the server response is uncertain, choose **Latest notifications** to read the stored preference before another change. This control does not change email or external delivery settings. Before reopening a restored inbox, run the [offline preference and history comparison](PHASE_71_SEEDS.md#private-product-inbox-v1).

The tenant inbox GET accepts the preceding page's final visible ID as the optional `before` query parameter. The server looks up its time and ID within the authenticated account and uses that descending sort order for the next page. This is a moving list. Refresh the first page to see later arrivals. The cursor conveys no authority. Missing, hidden, foreign or ambiguous IDs return 404. Malformed or repeated cursors return 400. Clients never receive internal event keys.

Run `python -m unittest discover -s shared/backend/tests -p test_notices.py` with the shared package installed. In the disposable PostgreSQL login harness run both security modes with 51 synthetic notices per product. In shared/frontend run `flutter test test/notices_test.dart`. Check keyboard navigation, status announcements and wrapped text with assistive technology separately. These are private in-product notices. No real transport, mailboxes or provider access are required.

## Verify a hosted iMail archive in isolation

Run the [Maildir rehearsal](PHASE_71_SEEDS.md#imail-hosted-maildir-v1), then the iMail backend tests. The synthetic two-folder case checks all four messages, both body alternatives, binary attachments, read flags, UID files and timestamps. A second case rechecks both mailbox projections even on replay. Use the existing network-disabled Dovecot job for the independent provider reopen. It checks the original path-only archive as well as a separate owner-bound trial against the same UID validity, UID, unseen count and raw content. Treat a skip as missing evidence.

## Verify a tenant's Maildir set

Run `python -m scripts.independence.test_maildir_group_seed` and the existing single-owner and Office hosted exercises separately. The [group rehearsal](PHASE_71_SEEDS.md#one-tenant-with-multiple-approved-maildirs) verifies private plain text, HTML and binary attachments in two folders with identical names across two homes. Preserve the time comparison, duplicate and missing mailbox cases, owner change during staging, concurrent replay and same-size content conflict checks. No filesystem path is returned on preview.

## Verify every approved Accounting journal reader

On a frozen disposable restore run `products/accounting/backend/tests/postgres.sh` with its existing PostgreSQL and extension prerequisites. Compare the maintenance inventory and active grant set first. A successful membership lookup for one reader says nothing about the next reader. The restricted portfolio check reads the full approved journal history under every current grant and tests previously approved but now revoked subjects with all four relations expected to be empty. Keep the separate grant check and company exclusions. The result still counts distinct companies. Work scales with grants and journal lines, so measure again before setting recovery budgets. A discrepancy blocks reopening. Never create a grant to clear a missing-reader report.

## Verify a Customer Operations decision after an interrupted reply

The reviewed GET, POST and status endpoints each require licensed read and owner access at request time. An identical replay by the recorded reviewer is idempotent. A second reviewer gets 409 even when submitting the same choice. A missing or contradictory application event blocks the reviewed path before a trial or notification is added. This check uses local records and cannot establish the historic authority of imported staff.

Use **Check recorded decision** after an uncertain reply, conflicting review or plan outage. The panel compares the original tenant, applicant, company, submission time and plan with a fresh local read. The current account must be an independent reviewer with both `customer.read` and `platform.owner`, including their licence checks. The read never resubmits a decision or invokes the plan service.

- A pending result can still change. Recheck or load the application before making a new decision. An approved result shows the recorded trial request duration. Verify actual subscription state separately.
- A closed result identifies whether the reviewing account made the decision. No other reviewer's ID or rejection text is returned. The screen flags a different decision or duration and discards the in-memory comparison on a fresh application load.
- A conflict requires independent review. Verify that the applicant, separate reviewer, trial record and matching local submission and decision events agree. Missing, duplicate or inconsistent events must prevent confirmation. Historical host events need separate mapping.

Run `python -m unittest discover -s products/customer_operations/backend/tests` and `python -m scripts.independence.rehearse --native customer_operations` with synthetic fixtures. Verify a single trial request and notification in the reviewed race and compare the full snapshot before and after status reads for both restored tenants. In products/customer_operations/frontend run `flutter test test/app_test.dart` and repeat with `--platform chrome`. Review the result at 320 pixels wide and check announcements with assistive technology separately.

## Customer Operations ticket assignment

Use a verified tenant session with both `platform.owner` and `customer.read`, plus both entitlements when licensing is enabled. The product's staff directory must positively confirm the actor for this tenant. The standalone screen offers **Take a support ticket** to owners. Enter a number such as `MD-20261230-A1B2C3D4`, choose **Check ticket**, verify the number and priority, then choose **Assign to me**. The action only claims an open, unassigned ticket. It does not replace another assignee, grant permissions, send a message or reveal note contents.

Under the Customer Operations tenant API, GET `ticket-assignment?number=…` returns a review with tenant, ticket and staff identifiers, priority, audit revision and message count. POST the same fields to `ticket-assignment`. The product checks the directory again and compares the review under account and ticket locks. The assignment and one audit event commit together. A missing audit history, concurrent claim, added note or changed priority requires a fresh review. For 403 verify permissions, tenant and actor. For 409 recheck ticket and directory state. For 503 restore directory access first. If the response is lost or the receipt does not match, inspect assignment and audit history before retrying.

Run `python -m scripts.independence.test_ticket_assignment` with the local product and shared backend dependencies and PostgreSQL tools. The fixture creates four synthetic staff logins and a customer, races four valid reviews, then restores only the customer_operations schema to a second disposable store. It creates independent login storage with fresh credentials there. Expect one assignment, three conflicts, the same audit ID after restore and no additional notification. Original sessions must fail in the new store. Replays, foreign tenant requests and signed-out sessions must fail. The simulated directory does not establish a trusted mapping of historical staff accounts.

## Accounting runtime permissions after restore

Use `verify_runtime_portfolio` on a frozen disposable restore under the restricted login. It checks effective database, schema, table, column and function privileges in the read-only snapshot before applying any company selector. The existing row checks still run for unscoped, revoked and active readers. Never repair a grant as part of verification.

- Check all 25 company relations and the migration history. Require active, forced row security on the company relations. The migration history must be readable without a company selector and must have row security off.
- Reject ownership, database or schema creation, deletion, truncation, trigger creation, references, delegation and direct writes outside the table and column limits in the shipped migrations. Include privileges inherited through PUBLIC. This comparison imposes an upper limit on direct writes. Use the transaction regressions to detect missing operational permissions.
- For migrations 001–006, compare all 23 Accounting function signatures, result types, security modes, owners and fixed search paths against the [restore contract](../../products/accounting/backend/src/ithute_accounting/persistence/journal_recovery.py). The schema and routines must belong to the separate database owner. Only catalog-confirmed members of the `btree_gist` extension in this schema are excluded. Reject extra overloads and missing functions. Review any future migration together with the function list.
- Require runtime execution on the nine command functions and the `permitted` policy helper. Deny execution on internal posting, stock and calendar helpers and on restricted trigger functions. The six trigger functions left public by the migrations may have tighter execution rights. Reject delegation on every function and public execution of any command, including when the runtime already has its own direct grant.
- Run `python -m scripts.independence.test_accounting_visibility` for the empty-table checks. Run `tests/postgres.sh` from the Accounting backend for a full disposable restore. The latter tests five table, database or row-security changes and seven routine changes in the restored fixture only. Each change is undone before proceeding. Require the original reader coverage after each group. Never run these mutations against an existing store.
- If a check fails, preserve the original backup. Keep access closed and review the restored permissions against independently approved grants and migration history. A clean comparison cannot prove the completeness of source records, historical rights, function bodies, extension integrity, other roles’ grants or operating approvals.

## Restricted Accounting visibility and mail transactions

Use `python -m scripts.independence.test_accounting_visibility` with the shared and Accounting packages and disposable PostgreSQL. It creates 25 synthetic relations and a temporary role to test what the visibility query does when a row is visible. It checks foreign or null company identifiers, absent scope, unexpected membership and same-company audit restrictions. This is a probe of the checker. For actual policies run Accounting's disposable `tests/postgres.sh`. It tests the real runtime login on the restore, including temporary policy faults on accounts and audit. Keep the original portfolio, revoked-reader and journal reconciliation checks. Row visibility alone cannot establish balance or source completeness.

For iMail use `python -m scripts.independence.rehearse --native imail`. A queue comparison must run on transactional PostgreSQL connections. It establishes and verifies read-only repeatable-read snapshots on both sides. A receipt uses a frozen source and a caller-owned, writable read-committed restore transaction. Reject autocommit and stale target isolation before taking locks or modifying the queue. Roll back failed or unapproved work and keep schedulers stopped.

## Signed iMail recovery rehearsal

Run `python -m scripts.independence.test_mail_receipts` using the existing disposable iMail dependencies. This exercises a local reviewer signature. It cannot prove provider delivery. Independently confirm transport acceptance and retain separate sender and content evidence before reviewing any receipt. Keep uncertain deliveries quarantined. No signing, retry or reconciliation runs on startup.

1. Pin an Ed25519 public key, reviewer ID, tenant, unique rehearsal identifier and validity interval independently from the approval. Never accept a key from a submitted packet. Reject revoked or untrusted reviewers before constructing the policy. Key distribution and revocation are external requirements.
2. `mail_receipts.approval_bytes` defines the private v1 signature input. It binds the review window, job, mailbox, sender, optional relay, acceptance time, content digest and ordered attachment lengths. Protect the metadata and never log the signing input. No password, token or signing key belongs in the evidence.
3. Use a clean caller-owned disposable transaction with `reconcile_signed`. A dry run is the default. The second signature and expiry check runs inside the savepoint after row locking. Roll back on any conflict and verify the resulting store separately. An expired approval needs fresh review. The signed path requires the same content, sender, authority and independent source checks as the unsigned rehearsal.

The test creates ephemeral keys, rejects substituted identities, routes and content, simulates expiry while waiting, and compares two disposable restores. Two concurrent requests on a separate copy must give one reconciliation and one exact match for each of the hosted and relay fixtures. This test does not enable transport.

### Per-recipient iMail acceptance v2

Use `python -m scripts.independence.test_mail_receipts` for the v1 and v2 disposable tests. Keep scheduling and outbound transport disabled. A v1 approval binds the message to a review but cannot attest individual recipient outcomes. Never substitute it for a missing v2 decision.

1. Pin the reviewer and scope independently as above. In a private `EnvelopeV2`, pair the reviewed delivery with ordered To, Cc and Bcc tuples of `RecipientV2(address, outcome)`. Record each outcome as `accepted`, `refused` or `unknown`. Sign the exact `mail_receipts.envelope_bytes` input offline. Keep the packet, addresses and signing input out of logs and source control.
2. Use `reconcile_envelope` in a clean, caller-owned restore transaction. Start with the default dry run. It checks the signature and window, verifies both stores and compares the ordered groups under the restore row lock. The rehearsal requires a primary recipient and supports up to 100 entries per group. It checks normalized mailbox syntax locally without DNS. Duplicate addresses across any groups, ambiguous casing, missing or extra recipients, moved or reordered entries and partial acceptance all require review.
3. Only a complete, independently trusted acceptance can proceed to `apply=True`. Verify the result and commit the disposable transaction explicitly. Expiry during lock acquisition or reconciliation causes the savepoint to roll back. On rejection roll back the caller transaction, retain the hold and investigate privately. Never retry a delivery on the basis of missing evidence. An exact replay still requires a current approval.

The fixture uses ephemeral keys and simulated acceptance. The rehearsal neither sends mail nor proves inbox delivery. Authoritative provider capture, trust distribution and reviewer revocation remain separate requirements.

## Review a Billing plan draft

The draft is a tenant's internal preference. It never changes a subscription, activates service, creates an invoice, grants an entitlement or initiates a payment. The catalog remains under separate administration.

1. In a fresh disposable Billing database initialized by the standalone package, call `ithute_billing.plan_drafts.provision(engine)` once. This explicitly adds `billing.plan_draft_history_v1` with a primary key on tenant and revision. Existing deployments do not acquire this table automatically. Configure `create_app(verify=login, sessions=sessionmaker(engine), meter=local_meter, plan_drafts=True)` with a synthetic meter and isolated product login. The default remains off. Use a separate database owner to provision the table. The application only appends and reads draft history. Plan selection also uses a shared PostgreSQL row lock on public candidates.
2. Require both `billing.read` and `billing.manage`. Map both to the applicable features when using product licenses. Review the organisation, public plan name and code, allowances, minimum term and metering result. Exceeding an allowance is a warning for evaluation. This screen cannot establish eligibility or make a quote. Use **Review plan draft** and select a candidate. Check the confirmation before **Save draft**. Cancel leaves the old draft in place.
3. Under the verified Billing tenant, GET `plan-draft` reads the latest preference and alternatives. POST accepts only the reviewed revision, plan ID and review value. It rechecks tenant, actor, public terms and usage. A revision conflict or changed input requires a new review. The server can recognize an exact replay of the latest saved action by the same actor. Both the retry and the status lookup withhold a plan receipt if the plan has changed, retired or become hidden. A conflict returns 409 without a plan ID or review value. An unchanged replay works without the meter and appends no new decision. If a response is lost, use **Check last decision** in the same session. The panel makes one GET to `plan-draft/status` and sends no draft details or review value. It compares the signed-in tenant, next revision, plan ID (null for withdrawal) and exact review value with the original choice. A positive result confirms only a recorded draft action. Treat review values as private and keep them out of logs.
4. **Withdraw draft** requires separate confirmation. This records a new revision with a null plan ID. A hidden, retired or changed plan is labelled outdated without disclosing hidden terms. A failed meter prevents new choices but permits withdrawal. Leave drafting disabled if storage or permissions are unavailable. Disable the feature flag to stop use while preserving history. No destructive rollback or production migration is included.

5. Interrupt the reply after a synthetic save and after withdrawal. While the usage meter is offline, check the latest action twice against the restored store and verify identical snapshots. The route requires both licensed permissions and the original manager. It declines to return a receipt if there is no history, another manager acted last or a selected plan is hidden or has different terms. It does not call the meter. A conflict cannot distinguish a missing save from a later change. Use **Reload draft** for a fresh review. Loading a new review or leaving the session discards the in-memory comparison.
6. Check that a network error during the lookup permits another read without a second write. A revoked session or permission must stop the check. Try a later revision and a different plan in the test fixture. Neither may confirm the original selection. The draft and application review routes require integer JSON tokens for revisions, allowances and trial days on native and web. Keep unrelated routes with fractional values unchanged.

Run `python -m scripts.independence.test_plan_draft` and `python -m scripts.independence.test_trial_session` with disposable PostgreSQL, shared login and security dependencies. The draft test compares complete synthetic Billing snapshots before and after the workflow and restores the Billing schema separately from login. From the Billing frontend run `flutter test test/plan_draft_test.dart` and repeat with `--platform chrome`. Check narrow layout, keyboard access, duplicate taps, cancellation, incomplete replies and withdrawal while the meter is offline. Real operator acceptance and historical commercial authority remain open.

## Billing plan comparison

With `billing.read`, choose **Compare plans** in the standalone Billing screen. The tenant-scoped GET endpoint `plan-comparison` applies one usage reading to the public catalog, excluding retired, legacy, inactive, hidden and tenant-specific effective plans. The server uses the existing allowance and overage rules. An unpriced excess is reported as above the allowance. Inspect the named resources before making decisions. This comparison does not quote a price, establish eligibility, change a subscription or capture billable usage. A missing or malformed reading must clear prior results. Use the disposable Billing regression to compare two tenants, failed meters, concurrent reads and an invalid catalog entry.

## Reconcile every Accounting chart after restore

Use `ithute_accounting.persistence.chart_recovery.review_charts` on a frozen disposable source under its unprivileged maintenance login. Review the company metadata, number of accounts and versioned digests independently. Retain them privately alongside the journal and grant inventories for that same recovery point. Do not take the expectations from the restored database.

Run `verify_charts` with the restored maintenance login. It compares all companies, including those without a reader, checks account ancestry and verifies that journal lines have a same-company account. Supply the same approved tuple as `charts=` to `verify_runtime_portfolio` with the restricted login and the approved journals and grants. This adds the chart comparison to each active reader's scoped journal checks. The existing call without that keyword checks journals and boundaries only. Keep companies without active readers separate from verified reader counts. Never create rights to fill a gap.

Reproduce with `bash tests/postgres.sh` in the installed standalone Accounting backend with disposable PostgreSQL and btree_gist. The script uses synthetic accounts, restores a separate database and introduces a restrictive policy hiding one clerk's accounts. The restrictive policy must stop both maintenance inventory and the clerk check. Separately, a narrowed scoped_read policy must leave the owner inventory intact and still fail the clerk check. Both checks must pass after the original policy is restored. Treat any discrepancy as a reason to keep the restore offline. Comparisons do not prove that the original classifications were correct.

## Accounting transaction cleanup

Run `bash products/accounting/backend/tests/postgres.sh` only in a disposable test environment with btree_gist. Check both `test_close_after_failed_commit` and `test_direct_source_bypass_and_audit_rollback`. The first uses temporary tables to defer rejection until commit. The second checks the existing purchase constraint. Both must preserve the database error and close the dedicated connection. Check the logs for connection warnings as well as the test summary.

## Offline role decisions

Run `python -m scripts.independence.test_role_recovery` with disposable PostgreSQL and the Hardware backend on the Python path. This exercises the local MFA and approval endpoints and restores three synthetic snapshots covering pending, granted and withdrawn access. The role snapshots omit credentials, sessions, device state, factors and sign-in flows. Only the synthetic account scope, status and direct grants are projected alongside the role history. No provider is contacted.

For independent review, use only isolated, frozen, unfiltered copies with the original product_login schema and distinct database names. Have a separate reviewer confirm the latest complete source and retain the private RoleReviewV1 result from `role_recovery.review` outside source control. Compare that source and the candidate using `role_recovery.reconcile`. The check reads account scope, direct permissions, role requests, decision history and current memberships. It does not select credential fields. Keep divergent copies isolated and investigate from the independently approved history. Never replay grants automatically.

Matching counts alone cannot establish authority. The comparison requires matching content, complete role history and consistent membership versions. It cannot prove the source is current, validate the configured role catalogue or authorise a restart. Independently verify policy, revocations and session invalidation. The default exercise uses Hardware. Add `--catalog` in a complete development checkout to exercise all 14 product adapters on independent disposable stores. These are synthetic roles. The native adapters use the same simulated services as the login regressions. Keep actual business grants, company membership, policy versions and licensing subject to separate review.

### Check a pending role proposal

Use a disposable tenant and a requester who has direct `guard.request` and a verified MFA session. Confirm that `guard.review` and `guard.audit` are absent. Open **Request a role change**, select a subject with **Check assignment**, choose a role or withdrawal and submit it once. Interrupt the response in a local fixture. The Security app offers **Check my pending request**. It never retries the submission automatically.

The existing product-local POST `security/role-proposals` accepts a separate, read-only check. Wrap the exact reviewed fields in a single `check_pending` property. Keep the body private. Do not put subjects, permissions or session details in URLs or logs. A check cannot enqueue, cancel or decide a request. The original preview and submit contracts are unchanged. The check requires the same product, tenant, active target, authorized requester, assignment, history count before submission, role and permissions. It respects an installed feature restriction on `guard.request`. The current catalog must still match. The server requires one extra record, one unexpired pending request and a single matching request event. A receipt confirms a matching pending action by that account. It cannot prove which device sent the request or establish its eventual outcome.

- If the connection fails again, repeat only the check. **Dismiss check** forgets the local fields. Signing out clears the session. Neither action withdraws a proposal.
- If the history changed, the request expired, a decision was made or the check is unsupported, do not infer rejection or retry blindly. Use a separate reviewer and auditor to verify the outcome. Continue to require independent approval for every change.
- Run the isolated `scripts/regression/product_security.py` fixture and the 14-product role recovery rehearsal. Verify no request or audit growth after concurrent checks, no exposure of another requester's receipt and denial after a decision. Repeat `flutter test test/app_test.dart` and `flutter test --platform chrome test/app_test.dart` in the Security frontend. Check a narrow screen, rapid taps, stale receipts, fractional version tokens and loss of access.

### Verify the restored role catalog

Run `python -m scripts.independence.test_role_recovery --catalog` with all 14 product backends available. Use only frozen disposable copies. Each product exercises three different snapshots. A pending proposal confers no privilege. An approved grant must match its role definition. A withdrawal must remove its permissions while preserving the history.

1. Obtain an independent review of the exact catalog and its revision for the whole period. Construct separate local `ProductSecurity` instances from the source and restore configurations. Never derive the candidate settings or either revision from the expected result. Revisions must be nonempty ASCII identifiers up to 128 characters, beginning with a letter or digit and otherwise allowing letters, digits, dots, underscores and hyphens.
2. Use `role_recovery.review_policy(source, revision)` for a private `PolicyReviewV2`. Keep it separate from the databases. It covers the existing account and decision history plus the complete configured catalog. Each historical proposal for a role must match its exact permission set. The empty role represents withdrawal. The v1 history check alone cannot verify the catalog.
3. Call `reconcile_policy(source, restored, approved, source_revision=left, restored_revision=right)` with the reviewed record and the independently obtained versions. It compares both copies with that record and returns aggregate counts. Two equally changed copies still fail. A missing role, changed permission, stale revision, different unused role or policy reload detected on readback requires fresh investigation.

This single-policy protocol cannot prove the origin of a revision or the absence of changes between captures. It deliberately rejects history requiring different definitions of the same role. Keep that failure visible and use the separate multi-period comparison below only with independently verified inputs. Never apply grants, reset sessions or enable a service from either result.

### Verify roles across policy changes

Run `python -m scripts.independence.test_role_recovery --catalog` in the isolated workspace described above. The same command retains all single-policy cases. The additional rehearsal changes a synthetic operator role from collection to inspection only after a separately approved withdrawal. It exercises both tenants, requires a fresh request and approval, checks revocation of the earlier session and compares two reads against the fourth restored store. No historical password, session or second factor is copied. This is an offline consistency check. It does not import or grant access.

**Before comparison**

1. Obtain two independently frozen, differently named local databases for the same product. Keep the expected evidence outside both stores. Require a separately reviewed list of changes, including explicit event boundaries and who could request and decide changes under each policy. Do not infer authority from an existing grant, the event actor or the current configuration. A database sequence alone does not prove which policy was in force. Stop on uncertain ordering, intervening policy changes with no matching role events or missing capture evidence.
2. For each copy supply a tuple of at least two `role_recovery.RolePeriodV3` records in order. Each record holds the product key, unique revision, inclusive first and last role event IDs, full catalog, requester roster and reviewer roster. Use a sorted tuple of distinct role names paired with sorted permission tuples. Include unused definitions. Represent each roster as a sorted, unique tuple of tenant and subject pairs present in the account directory. The empty role remains reserved for withdrawal.
3. Require complete coverage of the ordered role events. Non-role events may occur between them. The check rejects a split request and decision, a backward timestamp, a wrong membership version and an outstanding role at a policy change. A cancelled proposal can be reconciled only when an approval in its own period invalidates that target or requester in the same tenant. There is no independent cancellation timestamp in this projection. Open proposals, unexplained cancellations and changes with surviving grants require separate evidence.

**Compare and retain evidence**

1. On the approved frozen reference, use `review_timeline(policy, revision, periods)` for a private `TimelineReviewV3`. Independently review the source authority, all boundaries and the effective final catalog before accepting it. Keep it separate from candidate data. Do not log the rosters or digest.
2. Use `reconcile_timeline(source, restored, approved, source_revision=left, restored_revision=right, source_periods=original_periods, restored_periods=copy_periods)` with independent product security configurations and their own reviewed inputs. Expect aggregate counts only. The fixture checks four accounts, five requests, four decisions and two periods per product. The final definition must match each configured catalog. A stale restore, an altered unused role or a different roster on both copies must fail.
3. On mismatch, preserve both copies and review the discrepancy separately. Repeat from clean disposable stores. No retry may change the source, approve a request, overwrite history or reactivate a session. Keep historical staff authorization, consent, independently authenticated policy provenance and central revocation evidence separate from these synthetic results.

## Mail Operations review receipts

Run `python -m scripts.independence.test_queue_session` and `python -m scripts.independence.test_queue_recovery` separately in the disposable environment. The first logs in a requester and a reviewer, drops the decision response body and checks the original snapshot through a read-only request. Withdrawing either view or decision access must deny the lookup. Forty reads with four workers must agree without changing either audit event or contacting the queue. Check expiry and independent logout. The second compares both decisions against an earlier restore with the snapshot provider offline. The fixture resets no live accounts and calls no transport.

For an interrupted confirmation, press Enter on **Check saved decision**. Compare the queue item, requested action and snapshot. The saved outcome may differ from the last attempted decision. Avoid resubmitting on an unknown result. Treat mismatches, duplicate decisions, requester self-approval and decisions predating the request as reconciliation failures. Reloading reviews discards the temporary lookup. Preserve source evidence separately and keep dispatch disabled.

## Local Domains order review

Run `python -m scripts.independence.test_domain_review` with the shared and Domains packages and disposable PostgreSQL tools. Keep the authentication database separate. This fixture generates 1,024 synthetic orders with 512 matches, 256 unrelated names and 256 later records from another tenant. Verify the eight expected order IDs, dates, terms, status and total without exposing provider replies, actor IDs or DNS values. Require the same result before and after restoring only the Domains schema. Check the unrelated tenant, canceled licence and revoked session are denied. Compare all tables after the four readers finish.

In an isolated frontend, enter `Example.Invalid.` with a synthetic claim and submit from the keyboard. Confirm a completed order alone leaves ownership unverified. A verified external claim should show no draft. For platform claims compare the unpublished count and revision while editing the draft. If any detail disagrees, stop and reconcile the source. Use `python -m scripts.independence.test_domain_order_seed` separately for closed manual registration replay. No DNS publication, registrar actions or activation of imported accounts are part of the review.

## Restored trial eligibility

Run the Billing backend unit suite and `python -m scripts.independence.rehearse --native billing` with local PostgreSQL tools in the isolated workspace. The native exercise creates a separate synthetic trial after the existing simulated invoice checks. Two clients read all nine entitlement types after the trial ends, including a fixture with a future grace date. The trial must receive no new resource grants, invoice or payment history. Both tenant summaries must remain unchanged across those reads. Check that the active tenant cannot read the other tenant's trial.

Compare the entire database after restore. Replay the storage decision one microsecond before the trial, at its start, one microsecond before expiry and at expiry. Only the middle two may allow storage. Repeat at the current time for the expired fixture. Confirm the stored subscription and usage history are unchanged. Do not use a provider account or production database.

### Signed-in Billing trial review

From the isolated test environment run `python -m scripts.independence.test_trial_session` with local PostgreSQL tools and the Billing and shared Python packages available. It creates disposable source, destination and login stores. The meter deliberately fails. Check that the trial read still succeeds while the usage summary returns 503. The rehearsal restores only the Billing schema, then checks the same evidence with the separate login store. Licence withdrawal must block reads and a signed-out session must be rejected. Both password-only and MFA runs must pass.

Run `flutter test test/trial_test.dart` in the Billing frontend for keyboard, narrow display, timing and refresh cases. If dates conflict, leave the subscription unchanged and reconcile its ownership and original UTC boundaries before retrying. Keep checkout and all external calls disabled. These checks do not demonstrate recovery of an identity store or a live payment integration.

## Domains address drafts

Run `python -m unittest discover -s products/domains/backend/tests` and `python -m scripts.independence.test_domain_addresses` with shared and Domains installed and PostgreSQL tools on the path. Use only the generated local service, separate authentication database, simulated TXT challenge and disposable claim. No DNS server or registrar is needed.

Check the two competing sets for one success and one conflict. Ignore the write response bodies and read the exact host. Compare the draft with the complete zone and restore the Domains schema into a fresh database. Verify a single revision, a single insert audit with the winning count and actor, identical table snapshots, replay rejection and denied access after logout. During the simulated package outage or licence denial the original snapshot must remain unchanged. The backend cases also force audit failure after flush and reject inconsistent stored values.

From `products/domains/frontend` run `flutter test test/address_test.dart` and `flutter test --platform chrome test/address_test.dart`. Repeat the [operator steps](../../products/domains/README.md#add-a-draft-ipv4-address-set) using an isolated signed-in session. Inspect keyboard focus, status announcements and the visible name and lifetime at narrow width. A matching read after a lost reply cannot identify which writer succeeded. Reconcile against local audit history and leave publication disabled.

## Hosting cancellation after restore

If the reply to **Confirm cancellation** is lost, stay in the same session and use **Check cancellation receipt**. The general reservation search can display the recorded state. The receipt also checks the original requester, current placement, creation evidence, cancellation event, quota amount and event times. It requires both `hosting.read` and `hosting.manage` with a current local licence. The lookup does not contact Billing or any provisioning agent.

- A queued request still counts toward usage. Check again before acting. A receipt never resubmits the cancellation.
- A cancelled result must match the original tenant, request ID, project, node, engine, name and size. Check the usage totals separately. The name stays reserved.
- If history conflicts or the request has already been claimed, stop and reconcile independently. An unconfirmed outcome keeps the original request ID selected. Review the receipt until a matching queued or cancelled result resolves the ambiguity. An access denial ends the comparison for the current account. A matching queued result permits a fresh review and explicit confirmation. Never use another operator's session to confirm it.

Run `python -m scripts.independence.hosting_browser --http-only` in the disposable PostgreSQL environment for the supplementary real HTTP fixture. The compiled browser test (`python -m scripts.independence.hosting_browser`) additionally requires Hosting's standalone Flutter web build and isolated Chromium. Its 360-pixel viewport exercises local sign-in, keeping a reservation, fresh review, confirmation, receipt checking and sign-out. The fixture returns a synthetic 503 after the real local commit and disables the simulated plan provider. Require exactly one cancellation POST, a matching receipt and unchanged audit and quota totals on further reads. Confirm receipt access is confined to the requester. This test never allocates a database on a hosting node or communicates with an external provider.

The tenant-relative GET route is `databases/cancel/status?id={request_id}`. The original POST contract is unchanged. The Flutter test exercises mismatched evidence, queued status and recovery without repeating a write. Run it in `products/hosting/frontend` with `flutter test test/app_test.dart` and `flutter test --platform chrome test/app_test.dart`.

Run `python -m scripts.independence.test_hosting_cancellation` with the shared and Hosting backends installed and local PostgreSQL tools available. Run the [Hosting regressions](../../products/hosting/README.md#regression-checks) in a separate empty loopback database. Both exercises prohibit agent calls. The restore test uses a generated reservation, a constant test storage placeholder and a separate authentication database. It discards the creation response body. No real database is provisioned.

Compare the complete Hosting schema with two disposable restores. On the first copy change only the synthetic creation actor. The original owner must receive a conflict, the second manager must not find the reservation, and the audit, usage and queued state must remain unchanged. Keep a conflicting restore isolated. Never edit its audit to force acceptance.

Use the second, untouched copy for recovery. Verify disabled licensing, ineligible package and different manager denials. Cancel as the original requester and discard the response body. In a fresh client verify the same record, released database count and bytes, one creation and one cancellation event and a rejected replay. Sign out and confirm the old token cannot read the reservation. Compare the original and conflicting stores again. No placement or credential callback may run on either restore.

Take a third disposable copy after cancellation and compare it with the committed snapshot. Four parallel receipt reads must match without calling the plan service. A second manager gets 404. Compare every product table before and after the reads. An inconsistent cancellation actor in the disposable copy must produce 409 without changing the copy.

## Queue request evidence

### Requester receipt after an interrupted response

While still signed in as the original operator, use **Check saved request**. Only a configured tenant reader with permission to request reviews can use `GET /queue/reviews/{snapshot_id}/{queue_id}/{action}/receipt`. Match the canonical ID and action to the frozen snapshot. A later observation can reuse an ID. Never fall back to the current queue. If there is no match, leave the outcome unresolved. Resolve conflicts against the reviewed capture before making any decision. Dismissing the check or leaving the session discards the in-memory reference. A local receipt never establishes transport or delivery.

In a disposable copy, retain the original approval, rejection and a later pending deletion under a reused ID. Disconnect the provider. Check each receipt as its requester and check the separate reviewer status. Require matching state and unchanged tables. The other operator must not be able to retrieve the requester's receipt. Repeat after disabling each required feature and revoking the session. Keep existing request and decision permissions separate.

Install the shared and Mail Operations backends locally. Run `python -m unittest discover -s products/mail_operations/backend/tests`, the [loopback regression](../../products/mail_operations/README.md) against an empty disposable `mail_operations_tmp`, then the two isolated exercises.

```sh
python -m scripts.independence.test_queue_session
python -m scripts.independence.test_queue_recovery
```

Check the requester, action and recorded instant against the matching audit. The batch fixture includes 32 entries, another tenant and a reused ID at a different instant. A missing, conflicting or duplicate event and two snapshots claiming the same request must each stop the affected operation. An orphaned decision must not acquire a new request. On PostgreSQL, both reviewers must get conflicts with no new decision while the creator disagrees. With intact evidence, concurrent approvals return the same saved outcome.

The isolated session repeat measured 40 reads with four concurrent readers of one saved review. Median latency was 117.31 ms, p95 was 263.67 ms and the maximum was 276.53 ms. This small local sample does not settle the earlier login contention finding. Verify the distinct-source recovery test independently, including rollback, replay and lost responses with the adapter unavailable. A local review never dispatches a retry or deletion.

## Hardware directory changes

Run the Hardware backend tests, `scripts/regression/hardware.py` against a newly created loopback `hardware_tmp` and `python -m scripts.independence.test_hardware_session` with the shared and Hardware packages installed. Only use the generated inventory and injected adapters. Run `python -m scripts.independence.test_asset_seed` separately with Operations installed to verify the existing inactive inventory rehearsal.

Keep the tenant and server IDs unchanged and change the name returned by the synthetic directory. Confirm that collection, maintenance, acknowledgement and retirement refuse the change. Repeat with a wrong tenant, unavailable directory and changed binding during observation. A failed observation must leave readings, incident state, suppression and audit history unchanged. After the original binding returns, the valid unconsumed sample can be collected. A separately signed-in reader must still see the stored incident during an outage. Verify licence withdrawal, concurrent writes and sign-out independently.

These checks use a bounded local lookup before and after collection. They cannot lock an external directory or attest to physical device ownership. Keep site evidence, agent authenticity and ordered historical snapshots separate from this exercise.

## Factor timing in disposable sessions

Run each module in its own process using the installed test packages, local PostgreSQL tools and synthetic accounts.

```sh
python -m scripts.independence.test_plan_draft
python -m scripts.independence.test_trial_session
python -m scripts.independence.test_operations_session
```

Each module runs with MFA off and on. For newly enrolled fixtures the helper chooses adjacent intervals with distinct synthetic codes. It holds the in-process security clock at the start of the second interval for four synchronous requests. Require 401 for a missing code, 401 for the preceding second, 200 for the current code and 401 for replay. This preserves password verification, the real factor checker, session expiry and the single-use rule. No code or token should appear in logs. Run the wider login and provider outage checks separately. These cases establish boundary behavior in isolation only.

## Hardware retirement after a lost reply

1. Run `python -m unittest discover -s products/hardware/backend/tests` and `python -m scripts.independence.test_hardware_session`. Test a separate read-only owner, a withdrawn read licence, another tenant and a signed-out user. The status route must refuse ambiguous or missing receipts. Keep the directory unavailable while reading stored history.
2. Run `python -m scripts.independence.rehearse --native hardware` with the shared and Hardware packages installed and local PostgreSQL tools. The disposable fixture races four confirmations. One succeeds and three conflict. With the directory offline, compare two status reads with the single audit ID. Restore into a separate database and repeat as a reader. Verify all five tables are unchanged after the checks. Never contact an actual agent.
3. Run `flutter test test/retirement_test.dart` and repeat with `--platform chrome` in products/hardware/frontend. In a 320-pixel viewport, review a synthetic tag, confirm once and simulate a timeout. Check keyboard focus on **Check retirement status** and use Enter. Require a live announcement, one write and a read of the original equipment ID. A changed tag or new review must clear the lookup. A conflicting audit reference, older revision or mismatched identity must never display a verified result.

This check compares local records. It cannot attribute a lost request to an individual, attest to a physical site or prove that the server stopped. Preserve original records for separate review on any discrepancy.

## Expired invitations and sign-in state

Run `python -m scripts.independence.test_session_cleanup` with the installed shared package, PostgreSQL tools and psycopg, as an unprivileged test user. The harness creates a fresh store per product and simulates Identity in process. Keep assertions enabled. Credentials, bindings and codes must stay in memory.

1. Repeat with product security off and on. Hold a lock on the oldest expired row and leave 129 more expired rows unlocked in each tested table. Require the other tenant's sign-in, reset issue and SSO start to succeed with a 350 ms database lock timeout. This timeout limits lock waits, not total sign-in time.
2. Require exactly two expired rows to remain per table after the first pass. The locked row must be one of them. An expired session, invitation and callback must remain unusable. A rejected callback must never reach the simulated exchange.
3. Release the locks and repeat issuance. Require the deferred rows to disappear without disturbing live records. Check reset replacement, the active tenant and permission set, logout and rejection of the consumed SSO state even with the original browser binding. Require exactly one exchange.
4. Run the [paired sign-in drill](PERFORMANCE.md#sustained-paired-sign-ins) separately. It measures password requests. The locked-row exercise covers ticket and callback correctness.

Each issuance sweeps at most 128 unlocked expired rows in the relevant table, oldest first. Expiry is checked separately on use. Direct replacement and revocation still wait for their intended records. An idle product or a long transaction can leave expired records on disk. If counts grow, compare issue rates and lock duration in a disposable copy. Do not shorten password verification, change session lifetimes or purge records to make this drill pass.

## Review a restored approved trial

Follow the [inactive history procedure](PHASE_71_SEEDS.md#inactive-approved-trial-history-v1) on disposable stores. Keep native Customer Operations and Billing services stopped. The original profile and event ownership must be independently approved before any future use. Check all three source matches, the separate import record, the 52 plan fields and the original subscription interval. Verify zero new local applications, trial requests, notifications or grants. Stop on any conflict, including a newly changed source subscription. Retain the original evidence for separate review without issuing a decision or repairing a record.

## Standalone iMail inbox paging

Run `python -m unittest discover -s products/imail/backend/tests -p test_inbox.py` with the standalone package installed. Check selection boundaries, duplicate identifiers, incomplete metadata and missing responses. A bounded partial fetch can serve 2 to 100 selected messages. Missing, ambiguous and 64 KiB or longer literals require individual reads. Each call uses the selected mailbox in the authenticated connection. No shared page cache is involved. The host adapter retains its previous behaviour for ordinary reads.

Run `python -m scripts.independence.measure_imail --pages` from the repository root with the local test dependencies and redis-server. This starts disposable loopback Redis and simulates IMAP. Four accounts reuse the same 257 UIDs in Archive. Verify descending results for offsets 0, 100, 200 and 300, no duplicate or skipped rows, unread state, correct private subjects, cache policy, logout replay denial and dependency failure. A missing response for UID 48 and an oversized message at UID 220 exercise fallback. See [timing limits](PERFORMANCE.md#standalone-imail-inbox-paging).

In the network-disabled backend regression fixture, supply only its disposable Redis URL and Dovecot IMAP binary. Run `python -m unittest discover -s products/imail/backend/tests -p test_standalone.py -v`. Require `test_parallel_mailbox_pages_and_attachment_ownership` to run without skipping. It appends 257 messages to each of two temporary Maildirs and reads concurrently with independent sessions. Expect three page fetches and one individual fetch for UID 220 per mailbox. Verify the two different 65,536-byte attachments, denial of account overrides, logout and no messages marked seen on reopening. A skipped local service test gives no Dovecot evidence. No SMTP delivery or external mailbox is needed.

## Restored Office revision and format checks

With local Office dependencies installed, run the following in a disposable test environment. The PostgreSQL rehearsals create temporary clusters. Keep all document bodies, accounts and keys synthetic.

```sh
python -m unittest discover -s products/office/backend/tests
python -m scripts.independence.rehearse --native office
python -m scripts.independence.test_office_seed
python -m scripts.independence.test_office_hosted_seed
python -m scripts.independence.measure_office
```

The native rehearsal sets synthetic dates before sealing the source. Revision 2 predates revision 1 on the clock. On restore in a Maseru database session the list and history must agree on revision 2 for each original owner document in all three formats. The returned UTC time is 23:00 on 31 December 2024. Verify both owners independently, including reused IDs and the existing save versus stale removal race.

After the restored edit, fill the retained history until revision 1 ages out. A spreadsheet reusing that owner's Word document ID must receive 409 and leave history unchanged. Simulate an already mixed history only in the disposable target inside a transaction. Removal must stop with 409. Roll back the fixture and compare the retained history. Never resolve conflicts by silently choosing a format or deleting a row. Quarantine ambiguous copies for independent reconciliation of the owner, revision chain and key custody. No automatic repair runs on startup.

The [full-library sample](PERFORMANCE.md#office-at-the-document-limit) also checks quota refusal, retry of the last save at quota, a foreign open, revocation and continued access by the independent tenant.

## Domains ownership checks after restore

Run `python -m scripts.independence.test_domain_addresses` against its own disposable stores. On the restored copy, remove only the ownership timestamp and then separately test a negative zone revision. Check both the original zone API and the address draft. An inconsistent verified claim must block zone retrieval, replacement, mail preview and lifetime changes with 409. Omit invalid records from the TTL list. Leave the claim inspection route available for reconciliation. Compare the complete fixture before and after each set of denied edits, including audit events.

Return the fixture fields and its ORM-maintained timestamp to the original values. Require exact agreement between the pre-drill snapshot, source and restored copy. Never reconstruct a missing verification date in a real store. Independent evidence is required. Repeat `python -m scripts.independence.test_domain_review`, `python -m scripts.independence.test_domain_order_seed` and `python -m scripts.independence.rehearse --native domains`. No record is published.

## Accounting password session verification

Use the [company login drill](../../products/accounting/README.md#company-password-access) with synthetic memberships. Test the two tenants independently using the same local username and subject. The backend test uses disposable PostgreSQL for the product identity and the local company directory fixture for the two grants. It checks the login methods, local session response, no-store headers, exact company selection, denial of foreign company and chart reads, a missing Accounting permission, logout and rejected session reuse. In the MFA run, omit the code, supply a previous code and replay the accepted code. All three must fail.

Use the native and Chrome tests to check the form separately. Open **Sign in with password**, exercise the code field's keyboard submission, and repeat without an enrolled factor. Reject a wrong product, another company, invalid credentials, unavailable local login, an expired session or an insecure origin. On a server logout failure check that company details disappear and the user sees a warning. On expiry check the selector returns to sign-in. Verify the original directory token workflow, including its company switch and statement controls. These widget tests use simulated HTTP. No real account, tenant, SSO provider or ledger is involved.

The on-screen form handles password sign-in and an existing authenticator enrolment. See [Accounting Identity return](#accounting-identity-return) for optional browser sign-in. A browser closing or losing connectivity cannot guarantee server-side logout. Use independent revocation if necessary.

## Time checks after a Mail Operations or Hosting restore

Use disposable PostgreSQL with synthetic records and the transport and provisioner disconnected. Before accepting a review or a reservation outcome, verify the source clock independently. A local timestamp comparison cannot establish the authority of an external event.

1. Run `python -m scripts.independence.test_queue_recovery`. Open the reviewer transaction before the request is submitted in a separate session. Check that the approval uses a fresh database instant after the account lock, replays without dispatch and disappears on rollback. On a separate restored copy, advance both a request and its audit by a day. Expect 409 on approval, list, status and receipt. Check an unaffected queue ID separately, then challenge it with a future decision. Neither challenge may change the snapshot.
2. Run `python -m scripts.independence.test_queue_session`. Verify independent requester and reviewer sessions, feature withdrawal, expiry, concurrent reads, sign-out and the absence of dispatch. Reusing a queue ID in a newer snapshot must not change an earlier receipt.
3. Run `python -m scripts.independence.test_hosting_cancellation` and `python -m scripts.independence.rehearse --native hosting mail_operations`. A creation audit before the reservation, a future reservation, a claim before creation, an early completion or an early result audit requires reconciliation. Confirm a refused cancellation preserves quota and both stores. Check that a new valid cancellation uses one database timestamp for the outcome and its audit. Older valid completion and audit instants can differ.
4. If a check fails, isolate the copy and compare the reviewed source records, lock history and time settings. Never rewrite dates, dispatch a queue operation, create a database on an external host or release storage to clear an inconsistency.

## Accounting invitation and recovery

Run `python -m scripts.independence.test_accounting_access` with the same local tools as the [password check](#accounting-password-session-verification). This drill creates new disposable clusters. It rejects redemption before explicit lifecycle setup. In the test store only, initialise the Accounting ticket table once, bind `Lifecycle` to the same login instance and install its redemption route on the fixture app. Only the trusted fixture invokes invitation and recovery issuance. No browser issuance route, public registration, migration on startup or delivery provider is involved.

1. Check `GET /api/v1/accounting/auth/methods` for both local and lifecycle support. Test the [user flow](../../products/accounting/README.md#accept-an-invitation-or-reset-a-password) separately on native Flutter and Chrome. Reject unsafe origins and discard pending credentials after a directory change. Simulate an outage, a redirect, a policy change and a response with an unexpected body. Require an empty HTTP 204 to confirm success. Never retry a submission automatically.
2. In each security mode, reject the other company's ID, a mismatched purpose, a short password and extra privilege fields. Race two submissions for each purpose. Require one 204 and one 400, and reject a third use. The new account can authenticate but must receive 403 on the company directory.
3. Give one synthetic viewer access to two companies. Reject an expired code, then issue two recovery codes in succession for one company. Reject the older code and keep the original session usable until redemption. Require a 401 on that session after reset. Check the other company's session still works, the new session sees only the original company and enrolled MFA is still required.

The backend and Flutter exercises use separate test clients. They do not prove trusted issuance, delivery to a real recipient, optional Identity sign-in or human accessibility acceptance.

## Accounting Identity return

Use only the synthetic issuer in `python -m scripts.independence.test_accounting_access`. The explicit link belongs to one company viewer in a new disposable PostgreSQL database. Check the simulated outage, unrelated audience and unlinked subject. None should redirect into the company UI. The shared fixture verifies the authorization code exchange, browser binding, one-use state, finish origin and handoff replay. Require one successful return to `/?ithute_login=accounting`. Repeat with local security off and on. Require product MFA when enrolled, denial of access to the second company, successful local logout and rejection of the revoked token.

Run the [Accounting Flutter checks](../../products/accounting/README.md#company-password-access) on native and Chrome. The browser adapter requires a matching HTTPS origin and a same-tab, unexpired company ID. Check the session against the sole company returned by the directory. Revoke an unexpected session without showing its company details. Check that rejected codes permit a fresh attempt and that codes are sent only to the local finish endpoint. Never put a session token in a URL or in tab storage.

The widget tests substitute browser navigation, storage and HTTP. The separate API drill signs synthetic assertions locally. A full browser redirect with cookies, real provider operation, historical account consent and independent operator assessment remain unverified.

## Accounting compiled browser check

In a disposable Linux workspace with Python 3.12, Flutter 3.32.8, PostgreSQL tools, OpenSSL and Playwright Chromium installed, run the following from the repository root. Keep the output directory local. Use the same dependency versions as the architecture workflow.

```sh
export PATH="$(pg_config --bindir):$PATH"
python -m pip install './shared/backend[sso,security]' ./products/accounting/backend playwright
(
  cd products/accounting/frontend
  flutter pub get
  flutter build web --release --no-pub --no-web-resources-cdn
)
python -m scripts.independence.accounting_browser
```

The fixture binds a fresh ephemeral IPv4 loopback socket before starting the server. The two HTTPS origins use 127.0.0.1 and localhost with the same temporary certificate. The test browser context accepts this synthetic certificate and restricts requests to the two local origins. The issuer simulates the authorization page and signs test assertions. The product checks them with its own verifier. No customer account, registered provider, published artifact or external delivery is needed.

Start at the compiled company's sign-in page. Require the exposed Identity button and company field, return to the same tab, check the company displayed and reject a second finish request. Require an empty pending-company entry, no browser-stored Accounting token and zero remaining sessions after sign-out. Enrol the local test authenticator, repeat the redirect, require a challenge, then provide a current code and sign out again. Do not record browser storage, fixture codes, cookies or tokens. The test logs paths and response status codes only for the relevant requests.

For a synthetic authenticator challenge, compare the complete keyboard insertion at the input event, then compare the submitted header inside the isolated browser fixture. Never reveal an obscured field to confirm its value. Keep screenshots, traces and request dumps disabled. If the event differs, stop before submission. If a request differs, discard the disposable session and investigate the form.

A 401 challenge must contain only the second-factor prompt. Inspect the disposable state in three stages.

1. Require one short-lived pending handoff, zero active sessions and no device. Ask the product resolver to check the pending record and require refusal. Counting all rows as active would misclassify this state.
2. Following successful verification, require one active session with a new fingerprint and one SSO device with the correct verification flag. The pending reference must still fail. Verify the selected company through the resolved session.
3. After sign-out, require zero session and device records and refusal of the previous active session. Never include identifiers or credentials in the log.

After both simulated Identity passes, exercise the password forms in the same tab. The disposable fixture explicitly installs the local account lifecycle before mounting the web build. Issuance stays inside the operator process.

1. Redeem the generated invitation in Flutter. Require no active session, no device and no company permission. Reject a second redemption.
2. Leave a verified viewer session open in the service. Redeem a separate recovery code in Flutter. Check that the original session no longer resolves, its device was removed and the authenticator is still enrolled.
3. Verify rejection of the previous password with a fresh factor and of the replacement password without one. Wait for a new authenticator period when needed. Never disable replay protection. Submit the replacement and current code through the form. Only the selected company and original viewer permissions should be available.
4. Sign out, confirm removal of the new device and session and check for an empty browser token store. A failed recovery requires a fresh disposable fixture. Do not reuse or log codes.

The HTTP-only transport rehearsal can verify redirects and cookies with a synthetic landing page but cannot verify the compiled app. Keep it separate from the browser result. A browser pass with the fixture would still leave live issuer verification and human accessibility review open.

## Retained role assignments across policies

The [version 3 review](#verify-roles-across-policy-changes) still stops at every surviving grant. Version 4 is an explicit, read-only comparison of unchanged assignments against independent evidence. Run `python -m scripts.independence.test_role_recovery --catalog` in the same disposable environment. Keep each policy, boundary and authority roster outside the two frozen databases under review.

1. Supply the complete version 3 policy periods. At each boundary list every assignment that survives from the previous period, sorted by tenant and subject. Concatenate these lists in policy order into an immutable tuple of `RetainedGrantV4` records. For a grant crossing two boundaries, include it twice with the respective revision pairs. With no surviving assignments use the existing version 3 review.
2. Each record binds the previous and following revisions to the tenant, subject, account ID, original approval event ID, membership version, role and ordered rights. An approval must have an independent reviewer under the original policy. The role and all its permissions must still match exactly in the next period. A removed or changed role, an intervening open request, a missing entry or a duplicate stops the review. Do not infer any missing approval from present membership.
3. Capture `review_continuity(policy, revision, periods, retained)` on a frozen, separately approved reference. Obtain independent review before using its result. Run `reconcile_continuity` with the same arguments as the version 3 comparison plus `source_grants` and `restored_grants`. Pass only a version 4 proof. Keep all names, evidence and digests private. The check returns counts and never updates a policy or grants access.
4. On a mismatch, isolate the copies and review the original events, prior authority and terms. Do not grant the current role to recover an older state. Direct permission changes, unexplained cancellations, missing historical authority and live revocation remain separate work.

## Reviewed Hardware maintenance

Use a disposable PostgreSQL cluster, the local Hardware and shared packages, Playwright Chromium and Flutter 3.32.8. Keep production settings unset. All accounts and equipment are generated. The directory returns one synthetic binding, and no telemetry agent or provider participates.

1. Run `python -m unittest discover -s products/hardware/backend/tests` and `python -m scripts.independence.test_hardware_session` from the repository root. Confirm the viewer cannot change the deadline, a withdrawn read licence blocks confirmation and a new reading invalidates a pending change. The PostgreSQL Hardware regression in the persistence job also races four independent callers on start and clear. Each race must produce exactly one successful request and three conflicts.
2. In `products/hardware/frontend` run `flutter pub get`, `flutter analyze --no-pub`, `flutter test --no-pub`, `flutter test --no-pub --platform chrome` and `flutter build web --release --no-pub --no-web-resources-cdn`. The widget checks include a narrow viewport, keyboard submission, Escape before confirmation, a late lookup after a focus change and uncertain receipts.
3. From the repository root run `python -m scripts.independence.hardware_browser`. The compiled client uses a local password and the real product API on loopback. Another synthetic manager clears and restores the same deadline. The first confirmation must return 409. After a new lookup the clear must succeed once, its audit ID must belong to the signed-in operator and sign-out must invalidate the session. Do not log cookies, passwords, tokens or response bodies.
4. On a conflict or uncertain response, reload the exact equipment and check its current window and audit trail before deciding what to do. Never resend the earlier confirmation automatically. The revision comes from retained product audit history. Require separate review if the history has been restored or its continuity is in doubt. Older API calls preserve their original behaviour and cannot supply this stronger guarantee.

This browser exercise covers a synthetic signed-in path. Manual keyboard, assistive technology, real site ownership and historical telemetry reviews remain separate.

## Compiled Billing draft recovery

Use only the disposable fixture and generated accounts. Install the standalone Billing and shared backends, the PostgreSQL tools, Playwright Chromium and Flutter 3.32.8. From `products/billing/frontend` run `flutter pub get`, `flutter analyze --no-pub`, `flutter test --no-pub`, `flutter test --no-pub --platform chrome` and `flutter build web --release --no-pub --no-web-resources-cdn`. From the repository root run `python -m scripts.independence.billing_browser`.

The loopback server uses separate login and Billing stores. A synthetic licensed manager signs in, cancels one review and saves the next. The fixture replaces the first committed response with 503. It then takes the meter offline. **Check last decision** must read the matching receipt without another write or meter call. **Reload draft** must show no new choices. Confirm withdrawal, check the stored revision and sign out. Compare all Billing tables before and after. Only two rows of draft history may change. Never log request payloads, session tokens or review values.

For keyboard review, open a second choice, press Escape and check that focus returns to the same choice. Reopen the confirmation. Focus starts on **Cancel**. Tab moves to the explicit save action. On an uncertain response, check the last decision before requesting another review. A delayed result must leave focus in another active panel. These automated checks leave manual assistive technology and device testing open.

## Competing Customer Operations reviewers in Chromium

Use a disposable workstation with local PostgreSQL tools, Flutter, Playwright Chromium, the shared and Customer Operations packages and the same isolated test dependencies as the other browser fixtures. In `products/customer_operations/frontend` run `flutter pub get` and `flutter build web --release --no-pub --no-web-resources-cdn`. From the repository root run `python -m scripts.independence.customer_browser`.

For a keyboard check at 320 logical pixels, load the proposal and select **Approve** or **Reject**. Focus should start on **Cancel**. Escape should restore focus to the original choice. A confirmed request with an uncertain outcome should move focus to **Check recorded decision** without sending a second request. Confirm the operator can distinguish another reviewer’s approval from their own. Automated key events leave manual assistive technology testing open.

The first reviewer signs in locally, opens the pending 21-day proposal, cancels, then opens it again. Another licensed reviewer approves first on loopback. The fixture then takes the simulated plan adapter offline. Confirm that the original window receives 409 and can check the decision without another write. A closed review shows only its status and tenant. Verify one trial, one notice, the applicant and actual reviewer on two events, unchanged product tables after the competing attempt and an invalid session after sign-out. If the history is inconsistent, stop and reconcile the original events independently. No external plan, delivery or account is required.

## Hosted Office and iMail creation checks

Use the offline rehearsal environment and disposable PostgreSQL databases with synthetic fixtures only. Follow the [v3 field mapping](PHASE_71_SEEDS.md#hosted-creation-evidence-v3) when reviewing events. Run from the repository root.

```sh
python -m scripts.independence.test_maildir_group_seed
python -m scripts.independence.test_office_hosted_seed
python -m scripts.independence.test_office_seed
python -m scripts.independence.rehearse --native office
```

1. For iMail, reconcile one domain action and two internal mailbox actions. Verify both directories together. Require rejection of conflicting events, changed ownership and file changes before accepting a replay.
2. For Office, check both tenants, including separate domain and mailbox creators. Require a second writer's committed change to the authority, directory or retained history to abort the affected rehearsal. Check caller work survives rollback, then verify an unchanged restore, replay and key change.
3. Keep every input frozen throughout review and until the caller decides the transaction. Office opens fresh snapshots for the second comparison. Changes reverted between reads or committed after the final comparison can escape detection. Discard the candidate if the inputs were writable outside the controlled negative tests.
4. Keep the rehearsal offline. Retain only counts, outcomes and approved references. Never publish a mailbox, grant access or use the result as proof of historical permissions.

## Compare an uncertain Domains lifetime edit

The standalone editor keeps the selected zone, host, record type, reviewed revision and requested lifetime when the write reply is uncertain. Use **Check current lifetime** to compare those details with the exact unpublished record. The read returns only draft metadata, not DNS contents, and does not consult the package provider. It is not an audit receipt: matching values do not prove which operator made the change. A matching successor, unchanged review, or later revision requires a fresh review before another edit. Mismatched or unavailable responses retain the reviewed record; access denial or disappearance clears it. No publish operation is part of this workflow.

Run `python -m scripts.independence.test_domain_addresses` using disposable PostgreSQL. The existing address race retains its original evidence. The additional lifetime exercise restores the synthetic zone, deliberately replaces a committed lifetime response with a local 503, then checks the exact current metadata twice with the provider unavailable. It compares all retained addresses, the one lifetime audit event and the unchanged source and restored snapshots. The Domains unit tests exercise a record beyond the first listing page, read permission, tenant isolation, missing records and content-free TXT metadata. The Flutter tests exercise matching, later, unchanged and unavailable comparisons at 320 pixels; use the existing standalone native and Chrome jobs to verify them.

Do not publish DNS, import real claims or treat a matching draft as independent historical ownership evidence.

## Follow an acknowledged Mail Operations request

A successful pending review request is not a queue action. The requester now keeps its immutable snapshot, queue ID and requested action selected for the same read-only receipt check used after a lost reply. The check remains available while the decision is pending and clears when a matching terminal decision is returned. The operator may dismiss the check explicitly without changing the request. A separate approver remains mandatory.

Run `python -m scripts.independence.mail_queue_browser --http-only` in disposable PostgreSQL, or compile the standalone Flutter web app and run the same module without the flag in isolated Chromium. The fixture uses separate local logins and the disabled simulated queue. Submit a request, confirm pending status, approve using the separate reviewer through the local API, make the queue provider unavailable, then read the original requester receipt. Confirm no further provider call, two local audit events, exactly one review, unchanged product snapshot and separate sign-out. No real queue operation or delivery is enabled. The narrow widget checks exercise keyboard receipt follow-up after both acknowledged and lost replies. The compiled browser and widget evidence must come from the exact CI revision.

## Compare a saved delivery note after a lost reply

When the reviewed note opens, keyboard focus starts at **Check delivery details** and the document summary is brought into view. Read each exact quantity and description before Tab moves to **Edit details**, then to **Save delivery note**. Escape from the review returns to editing with the typed fields intact. This is local automated accessibility evidence, not independent assistive-technology acceptance.

After selecting **Save delivery note**, an unavailable reply retains the immutable owner, request ID and all reviewed fields. **Check saved note** now reads `delivery-notes/receipt?request_id=…` under the same local product session and the active owner directory, without issuing another write. This reads only the request-derived note for that owner. It returns private, no-store first-revision metadata and the reviewed quantity-only fields; the client checks each item, quantity, reference and scope against the retained request. A matching result establishes the saved content at the time of reading, not the historical operator or independent source provenance. A later revision, nonstandard note, missing record, foreign owner or unavailable response does not confirm the save. An explicit retry is still the original idempotent request; never issue a new request merely because a reply is missing.

Run `python -m scripts.independence.delivery_browser --http-only` locally and omit the flag in CI after compiling the standalone Flutter client. The fixture creates an earlier note in one encrypted synthetic archive, restores the full product schema, signs in as the original owner on the restored copy, commits a second reviewed note and substitutes a synthetic 503. It then compares the exact receipt with no second creation, checks another owner receives 404 and confirms two notes, two audit events, the correct series number and no product table changes during reads. No notification or Accounting provider is called. The HTTP path passed locally; compiled narrow-screen interaction requires CI. Verify the integer-only client decoding, retained request on a missing or mismatched response, and no automatic replay in the native and Chrome widget suites.


## Unpublished installed release-candidate rehearsal

From a reviewed clean checkout in a disposable test runner with the selected product's usual third-party test dependencies, Python 3.12, pip, setuptools and wheel plus Flutter 3.32.8:

1. Build the selected product's Flutter frontend from the reviewed checkout with `flutter pub get` and `flutter build web --no-pub --release --no-web-resources-cdn`. Use the actual compiled output and do not reuse a stale build from another revision.
2. From the checkout root run `python scripts/independence/verify_release_candidate.py business_documents` (substitute one exact catalog ID). The command rejects dirty tracked build inputs, obtains the actual checkout commit, builds selected first-party wheels with no index/dependency resolution, and pairs only those wheels with the complete local compiled web assets. The archive manifest records the product, tested checkout SHA, each path, size and SHA-256. The verified archive's SHA-256 and resolved direct base dependency versions are recorded in the job log; this checks existing compatible dependencies, not recursive dependency closure. On a pull-request merge-ref CI checkout, the manifest names that actual checked-out commit; the CI run is separately associated with the draft head SHA.
3. The exercise checks independently retained manifest and archive checksum, installs into a new disposable target, compares all installed first-party files and confirms that an edited, missing or foreign file/manifest cannot replace a previous candidate. No candidate is uploaded or retained for publication.
4. An isolated process from an empty working directory mounts the extracted web tree on the installed product API, verifies the actual index, bootstrap and compiled JS bytes over in-process HTTP and performs the existing factory-specific checks. It then runs the selected unmodified standalone backend test suite using only this candidate's first-party packages. Other runtime dependencies come from the existing test runner. Record skips and warnings; do not count skipped services as working.
5. Run `python -S -m unittest discover -s scripts/independence` to verify the archive's repeatability, wrong product/revision, changed file, unexpected/missing inventory, incomplete or linked build and preserved earlier installation. The prior source-kit and wheel-only verifier remain separate. The 14 standalone CI jobs exercise real compiled assets; local synthetic static fixtures validate the installer but are not compiled UI evidence.

The command is a disposable installability rehearsal, not a deployment tool. It does not bundle a third-party wheelhouse, prove signatures, start a real configured provider-backed instance, publish artifacts, operate a customer site or perform a previous-version cutover. Use the dedicated product restore and browser exercises for configured workflow evidence, and keep release approval and independent operator/provider acceptance separate.


## Complete Identity local account lifecycle after selective sign-out

Run `python -m scripts.independence.identity_session_browser` after building
the standalone Flutter web directory and installing the shared and Identity
product packages with the existing PostgreSQL tools and local Chromium runner.
It creates its own disposable loopback cluster and two synthetic tenants. The
source is retained unchanged, the reviewed product-login schema is restored
into a separate store, and the signed-in operator selectively revokes an
Android session while a deliberate synthetic 503 hides the committed reply.
The read-only comparison must show the remaining Linux and current devices,
exactly one selective revocation, and no other-tenant changes. The UI holds
an unresolved review until an explicit comparison or dismissal.

On the restored store, the same explicitly configured Identity factory then
accepts an operator-issued invitation and recovery code. The browser completes
the actual forms and signs in again. A registration does not grant rights or
auto-create a session; a code cannot be used in another tenant or replayed.
Recovery invalidates the original account's previously surviving session,
preserves its subject and permissions, and leaves the other tenant active.
The final synthetic audit must contain precisely the issuance/completion events
for the expected two local accounts. No code or credential is logged.

The local backend suite exercises the real API in both modes, using disposable
SQLite fixtures with explicit test-only security tables. It also checks
enrolled-factor preservation after recovery and rejects a replayed factor;
PostgreSQL audit triggers and compiled web remain separate required checks.
Trusted code issuance, real Identity SSO/provider operations, historical
account authority and production recovery remain outside this evidence.

## Compare reviewed Operations thresholds after an unavailable reply

Use a locally installed Operations product, shared security dependencies and PostgreSQL tools. Run `python -m scripts.independence.test_operations_session` in a fresh disposable environment; the MFA-off and MFA-on exercises compare the restored server, unchanged incident, exact revision, license and tenant denials, stale replay and one signed operator audit. The successful underlying response is deliberately replaced with an HTTP 503 on the local server. A subsequent authorized GET reads the exact current thresholds without writing or contacting an observation provider.

Run `python -m scripts.independence.operations_browser --http-only` for the separate local HTTP restore/reconciliation fixture. Omit the flag after compiling the product's standalone Flutter web UI with local resources, using the isolated browser documented in the architecture workflow. This exercise creates separate synthetic accounts and a server with the same hostname in each tenant, observes one synthetic incident, restores the Operations schema, signs in and loads the original thresholds. It commits one reviewed threshold change whose reply is deliberately replaced with a 503, compares the exact current settings, and signs out. The observer can read without management permission; another tenant cannot read the reviewed record, even with an identically named server. The original source, the other tenant, unchanged incident and exact post-commit product snapshot are reconciled. Only the target server and its audit table change. The provider must remain unused after restore.

For an uncertain save the standalone editor retains the original reviewed hostname, tenant, server, revision, limits and proposal. It permits the operator to compare or dismiss without repeating the POST. It accepts a matching current server, exact integer limits and the next revision, without claiming who saved the settings. Narrow widget tests cover stale and mismatched values, malformed integer wire representations, denied or unavailable results and focus restoration. The local HTTP exercises passed; compiled browser and Flutter checks require the hosted runner. Independent historical change authority, representative production workloads and operator assistive technology acceptance remain open. No live server or observation agent is required.

### Atomic approved iMail queue batch — disposable rehearsal only

Run `python -m scripts.independence.imail_batch_restore` from the repository root with the iMail PostgreSQL extra, shared backend and local PostgreSQL client/server binaries in PATH. It creates a fresh temporary loopback PostgreSQL cluster with random test credentials; no existing URLs, provider or worker are accepted. The original full-store import, mailbox/Maildir recovery and independent single-receipt tests still execute. The new explicitly invoked `reconcile_approved_deliveries` v1 batch takes a nonempty immutable tuple of at most 128 complete `DeliveryReviewV1` approvals for exactly one tenant, in a clean explicit recovery transaction. It defaults to dry-run and returns only counts. It does not dispatch, commit the caller's transaction, accept a same-named source, export authentication material or authorize a worker restart. An independently approved frozen newer snapshot must supply each exact sender, message, decoded attachment and accepted-time record. The entire batch uses one source read-only repeatable-read transaction and one target savepoint. Stable lock ordering, exact replay and late failure rollback protect against partial receipt reconciliation.

The hosted exercise creates two synthetic tenants, four hosted mailboxes and four disabled-sync synthetic connected accounts. Three fresh copies of the versioned prior store (newer synthetic acceptance, forward restore, reverse restore) preserve all modeled tables and schema version, including four archive rows, counters and disabled mailbox rules. It explicitly reviews 96 jobs with distinct text/HTML, sender/relay binding and two ordered attachments each at canonical encoding boundaries; 48 acceptances are synthetic fixture records, not actual receipts from a provider. The restricted recovery login has SELECT on the three queue tables, source read-only, target queue UPDATE and narrowly granted owner/account lock privileges; it cannot delete rows, change tenant ownership or read archive content. The administrator of the disposable cluster alone compares complete raw snapshots.

Dry-run, incomplete/duplicate/mixed-tenant/same-store/unknown approvals, a late invalid sender and last-item attachment conflict must not retain any preceding receipt writes; successful caller rollback must likewise retain all old rows. Two competing batch writers per tenant reconcile each pair once with an exact replay, while two independent scoped readers reopen unchanged messages. All 48 unapproved queued or interrupted rows remain byte-identical, with no resending. Verify correct hosted vs connected-account ownership, denial for the wrong account or tenant, exact prior/newer inventories, all retained ciphertext and archive/counter rows, and every approved receipt field. Both source stores must remain unchanged. Never use this exercise to infer historical authority or actual transport acceptance; a separate, complete independent queue and ownership review remains mandatory before any future recovery rollout.

### Hosting reviewed creation and exact unavailable-reply receipt

The existing 201 database creation API is unchanged. The standalone editor's explicit v1 review submits the canonical lowercase name, one of the existing PostgreSQL/MySQL engines, integer storage between 128 and 102400 MB and an optional product-owned project ID. No manual placement override or engine-version substitution. The 200 reviewed reservation route uses the existing capacity and placement contract; it checks both manage and read permissions and explicitly installed product licensing. The original one-time generated database credential is shown only on explicit reveal after a successful initial reply, remains in widget memory and is discarded when the receipt is cleared or the signed-in scope changes. It is never returned by receipt lookup. No credential is retrievable from a lost reply. No provisioning work is performed by this editor or rehearsal.

Before confirm, the editor checks for an existing exact reservation by name and engine. If one exists, it displays the existing receipt without another POST. After an uncertain result, the review remains immutable and only receipt checks are offered: a 404 or mismatched row is not evidence that a previous write cannot still commit. The read-only receipt route matches the original requester, tenant, canonical name, engine, storage, project and default engine version; it checks existing creation/cancellation provenance, no claimed/live host and local placement. It does not call plan or placement. A matching existing reservation is evidence of that reservation, not proof that a particular HTTP response reached a user. An unclaimed reservation can be cancelled using the existing cancellation workflow. If credentials are unavailable, seek an independently approved recovery action rather than submitting another create. No automatic retry, password reset or live provision is authorized.

Disposable commands, from the repository root in the existing isolated runner with PostgreSQL executables and product packages installed:

- `python -m unittest scripts.independence.test_hosting_reservation_delta`
- `python -m scripts.independence.hosting_reservation_browser --http-only`
- Compile the actual Hosting Flutter application as in product-architecture.yml, then `python -m scripts.independence.hosting_reservation_browser`.

The complete rehearsal starts fresh source/restore/auth PostgreSQL databases, retains an independently scoped other-tenant reservation sharing the same name, restores all modeled Hosting tables, tests simulated plan and placement refusals without any change, forces a disposable late audit rejection and verifies complete rollback, and races two actual signed-in sessions for one additional reservation. Exactly one succeeds and one conflicts; no worker or live provider is constructed. The narrow compiled browser then reviews the exact name/engine/512 MB, submits once, observes the simulated unavailable response after an actual committed local write, matches the same read-only receipt while plan and placement are unavailable, and signs out. Compare all original table rows byte-for-byte and permit only the precise two new reservations and corresponding audit events over the two acceptance exercises. Require requester/foreign tenant exclusion, mismatched storage/project rejection, absence of credentials in read-only receipts, and exact quota. Keep all prior native, Chromium cancellation, packaging and optional security checks.

Historical node and project mapping, actual provider acceptance, independent operator review and any real credential recovery remain out of scope. This is a future non-production rehearsal, not an approved deployment, release or migration.

### Domains reviewed manual order and exact unavailable-reply receipt

The existing 202 manual order API and its domain/claim/renewal checks remain unchanged. The additional 200 `order-requests` route takes a product-local, operator-reviewed UUIDv4 reference, canonical domain name, operation and integer duration. It requires both read and manage permissions, with the explicit optional product licence enforced if configured. An exact existing request is compared to its requester, tenant, complete intent and immutable creation/status audit before being returned. An absent ID cannot establish that an unavailable write never committed. The new editor requires deliberate confirmation and provides a read-only exact lookup after an unavailable response; it does not resubmit, and an operator can retain the exact reviewed reference for lookup after signing out and signing in again. A receipt is evidence of a local manual request, not registrar fulfilment, ownership, renewal, payment or DNS publication.

In the disposable runner with native PostgreSQL and the installed product package:

- `python -m unittest discover -s scripts/independence -p 'test_domain_order_delta.py'`
- `python -m scripts.independence.domains_order_browser --http-only`
- Build the actual Domains Flutter web bundle with the offline resource option as in product-architecture.yml, then `python -m scripts.independence.domains_order_browser`.

The rehearsal retains an unrelated verified synthetic claim and unpublished draft, a closed same-domain order, and another tenant's independent pending order. It restores all modeled tables to a new database and runs the reviewed order/receipt API through a separate synthetic non-superuser product-store login. The role can read product tables, insert only order/audit rows and acquire the existing tenant account lock; it is denied UPDATE/DELETE/TRUNCATE on order, audit, claim and draft tables, cannot create in the product schema, and cannot connect to source/auth stores. The account table has only its tenant ID column, so PostgreSQL requires that column UPDATE privilege for the existing account-row lock. This is a disclosed limitation, not a full runtime least-privilege claim. The new receipt checks serialize with order/status writers using that existing account lock without requiring an UPDATE grant on order/audit merely to compare history. The prior reconciliation write retains its row/event locks. The same actual signed-in caller with an expired explicit licence, missing roles or another tenant is rejected. A disconnected plan outage before creation leaves all tables unchanged. A late audit constraint rejection rolls back the inserted order. Two signed-in sessions racing the exact same intent/reference must yield one order and one audit; a distinct open-order reference and a foreign ID collision must not add rows. Native narrow widget checks require real review/receipt heading focus. The narrow compiled browser must observe the exact visible heading and accessible review/receipt summary from the real rendered DOM/Chromium tree, then deliberately submit the exact reviewed canonical domain and term once, receive a simulated 503 after actual committed local state, then recover the exact receipt with GET only, including after a fresh sign-in. Verify exact tenant/requester/previous-order separation, inconsistent intent denial, no plan/TXT invocation during receipt lookup, no other table or source changes, and no registrar, certificate or external provider invocation. No historic claim mapping, live authority, provider or commercial acceptance is established.

The standalone Domains candidate also bundles the exact already-reviewed repository Roboto faces plus their licence, declares the product's offline font family, and checks that the compiled font manifest and bytes match the source. The loopback Chromium acceptance requires actual font responses before both signed-in reviews and exact visible review and receipt text; all non-loopback requests remain blocked. This is a packaging prerequisite, not external accessibility or registrar acceptance.

### Mail Operations independent reviewed request, decision and history recovery

The local queue-review record is not a transport action. An operator explicitly inspects the original queue snapshot, checks the action and queue ID, and confirms the request; a separately authorized reviewer reviews the same snapshot/action/ID and confirms the decision. Both roles can recover their own authorized exact history reference after an unavailable reply or a fresh product sign-in, without loading an unavailable current queue or issuing another POST. Read-only receipt lookups retain the full original tuple, reject inconsistent replies and clear stale results. An old rejected deletion and a newer approved retry on the same queue ID must remain distinct; another tenant's same reference remains pending and isolated.

Acceptance: `python -m scripts.independence.mail_queue_recovery_browser` requires the actual compiled standalone Flutter app and fresh native PostgreSQL source, restore and separate auth stores under the disposable harness. All four licensed compiled font assets must match the source bytes, the regular face must actually load from loopback with no CDN fallback, and the browser must render the exact review and recovered-state headings and summaries. Both explicit POST bodies are checked; synthetic 503s follow actual commits, then only read requests reconcile the outcomes. No queue operation is invoked. The restored runtime uses a separate non-superuser login with product table reads and inserts only into review/audit history; existing tenant account locking requires the column UPDATE privilege on the account's sole tenant_id column (not a claim of full least privilege). No mutation rights on queue/audit/mailbox/node history, no source/auth database connections. Late audit failures roll back request and decision independently. The test checks exact persisted source/restore state, separate reviewers, missing roles and expired licences, another tenant, exact immutable request/audit additions and concurrent native terminal replay while the queue is unavailable. No real queue, SMTP or provider connection, live deletion, mail dispatch or production data. Native and compiled hosted results, not this description, determine readiness.


Exact ec56371 acceptance: [frontend 164224012200](https://github.com/ithute-stak/ithute/actions/runs/53036095829/job/164224012200) and [standalone 164224719684](https://github.com/ithute-stak/ithute/actions/runs/53036095829/job/164224719684) passed. All four fonts served from loopback; review and receipt labels exact; POST 503 occurred only after the synthetic durable create; subsequent GET 200 confirmed exact state with no credentials and no repeat creation. Full exact regression run 53036095829 (16/16 workflows, 20/20 architecture jobs) completed successfully. No real provider calls or production action. See the readiness review for the two supported cell changes.

### Disabled Developer client staging and exact receipt

The standalone Developer operator can explicitly stage a **disabled** client
from an independently approved access request. The original request ID, tenant,
applicant, product, client ID, name and reviewed exact scopes are confirmed
before saving. Stage and readback both require the existing elevated owner
session, Developer clients and read permissions, and any configured licence.
The transaction preserves the existing tenant account lock. It adds one disabled
client and one bound audit only; the existing registration and disable APIs are
unchanged. Existing legacy client records cannot become staging receipts.
A lost reply leaves the reviewed intent fixed, exposes only an exact read-only
receipt check, and permits recovery of the same request/client reference in a
fresh signed-in session. Receipt reconciliation checks persisted independent
approval and exact actor-bound history, without contacting the entitlement
adapter or mutating the record. A no-longer-current entitlement still blocks a
new stage; current product access and licence are required for receipt reads.

For a disposable fixture only, with the Developer wheel, shared package, PostgreSQL
binaries, and Playwright installed, run:

```sh
python -m unittest discover -s scripts/independence -p test_developer_stage_delta.py
python -m scripts.independence.developer_stage_browser --http-only
# After compiling Developer web locally with --no-web-resources-cdn:
python -m scripts.independence.developer_stage_browser
```

The rehearsal requires two tenant fixtures, independent approval, historical
active/disabled client preservation, missing-role and expired-licence rejection,
provider outage, late audit rollback, exact concurrent replay under a separate
non-superuser restore role, and every-table comparison with exactly the new
disabled rows and corresponding audits. The compiled test requires actual local
font resources and the visible accessible reviewed client and scopes, one real
synthetic committed save returning 503, exact GET recovery, repeat GET after
sign-out and local sign-in, and no credential or webhook creation. It is not a
real onboarding, activation, provider dispatch, historical authority or
production migration test. Local pure delta tests and syntax checks are not
a substitute for the pending native PostgreSQL, widget and compiled CI gates.

### Hardware reviewed registration receipt after an unavailable response

Run the source-free Hardware API/widget suites and offline compiled browser build, then `python -m unittest scripts.independence.test_hardware_registration_delta` and `python -m scripts.independence.hardware_registration_browser`. The latter uses only the repository's disposable cluster helper. Its optional `--http-only` mode is diagnostic and cannot satisfy compiled-browser acceptance. The runtime role has product schema SELECT, equipment/audit INSERT and the account lock's column UPDATE, no historical equipment/audit changes or source/auth database connectivity. The synthetic source contains existing active and retired inventory; full source and restore contents must match before confirmation. A targeted constraint rejects only a newly proposed registration event so rollback is tested after insert, without excluding valid original history. Check exact preview/name/source/asset/tag, deliberate keyboard/mouse confirmation, one committed registration with a synthetic 503, a matching read-only receipt after directory outage, later sign-in with no cache of the old preview, exact tenant/actor/audit checks and no other changed tables. Two independent concurrent foreign sessions must obtain one matching receipt and one insert/audit, not two. Legacy registrations are not retroactively attributed to a reviewed receipt. Stop on any inconsistent receipt. No real device, telemetry, source mapping, production data or provider acceptance is claimed; the evidence remains pending until the exact gate passes.

### Billing private catalog proposal rehearsal

Use a disposable PostgreSQL cluster created by the existing `disposable()`
helper. Do not connect to a production store. The factory's optional
`catalog_proposals=True` requires explicit one-time provision after the base
schema, never initialization at startup. Give the fixture runtime SELECT on
Billing and INSERT only on the two proposal tables. The fixture revokes access
to the original store and independent login store. Synthetic earlier tenant
and foreign history, trial subscriptions, draft invoices, usage and unverified
payment events are reconciled before and after restore. No real payment or
communication occurs.

Run `python -m scripts.independence.billing_catalog_acceptance --http-only`
with the existing Billing/shared/security/PG development dependencies; it
checks no-security and security modes, scoped licensing and roles, exact
receipt, concurrent replay and opposed decisions, changed source terms,
rollback of a late decision constraint, repeat recovery and unchanged financial
tables. The two browser actors must differ. Build the standalone Billing web
app with `flutter build web --release --no-pub --no-web-resources-cdn`, then run
`python -m scripts.independence.billing_catalog_acceptance`. Chromium is routed
only to the loopback app and uses bundled licensed fonts. Require the exact
visible amount and allowances in review, explicit submission, independent
approval, one committed unavailable reply for each, read-only exact receipts
(including fresh sign-in), whole table reconciliation and sign-out. No live
catalog publication or financial execution.

The strict local delta oracle runs with
`python -m unittest scripts.independence.test_billing_catalog_delta`.
Both standalone native and Chrome widget suites and the full architecture
workflow are required before claiming acceptance. Human/commercial authority,
public offering approval and independent historic source mapping remain open.

## Identity restored outstanding invitation and recovery receipts

Use only the repository disposable cluster generator. The new
`python -m scripts.independence.identity_lifecycle_restore` rehearsal issues
synthetic invitation and recovery codes through the existing trusted local
issuer before a PostgreSQL archive. It never creates an anonymous issuance
route or touches an external issuer. Restore the complete login schema into
another disposable database and run Identity with separate restricted runtime
credentials: no database/schema creation, source access, existing membership
change, event mutation or ticket issuance; limited credential-state updates,
session/device lifecycle, and append-only audit insertion. The application
still owns tenant and permission enforcement; this is not a database RLS or
independent historical issuer attestation.

Run security disabled and enabled, including an enrolled synthetic factor,
old sessions, separate-tenant pending codes and decisions, and one expired
code. Both actual restored ticket claims must reject the wrong scope, roll
back all tables on an injected late target failure, then have exactly one
winner in two concurrent claim requests. Compare every restored table against
the ticket-bound expected delta using `identity_lifecycle_delta`; preserve
account identifiers/permissions, unrelated tenants and prior audit events,
revoke only selected sessions/devices, and preserve the factor with replay
rejection. Sign in explicitly, never automatically from a redemption; no
secret or fixture credential is recorded in logs. The fixture does not prove
an old backup containing a previously consumed real code is safe to restart.
Independent current ticket and grant provenance is still required before a
real recovery.

Run `python -m scripts.independence.test_identity_lifecycle_delta` for the
pure exact row reconciliation oracle and its negative cases. In addition to
the existing compiled Chromium lifecycle check, use
`python -m scripts.independence.identity_session_browser --lost-redemption-reply`
against the actual standalone Identity build. The loopback proxy masks each of
two committed successful redemption replies with a synthetic 503; the UI
must visibly announce an unconfirmed result and guide the operator to a fresh
sign-in, not claim a failed save or retry. Existing exact request, replay,
foreign tenant, account grant, restored audit and sign-out checks remain.
A transient database failure returns private 503 with no diagnostic or secret
and no automatic retry. The native/Chrome shared and Identity suites and actual
compiled/browser/restore tests remain the acceptance gate.

## Security historical decision receipt after an unavailable reply

The Security-only receipt `GET /api/v1/security/tenants/{tenant}/security/requests/{request_id}/receipt` is a historical result for the current independent MFA-verified reviewer, never a grant or recommendation to change a role. Record the exact request ID, review the local applicant, target and permissions, deliberate approval/rejection, and check the stored receipt when delivery of the decision reply is uncertain. Do not retry blindly. A receipt validates request and both original audit events, not current role assignments or independent historical authority. A later withdrawal does not change the old receipt. A different reviewer, expired licence, missing grant, absent MFA, wrong product/tenant, unfinished or contradictory history cannot use the receipt.

Acceptance recipe from a fresh isolated candidate, with no connections accepted from the caller: `python -m unittest scripts.independence.test_security_decision_delta`, installed shared backend and native/Chrome receipt tests, `python -m scripts.independence.security_decision_browser --http-only`, and `python -m scripts.independence.security_decision_browser` after building the Security standalone frontend with the bundled, licensed fonts. The scripts allocate a temporary loopback PostgreSQL instance from scratch, start separate synthetic local, foreign and security-disabled login stores, make real local requests, restore an archive into a second database, and use a restricted runtime role with append-only history and no permission to update direct grants or connect to the source. They check exact denials and receipt read-only state, targeted late audit failure rollback, competing approvals/rejections and exact whole-store transition. The compiled Chromium path signs in using synthetic MFA, makes a request, reviews the exact visible ID/account/role/rights, submits a single deliberate approval, recovers the masked committed 503 using an exact read-only receipt, signs out and reopens it under a fresh reviewer session. A later withdrawal must revoke the elevated session while retaining the historical receipt and unchanged other-tenant rows. No external provider, command, production credentials, data, live migration or deployment is used.

The four pure receipt and three pure transition-oracle cases pass locally; full independent script discovery, static syntax and matrix checks are also required. Flutter, PostgreSQL, psycopg and local compiled Chromium are not available in the current local environment; actual native/Chrome, restricted database and compiled browser proof must come from the exact hosted candidate. A completed technical rehearsal still does not authorize historical mappings, independent reviewer authority, real infrastructure actions or production cutover.

### Verify a new support-ticket claim after an unavailable reply

Run only with disposable PostgreSQL binaries, the installed Customer Operations and shared backend packages, compiled standalone web build and local Chromium. The harness accepts no existing database or provider addresses, creates separate source, restored and local authentication databases, and removes them with its temporary cluster. The existing compiled application-review regression remains required.

```sh
export PATH="$(pg_config --bindir):$PATH"
python -m unittest scripts.independence.test_customer_claim_delta
python -m scripts.independence.customer_claim_browser --http-only
(cd products/customer_operations/frontend && flutter build web --release --no-pub --no-web-resources-cdn)
python -m scripts.independence.customer_claim_browser
```

Expected evidence: restricted restored customer database, exact before/after contents, one successful competing claim, a late audit insertion failure restoring the whole table state, protection of tenant, note and previous claim history, license/member/other-actor denials, and read-only exact lookup during simulated staff directory outage. In compiled Chromium, verify the actual reviewed priority, revision and message count before one explicit submission. Mask the committed reply as a synthetic 503, check the visible unconfirmed notice, recover the exact receipt using GET only, sign out and sign in anew, recover again with the same reference, and compare all restored tables. No delivery, communication, commercial decision, production access or current-directory-authority assertion is involved. A legacy random-ID claim, changed revision/message count or reassignment deliberately returns no exact current receipt. Retain original audit IDs; do not retrofit historic claim review data.

## Accounting restricted standalone manual journal review

This candidate is deliberately not enabled by the default factory or host
composition. Do not use live settings, production credentials, historic
records or real payments. The following commands assume the reviewed local
test dependencies and Flutter are installed, and only use a new random
loopback PostgreSQL cluster with isolated temporary archive and credentials.

```sh
cd products/accounting/frontend
flutter pub get
flutter analyze --no-pub
flutter test --no-pub
flutter test --no-pub --platform chrome test/app_test.dart test/manual_journal_test.dart
flutter build web --release --no-pub --no-web-resources-cdn
cd ../../..
python -m scripts.independence.accounting_manual_browser --http-only
python -m scripts.independence.accounting_manual_browser
```

The native gate runs twice with security disabled/enabled. It creates only
synthetic chart accounts, open/closed periods, retained two-company journals,
local operator accounts and an explicitly configured synthetic licence. It
dumps and restores the disposable source, checks every stored table before
the first operation, and signs in through the actual local login. The API is
bound to the ordinary restricted Accounting runtime role. That role cannot
write the journal/line/audit tables directly, create schema objects or connect
to the source and authentication databases after restore. The existing
controlled ledger functions own all financial mutations.

Tests reject default-disabled and unlicensed operation, directory tokens,
wrong-product sessions, repeated authorization, missing read or write grant,
viewer and clerk-review roles, foreign account/tenant values, invalid
dates/amounts, closed periods, exact and conflicting duplicate references,
incorrect decision reference, self-review and withdrawal of current fixture
permissions without modifying the restored ledger. Synthetic late write/decision failures leave the
whole store unchanged, and concurrent preparation and independent approval
each have one winner. A rejection retains its reason and the two original
entry lines but does not affect the independent statement totals. Exact
append-only head, line and audit transitions (including rejected decisions)
are reconciled with retained source rows and every unchanged table.

Native and Chrome widgets also verify a 43-account chart can be searched,
paged and selected from the draft without losing previously entered data.
The actual compiled Flutter path loads the already repository-licensed local
font bundle, signs in as a fixture clerk, enters an amount beyond JavaScript's
safe integer range as an exact decimal string, reviews the two account lines,
corrects the reviewed draft and asserts no write before confirmation. A
simulated unavailable response follows one committed pending submission.
Read-only lookup retrieves the exact pending receipt. A different signed-in
approver reviews the same entry and deliberately approves it; another
synthetic committed unavailable reply is reconciled through GET only.
A fresh clerk sign-in retrieves the same posted receipt and reads the
statement including exactly the two synthetic posted entries; the rejected
entry and foreign tenant remain unchanged. Sign-outs revoke the local
sessions. No real transaction, provider, external delivery, release or
production migration is involved.

This is a proposed criterion-6 acceptance package, not an awarded point.
The restored runtime and exact browser checks must pass at the same draft
revision, together with all existing gates; independent historical and
operator authority and physical accessibility remain outside this exercise.

## Private Office standalone ownership and exact version recovery

The default standalone Office editor remains local: no authentication or cloud connection is required to create and download documents. An explicitly composed Office app may opt into the product-local documents routes with its trusted owner lookup, existing encrypted version store and product login. No host or runtime is configured by the candidate; missing owner binding, permission, current tenant or configured licence denies access. The existing hosted POST routes are unchanged. The standalone read routes use GET only (list, exact revision and history), and the standalone save API does not expose whole-document removal.

Run in the same disposable CI environment as the Office package:

```sh
export PATH="$(pg_config --bindir):$PATH"
python -m scripts.independence.office_private_browser --http-only
python -m scripts.independence.office_private_browser
```

The native test creates three new disposable databases and random per-actor keys/identities for each security mode. It writes nine encrypted historical versions in all three formats, reusing document IDs across two tenants and different owners within one tenant, restores the exact ciphertext, and uses a restricted non-superuser runtime. A minimal timestamp-column UPDATE privilege is required by the pre-existing row lock; ciphertext, owner, document, format and version remain non-updatable under that role. The test exercises access, licence and local account withdrawal, same-tenant other-owner denial, cross-tenant denial, same-revision race, exact replay and a synthetic database constraint rejected before commit. Whole-table reconciliation includes all unchanged ciphertext and the exact new revision. No production connection, existing user data, external provider, actual key custody or deployment.

The standalone compiled app signs in to an explicit private workspace, creates and enters actual Word, Excel and PowerPoint content, and deliberately starts the opt-in save. The disposable server masks each committed response as 503. The editor exposes the unavailable result and permits an explicit GET-only exact stored version check (owner, format, document, revision, filename and every page field); a conflicting or missing version does not result in a repeated write. A newer local edit remains distinct. Fresh sign-in reopens the three exact editor values and another tenant's own private library, followed by server sign-out. The isolated test requires actual compiled Flutter, local licensed fonts and Chromium; no DOM-synthesized content and no external requests. Native and Chrome package suites and existing host Office regressions remain required.

### Operations disabled inventory registration and exact receipt

This is a product-local synthetic inventory exercise, **not** a server
provisioning, host-management or production migration procedure. It needs no
provider credentials and must never use an existing database.

Run from a disposable checkout with the installed shared and Operations
packages, PostgreSQL CLI, Flutter 3.32.8 and Playwright Chromium:

```sh
python -m unittest scripts.independence.test_operations_inventory_delta
python -m scripts.independence.operations_inventory_browser --http-only
(cd products/operations/frontend && flutter pub get &&
 flutter analyze --no-pub && flutter test --no-pub &&
 flutter test --no-pub --platform chrome &&
 flutter build web --release --no-pub --no-web-resources-cdn)
python -m scripts.independence.operations_inventory_browser
```

The exact standalone CI step uses the already compiled product build. The
native HTTP-only run exercises local sign-in with and without optional Security;
the compiled run uses non-security local sign-in and independently reruns
secured native HTTP. Both configure a synthetic licence and use an unavailable
observation provider that must never be called by registration or receipt.
Each run creates fresh source, restored, independent product-auth and
cross-product-auth databases under the disposable PostgreSQL helper. The source
contains two tenant inventories (one same-hostname foreign record), a same-tenant
peer's reviewed registration and a legacy registration. The restricted runtime
can select the store, insert only servers and audit, and acquire the tenant
account row lock; it cannot change existing server values, delete or truncate
tables, create objects, or connect to the source/auth databases. A forced late
audit constraint failure must leave all tables identical. Two same-hostname
reviewed registrations race; exactly one may commit. The delta verifier
compares full table sets and all existing rows, requiring one exact disabled
server and one audit with the verified actor and reference. No samples,
incidents, reviews or other rows may change. Role, cross-tenant, different
same-tenant actor, cross-product token, revoked account and licence denials must
not write. Duplicate and conflicting references never replay. The source
snapshot remains unchanged.

Real compiled Chromium verifies the actual reviewed name, host, region, role,
disabled status and displayed UUID; it deliberately confirms the exact JSON
only once and gets a synthetic 503 after the committed response. It then
checks the exact stored receipt by GET, sees the audit reference and original
reviewed fields and signs out. A fresh local sign-in finds the same receipt by
reference, without another registration POST. All requests are limited to the
loopback fixture and actual fonts are loaded locally. A later audited metadata
change invalidates receipt attestation; it is not an immutable historical
snapshot outside controlled write paths. Independently approved historical
server ownership and incident provenance, operator/human accessibility and
provider acceptance remain separate evidence. Never count this as real
infrastructure registration or production migration.


### Office optional authentication and local lifecycle acceptance candidate

The Office shell now opts into private mode on the exact Office callback marker only, so the existing one-use, server-validated SSO handoff actually finishes in compiled Office. Other product markers and ordinary offline starts do not activate private session code. The new isolated HTTPS Chromium step uses generated certificates, keys, synthetic accounts and disposable PostgreSQL; the issuer exchange is simulated. It checks both security modes, callback rejection/replay, same-owner private Word library and sign-out, then local invitation and recovery forms, no inherited permissions, replay denial, password replacement, old-session revocation and retained enrolled security. External requests are prohibited by the fixture. Run after the standalone Office web build with `python -m scripts.independence.office_sso_browser`. Python syntax checked locally; actual compiled/service acceptance is pending on this integrated draft. C2 stays unchanged; independent linked-account lifecycle, expiry/revocation and human review are still required. No live provider or migration evidence.



### Hosting local project lifecycle acceptance candidate

Add an independent end-to-end local project lookup and reviewed metadata
suspension/resumption workflow without provisioning or dispatch. The
actor/tenant-bound review includes canonical identity, placement, resource
allocation, versioned state and audit history. A single project-status write
and unique receipt audit commit atomically; source, unrelated projects,
reservation data and quotas remain unchanged. Exact stale or conflicting
reviews, duplicate creation history, unassigned placement and foreign scope
are rejected. Suspension works during synthetic billing/domain outage;
resumption revalidates both without allocating again. A lost response keeps the
reference and permits GET-only exact receipt recovery, including after a fresh
local sign-in. The legacy project and database APIs remain intact.

The dedicated non-production acceptance script
`python -m scripts.independence.hosting_project_status_browser` rehearses a
restricted restored PostgreSQL copy with explicit role/tenant/licence checks,
database rollback, a one-winner race, replay denial, both configured-security
modes, actual compiled browser review and exact saved payload, two committed
synthetic 503 replies, same-actor readback and source/other-table reconciliation.
Narrow widget tests retain exact visible labels, focus, receipt-only recovery
and lookup. Pure exact delta tests (three) and direct-file Pydantic review
contract test (one) passed locally, including the discovery invocation. Full
SQLAlchemy/PostgreSQL, native/Chrome Flutter and compiled Chromium require the
hosted gate; no acceptance points assigned pending actual execution and review.
Historical placement/ownership, commercial/operator, real provider and
independent physical accessibility evidence remain separate. This changes no
actual workload state outside disposable local control-plane tables.


### Domains local certificate renewal review (acceptance candidate)

Add an independent local workflow for a verified existing domain (platform or external DNS): explicit read-only canonical claim and ownership snapshot; immutable reviewed actor/tenant/domain/verification/zone revision/reference; deliberate pending-only write with one renewal row and exact audit; no DNS write, TLS probe, ACME, issuance, registrar or payment. Same-actor scoped and matching-audit GET recovery after committed unavailable response, including fresh local login during simulated package outage. No overwrite, no fabricated legacy receipt, no retry on uncertain outcome. Existing routes retained. A changed claim, orphaned pending history or conflicting reference requires independent reconciliation.

Reproduce with standalone source-free backend tests, all native and Chrome Flutter tests, compiled web build, and `python -m scripts.independence.domains_certificate_browser` in the Domains-only architecture job. Fixture uses dedicated synthetic source/auth/restore/cross-product stores and restricted runtime, actual PostgreSQL atomic rollback/failure and one-winner race, exact full-table snapshot delta, role/licence/actor/tenant/cross-product checks, compiled narrow review and one committed 503, GET-only exact receipt/fresh login/sign-out, no real provider or production action. Security-enabled native simulation and local compiled browser mode remain explicitly distinct. Local actual contract two tests and pure snapshot delta three tests passed; service and compiled evidence pending hosted CI. Do not award criteria points without complete exact-SHA acceptance and independent rubric review.


### Combined Hosting and Domains acceptance refinement

Both prepared packages are reconciled against the exact Operations accessible-notice correction d388d676473f6ed9bbd08576109ad48443e106c4. Two product-specific standalone acceptance steps only; no changed triggers, job names, prior steps or permissions. Hosting review now binds the actual optional domain UUID as well as hostname and existing project ownership/revision; it exposes all reviewed metadata, limits, time, audit count and exact reference as individually accessible labels, and the compiled/narrow tests require those actual values before submission and on readback. Domains exact delta checks the verified source claim itself, ownership timestamp, zone revision, scope, strict multisets, required tables and duplicate/changed rows; hosted entry point now runs the security-enabled native HTTP exercise before the separate compiled local-sign-in exercise. Both panels also expose individually named live recovery notices and receipt headings, with exact narrow widget assertions and explicit semantics disposal. No new data sources or provider calls.

Local isolated Pydantic contract tests (3), pure Hosting delta (3), Domains delta (4) and exact browser reference matcher (3) pass. Standard backend test discovery cannot import the full package in this worker (shared backend dependencies unavailable); pure contracts were deliberately loaded in isolation. Full backend discovery is still required in CI. All Python syntax, YAML additive-equality, exact blob/patch and 224-cell register checks are required. These are not native Flutter, Chromium, PostgreSQL or live acceptance; those hosted checks remain required before any score change. The two packages themselves earn no points pending their own exact proof; see the current reviewed matrix for the independently earned parent scores.

### Complete Billing and Hardware product-store and login-store recovery

In a clean disposable CI environment with the installed standalone product and
shared Security dependency, execute
`python -m scripts.independence.billing_hardware_restore_workload billing`
or `python -m scripts.independence.billing_hardware_restore_workload hardware`.
Only the runner's private loopback disposable PostgreSQL and fixture HTTP
services are used (no database connection string argument or external provider).

- Capture the populated service store and independently retired product-login
  store; check identities, full service history and exact prior security
  policy/event records. Closed sessions, flows and tracked devices must be
  empty before capture; synthetic factor seeds stay in memory. Omit audit or
  account rows deliberately in separate disposable incomplete archives, verify
  exact mismatch and deny runtime connection to both.
- Start service and login using separate restricted roles, neither permitted
  to connect to source, other runtime or incomplete databases; no login
  permission or salt/digest updates, no service history modification. Verify
  real fresh local login with Security enabled/disabled, old-session and
  factor-replay refusal, unavailable factor provider and distinct review
  roles. Preserve source and all unrelated records; logout before destruction.
- Review the prior Billing plan-draft receipt without meter or commercial
  action, and actual stored Hardware reading and incident history without
  monitoring or control actions. Complete the existing bounded reviewed
  workflow and exact recovery/replay tests in both orders. Use the separate
  evidence JSON fields `complete_auth_restore`,
  `incomplete_auth_quarantined`, `retired_source_sessions`,
  `auth_source_unchanged`, `restored_actor_count`,
  `reconciled_security_events`, `service_tables` and
  `ancillary_history_receipts`; prior workload latency limits stay intact.
  Treat any mismatch as a hard gate; no missing table or implicit fallback.
  These synthetic recovery results do not establish real key custody,
  historical owner/financial/telemetry authority, or production recovery time.

### Complete Hosting and Domains control-plane recovery

Execute `python -m scripts.independence.control_plane_restore_workload hosting`
or `python -m scripts.independence.control_plane_restore_workload domains`
on the same private disposable PostgreSQL / loopback fixture gate, with
the existing shared Security dependency and pinned fixture cryptography
package. In addition to prior measured reviews, compare the entire five-table
Hosting inventory (including source usage and a queued synthetic reservation)
or eight-table Domains inventory (including retained verification event, draft
RRset, undispatched local order and pending certificate-review receipts).
The separately retained ephemeral wrapping key is used only to compare
synthetic Hosting credential bytes; no real database is provisioned or
connected, no credential is returned by the API. All Domain actions remain
local review/metadata only; no external registrar, payment, resolver, DNS
publication, TLS probe or certificate issuance. Reconcile both complete stores,
separately quarantine incomplete service/account archives, renew local session
with and without Security, reject stale session and factor, and compare exact
prior role-decision and audit records after sign-out. Restore and compare all
rows and ownership before the existing bounded concurrent workload. Any
unexpected or empty modeled inventory is a hard failure, not a skipped case.

### Composite Customer Operations, Developer and Operations recovery

Use the existing temporary PostgreSQL runner and isolated account fixtures.
Run `python -m scripts.independence.reviewed_business_restore_workload customer_operations`
and the same command for `developer`; each runs the two prior insertion orders
with and without optional Security. Require all ten Customer Operations or
six Developer modeled tables populated and reconciled, including previously
reviewed support/application history and disabled/revoked Developer inventory.
Read prior receipts with real scoped service API calls before capture and after
restore. Require the prior 48-write/384-read workload and bounds in each mode,
independent restricted restored product login, unchanged originals, incomplete
archive quarantine, historical ownership checks and exact replay/rollback.
Developer never issues a usable credential or delivers a hook. Customer
notifications are existing synthetic fixture records, not dispatched messages.

Run `python -m unittest scripts.independence.test_operations_composite_delta
scripts.independence.test_composite_login_delta scripts.independence.test_workload_archive`
and `python -m scripts.independence.operations_composite_restore`. Both Security
modes require six populated Operations tables, exact existing disabled inventory
and local pending review receipt (not executed), telemetry observations and
resolved incident history, a distinct restricted account/login restore, fresh
sessions, invalid old tokens, isolated tenant/server permissions, single
commit from competing acknowledgements, rollback on constrained audit insertion,
read-only reconciliation of a committed unavailable reply, unchanged source,
and exact post-change audit/threshold comparison. The provider callback must
not be called. No observation of real hosts, command execution or connection to
existing infrastructure. These acceptance checks do not award points until the
exact hosted jobs and full gate are reviewed. Authoritative historical mappings,
physical/operator and provider evidence remain separate.

### Complete Business Documents encrypted product archive recovery

Run `python -m unittest scripts.independence.test_documents_composite_delta`
then `python -m scripts.independence.documents_composite_restore` in the
disposable suite. Both optional-Security modes seed five synthetic owners
(two tenants, two active writer/reviewer pairs and an inactive owner), all
seven modeled document tables, invoice receivables, supplier bill, review
queue, customer/supplier records, activity and series. Read invoice, quotation
and delivery receipts through the authenticated standalone service, plus
the native engine's scoped review, history and account summary under the
restricted restored database role. Keep the original encrypted bytes and
independent expectations; the incomplete activity and account archives must
never serve runtime. New first-save proves atomic rollback after activity
insertion fails, exact no-number-consumption, two competing same-request opens
producing one save, a separate ambiguous committed reply, read-only receipt,
replay and conflicting-tenant/owner rejection with new local sessions and
retired old sessions. The only totals worker responses are a fixed synthetic
value and explicit outage. No outgoing messages, real invoice, real funds
or live provider. Native engine review and accounts remain backend-only here;
this exercise does not add a full standalone commercial frontend for them
or prove real historical authority/key custody. No C12 point until exact
hosted results and complete regression review.


## Complete optional authority registry and retired-flow recovery

Run `python -m unittest scripts.independence.test_authority_inventory_delta
scripts.independence.test_workload_archive`, then
`python -m scripts.independence.authority_composite_restore identity` and
`python -m scripts.independence.authority_composite_restore security` with the
existing shared backend SSO/Security extras and disposable PostgreSQL tools.
Each product runs with and without Security. Seed two active synthetic tenants
and one paused synthetic tenant with explicit local and simulated issuer
bindings; independent request and approval retain role history when Security
is enabled. Create the Identity pending registration fingerprint separately.
Verify the paused tenant's device and session rows are retired atomically,
other tenant rows are unchanged, and a repeated pause has no effect. Retire
all sessions and remove the abandoned synthetic SSO flow before capture.
Check complete registry/table restore, exact historical bytes, incomplete
registry quarantine, fresh restricted login and both active/paused cross-tenant
denials; reject an abandoned callback before any issuer exchange and verify
exact factor and audit changes and final sign-out. The archived secret provider
is never exported. No real provider, production data or account is involved.
Only a new full hosted gate may support new C12 point review. The actual
historical organisations and issuer attestations remain external evidence.

### Review local mailbox desired state and recover the exact saved reference

Unscored acceptance candidate. With only disposable PostgreSQL, local
restricted account roles, installed product and shared Security test extras,
run:

```sh
python -m unittest scripts.independence.test_mailbox_state_delta
python -m scripts.independence.mailbox_state_restore
```

Both modes must reconcile all modeled service tables, exact prior scoped
login and optional Security, restricted restore, one rejected partial archive,
prior unrelated node/alias/group/queue rows, legacy quota race and two
additional exact versioned local mailbox transitions per tenant. For each
mode, a real database audit failure rolls back both status and revision;
one committed synthetic 503 is resolved by a read, two concurrent identical
requests produce exactly one audit, stale/conflicting and cross-tenant
requests are denied. Restoring through an unavailable synthetic domain
adapter fails without mutation. Historical receipts survive later restore
and replay without changing current state. The independent delta oracle
compares every Mail Operations table, exact deterministic audit identity,
unchanged password hash and unmodified source.

Build the standalone Flutter web client offline (same build used by the
existing compiled queue review gate). Run
`python -m scripts.independence.mailbox_state_restore --review-browser`
with disposable Chromium and local Playwright installed. In the unsecured
fixture the actual compiled client must load offline fonts, enter an exact
synthetic address, expose the visible review state/revision, deliberately
submit the exact payload, receive a synthetic 503, read the original
receipt, sign out, sign in again and read the exact reference again. The
receipt must be visibly accessible and a second change must never occur.
The browser is restricted to one loopback fixture. Security-enabled API
acceptance is retained. No transport, DNS, communication or live action.
Independent source mappings, operator/device accessibility and provider
acceptance remain external evidence.

### Review a local evaluation trial

This is a disposable-only exercise for an explicitly configured, versioned,
Billing-owned evaluation offer, not production onboarding. Use the existing
independent disposable PostgreSQL fixture runner with installed Billing and
shared Security dependencies. No real records, payments, messages, provider
calls or production credentials. Run the native and Chrome Billing tests and
its release web build, then `python -m scripts.independence.billing_trial_enrollment`
(both optional Security modes) and
`python -m scripts.independence.billing_trial_enrollment --browser`
(compiled Chromium loopback). The runner creates a new confined database cluster
and synthetic local identities, archives only synthetic Billing tables in its
private temporary directory, and destroys it on exit.

The source has an independently retained active legacy subscription, plus a
previous locally started and canceled evaluation and exact receipts. Compare
the complete restored database before starting. An intentionally missing
receipt-history archive must fail the comparator and remain quarantined.
The service role has SELECT on Billing tables, INSERT on the subscription
and local trial receipt tables, UPDATE only on subscription status and the
normal update timestamp, and no plan or invoice/payment write rights, DDL,
DELETE, TRUNCATE or access to the source, incomplete or auth databases.
Do not broaden those permissions. The restored service cannot auto-invoice, accept payment events,
renew or convert the local trial.

With a synthetic licensed manager, choose the approved free 14-day fixture
plan, check its visible name, duration, exact allowance and usage, back out
once and verify no write, then confirm deliberately. Deny other tenant,
wrong-product token, read-only roles, expired license, an already subscribed
tenant, changed/missing source and meter failure. Race distinct manager
reviews; a single start/receipt may win. Force a synthetic late insertion
failure and verify entire rollback. Verify included allowance at the actual
entitlement endpoint and denial after a synthetic plan-term drift, then restore
the disposable fixture's exact source values. A committed 503 must be resolved
through exact read-only receipt without reissuing the POST. The same reviewed
request is idempotent; conflicting replay denies. Cancel amid the simulated
meter outage only if it is the locally enrolled subscription with original
identity and period; compare exact before/after status and preserve IDs and
all historical, plan, usage, invoice and payment records. In compiled Chromium
review visible exact accessible terms, deliberately confirm, resolve both
unavailable replies, sign out and sign in again and independently read both
historical receipts. Compare every table and the unchanged source. Do not treat
a simulation or a green build as a real commercial/provider acceptance.

Withheld scope: current or historical real commercial plans, licensed
customers, paid conversion, provider/billing/support acceptance, physical
operator review and approved source mapping are external evidence. This
optional versioned table is not added to existing databases at startup and
does not expand Phase 71 source mappings; those still require independent
approved historical mappings.

### Identity reviewed local link withdrawal — non-production acceptance candidate

The explicit `Lifecycle.initialize_reviewed_withdrawal(engine)` addition is
version 1, not startup DDL. Use only a disposable Identity store, and configure
`Lifecycle(login, reviewed_withdrawals=[(tenant, subject)])` in an isolated
factory after the fixture's local password and optional binding exist.
An omitted policy must expose no route; a configured policy without the
receipt store must fail closed. Existing trusted linking and token exchange
remain unchanged. Do not transfer source passwords, issuer tokens or private
records. Historical consent, ownership and source mapping require independent
review; no real issuer, production migration or sale is authorized.

The rehearsal builds two tenants with separate bindings, a reader and an
unlisted manager, plus a genuine different-product local account in another
disposable database. It explicitly initializes the receipt table and includes
it in a complete synthetic archive; compare all table contents before and
after restoration. An archive excluding the receipt table must fail closed
before any operator action. Also retain a paused organisation and deny its
retired login. The runtime role is limited to reads, local password
failure/retry fields, binding removal fields, local session insert/delete
and expiry row-lock privilege, the existing organisation name-only SHARE
row-lock privilege (not organisation status), and an append-only receipt
insertion; no source, incomplete or different-product database access, no
account grant or credential changes, receipt updates/deletion, creation,
truncate or source connectivity. Security-enabled mode adds only existing
device, event and MFA progression permissions. Do not broaden the role.
Original tables, IDs, permission state, foreign binding and sessions, and
other-product store must remain identical except the selected exact expected
deltas. PostgreSQL sequences may have gaps after rolled-back inserts; the
audit rows themselves must reconcile.

Run the new script without arguments in both optional Security modes, with
the real local password flow and generated synthetic MFA secret in memory.
Deny wrong product, tenant, role, allowlist, unverified MFA and unavailable
license; reject wrong/duplicate/oversized review, and a changed set of
pending/active optional sessions. Force a late receipt insert failure
after local unlink and compare a complete rollback. Race two exact
same-review confirmations: one mutation, one immutable receipt, both
return the same record. Check wrong receipt, replay, fresh local sign-in
and sign-out. No issuer request is permitted (exchange trap and loopback).

Run the actual compiled Identity web app (bundled fonts, narrow native and
Chrome widgets, loopback browser) with `python -m scripts.independence.identity_withdrawal --browser`.
Verify exact visible accessible review text, deliberately submit by keyboard,
inject one synthetic unavailable reply only after the committed POST,
perform the exact GET read-only receipt, validate persisted count/tenant/
subject/digest, reconcile every restored table, then sign in afresh and
retrieve the historical receipt. All existing regression tests remain
required. This is a pending C8 acceptance package, not an independently
approved historical consent, issuer or production migration.

### Reviewed customer-facing support request with exact read-only recovery

Run the existing Customer Operations native and Chrome widget suites, build the
standalone Flutter web client, and in an isolated runner with dependencies
installed run:

```sh
python -m unittest scripts.independence.test_ticket_request_identity
python -m scripts.independence.customer_request_restore
python -m scripts.independence.customer_request_restore --browser
```

The new additive customer-facing route uses the pre-existing ticket creation
transaction and tenant account lock. A v1 requester-scoped request reference
binds the deterministic ticket ID and immutable creation audit to the exact
subject, normalized category, description, original priority and ticket
number. The reference is not an authorization credential. Existing legacy ticket
APIs and randomly assigned IDs/audits remain unchanged. Only the same local
requester with current customer read permission and entitlement can check the
exact receipt. A changed payload conflicts; a missing/inconsistent historical
audit fails closed. The read-only receipt deliberately survives subsequent
legacy priority/status changes without claiming current ticket state.

The disposable restore script exercises fresh product login with and without
optional Security, licensed and denied actors, two tenants, a separate product,
an incomplete historical audit quarantine, late failure rollback, concurrent
exact replay and committed unavailable reply. It compares every modeled service
table, specifically one ticket, one local in-app notification and one creation
audit per accepted reference, and rejects unexpected changes. The compiled
loopback Chromium path deliberately enters and reviews exact synthetic fields,
keeps the displayed reference, confirms one POST, recovers through GET after
synthetic 503, signs out, signs in again and recovers the same reference. All
fonts must be local. No messages or notifications are dispatched externally.

This candidate does not establish independent real operator acceptance, live
support, historical mappings or commercial/provider evidence. Do not rescore
until actual restored PostgreSQL, native/Chrome, compiled Chromium and all
mandatory exact-revision workflows pass.

### Developer applicant request receipt rehearsal

In a fresh disposable test environment with local PostgreSQL tools available,
install the Developer test dependencies, build the standalone Flutter web
artifact with the bundled fonts using the existing offline packaging workflow,
and run:

```sh
python -m pip install './shared/backend[security,test]' './products/developer/backend' 'psycopg[binary]==3.3.6' playwright
python -m playwright install --with-deps chromium
python -m unittest scripts.independence.test_developer_request_contract
python -m scripts.independence.developer_request_restore
python -m scripts.independence.developer_request_restore --browser
```

All actors, entitlement decisions and passwords are disposable synthetic
fixtures. The additive POST /reviewed-requests and GET
/reviewed-requests/receipt endpoints are tenant scoped and require both existing
developer read and request permission and the current license. The existing
tenant account transaction lock serialises creation. A new request still
requires current verified entitlement and follows the existing daily and
duplicate rules. The original creation audit is retained; a second versioned
canonical digest audit binds the original UUID, tenant, applicant, product,
justification and no-credential creation state. Stable historical receipt
reads/replays do not consult an optional unavailable entitlement adapter.
An owned reference with a missing v1 marker is a 409 reconciliation case;
only an actually absent or non-owned reference gives 404. Legacy request and
decision/registration APIs are unchanged. Do not treat
the digest as independent authority or as a credential.

The rehearsal covers tenant and actor boundaries, cross-product sessions,
missing permissions and license, historical approval and registration
preview, absent audit quarantine, restricted restore role, late audit failure
rollback, concurrent exact replay and committed synthetic unavailable reply.
Compare all modeled tables: one access request and two immutable creation
audit rows for each new accepted reference and no client, key or webhook
changes. The compiled local app must expose the exact review and reference,
submit once, recover only by exact GET, and recover the same receipt after
a fresh login, with locally served fonts only. Never activate clients,
issue credentials, connect real providers or use live data. At future migration
review, preserve both creation events and their source-owned UUID/actor
bindings; independent source authority remains a separate unresolved gate.


### Installed operator workflows and native Accounting lifecycle — next acceptance

Four C1 packages explicitly reuse existing synthetic end-to-end fixtures from
a sealed, exact-Git-blob operator capsule, executed outside the checkout from
the product and shared wheels only. Customer Operations requester and support
claim, Developer requester and disabled client staging, Billing reviewed trial
start/cancel, and Hosting disconnected reservation/cancellation use temporary
local PostgreSQL and real loopback HTTP. Customer Operations, Developer and
Billing include both optional Security profiles on their requester/trial
workflows; Hosting reservation/cancellation use the unsecured local profile.
Existing independent secured Hosting tests remain required. The capsule
rejects unexpected source and first-party packages, and constrains Python HTTP
to numeric loopback; it is not an OS network sandbox. No external provider,
credentials issuance, provisioning, payment or communication is performed.

Run the existing "Verify complete unpublished wheel closure in a fresh offline runtime"
step for each of these four products. In a fresh disposable checkout after the
existing wheel and compiled web steps, run
`python scripts/independence/verify_offline_closure.py <product>`.
It must retain the original runtime-only probe, installed regressions and
compiled assets, then report the exact fixture manifest hash, installed
operator profiles, selected workflows, actual HTTP and exact restore/replay
receipts. Observe the existing step timeout; do not omit cases.

Accounting's optional account-lifecycle composition explicitly binds the same
configured local Accounting login, accepts no withdrawal adapter, and leaves
legacy routes, company grants and default configuration unchanged. The new
compiled local workflow adds a no-Security profile, scoped registration/reset,
replay denial and newcomer company-access isolation alongside the existing
secured workflow. Run the existing Accounting native tests and compiled
Accounting company-selection workflow in both profiles. No startup seeding,
migration of historical accounts or production credential use.

These five acceptance packages are **pending hosted exact-revision verification**.
No C1 or C2 points are awarded yet. The previously reviewed four C4 changes are
supported by the separate exact 23e2136 green gate above. Preserve the 224-cell
rubric, the 152 milestone and the 159 individual target, and continue evidence
review only after all 16 workflows and 20 architecture jobs pass.


### Exact a98ca69 installed operator independence and Accounting local authentication review

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53218891360) passed on exact [a98ca69](https://github.com/ithute-stak/ithute/commit/a98ca697306de53296e1385a8c1d1883d9464326); hosted checkout 41f6aa6cf471a0619649a36eecf25c2a2d80a966 includes that draft and has identical tree 5e4c4c32499977367945fee2c417deb73eae361e. The actual independent selected operator workflow, not a build or a mocked test, was replayed with installed verified first-party wheels only. The separate native, compiled and original runtime-only checks remain required.

- billing: [verified job 164805229103](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229103), wheel-only local trial enrollment/cancellation in both optional Security modes, exact restricted restored history and entitlement, no invoice/payment. C1 8→9, total 129→130/160. Exact fixture manifest SHA-256 `2dd3031f3b71f2fe92e302e73d9f94848c3108669e738ea237a6b6a580bfb53f`.
- customer_operations: [verified job 164805229102](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229102), wheel-only independent requester creation and staff claim, both optional Security modes, one-winner rollback/replay and restored receipt. C1 8→9, total 128→129/160. Exact fixture manifest SHA-256 `5bfa06228e0ba6af28ced7ee8a7d6a890454c4f51c93fd1e1072ced0c82fdf87`.
- developer: [verified job 164805229113](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229113), wheel-only independent applicant request and disabled-client staging, both optional Security modes, exact restored append-only history, no credential or live integration. C1 8→9, total 128→129/160. Exact fixture manifest SHA-256 `4a192a141bef09c1086bc5ec7d1a6eccee30a1bab600ad0a8284bcb711083f4c`.
- hosting: [verified job 164805229183](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164805229183), wheel-only exact reviewed local reservation and cancellation, restricted restore, uncertainty and read-only receipts; unsecured local profile, earlier secured checks retained. C1 8→9, total 128→129/160. Exact fixture manifest SHA-256 `f49964a80a3c0a26a9aecbc1f52eafb3dedac706eec963491f34e9bcd158d3d0`.
- accounting: [verified job 164804585161](https://github.com/ithute-stak/ithute/actions/runs/53218891360/job/164804585161), compiled native local registration, account recovery, scoped sign-in/out, session revocation, configured MFA and optional simulated HTTPS issuer redirects in both Security configurations, native exact local authority binding. C2 8→9, total 134→135/160.

Exactly five of 224 cells earned one point each; aggregate 1812→1817/2240, deficit to individually reach 159 is 414→409. Historical 152 milestone unchanged. One installed pass: 355/459 successful, 104 explicit skipped service-dependent cases (accounting: 71 native PostgreSQL unavailable in installed fixture; separate actual 127 native cases passed; imail: 33 disposable service dependencies unavailable in installed fixture; actual persistence gate separately required). Accounting actual disposable PostgreSQL 127/127 passed; backend 1168 passed, 3 warnings. Exact compiled Business Documents review and receipt, other native and compiled regressions passed. No live/physical/commercial acceptance, historical provenance or production capacity assumed. No production action.


### Sealed installed operator acceptance for seven remaining C1 candidates (pending)

The same unpublished offline wheel-closure gate now repeats actual existing
standalone lifecycle/recovery workflows for Domains, Hardware, Mail Operations,
Operations, Identity, Security and Business Documents. Domains exercises
manual order and both Security certificate profiles; Hardware exercises
local registration; Mail Operations exercises both local mailbox-state
profiles; Operations exercises local inventory both modes and threshold
review. Identity exercises both Security profiles for local registration,
recovery and withdrawal. Security exercises local scoped review, one-winner
decision, exact historical receipt, rollback and disabled-extension rejection.
Business Documents exercises the delivery receipt and both encrypted
document/content/authority restore profiles, including its catalogued owned
document-engine wheel only. Other products cannot import that engine as
an undeclared dependency.

Run the existing `Verify complete unpublished wheel closure in a fresh offline runtime`
gate on each product after existing native/compiled checks;
`python scripts/independence/verify_offline_closure.py <product>`.
Verify the exact installed module provenance, fixture-manifest hash, explicit
test-only dependency closure, actual numeric loopback transport, no suite
portal or sibling imports, exact restored state and original negative and
replay assertions. No production provider actions. Local syntax, 187
independence discovery tests, 17 architecture tests and 13 focused offline
closure discovery tests passed. Actual PostgreSQL/Flutter/installed application
acceptance remains pending on the new exact hosted commit. No C1 point awarded
for any of these seven candidates until the full gate and evidence review.


### iMail explicit configuration collision and independent restored restart (C7 candidate)

A direct, connection-free reproduction on the previous version accepted an
iMail database URI whose database name matched the explicitly configured
Accounting database. The existing platform comparison already refuses
matching database names even if connection labels differ. Apply the same
rule to the actual Accounting configuration contract before constructing
any provider/resource; do not scan arbitrary unrelated environment or
change valid separate product settings. The normal local iMail config
loader remains mandatory and never falls back to either sibling or host.
The actual existing native persistence fixture now loads the isolated
target through that same configuration loader, checks rejection before
provider construction, recreates a distinct connection pool without
startup seeding, and verifies exact restored owner, other tenant and queue
IDs plus scoped queue read/denial. Existing PostgreSQL schema ownership,
migration prerequisites, APIs and provider contracts remain unchanged.

Three actual connection-free configuration assertions and syntax passed
in the local environment. Hosted full composition, persistence and prior
regressions are required on the successor SHA. No C7 point or real-provider
acceptance is awarded from these local checks. No production connection,
credential, record, communication or migration.


### Exact fd62c2e sealed operator acceptance and configuration repair review

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53227764490) passed on exact [fd62c2e](https://github.com/ithute-stak/ithute/commit/fd62c2e4683b7d2d72a93136c544c80d0ab3a774). The hosted checkout a3ed088bca1d8d0a6a96eb15788e1f9f28675a69 has that exact parent and identical tree e36b086e7b258eefd58a8d65a62b7950f7daae02. The eleven installed actual numeric-loopback operator capsules completed; verified all child/parent product, optional profile, exact selected workflow, installed first-party package inventory, zero external-provider count and source Git blob lists against this tree, and recomputed all 11 fixture manifest SHA-256s. The standalone native/compiled and normal installation checks also passed.

- Business Documents: [standalone job 164833842053](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842053), reviewed delivery with exact receipt plus complete encrypted document and authority restore in two Security profiles; explicitly product-owned document-engine wheel. C1 8→9, 128→129/160. Fixture manifest SHA-256 `e6faa166a17c117fe6b97e37397f836d0553fbe4ba53fa6a53afc6a820cbcc7e`.
- Domains: [standalone job 164833842088](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842088), manual order and certificate review/recovery with both Security states; local simulated registrar/DNS only. C1 8→9, 128→129/160. Fixture manifest SHA-256 `092c6a6d5adf86e6c297711ea5f5be5dc9f9bd79863051423b0234a5de0add3b`.
- Mail Operations: [standalone job 164833842073](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842073), local mailbox desired state review and exact restricted restored receipts in two Security profiles; transport disconnected. C1 8→9, 128→129/160. Fixture manifest SHA-256 `a4f6ac8bd7ab79f8eaa709ea35967e216d33ffc28df453d95b68449234c3d88b`.
- Hardware: [standalone job 164833842069](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842069), local reviewed device registration and restored receipt without central service; no device commands (plain installed profile; prior native secured regression retained). C1 8→9, 128→129/160. Fixture manifest SHA-256 `6ba93dfb043e8fe2b0ac02f671be7e2c8c091dab4d300330b46576a49967b573`.
- Identity: [standalone job 164833842057](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842057), local registration/recovery, restored account boundaries and scoped withdrawal in both Security profiles with no actual issuer. C1 8→9, 129→130/160. Fixture manifest SHA-256 `60ca6d0ff8b39b69ea2c6f7c955235527623975fa342e03d10a8effb27d4d032`.
- Security: [standalone job 164833842066](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842066), scoped local role decision, one-winner rollback/receipt and extension-disabled denial; both profiles. C1 8→9, 129→130/160. Fixture manifest SHA-256 `870981b9a56f3a481d55cb1b07a5ad01c2c7acfdcdefc6104719f09812ab203b`.
- Operations: [standalone job 164833842059](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842059), local inventory and threshold review, receipt recovery in both Security profiles; no remote execution. C1 8→9, 128→129/160. Fixture manifest SHA-256 `2fe98d4af27e9b51f13cecf9445ad5fc42ba0c80ac54893ab90b16769e2449c4`.

These seven newly reviewed installed product-only workflows finish the C1 8-to-9 local architecture acceptance for the remaining products, supplementing the existing native and compiled operator evidence. Exactly seven cells increase by one; aggregate 1817→1824/2240, remaining individual threshold gap 409→402. All fourteen C1 scores are now 9, not 10: actual independent customer operations and accepted ownership/dependency evidence remain external. No other scores are changed.

Customer Operations [164833842029](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842029) passed the repaired real installed HTTP rollback/read-after-failure workflow without retry, and iMail persistence [164833841905](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833841905) passed the exact restored connected-account scope and all other named main steps. The iMail C7 collision/restart evidence is verified but the explicit enabled/disabled optional composition across recreated configurations is included in the next acceptance package rather than awarding a point early. Business Documents [native/Chrome 164833842053](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833842053) passed 37 native and 37 Chrome widget cases, build and installed workflow. [Compiled frontend 164833352900](https://github.com/ithute-stak/ithute/actions/runs/53227764490/job/164833352900) passed exact visible DOM and AX label 2 × Parcel (not 1 × Parcel), synthetic committed 503 then read-only GET 200 receipt and retained scope/reconciliation/sign-out. Both original Business Documents red gates are resolved on this revision.

One installed pass represents 356/461 successful named API regressions with 105 explicit service-dependent skips (Accounting 71, iMail 34); the separate Accounting actual disposable PostgreSQL gate passed 127/127 and iMail actual persistence/independent service gates passed. The skip count is not zero and repeated installed passes are not new distinct cases. Host backend 1,168 passed, 3 warnings. Boundary: 17 architecture, 188 lightweight independence, 14 offline-closure and other focused suites passed; frontend shared 18 native and 117 Chrome widget cases, plus compiled product workflows. Preserve conditional matrix steps and other skip/warning evidence; no live provider, commercial, physical-accessibility, historical-source approval, production-volume or independent operator acceptance is implied.

### Explicit isolated configuration acceptance package (C7, pending actual gate)

The next acceptance package tests configuration against the actual installed
product and its independently configured stores, not merely parsed
environment values. Eleven standard standalone app capsules load local
settings, explicitly bind optional simulated providers, reject mismatched and
missing providers and foreign login databases, refuse ambient compatibility
files only when explicitly opted out, retain default and explicit-adapter
compatibility, require separate ticket provisioning, exercise exact configured
invitation/session lifetimes, deny replay and cross-tenant account redemption,
restart a new app with the same configuration, then revoke the original
session. The original native/compiled workflow and its exact reconciliation,
permission and entitlement checks still execute using explicitly loaded
settings. No account or schema is auto-created on application startup.

Accounting's existing restricted restored manual journal workflow now uses
the product's actual configuration loader before source/restore, with only
generated catalog/access metadata in the ephemeral work directory and
same-database collision refusal. Office has opt-in explicit storage settings
for the existing encrypted V1/V2 store and actual source, restricted native
migration and restored runtime; empty and mixed schemas are refused without
changes. The pinned V1 source files and existing host embedding remain
unchanged. iMail's verified collision/restart gate retains its connected-account scope and exact attachment and ownership assertions. A new explicit factory configuration test repeats setup with a simulated read-only Office adapter disabled, enabled, then disabled, checks an exact configured core response and optional route absence/presence, and requires balanced lifecycle closure and zero event dispatch. This checks configuration only, not live Office/transport interoperability.

Local evidence comprises 189 lightweight independence tests, 17 architecture
tests, the 224-cell register, three Office connection-free settings tests,
actual Accounting pure catalog and access parser exercise with synthetic
inputs and exact patch replay; the new iMail composition test also passed locally using the actual configuration, factory, MailBackend, lifecycle and route implementation (unrelated standalone runtime import omitted from the focused harness because Redis/email-validator are unavailable); local PostgreSQL, SQLAlchemy, Flutter and
working Chromium were unavailable. These are not proof of native PostgreSQL,
compiled, provider or operator acceptance. Verify every actual child and
parent fixture manifest and full gate on the publication SHA before reviewing
C7, and do not change historic earned points until a supported criterion
review. No production data, provider dispatch, live infrastructure, migration
or deployment.


### Exact 150d6a4 configuration criterion acceptance (2 January 2027)

All sixteen pull-request workflows and twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53232746611) passed on exact [150d6a4](https://github.com/ithute-stak/ithute/commit/150d6a4245237619107178090a78df8d606a0c10). The hosted checkout ce7041d7943dfaabcfddb93a3092b03dac55ef41 has that exact draft parent and identical tree 51fca9f2f9b87d3bbfd37cfdd6e64c0614a90b4d. The prior 61eb82c boundary failure was corrected without changing the dependency policy, V1 sources or schema/recovery assertions. The newly reviewed criterion is configuration (C7), not live provider acceptance.

Eleven installed actual local-HTTP product-specific capsules passed all explicit configuration assertions: clean product namespace, refusal of host defaults and foreign database, disabled/missing provider checks, default legacy compatibility and strict opt-out, no implicit schema provision, exact 120-second session/240-second ticket lifetimes, registration/replay/restart/logout. Exact native/compiled core operator regressions remain intact. All eleven child/parent manifest SHA-256s and fixture Git blobs were reconciled against the exact tested tree. No external dispatch.

- iMail: C7 8→9, 134→135/160; explicit service settings and database separation, configured restored/restarted mailbox and connected-account scope, optional simulated Office adapter disabled/enabled/disabled with balanced lifecycle and zero dispatch; [job 164849873472](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873472), [job 164849873457](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873457).
- Office: C7 8→9, 133→134/160; explicit encryption and dedicated V1/V2 store, empty/mixed/foreign schema refusal with unchanged contents, exact both-mode restored operations and preserved pinned V1 history; [job 164849873499](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873499), [job 164849873457](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873457).
- Accounting: C7 8→9, 135→136/160; product-specific TOML catalog/authority settings, isolated source and restored restricted runtime, same-database collision refusal, exact compiled manual journal and local auth evidence; [job 164849873496](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873496), [job 164849407029](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849407029).
- Business Documents: C7 8→9, 129→130/160; [standalone 164849873502](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873502), configured capsule SHA-256 `1bf64a7c59dfb2b18e2d0822a7dfd0ac9723a82d02dd3d070012e27f84b66d56`.
- Billing: C7 8→9, 130→131/160; [standalone 164849873447](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873447), configured capsule SHA-256 `06b8c661c3ab4f591ce4238719950d482740584314b875ab1f6d2924c97e4c99`.
- Hosting: C7 8→9, 129→130/160; [standalone 164849873504](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873504), configured capsule SHA-256 `8395434f816be8731da591cfa5d8dba9d89a3c0735512a53796df83fb197812d`.
- Domains: C7 8→9, 129→130/160; [standalone 164849873401](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873401), configured capsule SHA-256 `67a9d82963e0abfdc34ebb157633707669694f0e5fe295bbf56646258ddcd43f`.
- Mail Operations: C7 8→9, 129→130/160; [standalone 164849873464](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873464), configured capsule SHA-256 `fb7bd43212075336c6044f27968add616dfc49848b73e2cae1b917e72be211fd`.
- Hardware: C7 8→9, 129→130/160; [standalone 164849873584](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873584), configured capsule SHA-256 `b12410cde994b2f8e4b529cb903aa1e4cca1a5d8a2cbdbecd13f77ce23f7c977`.
- Customer Operations: C7 8→9, 129→130/160; [standalone 164849873432](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873432), configured capsule SHA-256 `861ccca113b1d86f2613f897904322da9332fe3cc76a2d1549a3ca7c415668f1`.
- Developer: C7 8→9, 129→130/160; [standalone 164849873547](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873547), configured capsule SHA-256 `2f9f63ac8b696810954849f7cb401626586d0174d46cd74028b3fedcbe58556e`.
- Identity: C7 8→9, 130→131/160; [standalone 164849873535](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873535), configured capsule SHA-256 `7693c2640588800e9bbbe4fc65b9a78ad01e78bd304a18e58b710ca1604c0de9`.
- Security: C7 8→9, 130→131/160; [standalone 164849873467](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873467), configured capsule SHA-256 `ea4f9f2046c21450c74d56fe65ea899b8f6927b54dca781db7586e9a06d48ce4`.
- Operations: C7 8→9, 129→130/160; [standalone 164849873520](https://github.com/ithute-stak/ithute/actions/runs/53232746611/job/164849873520), configured capsule SHA-256 `f6a99941a01a6f92ce69d24c4af5a3ebc2450d0560ef7347050002e18ec5d3e8`.

Exactly fourteen cells rise by one: total 1824→1838/2240; sum of per-product gaps to 159 falls 402→388. All 14 configuration cells are now 9. C7 10 still requires actual operator-approved provider/transport and independent configuration acceptance. No other cells or criteria changed. Installed API regression pass: 360/465 successful with 105 explicit service-dependent skips. Accounting actual disposable PostgreSQL and iMail actual persistence regressions are separate; do not count installed skips as live proof. Hosted backend 1,168 passed with 3 warnings; preserve all conditional skips and named job logs. No live/provider/commercial/physical-accessibility or historical-production acceptance inferred.

### Customer Operations support conversation acceptance candidate

The additive standalone requester/assigned licensed staff workflow provides public discussion paging, explicit reply/resolve/reopen, exact local message and audit transaction, stale and duplicate detection, immutable historical receipt and recovery after unavailable reply; legacy routes and schema unchanged. No provider dispatch. Local actual source policy and syntax, four identity contract tests, six invalid Pydantic model cases, 193 lightweight independence and 17 architecture tests passed, and the workflow adds only one disposable acceptance step without changing the existing jobs/triggers/permissions/checks. Four Flutter widget cases and the restricted PostgreSQL (Security disabled/enabled) and compiled Chromium exact review/503/fresh receipt tests are included but cannot be executed in this local toolchain. All require actual hosted testing on the publication SHA; do not award C5/C6/C8 before review. Onboarding/trial acceptance and external operator evidence remain separate.


## Repeat an unpublished exact-version candidate rollback

This is an acceptance **rehearsal**, not a deployment or release tool. Use an
empty disposable CI checkout of the current draft and a separate disposable
checkout at the previously verified extension baseline
`d5c7b5fefecc383e3ea16bb944a66670859d5f0d`, Git tree
`ecc24506ddede6893e60df742a6fc88eb0f06e50`. Do not point the script at an
installed service, existing user directory or production environment. The
existing standalone workflow builds the current Flutter web assets and then
independently compiles that exact previous product using the warmed dependency
cache (`flutter pub get --offline`, release web build with no web-resources CDN).
It checks the catalog, Git source identity and clean tracked package inputs.

The existing complete offline wheel-closure verification now accepts
`--rollback-source` for this exact prior checkout. It independently builds the
old product, its declared shared packages and document engine where required,
reusing only the already verified current external wheel files. No additional
registry downloads are performed for the previous package. The verified old
artifact and current artifact have separate private archives, manifests,
extracted directories and fresh offline virtual environments. Each package's
actual installed bytes and dependency closure are reconciled. The prior
installed test counts and explicit skips are printed, not claimed as all
passing cases. The four local selections prior→current→prior→current each
reopen an actual isolated loopback app and compare its served compiled assets
and base API probe against the selected verified artifact. Truncated archive,
changed extracted bytes, stale or concurrent selections and unrelated product
identities fail without replacing the earlier artifact. No database changes,
production runtime cutover, release publication, or cross-process deployment
contract is implied. The receipt is private to this rehearsal and both artifact
trees are retained only for the duration of the disposable test.

Use `python -m unittest discover -s scripts/independence -p test_candidate_rollback.py`
for the fast real synthetic-wheel and selection tests. The hosted per-product
standalone step is the separate actual 14-product checkpoint. Review all
reported SHA-256 receipts, prior source files, installed test/skip counts and
four loopback probes before considering the deployment criterion. Independent
release artifact approval, applicable real operating/cutover acceptance and
production-scale rollback evidence remain unavailable under the draft scope.

## Review a priced Business Documents quotation after an unavailable reply

In a synthetic isolated licensed owner session use **New quotation**, review
issuer, customer, currency, dates, exact quantity/price and tax, and deliberately
save once. The actual compiled test fixture uses two units at LSL 12.50 and
15% tax; quoted total LSL 28.75. The separate restored native exercise uses a
second LSL 0.05 line and verifies half-up rounded LSL 28.81. The fixture totals
worker is simulated and fails closed; no actual provider is used. Keep the
original request reference. After the synthetic committed 503, select **Check
saved quotation**; require the exact saved document, reference and totals while
the worker is unavailable, without a new write. Verify the restored restricted
owner archive, single activity, continuous series, unrelated table preservation,
concurrent/replay behavior, expired licensing and another-owner/tenant denial,
and sign-out. `quotation_browser` and `documents_composite_restore` implement
these checks with disposable databases only. No payment, communications or
production migration.

### Exact Customer Operations conversation acceptance — criterion review (2 January 2027)

The exact draft [81c574f](https://github.com/ithute-stak/ithute/commit/81c574f881db79e4254da64345183ad728f0c3bf)
passed all 16 workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53240336360).
The actual runner checkout `6f79f571af30d9713b8230a637312a072a415272` has that
draft as second parent and identical tree `73a80ad8789db438d278de03312cdf8c681b1c4f`.
Both original Business Documents regressions passed: [standalone 164874503472](https://github.com/ithute-stak/ithute/actions/runs/53240336360/job/164874503472)
with 15 backend, 37 native and 37 Chrome widget cases; [frontend 164873880427](https://github.com/ithute-stak/ithute/actions/runs/53240336360/job/164873880427)
confirmed the real DOM and AX exact 2 × Parcel (not 1), committed unavailable reply and read-only receipt.
[Customer Operations standalone 164874503498](https://github.com/ithute-stak/ithute/actions/runs/53240336360/job/164874503498)
passed 23/23 backend and installed regressions, 27/27 native and 27/27 Chrome
widgets, four conversation identity contract tests and both restricted restored
PostgreSQL profiles (Security off/on): 52-message paging, exact reply/resolve/reopen,
rollback, replay, concurrent stale review, licence/tenant/actor restriction and
whole-store reconciliation. Actual compiled Chromium (Security off) passed
the exact accessible review including both references, one committed synthetic
503, GET-only receipt, fresh sign-in, sign-out and whole-store reconciliation.
The previous exact audit-label failure remains recorded above.

Under unchanged criterion 5, the standalone native Customer Operations API
is now substantial (9): it combines existing scoped applications and
separate decisions, profile, support creation and assignment, notifications
and incidents with the newly verified complete public support conversation
lifecycle including paged history, transitions, transactional review/replay
and immutable exact recovery. It no longer offers merely scoped individual
support operations. C5 **8→9**, Customer Operations **130→131/160**.
C6 remains 8 (substantial editor, not a full independently accepted application);
C8 remains 8 (broader onboarding/profile/trial follow-through, attachments
and real support/operator acceptance not established). All other 223 cells,
rubric, weights and 152/159 gates are unchanged. Aggregate **1838→1839/2240**,
387 points remain to the individual 159 targets. Installed regressions
360/465 passed with 105 explicit service-dependent skips (71 Accounting,
34 iMail); separate Accounting native 127/127 and iMail persistence gates
passed. Host backend 1168 passed with three warnings. Conditional
product-matrix steps are intentionally inapplicable, not waived tests.
This is synthetic isolated operation, not live customer, commercial,
provider, historical source or physical accessibility acceptance.

### Applicant onboarding and reviewed company profile after restore

The standalone Customer Operations application request and profile review
share the existing scoped account lock, with no startup schema changes.
Use the [product runbook](../../products/customer_operations/README.md#applicant-onboarding-and-reviewed-company-profile-isolated-acceptance)
for the operator steps and disposable local command. In particular, the
applicant's current status and submission receipt are separate from actual
trial activation. A profile receipt attests only the unchanged current result,
not a historical copy of personal fields. If an unavailable reply is followed
by no recorded exact reference, an operator may explicitly retry the same
review; after a conflict or later write reload the current record instead.
The isolated fixtures require exact full-table reconciliation and source
preservation, with no live systems or protected data. Production terms,
human accessibility, directory authority, mappings and provider acceptance
remain external evidence.

The reviewed profile client also retains the unresolved request after a transport failure,
with no replacement or reload route until a definitive 404 or 409 receipt response.
The explicit reload opens current values read-only, does not attest the previous write,
and never auto-submits. Added a narrow widget regression for this distinction;
hosted Flutter acceptance remains required.


### Verified Business Documents priced quotation and prior-version rollback — f70f5f8

Exact draft `f70f5f8682bd858a56ac29dafc87b3fa5638e7ba`, checkout
`55b89bbb8be18d0d78e6ce589ac933671153ec6f` (same tree
`b48bf7440408b9ed3039c9efaad7b3179fc7b170`), passed all 16 workflows
and all 20 jobs in [Product architecture run 53245242005](https://github.com/ithute-stak/ithute/actions/runs/53245242005).
Both previously failing gates now independently passed, not just compilation:
[frontend-regression 164889641586](https://github.com/ithute-stak/ithute/actions/runs/53245242005/job/164889641586)
and [standalone Business Documents 164891153295](https://github.com/ithute-stak/ithute/actions/runs/53245242005/job/164891153295).
The compiled delivery review exposed exact `2 × Parcel` in DOM and AX
(the stale `1 × Parcel` was absent); the actual keyboard-reviewed submission
committed once despite synthetic 503, then matched a read-only GET and sign-out.
The compiled quotation exposed `2 × Synthetic wrapping · LSL 12.50 each`,
`Quoted total LSL 28.75` and `Tax LSL 3.75 (15.00%)`, committed one
reviewed quote (503), matched the original QTN-2026-000002 in a read-only
receipt (200), and compared restored records. Standalone analysis, 21 API
tests, 41 native and 41 Chrome widget tests passed. The complete encrypted
native restore passed both optional Security profiles, seven tables, two
deliveries and two quotations per profile, tenant/role/licence denial,
same-request races, atomic rollback, worker outage, exact receipt/replay
and audit reconciliation; original synthetic source remained unchanged.

C5 **8→9**, Business Documents **130→131/160**: the native backend now
offers substantial independent reviewed delivery and priced quotation
workflows, including totals validation, versioning, immutable archive,
PDF/report reads, durable first-save recovery and existing document
management endpoints. This closes the scoped-endpoints limitation under
the unchanged C5 rubric, not all business functionality. C6 and C8 stay
8 pending broader independent invoices, receipts, payroll and
receivables, operator acceptance and approved historical issuer mappings.
Other 223 cells unchanged. Aggregate **1839→1840/2240**; 386 points to
the individual 159 targets. Original 152 milestone and 159 gate unchanged.

All 14 unpublished current/prior installation and rollback checks
passed: 341 wheels per revision, 56 actual compiled assets and local HTTP
selection probes across the prior/current rollback sequences; 20 existing
optional Security operator profiles. Prior rollback installed tests:
244/347 passed, 103 explicit service-dependent skips (71 Accounting,
32 iMail). Current installed tests: 366/471 passed, 105 explicit
service-dependent skips (71 Accounting, 34 iMail); the separate native
Accounting and iMail persistence gates passed. Host backend 1168 passed,
three warnings. Product-inapplicable matrix steps remain visible as
conditional skips. C11 stays 8 because independently reviewed release
artifact/operator acceptance and operational cutover remain unavailable;
the rollback is unpublished and synthetic, not a release or deployment.

Reproduce the full prior/current artifact selection with the existing
`verify_offline_closure.py` and the pinned d5c7b5f rollback checkout, and
the delivery/quotation browser and documents composite fixtures. No
release artifacts are published, no production credentials or provider
actions are used.


### Native iMail installed cookie and restricted restore acceptance (pending)

The current fourteen-product unpublished rollback gate proves the native
iMail wheel and compiled runtime install, but no iMail native operator
workflow ran in its sealed current kit. Do not count the 34 service-dependent
installed skips as native PostgreSQL evidence. Extend the current candidate
only, preserving the exact previously verified d5c7b5f artifact scope, all
existing installed/native/full regression steps and the 224-point matrix.

Build a wheel-only iMail capsule from exact reviewed fixture blobs, allowing
only the declared iMail and document-engine distributions, no shared login
authority or sibling application. Keep the PostgreSQL extra explicitly
test-only, separate from the base runtime graph. Run the existing hosted
session, signature, rich body, exact 64 KiB attachment and same-UID archive
exercise over actual certificate-verified ephemeral HTTPS, so real Secure,
HttpOnly and SameSite cookie traffic is checked, not merely a TestClient
scheme. Four private synthetic mailboxes, 257 archive messages each, and all
64 unique attachments are compared. Actual private Redis, simulated IMAP,
401/403 scope and origin denials, provider and Redis outage, readback and
sign-out remain mandatory. No actual outbound mail, network provider,
live credential, or shared login module is used.

In the same installed-only native runner, measure two signature writers
against two simultaneous independent mailbox readers, 24 barrier rounds
per forward/reverse order: 48 exact mutation/readback pairs and 384 checked
private signature/body/attachment/page reads per order. Use the unchanged
2000 ms all-samples and 512 MiB Python peak RSS fixture bounds, report
median/p95/max, exact counts and any unexpected error; compare all four
final signature values, including unchanged reader mailboxes. These
measurements are synthetic local workload evidence, not production
capacity or provider acceptance. Preserve the prior serial/parallel reads
and provider outage/recovery assertions, and separately run the existing
complete native restricted SQL recovery (four mailboxes, 96 queued jobs,
complete modeled tables, both reconciliation orders, quarantined partial
copy, exact replay, rollback and attachment bytes; zero dispatch).
The PostgreSQL restore uses its own disposable cluster and role grants,
not a supplied or service URL. No historical ownership or real transport
acceptance is claimed.

The preparation environment lacks Redis, PostgreSQL and the native
iMail dependencies and cannot perform the full product exercise.
Real synthetic TLS fixture tests verify trusted ephemeral HTTPS, rejection
of an untrusted certificate, Secure/HttpOnly/SameSite cookies, independent
client sessions, sign-out and the sealed numeric-loopback guard with
non-loopback lookup refusal. The full installed product workload is
mandatory in hosted standalone iMail CI; verify both exact-SHA full
regression gates and timing/restore evidence before reviewing C9/C13.
C11 still requires independent release/operator acceptance; no point is
awarded from this preparation.

Reproduce on a disposable CI runner with the existing compiled web
and exact prior checkout commands: install the current native iMail
PostgreSQL test extra, ensure a local redis-server executable is available,
run `python -m unittest scripts.independence.test_fixture_runtime` and
`python scripts/independence/verify_offline_closure.py imail --rollback-source <exact disposable d5c7b5f checkout>`.
The fixture uses a new certificate, Redis instance and database cluster;
never substitute provisioned hosts, real mailboxes or queue records.

Extend the installed-only exercise to the two other native products whose
previous wheel closure had no operator profiles. Office uses the existing
full encrypted document/revision recovery exercise over real loopback HTTP,
in local and optional Security modes, preserving owner, encrypted content,
lost-response replay, races, migrations and restricted restored tables.
Accounting uses the existing reviewed manual journal, decision, statement
and restricted runtime recovery exercise over real loopback HTTP in both
Security modes. The original compiled-browser and native tests remain.
All three now require their actual installed operator workload, not just
application/asset/version probes. Office and Accounting explicitly add
the shared authority and its optional Security dependencies as test-only
wheels; the base runtime dependency closure must exclude that authority,
and the prior rollback package remains unchanged. The capsule verifies
exact staged first-party wheel sets, actual installed versions, physical
isolation of fixture sources, and audited loopback-only networking.
These tests remain synthetic, disposable, and do not submit real money,
messages, provider actions or production records. Current hosted
wheel-only acceptance and the existing full regressions must pass before
reviewing any additional C9/C13 or related points; none awarded here.

### Developer reviewed disabled webhook metadata and exact receipt

The independent elevated local operator can check approved active client
events, review exact disabled metadata, stage it once and recover the exact
original-actor receipt without a second submission or provider availability.
See [product operator instructions](../../products/developer/README.md#review-disabled-webhook-metadata-and-recover-the-exact-receipt).
The isolated commands are `python -m unittest scripts.independence.test_developer_webhook_contract`,
`python -m scripts.independence.developer_webhook_restore` (both Security profiles),
and `python -m scripts.independence.developer_webhook_restore --browser` after the
standalone release web build. The native fixture uses the exact local approval
and decision audit pair, opaque synthetic reference, tenant-scoped append-only
restored role, denial, partial archive, race, rollback, committed synthetic
503, replay and exact source/table reconciliation. The compiled browser verifies
the real accessible review and generated UUIDv4, exact POST, read-only receipt,
fresh sign-in and sign-out. No dispatcher or live integration is introduced.
These are required tests, not evidence of a production operator/provider review.

The reviewed Developer visible headings, disabled-delivery notice and
uncertain-reply warning now expose their own exact accessibility labels
as well as visible text. Native tests assert each of those exact labels
with explicitly disposed semantics handles. This is the same contract as
the existing compiled review and committed-503 receipt checks; no
assertion or selector is relaxed. Hosted proof remains mandatory.

The unpublished Developer wheel-only operator capsule also runs the full
non-browser disabled webhook fixture in both optional Security profiles.
It seals this fixture from the exact revision, independently restores its
disposable database and uses only the installed Developer and declared
shared authority packages over numeric loopback HTTP. The existing
applicant and client-stage capsule workflows and runtime-only probe remain
mandatory. No other product copies this fixture. This is additional
offline installation acceptance, not external operator or provider proof.


### Exact Customer acceptance gate recovery — 2 January

The older pending check named above is superseded by a newer exact draft
revision, not waived. Revisions `90017f07a623f32b20d124f2ed32fe0d821d844b`
and `ddcad7def0ef6809f119ceecf0d16e6be91555be` each finished 15/16
workflows and 19/20 architecture jobs; the only failing job was Customer
Operations (164926552669 and 164934316773 respectively). Both Business
Documents jobs, full frontend regression and persistence passed. On the
first revision actual compiled applicant exact company, plan, terms and
review heading, one committed synthetic 503 and read-only receipt passed;
the reviewer failed on three exact accessible values before the decision
POST. The next revision made reviewer company, plan, submitted date and
trial duration independently exposed exact real semantics, preserving
the visible text and selectable applicant. Exact native/Chrome tests,
analysis, web build and both Security native onboarding/profile modes
passed. The compiled applicant reached the exact review and POST 503;
then a transient locator detachment between wait-for-visible and
bounding-box lookup failed before receipt GET. The real diagnostic
showed the exact unconfirmed warning in both visible rendered DOM and
actual AX. This is not complete browser acceptance.

Revision `3fc9a144560e9a0d5815a4d06b36c2189ea20681`
[Product architecture 53262161596](https://github.com/ithute-stak/ithute/actions/runs/53262161596)
re-resolves the exact anchor on rendered frames, requires two consecutive
positive identical boxes, and refuses disappearance or movement after a
bounded six observations. Reference lookup uses the same stability
contract. No timeout extension, changed selector, synthetic DOM mutation,
skipped test or weakened visible exact label, payload, receipt, restore,
isolation or sign-out assertion. Four existing reference tests and three
new test-mechanics regressions passed locally; those unit tests do not
substitute for actual compiled Chromium. The new exact full 16/20 gate is
required before integrated publication and score review. Both prior
Customer jobs did not reach later compiled profile and installed closure
steps; Starlette/TestClient and Pydantic warnings and Node.js 20 action
deprecation remain visible in hosted logs. No score changed for these
repairs, no production actions.

The installed-only operator package now also seals and executes Customer's
complete reviewed conversation and applicant/profile workflows in both
optional Security modes, retaining the existing request and claim cases.
The native fixture defaults remain the existing TestClient; the capsule
explicitly injects actual loopback HTTP using the existing isolated fresh
connection factory, without changing assertions or compiled browser
execution. Its exact per-product manifest excludes these two fixtures
from every other product and excludes the browser-only modules from the
Customer capsule. The new installed HTTP acceptance requires the entire established
restricted restored stores, concurrent submit/profile review, stale and
legacy behavior, synthetic provider outage, independent reviewer,
licence/actor/product/tenant denial, exact receipt, rollback, replay and
original-source reconciliation; evidence from the new installed tests is
pending, not claimed. Trial request remains local and never activates
an entitlement. Independent historical source mappings, operator/provider
and manual accessibility review remain outside the current scope.

The integrated rebase passed 218 connection-free independence unit/fixture
checks across the same 48 modules (211 then the seven Accounting
delta tests in the initially misparsed discovery pattern), 17 architecture
checks, the 224-entry register and the actual strict checker refusal of
all 14 below 159. The first direct-file register invocation had an import
error; the documented module invocation passed. The 15 focused offline
closure tests include exact seal/dispatch checks for the new Customer
fixtures. Local PostgreSQL, Redis service dependencies, actual Flutter
and Chromium are unavailable, so the installed product and full hosted
regressions remain mandatory. No criterion point assigned from these
local tests.


#### Exact-head correction and publication gate (2 January, 09:08 Maseru)

The separate shared review anchor repair 3fc9a144560e9a0d5815a4d06b36c2189ea20681
advanced exact Chromium Customer applicant and profile acceptance through
the exact pending/approval and before/after review labels, committed 503,
read-only receipt, fresh session and sign-out. Its Customer job
164944189047 in architecture run 53262161596 then failed the unchanged
offline-font gate (fonts.gstatic.com requested). Both original Business
Documents jobs are green: frontend-regression 164943431690 (including
delivery and quotation receipt browser checks) and standalone
164944188985 (analysis, build, native and Chrome operator tests).
Exactly 15 other workflows and 18 architecture jobs green, one failed
and persistence 164944188936 still running at the 09:08 observation;
all terminal outcomes must be retained.

The separate focused repair 856f95de32b26bc10bb4ccc3264ccd4cf7bdc4e2 uses
explicit from/to wording for the old/new values; each of the four exact
bundled Roboto faces lacks the former U+2192 and contains the new fixture
label glyphs. Exact text and accessible label, payload, one-write and
receipt checks and the external font gate are preserved. Actual compiled
proof and full exact 16-workflow / 20-job baseline are required before
this combined acceptance batch can be published. Both branch and draft
PR read back the repair SHA; 35 workflow files unchanged, no release or
production action. The combined 30 paths have no overlaps with the
repair; all 22 existing and eight absent paths match that exact tree.
No new criterion point is supported yet.


### Exact 856f95d baseline acceptance and criterion review (2 January 2027)

The draft `856f95de32b26bc10bb4ccc3264ccd4cf7bdc4e2` passed all 16 workflows
and all 20 jobs of [Product architecture 53264248736](https://github.com/ithute-stak/ithute/actions/runs/53264248736).
The hosted checkout `5dc3bbce69927e9d8ed1ce37885016ffc60c2dcf` is a
synthetic PR merge whose tree `72a72fee0ba75dd5eeb97a6333571da312dad038`
equals the draft head tree; both parents were verified. The preceding
3fc9a14 terminal result was 15/16 workflows and 19/20 jobs, Customer
164944189047 failed the external font guard, persistence 164944188936
passed. No prior failure is erased.

[Customer standalone 164950672780](https://github.com/ithute-stak/ithute/actions/runs/53264248736/job/164950672780)
passed native API (28) and Flutter native/Chrome profile and application
regressions, restricted PostgreSQL optional Security off/on request and
conversation lifecycle (52-message paging, reply/resolve/reopen, exact
fresh receipts, stale review, replay, concurrent writers and rollback),
applicant review and independent trial decision, profile previous/new
values, exact current read-only receipt, fresh-session sign-out and
whole-store/original source reconciliation. Real compiled Chromium used
only the four bundled Roboto faces, no blocked external font hosts; it
displayed exact City: from Maseru to Hlotse, committed the exact POST
despite the synthetic 503, and reopened the exact read-only receipt.
It retained original profile fields, rejected mismatched scope,
stale/unconfirmed changes, and never activated a trial or sent a real
message. 28 current installed backend cases, zero skips, and 14 prior
installed cases, zero skips; existing installed support request/claim
profiles ran real loopback. The new installed conversation/onboarding
coverage in the combined batch is still pending hosted execution.

Both original Business Documents gates passed at exact head:
[frontend-regression 164949979209](https://github.com/ithute-stak/ithute/actions/runs/53264248736/job/164949979209)
(delivery and quotation exact review/receipt) and [standalone
164950672807](https://github.com/ithute-stak/ithute/actions/runs/53264248736/job/164950672807)
(native and Chrome tests, analysis, build and encrypted restore).
All 14 current and prior unpublished offline installation/rollback checks
passed. Current installed backend: 371/476 cases passed, 105 explicit service-dependent
skips (71 Accounting, 34 iMail). Prior: 244/347 passed, 103 explicit
skips (71 Accounting, 32 iMail); separate native restoration jobs passed.
The host backend passed 1168 cases with three warnings. Matrix-inapplicable
steps stayed skipped, not counted as tests or evidence.

Rubric review of the completed exact Customer acceptance package:
C6 Frontend **8→9**: the product's standalone compiled application covers
the applicant, independent staff decision, licensed profile editor,
requester/assigned staff conversation and claim with deliberate
review, correction, recovered errors and stored readback, not simply
the previous focused editor. C8 Business functionality **8→9**: the broad
local customer lifecycle joins application/approval and safe local
trial request, profile ownership and full reviewed support conversation
with persisted audit/receipts, scope and transaction tests. These are
product-owned local workflows; not live commercial, provider or human
acceptance. C10 remains 6 (actual entitlement activation, plan changes
and full simulated onboarding/billing lifecycle acceptance still open);
C9, C14 and C15 remain unchanged pending broader integration,
independent accessibility and complete installed operator coverage.
Only these two reviewed cells change: Customer **131→133/160**,
aggregate **1840→1842/2240**; 384 points to individual thresholds.
The original 152 milestone, 159 gate and all other 222 criteria
remain as before. No points are awarded for the new combined code
before its own exact hosted regression and evidence review.
No production actions, release, migration or deployment.

### Exact 34d4527 integrated operator acceptance and next closure package (2 January 2027)

The exact draft `34d452723d9d29852c553b537e9d70d9301242e6` passed all
16 workflows and all 20 jobs of [Product architecture 53270090350](https://github.com/ithute-stak/ithute/actions/runs/53270090350).
The hosted synthetic PR merge `482a68ed9457485036f08cdecdcd6582923bea34`
has tree `56f9470974f015345c289c2157be76b69b5ea9a8`, identical to the
draft, with parents `d78b7c766800af99b099c27d7991cecadd243acb`
and the exact draft. Corrected the earlier 91b2da0 boundary dependency
failure by declaring FastAPI, Pydantic, Uvicorn and cryptography in the
architecture test environment; no test removed. That earlier revision
ended 15/16 workflows; the boundary failed and downstream
shared/standalone/persistence were skipped. The current actual
[boundary 164968439465](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968439465)
passed 218 independence, 17 architecture tests and 224-cell register
validation. Hosted backend 1168 passed, three warnings. Current installed
backend regressions: 374/479 passed, 105 explicit service-dependent
skips (71 Accounting, 34 iMail); prior 244/347 passed, 103 explicit
skips (71 Accounting, 32 iMail). All 14 separate installed/rollback
checks passed; native service-only scenarios ran in the corresponding
actual service jobs, not counted as installed unit passes. Matrix
inapplicable steps remain skipped. The original Business Documents
[frontend 164968439558](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968439558)
and [standalone 164968933704](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933704)
are green including review, exact order lines, committed unavailable
reply, read-only receipt, native/Chrome tests, analysis and build.
Persistence 164968933452 passed the separate disposable rehearsals
including all fourteen inactive rosters, restoration, logout and
optional Identity/Security profiles. No production mappings accepted.

**Reviewed criterion changes (only four cells, exact hosted evidence):**

- **iMail C13 7→8 (135→136).** [164968933650](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933650)
  adds a separate source-free installed native HTTPS/Secure-cookie
  and private Redis workload to the prior source mixed queue evidence.
  Four synthetic accounts, 257 mailbox messages each, 16 64-KiB files
  each, two writers/two readers, 24 rounds per order. Both forward and
  reverse ran 48 verified signature writes and 384 verified private
  reads each; write p50/p95/max 133.84/202.34/213.95 ms and
  131.91/210.17/219.32 ms, read 50.84/120.09/166.95 and
  50.88/128.27/204.70 ms. Zero unexpected errors or over 2-second
  results, maximum Python RSS 110.26 MiB (512 MiB bound). Separate
  installed restricted PostgreSQL queue runs each reconciled 48/96
  approved rows, preserved 48 unapproved, 48 replays, 24 committed
  and 24 replayed batches, 384 concurrent reads; forward/reverse
  batch readback p50/p95/max 88.49/102.41/106.33 and
  90.20/101.37/103.73 ms for replays, read 4.79/22.54/46.41 and
  4.77/22.85/88.90 ms, peak RSS 210.27 MiB, no dispatch or
  unexpected errors. This materially broadens the earlier bounded
  database-only performance scope to independent actual installed
  authenticated content, attachment and signature workloads, with
  repeated order and reconciliation, not live mailbox capacity.
- **Developer C5 8→9 and C15 8→9 (130→132).**
  [164968933754](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933754)
  exercises a substantial standalone API: applicant reviewed access
  and independent historical approval, disabled client staging and
  disabled webhook metadata on the selected owner/client/event,
  exact review and retained reference, unavailable reply, read-only
  recovered receipt, append-only PostgreSQL state, concurrent/replay
  scope checks and sign-out. Actual compiled Chromium validates the
  same owner/product/organisation/endpoint/event/receipt values with
  no delivery or credential issuance. Both source and sealed installed
  HTTP workflows passed optional Security off/on, all 20 current
  installed tests (prior 11) with zero skips, and all applicable
  native/Chrome, boundary, host and persistence regressions.
  This closes the broad selected local API and testing packages;
  C6/C8 remain 8 for limited operator flows and disabled execution,
  C9 remains 8; no provider acceptance or real credential actions.
- **Customer Operations C15 8→9 (133→134).**
  [164968933639](https://github.com/ithute-stak/ithute/actions/runs/53270090350/job/164968933639)
  now demonstrates the entire previously reviewed requester/staff
  claim and conversation (52-message paging, reply, resolve, reopen),
  application/independent trial request and profile workflow in
  actual sealed installed HTTP plus source native/Chrome/compiled
  tests. Both optional Security modes pass restricted PostgreSQL
  restoration and whole-store/source comparisons, separate actor
  and tenant/role/licence, one-winner/stale review, exact receipt,
  replay, injected audit rollback and fresh readback. The synthetic
  constraint failure in the log is intentional and reconciled, not
  a swallowed failing test. 28 current and 14 prior installed tests,
  zero skips. The explicit Pydantic alias and Starlette TestClient
  deprecation warnings remain visible. No trial activation or real
  communication. C9/C10/C14 unchanged: wider integration, full
  commercial lifecycle and human/device acceptance not established.

Accounting 164968933701 and Office 164968933718 add actual source-free
native installed restore proofs in both optional Security modes:
Accounting two independent posted manual-journal decisions, four
lines, eight audit rows, exact statements and immutable source;
Office six private documents/30 revisions, two owners, two lost
replies and two version conflicts per mode, V1→V2 replay and
rollback/reapply with ciphertext, indexes, ACL and original state
preserved. These strengthen evidence for existing scores, not
automatic new points. Independent approved historical mappings,
operator/device/provider acceptance and broader frontend scope remain
open. Only four reviewed cells move; aggregate **1842→1846/2240**,
380 points to the individual 159 targets. No product reaches 152.
All criteria and both required thresholds stay intact.

**Next candidate in this same change (unscored pending exact CI):**
extend the existing source-free product-only installed operator
capsules for Billing (private catalog proposal/independent review,
exact non-applying receipt), Hosting (suspend/resume with quota
and exact historical receipt), and Operations (complete six-table
restricted recovery, local authority, threshold/incident receipts).
Keep the prior trial, disconnected reservation/cancellation, inventory
and thresholds, native and compiled source cases. Run both modes over
actual loopback HTTP, preserve scope/denials, lost replies, concurrency,
rollback, exact full-table and unchanged-source checks; no real
payment, placement or remote action. Current-only Hosting optional
Security fixture extra does not change the base or pinned prior graph.
The fixture-seal test verifies direct import-time dependencies for
all 14 products including a deliberately removed Operations support
module. Existing workflow triggers and all gates unchanged. The
34d4527 offline step took Billing 46.35s, Hosting 51.74s and
Operations 60.14s before additions; retain existing time limits,
420-second capsule and 15-minute job step. Local composition tests
are not actual PostgreSQL installed proof. Review C9/C15 against
the actual new exact hosted gate, not the presence of new calls.
No merge, deployment, production credential/data, migration or release.

### Exact 4f8da54 closure review — 2 January 2027

[Draft head 4f8da540e5530d1991687537c42d75f06f02a171](https://github.com/ithute-stak/ithute/commit/4f8da540e5530d1991687537c42d75f06f02a171)
passed all 16 workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53275346851).
The hosted synthetic merge 6b6fd6ed401a6a53a1738cffe188532d1cc62cb6
has the same tree c98d34a696ec193cb0c65229a0a2a1ef7f4edfc2,
and the exact draft and d78b7c7 base parents. All fourteen
standalone jobs passed. The formerly failing Business Documents
standalone and compiled browser checks are still green. Frontend
164985403631 and persistence 164986115258 completed successfully,
including Identity lifecycle/selective revocation and separate Security
decision recovery. The current installed suites passed 374/479 cases
(105 explicit service-dependent skips: iMail 34, Accounting 71);
the pinned prior suites passed 244/347 (103 skips: iMail 32,
Accounting 71). The other twelve products had zero installed skips.
Native service jobs remain separately required; these skips do not
earn acceptance credit.

**Reviewed changes (three criterion 15 cells, not a build-based award):**

- **Billing C15 8→9 (131→132).** [164986115701](https://github.com/ithute-stak/ithute/actions/runs/53275346851/job/164986115701)
  adds actual source-free installed POST and read-only receipt behavior
  for the previously source-tested private plan proposal and independent
  review, with exact whole-table reconciliation, prespecified scope,
  rejection/replay, outage, concurrency and rollback, in both standalone
  Security profiles, alongside the existing reviewed trial start/cancel.
  The compiled Chromium and native source tests retained the same
  selected business workflows. 20 current and five prior installed
  tests passed with zero skips. No invoice or payment action.
- **Hosting C15 8→9 (130→131).** [164986115447](https://github.com/ithute-stak/ithute/actions/runs/53275346851/job/164986115447)
  adds actual installed reviewed project suspension/resumption and
  restricted restored reservation/cancellation. In both Security
  profiles the local API checks separate actor/tenant/role/licence,
  exact historical receipts, rollback, competing reviews, quota and
  readback with simulated placement unavailable. The prior source
  native and compiled workflows also pass, including narrow Chromium
  cancellation. 20 current and eight prior installed tests, zero skips.
  No placement or workload changed.
- **Operations C15 8→9 (130→131).** [164986115445](https://github.com/ithute-stak/ithute/actions/runs/53275346851/job/164986115445)
  exercises the complete restricted six-table restored service,
  with separately restored local authority, incomplete service/auth
  archive rejection, one committed unavailable reply, one conflicting
  race, atomic rollback, four exact audit changes and two ancillary
  history receipts per optional Security mode. Five/nine actors restored
  respectively; 38 reconciled Security events in enabled mode,
  unchanged source and zero external actions. Prior source, native
  and compiled tests were retained. The source-free installed native
  API now checks the full selected workflow with the same assertions;
  19 current and 13 prior installed tests passed, zero skips.

This broadens the narrower standalone and shared integration cases
to independent installed service regressions plus prior actual compiled
client and optional profile coverage. No other cell moves: the new
evidence does not close broader backend, commercial, performance,
human accessibility or optional provider interoperability gaps.
Aggregate 1846→1849/2240; 377 points remain to individual targets.
No product reaches 152; the 159 threshold and all criteria remain.

**Next integrated candidate (pending its own exact full CI, unscored):**
Mail Operations' already-reviewed queue request and independent
decision/receipt are exercised over actual installed loopback HTTP
in both optional Security modes, including withheld provider,
late rollback, replay/concurrent conflict, exact whole-store state
and unchanged source. Business Documents adds the reviewed quotation
to the existing product-only capsule in both modes: explicit totals
outage before commit reserves no number and changes no rows/audit;
successful retry, one masked committed reply, exact read-only
receipt, encrypted archive, concurrent replay and conflicting
reference, and retained delivery and composite tests. Existing compiled
entry, review and receipt assertions are unchanged.

Hardware adds a restricted restored operator lifecycle: maintenance
start/clear with stale review refusal and audit rollback, separate
reviewers competing for one acknowledgement, retirement receipt
with unavailable replies and no directory dependency on readback.
The fixture verifies all updated rows and exact appended audit
references, rejects foreign, unlicensed and insufficiently privileged
sessions, and preserves readings, unrelated tenants and source.
The deliberate injected audit failure still returns HTTP 500;
the existing maintenance audit does not store immutable historical
old/new deadline values, so the fixture does not claim that receipt.
A later additive reviewed historical receipt contract is still needed.

The sealed helper uses real local HTTP sessions and explicit optional
synthetic MFA, with no external network. The existing workflow files,
prior rollback graph, limits and native/compiled assertions are
unchanged. Local pure and dependency-closure tests are not proof of
the new actual PostgreSQL/installed/compiled paths. Require the full
exact hosted gate, including all previously green checks, before
reviewing any additional point. No migration, merge, cutover,
production data or infrastructure, real payment or communication.

## Exact e5f3bc7 installed lifecycle gate and reviewed historical maintenance candidate

The draft [e5f3bc7369cf168bd5676e3a61ef9fed7d9a9748](https://github.com/ithute-stak/ithute/commit/e5f3bc7369cf168bd5676e3a61ef9fed7d9a9748)
passed all 16 pull-request workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53282580851).
The three installed lifecycle failures at b94cdff (Business Documents 165004692714, Hardware 165004692743 and Mail Operations 165004692747) are resolved on the exact tested revision.
The prior Business Documents native and compiled browser regressions both passed. Reviewed log evidence:

- Business Documents [165009186101](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186101): installed native HTTP quotation creation, precommit totals failure and rollback, committed unavailable reply followed by exact read-only receipt, concurrent replay and conflict, encrypted archive and unchanged source; both standalone Security profiles, 21 current and 12 prior installed cases passed with zero skips in this job. Source composite and [compiled delivery and quotation browser 165008459566](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165008459566) passed. C15 Automated testing 8→9, total 131→132.
- Hardware [165009186115](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186115): installed native restricted restored maintenance start/clear, stale conflict, deliberate audit failure and rollback, one-winner acknowledgement and retirement receipt, preserved source and readings; both Security profiles, 20 current and 10 prior installed cases passed with zero skips in this job. 47 native and 47 Chrome product widget tests, compiled maintenance and registration passed. C15 8→9, total 130→131.
- Mail Operations [165009186154](https://github.com/ithute-stak/ithute/actions/runs/53282580851/job/165009186154): installed native HTTP queue request and independent decision, provider withheld, rollback/replay/conflict, restricted source/target reconciliation in both Security profiles; retained compiled mailbox receipt and source composite; 20 current and 12 prior installed cases passed with zero skips in this job. C15 8→9, total 130→131.

These three cells satisfy native and service regressions plus installed product integration, not independent live acceptance. No other criterion changes. Aggregate 1849→1852/2240; 374 points remain to the separate 159/160 targets; all products remain below 152. The other test cases, security profiles, warnings and previously documented unavailable evidence remain in scope. The three job-level zero-skip statements are not suite-wide skip counts; in particular the earlier recorded Accounting/iMail installation and historical review exclusions are not cleared by these results.

This change also prepares an explicit optional Hardware reviewed-maintenance historical receipt v1 feature. The existing native V1/V2 schema and default reviewed POST response are retained. The separate product-owned receipt table has pinned schema, owner and grant validation, explicit staging (caller-owned transaction), no startup migration, atomic state, original old/new deadline and audit persistence, and a scoped read-only operator receipt. A pending uncertain Flutter submission is recovered only by read, matching tenant/device/reference/action/original and new deadline and audit; editing/sign-out discards the attempt, and old activity is not reconstructed. New isolated integration exercises both Security profiles, deliberate rollback, unprepared schema refusal, concurrent replay and stale reference, origin/foreign denial, later state change, backup and restricted restore, unchanged source, and genuine compiled browser receipt. No new score for this feature until exact revision CI and criterion review. Local syntax, discovery and package replay are supplementary, not PostgreSQL or browser proof. No deployment, production credentials/data, release, real communication or purchase.
