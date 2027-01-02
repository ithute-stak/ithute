# Product independence on draft PR #609

Only advance on verified checks at the current head. Keep all changes on the draft branch. No deployment, production migration, live delivery or payment operations.

| Phase | Evidence | Remaining work |
| --- | --- | --- |
| 47 Authentication | 91e8f23 and 94f3232. All 16 workflows passed at 94f3232, including 20 architecture jobs, 14 product login flows and 196 audience checks per mode. | SSO uses synthetic responses. No live provider enrollment. |
| 48 Security | 1046b6d verified at 94f3232 with MFA, revocation, approvals and audit regressions. | Optional security requires provisioning. Existing native login paths keep their own policies. |
| 49 Account lifecycle | acf19e1 added product-local invitations, reset and one-use ticket redemption. The shared Flutter form now checks the product capability. At 3675a3f, the 14-product PostgreSQL checks passed in both modes, including registration, reset, replay, revocation, authentication and 196 audience checks. All 16 workflows and 20 architecture jobs passed, including 1,168 host tests, 18 native, 117 Chrome and 10 shared Flutter tests. All 19 local backend tests passed. A disposable SQLite check confirmed one winner for two registration attempts, audit records, and MFA after recovery. | Shared Flutter supports 11 interfaces. iMail, Accounting and Office retain native UIs, with account redemption via the opt-in API. Operators still verify recipients and deliver codes privately. |
| 50 Organisations | Optional product-local registry. The direct ProductAccess path missed the organisation endpoint in f0364a5. A new test reproduced the 404 and passed after moving registration to the common installer. The 24 shared backend tests pass locally, including two tenants with the same subject and username. A separate PostgreSQL 16 test exercised the shared login registry in 14 isolated product databases. One concurrent reset succeeded out of two attempts. | At ab79372 all 20 architecture jobs passed. The PostgreSQL suite passed the 14 registry checks in each mode. |
| 51 Database ownership | Additive upgrade planning for account tickets and organisations. Synthetic account and audit rows were unchanged across rollback, apply and retry in 14 disposable PostgreSQL databases. | The separate business-store test passed across 62 tables in ten PostgreSQL databases, plus three local ownership tests. At ab79372 schema rollback and retry passed for all products with and without security. No production schema was changed. |
| 52 Independent APIs | All 28 local shared tests passed. The account endpoint was verified with synthetic accounts in 14 PostgreSQL databases. Ten scoped business API tests passed. | At 3c7c914 the PostgreSQL account checks passed in both modes, including all three native adapters and optional SSO. No live providers tested. |
| 53 Standalone clients | All 14 product entry points inspected. Eleven shared clients have an on-demand read-only overview. Native Accounting, iMail and Office retain their own interfaces. | At 3c7c914 all 16 workflows and all 20 architecture jobs passed, including 11 shared Flutter, 18 native and 117 Chrome tests. No claim of full host feature parity or live provider readiness. |
| 54 Configuration | ProductSettings isolates product-specific flags and lifetimes. Defaults, conflicting provider configuration, missing schema and invalid values tested. | At f533538 all 16 workflows and all 20 architecture jobs passed. The PostgreSQL checks covered configuration and licensing for all 14 products with security on and off. No implicit schema creation. |
| 55 Licensing | Local single-product and bundle grants, trial, cancellation, expiry and grace boundaries tested. 35 shared backend tests passed locally. Synthetic PostgreSQL tests with 14 separate databases confirmed local licence and configuration boundaries. | Opt-in trusted billing snapshots only. No live subscriptions, payment execution or external dependencies. |
| 56 Notifications | Product-local preferences, authenticated inbox, replay and read receipts. Concurrent PostgreSQL producers delivered one visible notice per event. | Explicit login schema upgrade required. In-app only. Native notification APIs unchanged. |
| 57 Files | Scoped file revisions with conditional writes, byte quotas and private downloads. Tested conflicts and cross-account isolation. | Test codec only. Supply an authenticated storage codec, provision storage and review retention before enabling. |
| 58 Reports | Account-level numeric inbox and document reports in JSON and CSV. 40 local shared backend tests passed. A separate PostgreSQL run exercised the shared API in 14 isolated databases with synthetic data, including cross-tenant denial and logout. | At 4b06a0a all 16 workflows and all 20 architecture jobs passed, including the 14-product private services checks and 196 audience checks in both modes, 1,168 backend, 18 native, 117 Chrome and 11 shared Flutter tests. No external report distribution. |
| 59 Integration contracts | Optional v1 routing, receipt binding, tenant filtering, timeouts, cancellation and safe failure handling. | Async adapters are simulated. Operators must separately approve real destinations. |
| 60 Workers | Duplicate enqueue originally returned the wrong result on PostgreSQL. INSERT RETURNING fixed this. In all 14 isolated databases concurrent inserts and claims had one winner and expired leases recovered. 49 local shared tests passed. | At-least-once processing. Receivers need deduplication. No real delivery. At 4e66fac all 16 workflows and 20 architecture jobs passed. Both security modes passed all 14 worker and integration checks, private services and 196 audience checks. Backend 1,168 passed with 56 warnings. Flutter passed 18 native, 117 Chrome and 11 shared tests. |
| 61 Packaging | Three offline source kit tests passed. Built local Billing and shared wheels from a fixture kit and ran five Billing tests against those wheels. | No publication. Repeat with clean committed source kits for all products. No local Flutter build. |
| 62 Monitoring | 52 shared tests passed including optional degradation, missing tables, owner mismatch and overdue jobs. | Requires a separate protected listener and explicit probes. |
| 63 Recovery | PostgreSQL 16.2 dump and restore assertions passed for each catalog key in a fresh local cluster. | Common schemas only. Native business records, external blobs and key recovery need dedicated tests. |
| 64 Performance | Thirty session resolutions per product and one post-restore login each. See [measurements and instructions](ISOLATED_OPERATIONS.md). | Contended cloud environment. No production SLA or end-to-end performance claim. |
| 65 Accessibility | Shared sign-in and recovery screens now expose status announcements, headings and keyboard navigation. Native entry points have targeted layout and semantics changes. Six Dart files passed local syntax parsing. | At ae72ccc the two new 320 and 1024 logical pixel tests failed at teardown because the test semantics handle was still active. The fix moves dispose into a finally block before end-of-test verification. All layout and accessibility assertions remain. Manual assistive technology and real device review remain outstanding. |
| 66 Onboarding | [Evaluation guide](ONBOARDING.md) includes 14 setup links, trial tasks, boundaries and handoff checks. | Commercial terms, provider access and release approval are outside this exercise. |
| 67 Isolation | Added standalone source archive checks and full native table comparisons. An isolated Accounting run exposed missing JSON contracts. Added the product contracts directory and tested the extracted Accounting kit. Three packaging tests and 14 partial-checkout archive checks passed locally. Product unit suites after fixing the fixture had 164 passes and 94 skips (67 Accounting, 27 iMail). Thirteen disposable table comparisons passed across separate runs. | Local Accounting migration blocked by missing btree_gist. The local kit fixture used backend sources, the Flutter entry point and package metadata, not the full Flutter tree. The snapshot logic passed with a synthetic two-table fixture. All 14 full source kit checks passed in the ae72ccc boundaries job. The Accounting migration step including pg_restore and the before/after table comparison passed at ae72ccc. |
| 68 Suite | Added a simulated provider outage to every product, with OAuth state replay rejection and existing local session checks before successful SSO. | The full local product_login.py --security run passed both modes, including 196 audience pairs each, all 14 provider outage checks per mode, MFA and revocation. Verify the CI head. Existing native interfaces are preserved. No live Identity connection. |
| 69 Quality review | Reproduced duplicate if-none-match acceptance, noncanonical version acceptance, unhandled storage failure, and invalid route configuration. Fixed all four. Nine focused tests and all 56 shared backend tests passed locally. The ten synthetic provider scope tests passed. Rechecked Dart syntax and fixed the ae72ccc semantics handle failure. | At 999388e all 16 workflows and all 20 architecture jobs passed, including both accessibility cases, 13 shared Flutter tests, 56 shared backend tests, 18 native and 117 Chrome tests, 1,168 host backend tests with 56 warnings, the 14 source kits, the Accounting restore and both 196-pair matrices. |
| 70 Readiness and gap remediation (open) | [Product matrix](READINESS.md) covers all 224 scores. No product reached 152/160. Improved Office recovery to reopen six encrypted revisions and reject a different owner and wrong key. All 13 locally supported native table comparisons passed in one cluster. Added active session review and a confirmation step for remote sign-out in the shared client, plus warning fixes for a Redis test fixture and Alembic configuration. | Verified at 02825e1. All 16 workflows and 20 architecture jobs passed, including both 196-pair matrices, 14 security flows, 14 shared Flutter, 18 native, 117 Chrome and 1,168 host backend tests with 3 warnings. The isolated expiry check passed for 51 synthetic Redis entries with the original 300-second lifetime. Remaining gaps and product-specific tasks are listed in the review. |

## Running products independently

The shared backend exposes `ithute_shared.settings.ProductSettings.load(product, values)`. Supply a mapping, not an implicit global configuration. Only keys with the prefix `ITHUTE_<UPPERCASE_PRODUCT>_PRODUCT_` are consumed. Unknown keys in that namespace fail startup. The four switches SECURITY, SSO, ORGANISATIONS and ACCOUNT_TICKETS accept lowercase true or false and default to false. SESSION_SECONDS defaults to 1800, TICKET_SECONDS to 900. Both accept 60 through 3600. The class never reads credentials, creates a schema or changes existing product defaults.

Construct `settings.login(engine, ...)` with the product's own provisioned engine and explicitly supplied services. Enabled switches require matching providers. Pass the login to the existing product factory, then use `settings.install_accounts(app, login)` before serving requests. Keep native Accounting, iMail and Office storage settings under their own adapters. Existing applications can keep using ProductLogin directly.

For licensing, a trusted adapter projects verified subscription records into `ithute_shared.licensing.ProductLicenses`. The catalog maps a plan code to product keys and allowed feature lists. Use product-specific snapshots even for a suite bundle. Only local features for the authenticated tenant are returned by GET `/api/v1/{product}/tenants/{tenant_id}/license`. A grant cannot confer a missing permission. An explicit `required` mapping limits ProductAccess.require operations by feature. Native services using other checks must enforce their own protected operations. Do not use an entitlement readout as proof of payment.

Active and trial periods are half-open. Past-due access requires explicit, unexpired grace. Rebuild the trusted snapshot on renewal, plan change or cancellation. External refresh and invoicing stay under the product's existing billing integration. No payment provider is contacted.

## Independent APIs and client views

With ProductLogin installed, GET `/api/v1/{product}/tenants/{tenant_id}/account` reports the verified local subject, sign-in method, second-factor enrolment and enabled account options. This is the caller's account only. Legacy sessions keep their existing endpoint. The new route does not accept a supplied subject, return password material or call an Identity provider.

Run `scripts/regression/product_api_scope.py` with the shared backend, product dependencies and document engine installed. The test uses synthetic verifier and provider callbacks. It checks that missing, expired, wrong-product, ungranted and wrong-tenant credentials cannot trigger a provider read, and that a simulated outage does not take down the session route. The 14-product login regression covers the other native integrations and Identity.

The shared Flutter clients request product data only after session verification and a user action. The tenant comes from the verified response. Views allow only selected fields, show at most 20 records and clear stale content on refresh or expiry. A service must be configured and the session must have the corresponding permission. A missing adapter is reported as unavailable.

| Product | View | Service resource |
| --- | --- | --- |
| billing | Invoices | invoices |
| business_documents | Documents | documents |
| customer_operations | Company profile | profile |
| developer | Access requests | requests |
| domains | Domain claims | claims |
| hardware | Equipment | equipment |
| hosting | Hosting usage | usage |
| mail_operations | Mailboxes | mailboxes |
| operations | Servers | servers |
| security | Security overview | summary |
| identity | Sign-in details | account |

## Phase 51 database controls

The operator-only `ithute_shared.login.upgrades.plan` inspects a single product login connection. Pass the expected product and an explicit subset of `("account_tickets", "organisations")`. The matching `apply` function requires PostgreSQL, takes a transaction lock on the local deployment record, and creates missing requested tables in the caller's transaction. A different owner, an incomplete login baseline or mismatched extension columns, primary key or ticket uniqueness blocks the operation. Neither function runs at startup. Existing tables are never dropped, rewritten or adopted from another product.

Rehearse against an isolated copy with synthetic accounts. Check the planned additions, run the upgrade inside a transaction, roll back and compare the plan and data. Repeat with commit, then verify a second run proposes no changes. To roll back after commit, restore the compatible application build while keeping the additional tables and registrations. Do not disable tenant checks on a running system. If data restoration is necessary, validate a backup in a separate database and reconcile intervening writes before any authorised switchover.

### Business databases

For the nine product-schema stores and the Office version database, use the optional `ithute_shared.business_store.BusinessStore` helper from a separate maintenance process. Supply the product key, expected physical database name from trusted configuration, original SQLAlchemy metadata and ordered (revision, table) additions in separate metadata. Never edit an adopted baseline. First run `store.plan(connection)` in read-only mode. Review ownership, grants, indexes, defaults, triggers, backups and the pinned SQLAlchemy version independently. The helper checks table names, column types, primary keys, uniqueness, foreign key targets and revision history. It does not audit every PostgreSQL object or permission.

Use `store.apply(connection)` only inside an operator-controlled PostgreSQL transaction. A baseline receipt records the existing schema. Only additional tables are supported. Check results before committing. Roll back the transaction on failure. After commit keep additive tables and receipts intact and use a compatible prior application build. Rehearse restoration on a separate database before any cutover. No product automatically adopts a baseline at startup.

The opt-in test `scripts/regression/business_stores.py` requires a fresh disposable loopback PostgreSQL cluster with createdb, PGUSER, PGPORT and PGPASSWORD, the shared package, document engine and product dependencies. Set ITHUTE_DISPOSABLE_POSTGRES=1 only for the isolated cluster. The script creates ten random test databases, rehearses rollback and retry, verifies a synthetic row and rejects a different database or changed revision. Dispose of the entire test cluster after the run.

Accounting and iMail have separate native migration tools. Accounting owns its checksummed SQL revisions, iMail its migration chain, Office its version store. Billing, Business Documents, Customer Operations, Developer, Domains, Hardware, Hosting, Mail Operations and Operations have individual schema initialisers. Initialisation alone is not an upgrade strategy. Identity and Security expose policy and security adapters. Their standalone account and control records live in the product login database. No independent business-table baseline was found for those packages. Host policy adapters still require independent configuration.

## Phase 50 tenant isolation

The organisation directory is optional and local to one product database. In an isolated setup call `ithute_shared.login.organisations.initialize(engine, product)` once after login provisioning. Construct `directory = Organisations(engine, product)` and use the trusted `directory.create(tenant, display_name)` API for each authorised tenant before passing `organisations=directory` to ProductLogin. Configure every worker consistently. Existing account rows continue to define membership. There is no cross-product tenant lookup.

An authenticated member can GET `/api/v1/{product}/tenants/{tenant_id}/organisation` only for the exact tenant in the session. Unknown or paused organisations are denied. Operator-only `directory.set_active(tenant, False)` invalidates product login sessions and unredeemed account tickets for that tenant. Resuming the tenant does not restore those credentials. Existing SSO grants at an upstream provider, delegated native cookies, independent native access and previously issued external credentials remain governed by their respective issuers. This registry does not replace native role, mailbox or company checks.

## Phase 49 operator boundary

The optional module is `ithute_shared.login.lifecycle`. For a fresh isolated product database with login already configured, call `initialize(engine, product)` from this module once, construct `Lifecycle(login)`, and call its `install(app)` before starting the application. The only new HTTP route is POST `/api/v1/{product}/auth/account/redeem`. Existing deployments do not create tables or expose the route automatically.

An operator must verify the recipient and tenant before calling `invite(tenant, name)` or `recover(tenant, subject)`. Deliver the one-use secret through a verified private channel. Never include it in logs or query strings. No outbound delivery is configured. Clients submit JSON with tenant, purpose (register or recover), token and password. A 204 response requires fresh sign-in. Invitations grant no permissions. Recovery cannot enable password access for SSO-only accounts. Local recovery retains existing grants, MFA enrollment and identity links while invalidating sessions. The default lifetime is 900 seconds.

## Optional private services

For an isolated installation, explicitly plan and apply the login upgrade for `notice_preferences` and `notices` in a transaction. Install `ProductInbox(login)` on the same application. Trusted producers call `post(tenant, subject, event, title, body)` with a stable event identifier. Muted events remain suppressed on retry. The authenticated inbox is under `/api/v1/{product}/tenants/{tenant}/inbox`. Do not place credentials or recovery codes in messages.

Provision a fresh product database with `ithute_shared.documents.initialize` before installing ProductDocuments. Configure size and account limits, and bind the codec to the supplied revision context. A new private file requires a UUID, binary content and If-None-Match *. Subsequent revisions require If-Match with the current ETag. Keep the codec available for recovery. Never use the regression fixture's in-memory vault for durable data.

Register document_summary and inbox_summary separately with reports.install. Require the product's reports.read and the corresponding files.read or inbox.read permissions. The optional .csv suffix exports counts only. See scripts/regression/product_login.py for a disposable installation example. To disable, omit the installers and producers, preserving existing schemas and records.

## Phase 70 follow-up after 02825e1

The Accounting recovery drill now checks restored runtime grants, viewer isolation and transaction cleanup. A synthetic two-company PostgreSQL policy fixture passed locally. Full schema restore requires the standalone Accounting CI job. Billing's disposable PostgreSQL regression passed with nine capacity probes, tenant rejection and unchanged summary. Hardware and Operations expose incident histories from their own services. The shared tests exercise both response shapes, field selection and mismatched parent rejection. Local Dart parsing passed. Flutter execution and full CI must be verified against the resulting SHA. These checks leave the readiness review open.

## Verified at 621e1db

All 16 workflows and 20 architecture jobs passed. Accounting restored runtime grants and viewer scope, Billing passed three Flutter cases and the disposable entitlement checks, and the 17 shared Flutter tests covered scoped requests and both incident response formats. Host backend reported 1,168 passes and three warnings. Frontend regressions passed 18 native and 117 Chrome tests. Both 196-pair login matrices and the 14 security flows passed.

## Intervening organisation rehearsal

5038c07 added an isolated organisation rehearsal. Package discovery failed on a premature SQLAlchemy import. At 1e3b15f the separate discovery and PostgreSQL steps passed, including all 14 product databases. All 16 workflows and 20 architecture jobs passed on that SHA. Both 196-pair login matrices, 14 MFA flows, 1,168 backend tests (three warnings), 17 shared Flutter, 18 native and 117 Chrome tests passed. This is a synthetic rehearsal only. See [the seed test notes](PHASE_71_SEEDS.md).

## Phase 70 follow-up after 1e3b15f

Business Documents now has a standalone delivery detail editor. Its product API requires an active owner, write permission and current revision. Local disposable PostgreSQL tests verified the changed field, an unchanged resubmission, stale revision rejection, tenant and permission denials, PDF generation and rejection of a simulated non-delivery edit. All 13 locally supported restore comparisons passed. The extended Business Documents recovery test passed separately with seven tables and 15 rows. Identity and Security each passed a separate nine-table, 117-row restore with scoped audit access and MFA. Each restored service returned all 102 fixture events across two pages without duplication and denied a non-MFA auditor, an ordinary user and a request for another tenant. Flutter syntax parsed locally. Verify widget execution and the full workflow set on the resulting head.

Security now offers an on-demand, paginated audit history. Local Dart parsing covers the client and new scope tests. The disposable PostgreSQL helper passes its ephemeral password to initdb through a pipe. The iMail desktop worker checks notification message origins. The new Node test rejected six invalid senders after reproducing the missed checks with a mocked notification API. The same-origin and destination test also passed.

Accounting now lists the selected company's chart of accounts on demand. The GET endpoint resolves the existing company grant and opens the same authorized transaction as the native ledger. The OpenAPI update preserves existing operations. Local Accounting unit and contract checks passed 21 tests, with 67 PostgreSQL tests skipped locally because btree_gist is unavailable. The disposable PostgreSQL job must verify account rows, isolation, denial of POST and revoked access.

The scorecard validator rejected seven inconsistent reviews locally. The target check deliberately exits 1 while any product remains below 95%. Phase 70 is open.

## Verified at 84df185

All 16 workflows and 20 architecture jobs passed. The Accounting database run passed 88 tests, restored table and viewer checks and six Flutter cases. The Security and Business Documents clients passed three and four Flutter tests respectively. Scoped document edits and stale revision rejection passed against disposable PostgreSQL. iMail desktop passed 17 tests. Shared Flutter passed 19. Host backend passed 1,168 with three warnings. Native and Chrome regression totals were 18 and 117. Both 196-pair authentication matrices and all 14 MFA flows passed.

## Phase 70 recovery and session follow-up

The product login service now supports targeted issuer logout and explicit unlinking through trusted callers. An unrelated tenant, a mismatched issuer or subject and an Identity-only account are protected. No new public route or automatic provider subscription is installed. Run the shared backend tests and `python -I scripts/regression/product_login.py --security` in the isolated architecture job environment. Locally 58 shared tests passed, as did both 14-product sign-out and unlink runs, both 196-pair matrices, outage and replay checks, and all 14 MFA cases. TestClient produced a local dependency deprecation warning.

A combined local native restore run passed across the 13 products supported by this PostgreSQL installation. The iMail drill exercised a seven-row fixture across 15 tables, with synthetic credentials, two simulated delivery paths, copied authorization rejection and an interrupted queue item. Production IMAP, SMTP and provider key recovery remain untested. The scorecard arithmetic passes. All products remain below 152 points. Check CI on the resulting head before progressing.

## Verified at ca81e9b

All 16 workflows and 20 architecture jobs passed. The two authentication runs covered 14 sign-out and unlink checks and both 196-pair matrices. The security run also verified 14 MFA flows. Shared backend passed 58 tests, shared Flutter passed 19, native and Chrome passed 18 and 117. Host backend passed 1,168 with three warnings.

## Phase 70 review, failure handling and performance

The shared client offers independent role review to sessions with guard.review. It filters the requester and target, checks expiry, requires confirmation and does not retry uncertain decisions. The isolated PostgreSQL Hardware security exercise passed pending-list permissions, removal, rejection and a two-reviewer race. The new Flutter cases passed local syntax checks only. Confirm execution in CI.

The first simulated equipment provider timeout returned HTTP 500. Hardware now translates operating system connection and timeout failures to 503. The Hardware and Operations reruns passed validation, incident retention and restore checks on disposable PostgreSQL, with no remote agents. [Three timing runs](PERFORMANCE.md) cover 210 sign-ins and 2,940 account reads. These are shared service measurements, with product-specific performance still open.

## Verified at a428df6

All 16 workflows and 20 architecture jobs passed on the same commit. Shared backend passed 58, shared Flutter 23, native 18, Chrome 117 and host backend 1,168 with three warnings. Both login modes passed 196 audience checks and 14 issuer sign-out and unlink checks each. The security run passed 14 independent MFA flows. The role review cases ran in shared Flutter.

## Phase 70 provider and approval checks

Placement, package and queue simulations initially raised unhandled connection errors. The three targeted paths now return 503. Local unit suites passed 7 Hosting, 8 Domains and 11 Mail Operations tests. The [three disposable restore comparisons](ISOLATED_OPERATIONS.md) passed with 5 tables and 7 rows, 8 tables and 20 rows, and 9 tables and 12 rows respectively. These covered scoped receipts, rollback, concurrent replay, TXT ownership, separate reviewers and a simulated lost reply. They did not connect to providers or dispatch actions. Check exact-head CI before accepting this increment.

## Phase 71 Customer Operations profiles v1

The [explicit profile rehearsal](PHASE_71_SEEDS.md) passed locally on isolated PostgreSQL with two approved synthetic tenant and profile pairs out of three. Wrong product, missing inactive organisation or account, owner and field conflicts, rollback, concurrent replay, separate restore and matching audit counts were exercised. The existing directory importer was used as a dependency and remains unchanged. No account was activated. Run this module explicitly because the packaging job only discovers unit tests.

## Verified at 1ccc7a1

All 16 workflows and 20 architecture jobs passed. Host backend passed 1,168 with three warnings, native and Chrome passed 18 and 117, shared backend and Flutter passed 58 and 23. Both login modes passed 196 audience checks and 14 issuer sign-out and unlink checks each. The security run passed 14 MFA flows. The Hosting, Domains and Mail Operations unit jobs passed 7, 8 and 11 backend tests. The profile import test runs separately on disposable PostgreSQL.

## Phase 70 client reviews and Phase 71 thread rehearsal

The shared editor now accepts fixed nested paths and an optional display permission. Mail Operations adds a separate approval screen. Hosting checks database reservations and project placement. Domains compares registrar status, ownership and draft revision. These client changes passed local Dart syntax checks. Verify the widget tests in CI before adjusting the matrix.

The explicit [thread rehearsal](PHASE_71_SEEDS.md) passed locally. Inactive actor scope, internal-note privacy, number collisions, incomplete threads, transaction rollback, forced child failure, concurrent insert, readback and separate restore were exercised. Remaining ownership mappings require individual review. No activation, communication or production migration occurred.

## Verified at 977ed2f

All 16 workflows and 20 architecture jobs passed. The 14 products passed both 196-pair login runs, issuer sign-out and unlink checks, and the security run passed all 14 MFA workflows. Host backend passed 1,168 tests with three warnings, native 18 and Chrome 117. Shared Flutter passed 25 tests. The Mail Operations job passed 11 backend and six Flutter tests, Hosting seven and three, Domains eight and three. See READINESS.md for the three score changes.

## Phase 70 Accounting statements

Added an authorised company statement read, explicit dates, posted-only movement and closing totals, exact integer strings and reconciliation before display. The first local contract test detected the missing OpenAPI path. All original operations and schemas were verified unchanged when adding the new path. The local rerun passed 24 Accounting cases and skipped 68 database cases. A separate SELECT-only PostgreSQL fixture checked two companies, prior, pending and future records and exact amounts above the JavaScript safe integer range. The full Accounting schema requires btree_gist, absent locally. Restore script syntax and Dart parsing passed. The full database, viewer restore and Flutter runs remain pending CI.

## Phase 70 Office ownership after restore

A synthetic Office restore passed with nine rows in one native table. A separate recovery key opened the wrapped document key. Two owners deliberately shared three document identifiers. Listings, history and recovered content remained scoped, and an unrelated key was rejected. The rehearsal uses no live key store. Full CI on the new head remains pending.

## Phase 70 Accounting verification, iMail recovery and Developer review

Head 40746d50192d7369e70a9d13268400b54c445437 passed all 16 workflows and 20 architecture jobs. Both authentication modes passed 14 local and federated flows, 196 audience pairs and 14 issuer logout and unlink checks apiece. The security run passed 14 MFA and revocation flows. Accounting passed its 92-test database suite, table and restricted statement comparisons after restore, and 12 Flutter tests on each of native and Chrome. Host regressions passed 1,168 backend tests with three warnings, 18 native and 117 Chrome tests.

- iMail now rejects incomplete IMAP counts and delays fingerprint advancement until an event append succeeds or the exact append is confirmed. Local recovery checks exercised duplicate UIDs under separate owners, attachment bytes, unread state and simulated outages. Of 95 local tests, 67 passed and 28 required separate services. Verify both Dovecot tests, identity and persistence in CI. Lost acknowledgements can still repeat invalidations when another event intervenes.
- Developer now offers a separate elevated reviewer a tenant-scoped decision with explicit applicant and product binding. Nine local API tests passed. The PostgreSQL rehearsal checked permission denial, self-review, tenant mismatch, outage, conflicting and concurrent decisions, one audit outcome and restore of 11 rows across six tables. The local test runtime reported a Starlette TestClient deprecation warning. Dart parsing passed. Flutter execution and full CI remain pending for these changes.
- The combined native PostgreSQL rehearsal passed for all 13 locally supported products. Accounting requires the separate CI database extension. Three package checks and all 224 matrix entries passed validation. No product reached the target.
- Phase 71 mappings are unchanged. Do not seed approved access or credentials from review history.

## Phase 70 recovery dependency correction

At 4fb094a701f53dee67186102fe3203f725afa296 the backend job passed 1,168 host tests with three warnings and six standalone tests, including the offline Dovecot recovery. The boundary job rejected six direct archive library imports across two iMail tests. The shared, persistence and standalone matrix jobs were skipped. The security workflow on that superseded SHA was cancelled. It passed on 19542b8. No readiness credit was taken. The Office restore drill also exposed a stale deletion after a concurrent save on a disposable database. That independent correction still needs verification.

The iMail runtime now owns the archive codec. Entries bind a version and an identity to their encrypted bytes. Recovery rejects unrelated keys, invalid data and mismatched identities. The unmodified architecture checker reproduced all six errors locally and reported none for the three focused product backends after correction. The local rerun passed 67 cases with 28 service cases skipped. Repeat the entire workflow on the correction.

## Phase 70 Office concurrency and account binding

The iMail correction at 19542b878e1d97df2012f5f588ef0976f15ca99a passed 16 workflows and 20 architecture jobs. The standalone iMail test run passed 67 and skipped 28 service cases. Separate jobs executed 20 identity, six persistence and six standalone cases including both Dovecot scenarios. Developer passed nine API and five Flutter tests plus the concurrent decision rehearsal. Both 196-pair authentication matrices, 14 MFA flows, 92 Accounting database tests, the restricted viewer check, 1,168 host backend tests with three warnings, 18 native and 117 Chrome regressions passed.

A disposable PostgreSQL restore reproduced a stale deletion after a concurrent save. The correction serialises document mutations before reading the latest revision. The same forced ordering now returns 409, preserves both revisions and verifies an idempotent retry. The original nine rows were compared before this test on the restored copy. Five Office tests passed locally including a standalone ASGI check with two tenants sharing a document ID and address. Browser checks for stale results, owner switches and mixed history parsed locally and await CI. No migration or change to the Phase 71 source list.

## Phase 70 first-save compatibility

At 71ec4baab8a015e8304be3d6d3719b695a106588 iMail Flutter validation passed 116 browser cases and failed the private autosave case. The standalone Office job passed five backend and nine Chrome tests including the delayed account switch and all three file formats. The first save needs only an owner reference. The legacy adapter returns that reference without the file inventory, so validating a full listing stopped the first write. Split owner lookup from file browsing. The unchanged iMail test remains the acceptance check for opt-in, coalescing and conflict recovery. Added scope-only, malformed and wrong-kind coverage. Local Dart parsing passed. Recheck the full browser and architecture runs on the correction before advancing.

## Phase 70 operational workflows and Phase 71 pending applications

On 71ec4ba the same autosave test failed in both browser jobs. Fourteen of 16 workflows and 19 of 20 architecture jobs passed. At 12886d3ca0db13c7854b9fc0f88967e96c6d2234 all 20 architecture jobs passed including 58 shared backend and 25 Flutter cases, 1,168 host backend cases with three warnings, both 196-pair matrices, 14 security flows, 92 Accounting database tests, the restricted viewer check, and five Office backend and ten Office Chrome tests. Both affected browser runs passed the unchanged autosave test among 117 cases. See READINESS.md for overall CI evidence.

- Pending application v1 joins an exact tenant, membership, applicant and profile on a read-only frozen source. The offline rehearsal passed ambiguous owner, plan and status conflicts, separate operator, inactive dependencies, audited rollback, concurrent replay and restored isolation. Profile and support thread rehearsals passed again. Approved and rejected cases are deliberately excluded. See PHASE_71_SEEDS.md.
- The independent Customer Operations review checks the displayed terms, plan availability and tenant under lock. Twelve local backend cases passed, plus the dual-tenant PostgreSQL approval races and simulated outage. The Hardware review checks the previous deadline, tag and server. Six backend tests passed, plus two four-way update races. A stale hardware reading cannot extend an expired suppression indication in the detail response.
- The synthetic mail recovery drill now interrupts a simulated send after acceptance, overlaps a second worker and restarts after the reclaim interval. No repeated transport attempt occurred. All 13 local native restore rehearsals passed together. Accounting requires its separate CI extension. No external transport or production data was used.
- The three product read measurements passed 210 timed requests and separate denial checks. See PERFORMANCE.md for sample counts and limitations. Local TestClient emitted a Starlette deprecation warning. The dependency checker found no Python import violations across the five focused product backends. Dart syntax and three package tests passed. Verify all new browser and widget coverage in CI before rescoring.

## Phase 70 Operations policy review and Accounting revocation

- Operations now supports a tenant-scoped threshold review and update with version checks against both review and legacy changes. All ten backend tests passed locally. Two competing PostgreSQL writes produced one success and one conflict. The synthetic restore matched 15 rows in six tables. The change preserves acknowledged incidents until the next successful reading. The four widget cases need Flutter CI.
- Accounting now rehearses a revoked viewer, an active clerk, a mismatched role, a different company and revoking the restored clerk independently. Locally, 24 Accounting cases passed and 68 PostgreSQL cases were skipped without the managed test cluster. The local distribution lacks btree_gist. The shell and embedded Python parsed successfully. A reduced loopback PostgreSQL fixture ran the grant SQL, dump, restore and repository authorisation checks. Full schema, ledger, role policies and statement checks on this change still require the Accounting architecture job.
- The focused Python import checks covered seven backends. Three package tests and the Dart syntax check passed. Local TestClient still emits the Starlette deprecation warning. No change to the production configuration, release workflow or migration history.

## Phase 70 Identity sign-out and Phase 71 Billing catalog

- At b704bc1 all 20 architecture jobs passed. The full Accounting job confirmed the second role, revoked viewer, stale clerk, role mismatch and company isolation on a complete restored ledger. Operations passed ten backend and four widget cases with a PostgreSQL conflict race.
- Identity now opts into reviewed sign-out of the other active sessions on the same local account. A stale, duplicate or incomplete list cannot revoke any device. Local tests passed for the disabled configuration, missing security, both tenants, replay, current-session preservation and one audit entry per revoked device. The 60 shared backend and four Identity cases passed locally. The new widget tests require CI.
- All 13 locally supported native PostgreSQL restore drills passed together on these changes. The Identity and Security fixtures each matched 117 rows in nine tables. The restored Identity race yielded one success and one stale conflict, preserved the current session and the second tenant, and invalidated only the two reviewed IDs. The Starlette TestClient deprecation warning remains. The local PostgreSQL distribution still lacks btree_gist.
- The Billing hidden legacy plan rehearsal passed locally with two plans, 52 fields each, independent frozen schema, separate approval, mismatched deployment, schema drift, rollback, concurrent replay and restore. A missing timestamp constraint in the test fixture was detected and corrected. The public plan list and all transactional tables stayed empty. No real subscription, payment, provider access or migration was performed. See PHASE_71_SEEDS.md for the limits of the source contract.

## Phase 70 Hosting reservations, Billing meter failures and Mail Operations requests

- The Identity job on a522077 passed four backend and five widget tests. Shared packages passed 60 Python and 25 Flutter cases. The two 196-pair matrices, 14 MFA flows, 92 PostgreSQL Accounting cases, restored clerk and viewer checks, five Office backend cases, ten Office Chrome cases, and the host's 1,168 backend cases with three warnings, 18 native and 117 Chrome tests passed.
- Hosting permits only the original requester with management permission and an active package to cancel an unclaimed local request. Existing rows and names remain reserved. Eight local backend tests passed. A test initially got 503 when the second tenant had a mismatched plan. Both that denial and the 404 after supplying the second tenant's own plan are now checked. The disposable PostgreSQL race rejected a late receipt and selected one winner between a receipt and a cancellation. The existing ready record survived. The five-table restore matched 13 rows. No remote service was contacted.
- The Billing regression reproduced an uncaught simulated timeout before the fix. The local rerun passed five backend tests and restored nine rows across five tables. Summary and entitlement requests now fail closed for five simulated meter failures. Historical read access remains scoped. A normal reading restores the original summary.
- Two local eight-product workflow runs passed. The final run after meter validation checked 560 timed reads, tenant denials and revoked sessions. See PERFORMANCE.md for scope and limitations. Local TestClient still reports the Starlette deprecation. Confirm the Hosting Flutter cases and full exact-head CI before crediting any further changes.

- Mail Operations adds a separately permissioned review requester alongside the decision editor. The new route requires both queue read and review rights. The original 202 route remains unchanged for supported requests. Ambiguous queue snapshots fail closed. Twelve backend tests passed locally. The nine-table restore matched 14 records. Competing requesters yielded one owner, one conflict and a denied self-approval. The original simulated timeout test stayed in place. No live action was dispatched.
- Dart syntax, three packaging cases and focused Python dependency checks across eleven backends passed locally. Run the shared editor grant test, both product widget sets and the full PR regressions on this exact commit before trusting the clients.

## Phase 70 document integrity and Phase 71 Billing safeguards

- [d5b52fe](https://github.com/ithute-stak/ithute/commit/d5b52fe5a23f9903132fa1bab183ee6c97376e54) passed 16 workflows and 20 architecture jobs. Host regressions passed 1,168 tests with three warnings, 18 native and 117 Chrome cases. Both 196-pair login matrices, 14 MFA flows and 60 shared Python and 26 shared Flutter checks passed. Accounting skipped 68 database-dependent cases in the first pass and ran all 92 against PostgreSQL. The Office Chrome suite passed ten cases.
- A malformed totals response previously escaped the PDF route and could be reported as invalid customer input on save. Nine local Business Documents tests passed after handling it as an unavailable provider. The additive document-detail endpoint checks read and write grants, owner, untracked quotation, reference, prior deadline and revision. The original delivery endpoint remains available. Two competing PostgreSQL requests returned 200 and 409. The saved document changed only its deadline and revision.
- All 13 locally supported native recovery drills passed. The final Business Documents run matched 30 rows in seven tables. Each of five encrypted formats rejected an unrelated key and owner. All four priced formats rejected inconsistent simulated totals. Local PostgreSQL lacks btree_gist for Accounting. The Starlette TestClient deprecation remains. Local Dart syntax, dependency checks and three packaging tests passed. Flutter execution and the complete new-head regressions remain for CI.
- Billing v1 initially accepted a different ID with an uppercase code padded by a tab and newline. After correction, two plans and 104 fields reconciled through replay, rollback, concurrent staging and restore. Missing primary keys, partial uniqueness, unexpected rules, triggers and row security now stop the rehearsal. All three Customer Operations seed suites passed again. The organisation mapping is unchanged. See PHASE_71_SEEDS.md for the remaining unapproved mappings.

## Phase 70 Domains draft revisions and Phase 71 closed order history

- [283322b](https://github.com/ithute-stak/ithute/commit/283322b8a08103226511ecc684fcd83023682d0b) passed all 16 workflows and 20 architecture jobs. Both 196-pair matrices, 14 MFA flows, 60 shared Python and 26 Flutter tests passed. The host had 1,168 passes with three warnings, 18 native and 117 Chrome passes. Accounting skipped 68 database cases in the first pass and ran all 92 on PostgreSQL. The standalone Business Documents job passed nine backend and eight widget cases. The competing quotation regression also passed.
- Domains adds a metadata-only paginated listing and a cache lifetime editor. The existing zone PUT remains available. One initial test showed that a Boolean package allowance could authorize a draft update. Malformed limits now return 503. Eleven backend cases passed locally. A disposable PostgreSQL race produced one success, one conflict, a rejected stale full update and one audit entry. No DNS record was published. The native restore compared 23 rows in eight tables.
- The closed order rehearsal maps a single failed or canceled manual registration through reviewed original IDs to an inactive local organisation and creator. Audit failure, conflicting provenance, concurrent replay and post-restore reconciliation passed. Separate Billing and three Customer Operations fixtures passed again. No approved mapping exists for live registrations or external registrar activity.
- Local syntax checks cover the new Dart files. Three packaging tests, the score check and focused Python dependency checks passed. The local Starlette deprecation remains. Check the pushed Flutter tests, full architecture matrix and workflows on the exact head before continuing. Accounting recovery depends on the PostgreSQL extension available in CI.

## Phase 70 independent role proposals and older iMail queue recovery

- [3097d81](https://github.com/ithute-stak/ithute/commit/3097d81788e78fd62c597872df3ee6d022034bc1) passed all 16 workflows and 20 architecture jobs. Host suites passed 1,168 backend cases with three warnings, 18 native and 117 Chrome tests. Both 196-pair matrices, 14 MFA flows, 60 shared backend and 26 shared Flutter cases passed. Accounting ran all 92 PostgreSQL tests after 68 skips in the first pass. Domains passed 11 backend and ten widget cases. Its separate manual order seed remains a local rehearsal.
- Security requester preview checks the current assignment, request history, exact local role permissions, tenant and subject. The legacy request route remains supported. The disposable Hardware role regression passed concurrent submissions, stale rejection replay and the existing approval race. All 60 shared backend tests passed locally. Security restored 129 rows across nine tables and verified a single decision from two distinct reviewers. Identity restored 117 rows. No operator credentials are stored in fixtures.
- iMail compared nine rows across 15 tables and reconciled two simulated post-backup acceptances without replay. The trial covered rollback, concurrency, body, attachment and tenant mismatches. Missing or ambiguous evidence never confirms a send. Seven local persistence tests passed using the pinned Alembic 1.20.0 after adding the isolated dependency directory to the test path. No external receipt verification or live delivery took place.
- The Starlette TestClient deprecation remains. Local Dart syntax, three packaging tests and focused dependency checks passed. Verify all Flutter behavior and the full workflow matrix against the new head. Local Accounting still lacks btree_gist. See ISOLATED_OPERATIONS.md for the additional offline drills.

## Phase 70 workflow sampling across the catalog

- [1a8bee2](https://github.com/ithute-stak/ithute/commit/1a8bee27b24d176ee585e1e66feb5469486b3078) passed all 16 workflows and 20 architecture jobs. Host regression passed 1,168 cases with three warnings. Flutter passed 18 native and 117 Chrome tests. Shared passed 60 backend and 26 Flutter cases. Both 196-pair audience checks and 14 product MFA flows passed. Security passed six backend and nine widget cases including the 320px requester. Seven iMail persistence cases and Accounting restored runtime checks passed.
- The separate local recovery run reconciled 406 rows across 95 tables in 13 disposable product databases. Local Accounting restore still needs btree_gist. The Accounting directory sample does not exercise that extension.
- See [workflow timings](PERFORMANCE.md) for the two orderings, sample sizes and isolation checks. Run the sampler separately from CI with disposable PostgreSQL. The Starlette TestClient deprecation remains. Full iMail request times, ledger reads and larger datasets remain open. No readiness score changes.

## Phase 70 interrupted Mail Operations decisions

- [9940f71](https://github.com/ithute-stak/ithute/commit/9940f7154f5a60e685125824fac41f40366c337b) passed 16 workflows and 20 architecture jobs. The host suite passed 1,168 tests with three warnings. Flutter passed 18 native and 117 Chrome cases. Both 196-pair checks, 14 MFA flows and the Accounting restored privilege checks passed.
- A separate loopback test restored two pending requests. It preserved the requester's evidence for each item and the independent approval and rejection, verified rollback and ID collisions, raced two recovery attempts and compared all tables. No transport operation ran. The API rejects ambiguous prior decisions. Follow ISOLATED_OPERATIONS.md to repeat the drill.
- The local baseline restore matched 14 rows across nine tables. Twelve Mail Operations and 60 shared backend tests passed after restoring the shared error fixture and matching psycopg and binary versions at 3.3.6. Three packaging checks passed. The Starlette TestClient deprecation remains. Check the new SHA in CI. No change to grades or host seed coverage.

## Phase 70 Developer client registration and Phase 71 Hosting projects

- [1615b0e](https://github.com/ithute-stak/ithute/commit/1615b0ec15f0a841d32b2372a14cf55a671b2519) passed 16 workflows and 20 architecture jobs. Mail Operations passed 12 backend and ten widget cases and the queue decision regression. The host passed 1,168 tests with three warnings. Flutter passed 18 native and 117 Chrome cases. Both 196-pair audience checks, 14 MFA flows, seven iMail persistence tests and the restricted Accounting restore passed.
- Developer now previews an independent approval and checks its audit pair against the current policy at registration. The legacy endpoint is unchanged. Eleven local backend tests passed. A loopback race recorded one client without issuing a new key or creating a webhook. Native restore matched 13 rows in six tables. The standalone panel checks the receipt before showing success. Verify the seven new 320px scenarios in CI. Dart syntax passed locally.
- Hosting passed eight backend tests and restored 13 rows in five tables. The separate suspended project fixture rejected all 11 dependent relations, foreign keys outside the reviewed set, mismatched ownership, unsafe settings and conflicting metadata. The dry run, rollback after audit failure, two-worker replay and metered read after restore passed. See PHASE_71_SEEDS.md for the limited scope. No production source or placement was used.
- All 224 score entries and three packaging tests passed local validation. The TestClient deprecation remains. Verify the latest commit before continuing.

## Phase 70 iMail queue comparison and authenticated settings

- [859994d](https://github.com/ithute-stak/ithute/commit/859994daacf96585476d0bf694b67c207fb42d92) passed all 16 workflows and 20 architecture jobs. Developer passed 11 backend and 12 Flutter cases including seven 320px registration scenarios, concurrent registry replay in PostgreSQL and a policy outage. Host regression passed 1,168 cases with three warnings, 18 native and 117 Chrome Flutter tests passed, and CI verified both Dovecot cases and Accounting runtime isolation after restore.
- Local login tests passed both 196-pair audience matrices, all 14 MFA flows and simulated Identity outages, unlinking, revocation, rollback, worker replay, tenant and licence isolation. The separate Security drill and 60 shared tests passed. Local backend discovery passed 99 cases in 12 products plus 24 Accounting cases and four standalone iMail cases. The 68 PostgreSQL Accounting cases and two Dovecot cases were skipped locally. The disposable PostgreSQL extension btree_gist and Dovecot binary are unavailable here. CI ran those suites at the baseline. Missing checkout files and the psycopg binary mismatch were resolved before recording the local passes. The Starlette TestClient deprecation remains.
- Six separate v1 seed rehearsals and the Mail Operations decision exercise passed. The 13 local native restores compared 408 rows in 95 tables. The new iMail inventory separately tracks missing jobs, changed owners, attachments, content, unverified acceptances and unresolved states. The local iMail restore passed again with stricter mailbox and SMTP route comparison. The new cross-mailbox fixture now explicitly checks foreign-key denial and uses consistent password epochs for matching synthetic snapshots. Eight persistence tests and 20 identity tests passed on disposable services.
- All 210 timed iMail signature reads verified distinct mailbox data and cache policy. Redis outage returned 503. IMAP was simulated. See PERFORMANCE.md and ISOLATED_OPERATIONS.md. Verify the new head in CI before continuing. No restart, delivery, migration or readiness score change.

## Phase 70 dependency audit remediation

- At [6c6c37a](https://github.com/ithute-stak/ithute/commit/6c6c37a21fa5bfbc2facc240ff5c487408800f1a) all 20 architecture jobs and 15 of 16 workflows passed. [Security CI](https://github.com/ithute-stak/ithute/actions/runs/52634795484/job/162881783742) flagged Bleach 6.4.0 under GHSA-g75f-g53v-794x. The three iMail modules used HTML sanitization. No email linkification was needed.
- Replaced the dependency with nh3 0.3.8 in the host and standalone manifests. Restricted the import to iMail's policy module. Retained the audit without exceptions. CSS now excludes resource references and arbitrary functions. Links require HTTP(S), mailto or a fragment where permitted. Test archived newsletters and signature compatibility before release.
- Local Python 3.12 passed `pip-audit -r apps/backend/requirements.txt` (audit on the revised manifest), 14 boundary tests and the iMail import check. Run `python -m unittest discover -s products/imail/backend/tests` with the Product architecture disposable PostgreSQL and Redis settings and both product source roots. With Bleach uninstalled, 101 passed including eight persistence, 20 identity and six new rendering cases. Two Dovecot cases skipped locally. The Starlette TestClient deprecation remains. Verify all checks on the replacement SHA.

## Phase 70 iMail ownership coverage and Phase 71 customer source checks

- [a7c3d86](https://github.com/ithute-stak/ithute/commit/a7c3d86bf105c2e544bbdedeb6d7b5a3f94604e8) passed 16 workflows and all 20 architecture jobs, including the restored dependency audit. Hosted backend passed 1,168 cases with three warnings. Both Dovecot tests, 18 native and 117 Chrome Flutter cases, 92 PostgreSQL Accounting tests, eight iMail persistence cases and 20 identity cases passed in CI.
- Separate local login runs verified both 196-pair matrices, simulated SSO outages and 14 MFA flows. Local results include 60 shared tests, 99 backend tests across twelve products, 24 Accounting tests, 14 architecture tests and three packaging cases. The initial selective checkout lacked the Accounting source catalog and contracts, shared contracts and installed shared package. All affected tests passed after restoring those exact inputs. PostgreSQL Accounting requires btree_gist (68 local skips). The Starlette TestClient warning remains.
- Thirteen native disposable restores compared 408 rows across 95 tables. Six v1 business seed rehearsals and the offline Mail Operations decision exercise passed. Re-ran the three Customer Operations cases with source constraint checks and the iMail native restore with complete reviewed UUID relationships. Local iMail passed 102 tests including nine persistence and 20 identity cases with isolated PostgreSQL and Redis. Two local Dovecot skips. The database refused a cross-tenant connection change. The new case asserts that rejection and verifies detection of a permitted same-tenant reassignment.
- See PHASE_71_SEEDS.md and ISOLATED_OPERATIONS.md for commands and outstanding evidence. Check the new head before extending coverage. No score, production or delivery change.

## Phase 70 standalone Operations incident review

- [75bc1ec](https://github.com/ithute-stak/ithute/commit/75bc1ec3ff30e81f028a6972b9933e049d39ca7c) passed 16 workflows and all 20 architecture jobs. The host backend passed 1,168 tests with three warnings, Flutter passed 18 native and 117 Chrome tests, and the iMail persistence job passed nine persistence and 20 identity tests. CI verified Dovecot, Accounting restricted runtime, statement isolation and both grant revocation boundaries.
- Added an Operations management panel and tenant-local review endpoint. Confirmation binds server, alert ID, displayed fields and transition count. The service records the session actor and returns the audit ID after commit. A conflict requires a fresh read. The legacy acknowledgement endpoint remains compatible. No dispatch, agent calls or alert resolution.
- Thirteen Operations backend tests passed locally. A forced audit failure rolled back. Escalation invalidated an old review. In the PostgreSQL race one submission succeeded and one conflicted. The six-table, 20-row restore preserved the event, denied stale and unauthorized submissions and retained the unresolved alert. Eight new 320px widget cases were syntax checked only. Verify the Flutter run on this head.
- Local backend discovery across all products and shared code passed 288 tests. The 68 Accounting database cases require btree_gist and the two iMail transport cases require Dovecot, both absent locally. Starlette TestClient deprecation remains. Fourteen architecture and three packaging tests passed. The ten product API isolation checks, six explicit v1 business seed rehearsals, Mail Operations decision restore and Security approval race passed. Thirteen native restores compared 413 rows across 95 tables. Both 196-pair login matrices, 14 MFA flows and separate shared recovery drills for every product passed locally with disposable data. The readiness matrix validated all 224 scores. The separate --require-target check returned 1 because every product is below 152/160. No score changes.

### Hardware retirement and recovery

At da467ad all 16 workflows and 20 architecture jobs passed. Operations ran 13 backend and 12 Flutter cases. The new Hardware workflow requires current directory ownership, verified read and management grants, a matching asset revision and no active maintenance or open incident. The legacy route remains available. Eight Hardware tests and ten product API scope checks passed locally. Four competing confirmations produced one retirement and three conflicts. An unavailable directory returned 503 without retiring the asset. An isolated dump and restore matched 11 rows in five tables, retained two readings and a resolved incident and rejected further changes without provider calls. Operations and Business Documents also passed restore checks with 20 and 30 rows. Starlette still warns about TestClient. Nine new Flutter tests require CI execution. No live hardware or directory used.

### Phase 71 source constraints and iMail recovery validation

Reproduced two source mistakes with disposable PostgreSQL. A second project dependency was hidden by set comparison and a missing order creator constraint was accepted. Check all declared key relationships, the actual referenced column, validation state and constraint counts. Reject extra grants on inactive creator mappings. The six explicit business seed modules in [Phase 71](PHASE_71_SEEDS.md) passed after these changes. The organisation rehearsal remains separate. No additional source categories have been approved.

Reproduced receipt acceptance for matching copies of an incomplete attachment. The scoped inventory and reconciliation now check plain scheduled message content independently in each copy. Ten persistence tests passed locally including missing, malformed, truncated and noncanonical attachment data in matching snapshots. The restored queued message retained its local authority and had no sent timestamp after each rejection. This cannot establish original content completeness or actual provider acceptance.

Local regression evidence for the combined changes:

- Shared and product backend discovery passed 294 tests. Local skips were 68 Accounting database cases without btree_gist and two iMail tests without Dovecot. The Hardware parent commit ran the 92-case Accounting database suite and both Dovecot checks in CI. Starlette TestClient still emits a deprecation warning.
- Both 196-pair login matrices passed, including local and simulated federated sign-in. Fourteen MFA flows, security races, provider failures, ten product API scope checks and Mail Operations restored decision replay passed. All 14 common recovery runs and 13 native comparisons passed. Native comparisons covered 95 tables and 416 rows. No local native Accounting restore.
- Fourteen architecture and three packaging tests passed. Run `python -m scripts.independence.measure_workflows` in normal and reverse order. Both samples completed 980 reads. The highest parallel p95 was 388.20 ms for Billing forward and 255.34 ms for Business Documents in reverse. These small synthetic runs overlapped login tests. A separate simulated inbox read had 276.71 ms parallel p95. They are not service targets.
- The score validator checked 224 entries. The target check returned 1 with all 14 products below 152. Check the exact new SHA before assigning any further evidence. No score changes or production actions.

### Phase 71 Office versions and independent recovery evidence

Parent 5d1059b passed 16 workflows and 20 architecture jobs. The dedicated synthetic Office import uses the seven columns from host migration 0107. Its v1 manifest preserves original owner scope, document, revision, kind, creation time and both encrypted fields. An independent approved mapping and compatible target decryptor are prerequisites. It never reads from the combined platform database. See [the manual seed rehearsal](PHASE_71_SEEDS.md) and [recovery checks](ISOLATED_OPERATIONS.md).

- The local v1 test passed with six retained revisions, a shared document ID under two owners and concurrent inserts of six and zero. It refused the wrong codec, missing and changed ownership, a late revision mismatch, mixed schemas, row security, schema drift and a missing primary key. The failed batch left zero rows. All retained versions reopened after restore and replay inserted zero.
- The separate native Office test verified two owners, six documents and nine encrypted versions across three formats. Missing approvals and a stale manifest failed. The test retained the wrong-key, cross-owner and competing save checks. All ten Office backend tests passed locally.
- Final local discovery passed 299 shared and product backend tests. The same 68 Accounting and two Dovecot cases remained unavailable locally. The seven manual business seed rehearsals, ten API isolation checks, three packaging and 14 architecture tests passed. Thirteen native restores matched 416 rows in 95 tables. All 14 shared restores, both login matrices and 14 MFA flows passed in this window. TestClient deprecation warnings remain.
- The branch still requires independent evidence of the original tenant and mailbox mappings, key custody and the contents of any future extract. The tests cover synthetic inputs only. The operator modules do not run automatically in CI. No product reached 152/160.

### Phase 70 standalone delivery creation

Parent 5fd97bb passed 16 workflows and 20 architecture jobs. CI passed ten Office backend tests, ten Office Flutter tests, 92 Accounting database cases including restricted restore checks, ten iMail persistence and 20 identity cases, both login matrices, 18 native and 117 Chrome frontend cases and 1,168 hosted backend cases with three warnings. The separate Office capacity rehearsal inserted 1,000 retained revisions for 200 documents and two synthetic owners. Exact replay inserted zero.

The new delivery form uses both document grants, owner-bound requests and automatic references. Twelve local backend tests passed, including rollback after audit failure, denied ownership, stale retries and no provider calls. Four concurrent requests returned one receipt, one number and one activity. Native recovery compared 35 rows in seven tables. Exact replay, a changed request, a reader and another tenant left the restored snapshot unchanged. Fourteen architecture tests, three packaging checks and ten API scope checks passed. The six Dart sources parsed locally. Nine new widget cases require Flutter CI. Starlette still emits a TestClient deprecation warning.

## Phase 70 delivery denial regression

At 3683b5f, the standalone Business Documents job passed 12 backend cases and Flutter analysis. Of 17 widget cases, 16 passed and the denied-review check counted both the Recipient label and the entered value. The corrected regression checks all six editable values in order after denial and still requires an access error and no save action. The six Dart sources parsed locally. Verify all 17 cases on the next head.

The isolated rerun passed 302 shared and product tests, 14 architecture tests, three packaging checks, ten API scope checks, both 196-pair matrices, queue reconciliation, all seven existing business seed drills, 14 common restores and 13 product-native restores. Local discovery skipped 68 Accounting PostgreSQL and two iMail Dovecot cases. Hosted checks ran all 92 Accounting database tests and both Dovecot cases. The two workflow performance orders each completed 980 disposable reads. The highest parallel p95 was 523.45 ms for Mail Operations forward and 355.26 ms for Accounting reverse. Another 140 simulated iMail reads reached parallel p95 values of 243.93 ms for messages and 402.69 ms for signatures. These are local samples only. Local Starlette TestClient deprecation warnings remain.

## Phase 70 reviewed iMail content and Phase 71 delivery-only rehearsal

At 623b89b all 16 workflows and 20 architecture jobs passed, including 18 native and 117 Chrome frontend tests. The denied-review fix at [623b89b](https://github.com/ithute-stak/ithute/commit/623b89b2fab265a99662277bc155ab6faff0ba1e) passed all 17 Business Documents widgets and 12 backend cases. The hosted backend passed 1,168 tests with three warnings. The Accounting database job ran all 92 cases and checked the restricted viewer after restore.

- The stricter iMail inventory compares both snapshots with separately supplied, ordered evidence of the intended message, recipient lists, scheduled time, decoded attachment sizes and bytes. The reviewed receipt path repeats verification under lock. Five content tests include a fixed binary vector. The two-database fixture rejects identical validly encoded truncation, changed bytes, changed text and edits after review without recording acceptance. Two simulated receipts passed the concurrent restore check. Three queued jobs and one in flight still require review.
- The dedicated delivery v1 fixture staged two documents, two saved events and one numbering row. It verified owner restrictions, mixed-source and linked-review refusals, rollback after a late failure, competing replay, byte equality and inactive access after restore. The next rolled-back reference was DLV-2026-000005. This does not resolve historic host ownership, mixed archives or key custody. See [the remaining mappings](PHASE_71_SEEDS.md#remaining-mappings).
- Local regression results on this change included 304 passing shared and product tests from 374 discovered. The local PostgreSQL package lacks btree_gist for 68 Accounting cases and two cases need Dovecot. Fourteen architecture tests, three packaging tests, ten API scope checks, both 196-pair login matrices, 14 MFA flows, 14 common restores, 13 product-native restores, the queue decision rehearsal and all eight manual business seed modules passed. Starlette TestClient deprecation warnings remain. Run the hosted checks against the new SHA separately.
- Use the [isolated operations guide](ISOLATED_OPERATIONS.md#independently-check-scheduled-message-bytes) for reproduction. All authority and content evidence here is synthetic. No score change or approval for release, worker restart, live delivery or migration follows.

## Phase 70 Accounting access and Phase 71 Office history evidence

At eee7a61 all 16 workflows and 20 architecture jobs passed. Hosted checks included 1,168 backend tests with three warnings, 18 native and 117 Chrome frontend cases, both login matrices, 14 MFA flows, ten persistence and 20 identity cases. Accounting ran 92 database cases. The additional local recovery work below requires a fresh run.

Office now accepts a separately reviewed digest of every retained ciphertext, creation time and owner relationship. Twelve local backend tests passed, including the fixed v1 vector and a last-row change among 1,000 synthetic revisions. The two-owner seed rehearsal rejected identical cross-owner substitutions in both copies before the first decoder call. It also verified that a concurrent edit could not change the verified read snapshot. The native restore compared nine rows before unwrapping the fixture key.

Accounting checks the union of active grants from two approved points in time using the restricted runtime and a read-only repeatable-read transaction. Three additional local cases passed. A new PostgreSQL case checks stale access, a reassigned role and a confirmed revocation with two other companies preserved. Run it in the full standalone Accounting job. The input lists cannot establish their own completeness or reconcile journal changes.

Local runs passed 309 shared and product backend cases, 14 architecture checks, three packaging checks, ten API scope checks, both 196-pair matrices, all eight manual business seed drills, 14 common restores and 13 native restores. Local discovery skipped 69 Accounting PostgreSQL cases without btree_gist and two Dovecot cases. Starlette TestClient warnings remain. Recheck CI on the new head before continuing.

## Phase 70 keyboard access for reviewed actions

[976ba70](https://github.com/ithute-stak/ithute/commit/976ba7053f6be067f803e1e766eb3e0efc8b7742) passed all 96 Accounting database cases including stale grants, reassigned roles and revocation with two other companies retained. Restored viewer and clerk access passed separately. Office passed 12 backend and ten Flutter tests.

All 16 workflows and 20 architecture jobs passed at 976ba70, including the two 196-pair matrices and 14 MFA cases.

Hardware retirement and Operations acknowledgement now accept keyboard lookup, focus the non-destructive Cancel action on review and support Escape without a write. A delayed lookup should leave the keyboard in another editor if the user moved on. New 320-pixel widget checks exercise the review, cancellation, repeat lookup, keyboard confirmation, audit receipt and delayed response. The shared session tests separately use simulated editor callbacks to check wrong product grants, keyboard activation and clearing a rejected session.

Thirteen Dart files parsed locally. Fourteen architecture and three packaging checks passed. The six new cases still require hosted Flutter execution. This is separate from manual keyboard, screen-reader and signed-in device acceptance.

## Phase 71 · Domains and Hosting target history

On the previous code a disposable Domains snapshot accepted a new inbound order reference, and a Hosting preview accepted a row-filterable audit table. Both now stop. Run the two explicit modules in [the rehearsal guide](PHASE_71_SEEDS.md#order-and-project-target-checks). Local PostgreSQL rejected five target changes for Domains and ten for Hosting, in both preview and apply. A second connection could not acquire a competing write lock before rollback. Audit failure, concurrent import, no-op replay and restore passed on both fixtures. Coverage remains one closed manual registration and one unplaced suspended project. No operational cutover or ownership transfer is authorised.

At af68bee GitHub verified 16 workflows and 20 architecture jobs including 15 Hardware, 14 Operations and 28 shared widget cases, 1,168 backend tests with three warnings, 18 native and 117 Chrome frontend cases, both 196-pair audience matrices and restricted Accounting restore. The local performance runs sampled 980 requests and 70 logins per order across 14 products. These are synthetic observations only.

## Phase 70 · Mail Operations request evidence

At b876d51 an extra request in the restored database with another snapshot but the same tenant, queue ID and time could reuse a legacy request event. In the disposable regression, reconciliation now requires a single request matching that event in each database and verifies the approved snapshot, requester and action. An ambiguous restored request and a separately mutated copy of the frozen source were rejected. A second tenant or another time did not interfere. Local Mail Operations unit tests and the offline decision rehearsal passed, including rollback, competing restorers and replay while the provider was unavailable. No delivery or deletion was attempted. Independent approval provenance, historic authority and actual transport outcomes remain unresolved.

## Phases 70 and 71 · Verify restored receipts and customer import evidence

At 0ae5a28 GitHub passed 16 workflows and 20 architecture jobs. Both authentication modes checked 196 audience pairs and the protected run checked 14 MFA flows. The local offline Mail Operations fixture separately verified that a legacy request cannot justify decisions for two simultaneous snapshots.

Reproduced acceptance of a Hosting receipt after changed placement, a Domains receipt with a different creator in the audit, and three Customer Operations retries without their seed evidence. The corrected [receipt drills](ISOLATED_OPERATIONS.md#reopen-placed-reservations-and-domain-orders) passed on synthetic PostgreSQL, including concurrent replay, quota and cancellation races, draft review with a read-only grant, missing history and tenant denial. The [three customer imports](PHASE_71_SEEDS.md#customer-operations-destination-evidence) passed the audit challenges before and after restore.

Local checks covered 14 common restores and 13 product restores, eight business import modules, both 196-pair login runs, 14 MFA flows, ten API scope checks and the offline queue exercise. Local unit results across shared and product backends were 309 passed and 71 skipped. The 69 Accounting database cases require PostgreSQL with btree_gist and two iMail cases require Dovecot. The local FastAPI TestClient deprecation warning remains. Check the new head separately. No external registration, live placement, delivery, migration or activation.

## Phase 70 · Restored grants, journal history and queue visibility

At 9c711f6 all 16 workflows and 20 architecture jobs passed. The backend ran 1,168 tests with three warnings. Flutter passed 18 native and 117 browser tests. The login job passed 196 audience pairs in each mode and 14 protected SSO flows.

The next [recovery checks](ISOLATED_OPERATIONS.md#review-restored-grants-journals-and-queue-visibility) add full active grant comparison and company journal evidence. Eight Accounting recovery unit tests passed locally. A small separate PostgreSQL fixture rejected missing, unexpected and policy-hidden memberships, an account substitution with unchanged totals, an unbalanced entry and an orphan line. Verify the full ledger restore on the new head in CI. The iMail empty queue test first accepted a filtered schema. Both stores now have visibility and ownership checks and all ten persistence cases passed locally.

Across local shared and product backends 314 tests passed on rerun. The 69 Accounting PostgreSQL tests need btree_gist and two iMail tests need Dovecot here. A WebSocket test raised CancelledError during cross-origin denial once, then passed the full iMail rerun and twelve isolated repetitions. Monitor for recurrence. TestClient and Redis deprecation warnings remain. Common restores passed for 14 products and native restores for 13, with iMail repeated after the schema change. Accounting uses its own PostgreSQL script. No live service, migration or restart.

## Phase 71 · Hosted Office ownership rehearsal

All 16 workflows and 20 architecture jobs passed at 7b13255. The Accounting job verified the unlisted grant, journal and revoked clerk cases after restore. The iMail job passed ten persistence and twenty identity cases. Both login modes checked 196 audience pairs and the protected run checked 14 SSO MFA flows. Backend regression passed 1,168 tests with three warnings. Flutter passed 18 native and 117 browser tests.

The new [hosted Office exercise](PHASE_71_SEEDS.md#hosted-office-mailbox-evidence-v1) requires a sealed version history, separate owner approval and two exact frozen identity projections before decryption. Two concurrent writers produced a single two-row import. Both tenant-specific presentations reopened after restore. Seven relationship changes on each side, missing and additional rows, filtered data, extra fields and missing address uniqueness blocked replay. Source authority, changes after capture, external identities and key custody remain open.

Local follow-up passed nine explicit business import exercises, ten API scope cases, queue reconciliation, 14 common restores and 13 native restores. The local shared and product backend run passed 314 and skipped 71 cases requiring btree_gist or Dovecot. The dedicated CI jobs ran the Accounting PostgreSQL suite and six standalone iMail cases with disposable Dovecot and Redis. The WebSocket error did not recur. Both local login modes repeated the 196 audience checks and the secured run passed 14 MFA flows. TestClient and Redis deprecation warnings remain.

Ran `python -m scripts.independence.measure_workflows` normally and with `--reverse` on separate disposable clusters. Each order measured 30 serial and 40 concurrent reads per product. Across both orders, per-workflow p95 ranged from 3.84 to 41.91 ms serial and 23.39 to 289.90 ms concurrent. The highest concurrent p95 occurred on the reverse Domains sample. Separately, `python -m scripts.independence.measure_imail` measured simulated message and signature reads and rejected revoked sessions and provider outages. These samples overlapped local regression work. They are not service targets or evidence of production capacity.

## Phases 70 and 71 · Hardware incident review and closed Billing history

At 92636b1 all 16 workflows and 20 architecture jobs passed. Backend regression passed 1,168 cases with three warnings. Flutter passed 18 native and 117 browser cases. The Accounting job ran 101 PostgreSQL cases and verified restored journal evidence and clerk revocation. Both local and federated sign-in modes passed 196 audience checks each, with 14 protected SSO MFA flows.

The two new Hardware tests first failed on the missing review route. All ten backend tests then passed locally. The [incident exercise](ISOLATED_OPERATIONS.md#review-an-open-hardware-incident) verified one acknowledgement from four simultaneous attempts, directory failure, actor and audit identity and read-only replay after restoring five tables and twelve rows. The original acknowledgement API remains available. Check the new widget cases in CI, including cancellation, focus, missing receipt fields and repeated taps.

The [closed subscription exercise](PHASE_71_SEEDS.md#billing-closed-manual-subscription-v1) initially found a schema mismatch. The importer now verifies PostgreSQL enum names, schemas and ordered labels separately for host and product. One synthetic record survived exact replay after restore with no entitlement. A forced reconciliation failure rolled back the insert. Other subscription states and financial history are excluded. All ten explicit business import exercises passed on disposable databases.

Local regression passed 316 product and shared backend cases and skipped 69 Accounting database cases and two Dovecot cases requiring additional local dependencies. Recheck their dedicated jobs on the new SHA. TestClient and Redis deprecations remain. Both local login runs passed 196 pairs each, including 14 protected MFA flows. All 14 common and 13 native recovery fixtures passed, plus 10 API checks, queue reconciliation, three packaging unit tests and 14 architecture unit tests. No real telemetry, subscription changes or delivery.

## Phase 70 · Whole-company Accounting and iMail sender checks

At 6b8fb7a all 16 workflows and 20 architecture jobs passed, including 10 Hardware backend and 28 widget tests. The ten explicit business seed exercises ran separately on disposable stores.

The Accounting maintenance review now includes the full company list and each company's journal and line history. A second pass checks restricted runtime visibility and reports companies without an approved reader. Ten local recovery unit tests passed. Check the new portfolio counts in the PostgreSQL job.
The iMail rehearsal checks sender and relay metadata against independent approval, rejects filtered queue visibility and races two reviewers per receipt without delivery. The local iMail run passed 108 tests with two Dovecot skips. Keep unconfirmed work quarantined.

Across shared and product backend suites 318 passed locally. The 71 skips comprise 69 Accounting PostgreSQL cases delegated to CI and two iMail Dovecot cases. All 13 non-Accounting native and 14 common restore rehearsals passed. A supplementary minimal PostgreSQL fixture identified one ungranted company, rejected hidden lines under runtime row security and rejected an unexpected company. Use the full migrated schema job for authoritative counts.

## Phases 70 and 71 · Reader isolation and closed subscription dependencies

All 16 workflows and 20 architecture jobs passed at 53a3cae. The PostgreSQL restore matched 208 companies, 126 journals and 285 lines. Restricted readers verified 205 companies. Three lacked a reader. The updated drill compares source and restored counts for inactive-only membership and absent membership, checks for unfiltered row leakage before and during reader selection and rejects a synthetic overbroad policy. No permissions are granted to close gaps.

The Billing manual rehearsal now rejects subscriptions predating tenant approval and usage or invoice rows with unknown owners. Each additional case reproduced unsafe acceptance before correction. The ten business seed rehearsals passed locally including concurrent replay, rollback and restore checks. Local backend totals were 319 passed and 71 skipped (69 Accounting cluster cases and two Dovecot cases). Eleven recovery unit tests passed. A supplementary three-company PostgreSQL fixture rejected scoped and unscoped line leakage and distinguished both unavailable reader cases. Confirm full-schema counts in the Accounting job.

## Phases 70 and 71 · Reviewed mail queues, Office parents and standalone record paging

All 16 workflows and 20 architecture jobs passed at e8fc844. The Accounting job distinguished one company with no memberships and two with only inactive memberships. The remaining 205 matched through restricted readers. The synthetic permissive-policy check passed. No new access was created.

The separate Office authority rehearsal checks five parent projections and the capture window for every sealed revision. Both old and strict two-writer tests use separate targets. The iMail queue review now checks metadata and expected state for every job including unresolved jobs. The six-job restore caught a mirrored state change and retained four unresolved jobs after the two simulated acceptances. A separate four-mailbox exercise downloaded 64 distinct synthetic attachments. See PERFORMANCE.md for timings and limits.

Standalone overviews can page through previously hidden rows in a response. Pending responses are discarded on session changes. Four new shared widget tests cover narrow keyboard navigation, off-page inconsistencies and delayed success or expiry after switching sessions. Flutter execution requires CI. The shared Dart files parsed locally. Across the changed tree 319 backend tests passed locally with 69 Accounting cluster and two iMail Dovecot skips. The 14 common and 13 non-Accounting native restore exercises passed, as did all ten business seed rehearsals. Both authentication modes passed 196 audience comparisons, including security-enabled MFA and revocation across 14 products. The new iMail tests initially lacked a time import and expected sender validation before the existing scope check. Both were corrected and the suite passed with two Dovecot skips.

## Phases 70 and 71 · Unbilled history and decision evidence

A separate Billing usage fixture validated three periods, 64-bit storage, identity collisions, inactive ownership, competing writers, rollback and restore. It created no invoices, subscriptions, entitlements or payments. A new test reproduced a stale snapshot accepting a tenant activated by a concurrent writer. Both preview and apply now reject stale isolation modes. Eleven business import rehearsals passed locally. Mail Operations previously accepted the same store as both inputs. It now checks separate stores, primary keys, tenant links and visibility on both sides. Its race, rollback and offline replay checks passed.

All 84 paired logins passed for 14 products. Tenant-specific deactivation preserved the other tenant's sessions. Both authentication modes passed all 196 audience checks with simulated SSO. Local backend suites passed 319 tests with 69 Accounting PostgreSQL and two Dovecot skips. Thirteen non-Accounting native and 14 common restore rehearsals passed.

## Phase 71 · Concurrent activation during preview

On the 9070d8a baseline, a suspended organisation appeared inactive to stale delivery and closed subscription previews after a second connection activated it. Both disposable reproductions failed their expected rejection checks before the fix. Preview and apply now require current target visibility and verify frozen source settings. The two rehearsals passed with the new cases, including rollback, concurrent replay and restore. The usage rehearsal passed with the same shared guard. A concurrent legacy plan insert with the same normalized code was missed during stale apply before this change. The catalog now uses the guard and the new conflict regression passed. No readiness scores changed.

The same stale preview reproduced in all three Customer Operations exercises and in Hosting and Domains. A second connection activated the organisation after the first read. All five now reject both preview and apply. The directory, all eleven business exercises and the native Office restore passed locally. Office rejects an unfrozen connection before calling the decoder. Billing and Office restore the caller's lock timeout.

The iMail run initially failed during TestClient cleanup after a denied handshake. The denial tests now await ASGI completion and check for one close frame, the expected code, restored request context and no pending listener. The positive socket still uses TestClient and checks revocation. Twenty repetitions of both cases passed. The iMail rerun passed 108 with two Dovecot skips. Other backend suites passed 211 with 69 Accounting database skips. Both login modes passed 196 audience checks each, including MFA when enabled. All 27 local restore exercises, ten API scope exercises, three package and fourteen architecture tests passed. Starlette still warns about TestClient's HTTP dependency.

## Phases 70 and 71 · Hosted mailbox recovery and Accounting readers

The new hosted iMail rehearsal passed with two disposable ownership databases, a 128 KiB attachment, a late failure, concurrent insert and replay, and owner drift on both sides. Five additional local Maildir tests passed. The local iMail run passed 113 tests with two Dovecot skips. The shared mailbox projection also passed the hosted Office rehearsal. The Dovecot test now exercises both archive formats and requires exact-head CI verification.

Two new journal regression cases reproduced missing reader coverage. All eight journal evidence tests passed after expanding restricted verification to every approved grant and separate revoked subjects. Accounting ran 106 tests locally with 69 database skips. Check the PostgreSQL job for the revoked-only policy fault and performance. All 13 non-Accounting native and 14 common recovery exercises passed locally. The target remains 152 per product.

### Maildir dependency correction

At c32fe1c the boundaries job rejected a direct cryptography import in the new test and skipped dependent jobs. Both diagnostics reproduced locally. The fixture now generates its disposable archive keys with the standard library, as in test_standalone, and uses the product archive interface. The unchanged Python rules returned zero findings over 364 local product backend files. All five new cases passed. The full local iMail rerun passed 113 with two Dovecot skips. Verify every workflow against the corrected head.

## Phases 70 and 71 · Tenant support assignment and recovery

All 16 workflows and 20 architecture jobs passed at [fdef6e7](https://github.com/ithute-stak/ithute/commit/fdef6e7d72c40d4774ae7a3b4b180c413987b8a0). The corrected import passed the dependency rules. The host backend reported 1,168 passes and three warnings. Both Dovecot cases ran, including the Maildir reopen. The separate persistence and identity groups ran 10 and 20 tests respectively. Accounting ran 106 PostgreSQL tests. Its restricted-role check reconciled 205 of 208 companies, identified one with no memberships and two with inactive memberships only, and rejected the injected revoked-reader leak.

Customer Operations now offers an explicit review and claim for verified staff owners. Four synthetic product logins reviewed the same ticket. One succeeded, three received 409 and one audit ID survived a separate business-schema restore. The fixture first forced a deferred audit failure and checked that neither an assignment nor a receipt survived. The first local trigger definition had an invalid SQL delimiter. The corrected fixture ran to completion. It also rejected replay, a foreign tenant, source sessions on the restored store and signed-out sessions. Historical staff mappings and backend integration with a trusted customer directory remain outstanding.

All 14 Customer Operations backend cases passed locally. Across shared and product suites, 328 cases passed with 69 Accounting database skips and two Dovecot skips. The local image lacks btree_gist, Dovecot and the Flutter SDK. Starlette warned about TestClient's httpx dependency. Both 196-pair audience matrices, all 14 MFA flows with simulated SSO, 13 native and 14 common recovery checks, ten provider isolation fixtures, 14 architecture unit tests and three packaging tests passed. Both orders of the [workflow timings](PERFORMANCE.md) completed. The four new widget cases and full branch CI still require verification at the new commit. No scores changed.

### Customer Operations editing regression

At 7477091, 15 of 16 workflows and 19 of 20 architecture jobs passed. The Customer Operations Flutter test checked the old widget tree after editing the number. Advance one frame before the unchanged absence check and also require the priority preview to disappear. A second case switches between two valid numbers and requires a fresh review before saving only the second. Verify both in CI because Flutter is unavailable locally.

## Phases 70 and 71 · Support authors and restore visibility

At 2472a77 all 16 workflows and 20 architecture jobs passed. The host backend reported 1,168 passes and three warnings. Customer Operations passed 14 backend and 10 Flutter cases, including both number edits. The original thread actor set accepted swapped assignment and a customer-authored internal note. The v2 rehearsal bound the creator, active membership, assignee and individual authors to approved IDs. A third actor remained distinct, with concurrent grants blocked during insertion. The two-actor case matched the restored thread. The corresponding historical role evidence is still outstanding.

An unscoped synthetic account row escaped the old Accounting recovery check. The expanded probe passed 25 tables, including membership and same-company audit restrictions. Verify the deliberately widened policies on the restored PostgreSQL fixture in CI. The iMail autocommit case originally surfaced a database lock error. Both comparisons and receipt application now check actual transaction modes first.

Local evidence includes 12 business seed modules, 13 native and 14 common restores, 196 authentication audience pairs per mode and 14 MFA flows. Shared and product suites passed 330 tests with 69 Accounting database and two Dovecot skips. The packaging and architecture tests initially failed to import from the workspace root. Discovery from their individual directories passed all three and 14 cases respectively. Ten provider checks, queue replay and the 364-file backend boundary scan passed. Flutter, btree_gist and Dovecot require CI. Starlette and Redis deprecation notices remain. No score changes.

### Shared sign-in tenant binding

After a password login the shared Flutter view now compares the verified tenant to the submitted tenant before saving the session or showing a workspace. Pasted tokens and SSO continue to use the verified session tenant. The two new widget tests use simulated responses with security disabled and enabled. Verify both in the shared CI job.

## Phases 70 and 71 · Reviewed deliveries, separate Office creators and Billing comparison

The 6ff6127 correction set passed all 16 workflows and 20 architecture jobs, including the two new shared login checks and the restored Accounting role probes. The Accounting portfolio counted 208 companies, 126 journals and 285 lines. The runtime verified 205 companies and 287 active grants before the synthetic revocation. Three companies lacked a current reader. No grant was added to close that gap.

The signed iMail exercise passed on two synthetic restores. It rejected tampered scopes, sender routes and content. Expiry during a write rolled back the receipt. Concurrent signed replays reconciled each hosted and relay job once. Review signatures here do not establish independent transport acceptance. The Office fixture mixed single and separate creators across two tenants, rejected an equivalent permission with a changed role before decryption, and passed rollback, contention and restored comparison. All twelve business mapping modules passed locally.

Billing now compares one meter reading against public plan allowances. Synthetic PostgreSQL tests passed for tenant differences, hidden and retired plans, hard caps, missing rates, five meter failures, bad catalog data and concurrent comparison without additional usage snapshots. The three new Flutter tests require CI. No subscription or payment action is exposed by this endpoint.

Local rerun for the combined changes passed 330 shared and product tests with 69 Accounting database skips and two Dovecot skips, 13 native and 14 common restores, 14 architecture and three packaging tests, two session tests, ten provider checks, both 196-pair audience matrices, 14 MFA flows and isolated security regressions. Flutter, btree_gist and Dovecot still require exact-head CI. Starlette and Redis deprecation warnings remain.

## Phase 71 ownership checks and discovery correction

At 32c9dbd the architecture boundary job failed when discovery imported optional iMail dependencies. The shared, persistence and standalone jobs were skipped. Load the dependencies only when running the receipt rehearsal. Local discovery with `python -S -m unittest discover -s scripts/independence` passed three tests, architecture discovery passed 14 and the explicit hosted and relay restore passed again. Run the explicit rehearsal separately because discovery alone does not exercise PostgreSQL.

A competing product insert succeeded in both original disposable order and project transactions. Both now reject it while the caller decides whether to commit. Explicit Domains and Hosting tests passed ownership schema faults, wrong product, caller rollback, concurrent replay and restored replay. No activation, registrar requests or infrastructure work occurred.

Local synthetic measurements at 32c9dbd covered 84 overlapping tenant logins (maximum 1079.96 ms) and 1,960 workflow reads across 14 products. Maximum per-product p95 was 44.81 ms serial and 325.09 ms in parallel in forward order, 52.11 ms and 135.70 ms in reverse. Reproduce with scripts.independence.measure_tenant_sessions and scripts.independence.measure_workflows with and without --reverse. Other local rehearsals overlapped. These small fixtures do not establish service targets.

## Phase 71 product ownership during offline imports

All 16 workflows and 20 architecture jobs passed at 02df523. That includes the six Billing widgets, both 196-pair audiences, 14 MFA flows, 1,168 backend tests with three warnings, 18 native and 117 Chrome tests. The database-backed Accounting run executed 108 tests. Its restored scope checks covered 205 of 208 companies with 287 active grants. Three companies had no active reader.

A second disposable connection could insert another deployment during six more import paths. The new checks pin the deployment before checking downstream tables. Run the explicit organisation, billing_plan, delivery, customer_profile, application and support_thread seed tests. The original code accepted all six competing inserts. The changed paths rejected them, including the organisation check on all 14 targets. Linked tickets now stop replay. Customer checks also reject unexpected incoming references, filtered audit history and missing subject uniqueness. No data or rights were changed outside disposable fixtures.

Local verification passed all twelve business-data rehearsals, 13 native restores, 14 common restores, both authentication modes, 14 MFA flows and provider isolation. The shared and product suites passed 330 tests with 69 Accounting database cases and two Dovecot cases skipped locally. The PostgreSQL extension and Dovecot checks require CI. Starlette and Redis deprecations remain.

## Phase 71 corporate chart projection and restricted recovery

The complete legacy account code is the original key. No tenant or account UUID exists on gl_accounts. The adapter now checks the reviewed company and code-to-UUID mapping against a frozen, unused corporate chart. Its synthetic PostgreSQL projection passed unchanged replay, foreign ownership, conflicting code, extra or inactive account, history, foreign key and row visibility cases. It preserved the original account classifications and matched the audit entries after a dump and restore. Independent evidence of company ownership is still required. See PHASE_71_SEEDS.md.

The restricted Accounting comparison can now validate each reader's accounts against separate company digests. Unit tests reject missing parents, cycles, cross-company parents, stale classifications and incomplete company evidence. The full PostgreSQL job must separately confirm the owner-only stage, rollback and concurrent import, restored audit replay and rejection of a hidden clerk chart. Its btree_gist extension is unavailable in the local fixture.

At 6c9e61e all 16 workflows and 20 architecture jobs passed, including the 1,168 backend regressions, 18 native Flutter and 117 Chrome tests. The local Accounting revision passed 334 shared and product cases with 70 full Accounting cases and two Dovecot cases requiring CI. Thirteen explicit business seed modules, 13 native restores, 14 common restores, both 196-pair authentication modes and isolated security checks passed locally. Deprecation warnings remain.

## Restricted chart correction and offline asset mapping

At 6058d53 all 113 Accounting tests and the two-account restored replay passed. The 213-company comparison verified 208 with active readers, with three unassigned and two inactive-only companies. A subsequent fault injection incorrectly expected owner inventory to accept a restrictive policy. The existing check correctly failed closed. An isolated PostgreSQL policy fixture now passes both denial paths and the clean recheck. Full PostgreSQL suite confirmation is pending. A psycopg connection ResourceWarning appeared in the earlier run.

The disabled Operations server and retired Hardware equipment rehearsal passed locally on separate stores. Both refused all 18 dependent links, ambiguous allocations and active organisations. Concurrent replay, forced audit rollback and comparison after restore passed. The shared primary key check now verifies ordered composite keys too. All eight previously affected seed modules passed locally, including the 14-target organisation race.

All 16 workflows and 20 architecture jobs passed at 05f367ae3e9835f68d180868afea8a6357c057e7, including 18 native and 117 Chrome Flutter tests. The Accounting job in [run 52700773616](https://github.com/ithute-stak/ithute/actions/runs/52700773616) passed all 113 PostgreSQL cases and the subsequent restored clerk policy checks. The chart comparison covered 294 accounts in 213 companies. The journal comparison covered 208 companies with readers and identified five without one. A psycopg connection warning recurred during the purchase tests. A local disposable PostgreSQL case reproduced an open connection when a deferred constraint rejected commit. Closing the dedicated connection independently of transaction exit preserved the exception and closed the connection on all three attempts, a successful read and a caller rollback. The PostgreSQL suite now asserts closure at the existing rejected purchase and in a separate deferred foreign key case. Check CI for recurrence. The backend job passed 1,168 regressions with three warnings. Both 196-pair login matrices and all 14 security flows passed in the persistence job.

## Phase 70 role decision recovery

Local disposable Hardware API tests used two tenants, MFA sign-in, four proposals, two approvals including a withdrawal, one rejection and one cancellation. Read-only recovery rejected both the pending snapshot and a restored copy still granting the withdrawn role, a composite key substitution, duplicate permissions, direct grant drift, missing event protection, membership-version changes, foreign permission scopes and a cross-tenant event. It changed no grants during comparison. The three disposable snapshots excluded credentials and sessions. Both 196-pair checks, all 14 MFA flows, 14 common restores, 13 non-Accounting native restores and 14 explicit business seed modules passed locally. Shared and product suites passed 334 cases with 71 PostgreSQL Accounting and two Dovecot cases skipped locally. Verify them on the new draft SHA. Starlette TestClient and Redis setex deprecation warnings remain.

## Phase 70 role coverage and Phase 71 private mailbox groups

At [e71ac91](https://github.com/ithute-stak/ithute/commit/e71ac91488837321900091656bdbea1b51d1e916) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52707062365) passed. Results included 1,168 backend regressions with three warnings, 18 native Flutter tests, 117 Chrome tests, both 196-pair login runs, and 14 security flows. All 114 PostgreSQL Accounting tests passed including both deferred rejection cases. The connection warning did not recur in that job. Reconciliation covered 294 accounts in 216 companies and 211 companies with readers. Five lacked an active reader.

The explicit role recovery test now accepts `--catalog`. All 14 adapters passed locally. Each used two synthetic tenants, MFA, reviewer separation, grant and withdrawal, session invalidation and three restored copies. The test rejects a previously valid role after withdrawal, detects permission and version drift and checks that the unrelated tenant retains access. Credentials and sessions are excluded from those snapshots. Actual historical role policy and external authority are unresolved.

The [grouped Maildir rehearsal](PHASE_71_SEEDS.md#one-tenant-with-multiple-approved-maildirs) checked two homes, four messages and eight files locally. It verified owner dependencies, concurrent replay, rejection of one incomplete mailbox, suspension during staging and a same-size attachment change with the original timestamp. Both single-owner iMail and encrypted Office exercises passed after sharing the mailbox authority checks. The group exercise also passed with neither the Office nor the Identity package importable, using single-creator approvals. The local run passed 15 business seed modules, 13 native and 14 common restores, 334 shared and product test cases, 14 architecture cases, three packaging tests and two session cases. The 71 Accounting integration and two Dovecot cases skipped locally require separate CI confirmation on the new SHA. The two slower [overlapping sign-ins](PERFORMANCE.md) remain flagged. No readiness increase or production action.

## Per-product 99% requirement

The [extension baseline](https://github.com/ithute-stak/ithute/commit/d5c7b5fefecc383e3ea16bb944a66670859d5f0d) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52708776630). The original 152-point milestone remains in the earlier evidence. Completion now requires at least 159 of 160 whole points for each product. The 224 individual scores remain unchanged.

Local unittest discovery passed 14 architecture, three packaging and three readiness tests. The readiness cases cover 152, 158, 159 and 160 with all other products at full marks, plus inconsistent summaries and missing or duplicate matrix entries. The current matrix passed the arithmetic check. The separate `python -I scripts/independence/check_readiness.py --require-target` returned 1 with 14 products below 159. The boundaries job discovers the new tests. Review the evidence for each criterion before awarding any points.

## Closed registration history and audit conflicts

[ca4997d](https://github.com/ithute-stak/ithute/commit/ca4997dc82a5442a7a85d0d188f2cc0ca4197f6b) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52713652273). The backend ran 1,168 tests with three warnings. The boundaries job ran 14 architecture, six independence and two session cases. The local login runs covered all 196 audience pairs in each security mode, MFA, revocation and provider failure. All 14 role recovery adapters and the grouped iMail exercise passed locally. The local overlap repeat measured 84 sign-ins and a 961.17 ms peak across products, including 705.19 ms for Customer Operations. Keep the earlier slower observations. No score change.

The [Domains group test](PHASE_71_SEEDS.md#complete-closed-registration-history-v1) reproduced an unrecognised audit action on a selected order being ignored during preview. All actions on that resource now enter conflict checks. The local synthetic PostgreSQL rehearsal rejected mixed owners, partial history, actor drift, ambiguous audits and changed order terms. A second audit failure left zero inserted orders and audits. Concurrent retries inserted two and zero orders respectively. Both IDs and audits reconciled after restore. The original single-order exercise and 11 Domains unit tests passed, along with 14 architecture and six independence tests. The local Starlette TestClient deprecation warning remains. No external authority or live registration was tested.

## Product inbox continuation and explicit acknowledgement

[72e9347](https://github.com/ithute-stak/ithute/commit/72e9347367d961b646a8300bf5556caefb5083db) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52715436063). The local run covered 15 explicit business seed exercises, 13 native and 14 common restores. Local product and shared discovery passed 334 cases with 71 Accounting and two Dovecot skips. The separate CI PostgreSQL job ran all 114 Accounting tests. Backend CI passed 1,168 cases with three warnings.

A local regression reproduced the first 50 notifications repeating on continuation. ProductInbox now uses an account-scoped cursor and rejects ambiguous acknowledgements. The optional shared Flutter panel opens only on request after a local session advertises support. [Verification steps](ISOLATED_OPERATIONS.md#read-earlier-product-notifications) cover close, expiry, paging and uncertain writes. Check the shared Flutter job on the new head for five new widget cases. Flutter was unavailable locally.

All 64 shared backend tests passed locally including six inbox cases. The disposable login checks covered a 51-notice traversal on all 14 adapters with security off and on, both 196-pair runs and 14 simulated MFA flows. The [four-client exercise](PERFORMANCE.md#private-notification-pages-under-concurrent-reads) verified 1,176 pages, 56 denied foreign cursors and 56,056 notice reads. Local Starlette TestClient deprecation remains. No external messages, live accounts or score changes.

## Phases 70 and 71 · Private notification preferences and recovery

Starting head 43ff1c711597048942b16ffd5a34ff4711893e6d passed 16 workflows and all 20 architecture jobs in [run 52717088445](https://github.com/ithute-stak/ithute/actions/runs/52717088445). The shared session now exposes the existing scoped preference API. It clears an uncertain preference and requires a fresh read before another write. The new Flutter cases cover keyboard activation at 320 pixels, foreign or conflicting replies, repeat clicks and clearing a session during a pending change. Verify them in the new shared job. Flutter is unavailable locally.

Run `python -m scripts.independence.test_notice_seed` for the explicit insert-only mapping. Local synthetic tests across 14 product stores checked two competing imports, exact replay, outer rollback, read markers, owner drift, disabled preferences and restored suppression. An injected rejection during the initial driver pipeline emitted a cleanup warning. Bounded inserts replaced that pipeline. A separate 501-event case rejected the final batch without retaining the first 500 events or the preference and refused matching corruption in both copies. Both local login modes passed authenticated preference changes and 196 audience checks each. The secured run also passed 14 simulated SSO MFA flows. Local backend discovery passed 338 cases with 71 Accounting and two Dovecot skips. All 14 common and 13 native recovery exercises passed. The separate native Accounting exercise needs btree_gist. The 15 other non-directory seed modules passed locally. Keep Starlette TestClient and Redis deprecation warnings visible. No production transfer, automatic import or score change.

## Phases 70 and 71 · Hosting after restore

All 16 workflows and 20 architecture jobs passed on [f0e85396737f1f75d5bd33cd957992ba3755caf3](https://github.com/ithute-stak/ithute/actions/runs/52726322318). The regression included both 196-pair login checks, 14 SSO MFA cases, 1,168 backend tests with three warnings, 18 native and 117 Chrome frontend tests. The readiness regression now exercises each of 14 products at 152, 158, 159 and 160 points with all others at 160. All 56 synthetic combinations passed. The real completion gate remains unmet for every product.

Before the correction a manager could reconfigure an unplaced suspended record and obtain a preview for a placed project on a disabled package. Both negative tests returned 200. The standalone service now refreshes the locked record, checks the existing package and domain before resumption or preview, and requires a configured placement for new linked database requests. Existing host composition can omit the optional update check. No changes to account grants, data definitions, billing records or deployment agents.

All 11 local Hosting backend tests passed, including package and domain outages. Three independent runs of `scripts/regression/hosting.py` passed the PostgreSQL race, tenant, audit and receipt checks. The [suspended record drill](ISOLATED_OPERATIONS.md#verify-developer-registration-and-suspended-hosting-records) blocked four manager actions and a competing row lock after restore. The separate native Hosting restore passed five tables and 13 rows. The local repeat passed 341 backend tests with the same 73 skips, both login modes, the security harness, 14 common and 13 native restores. Verify CI against the new SHA before continuing. Synthetic placement and plan evidence cannot authorise operational activation.

## Phase 71 · Disabled Developer client

The preceding [9dfda9a020baf755c7a144ec1762683fabe6d647](https://github.com/ithute-stak/ithute/actions/runs/52727783358) passed 16 workflows and 20 architecture jobs. The local repeat for this change passed 341 backend cases with 73 skips, 16 explicit seed modules excluding the separately exercised directory and inbox, and 20 architecture and independence unit tests. Check the new exact SHA separately.

The [offline Developer mapping](PHASE_71_SEEDS.md#disabled-developer-client-v1) requires a separate membership decision and forbids activation. Disposable PostgreSQL tests rejected ambiguous owners, multiple products, mismatched scopes, linked webhooks, schema drift, concurrent activation and changed audit evidence. Two competing applies inserted one disabled client and one audit. An injected audit failure rolled back the client. Restore and exact replay preserved the original IDs and created no key, grant or subscription. The 11 Developer backend tests, native six-table restore and isolated Developer concurrency harness passed locally. The first negative test fixture used an unescaped JSON colon interpreted as a bind parameter. Corrected the fixture and repeated the exercise.

[The performance repeat](PERFORMANCE.md#paired-local-samples-through-9dfda9a) covers 14 workflows in both orders, four-client inbox reads and concurrent logins. These are synthetic measurements. No score or production state changed.

## Phase 70 · Operations after an interrupted acknowledgement

The starting draft at 52a7be510d6ffe4dcc9a014d8e3519971359603d passed all 16 workflows and 20 architecture jobs. Two new local tests initially returned 404. After adding the scoped status query all 15 Operations backend tests passed. The PostgreSQL [recovery exercise](ISOLATED_OPERATIONS.md#verify-an-operations-acknowledgement-after-restore) matched six tables and 20 rows. It checked a single acknowledgement under contention, read-only checks during an observation outage and the same stored status after restore. The new local login drill passed with and without MFA, including cancelled licensing and revocation. Starlette warned about the deprecated TestClient transport. The UI adds a keyboard status check after confirmation, conflict or a lost reply. Verify its narrow-screen tests on the exact draft revision. Human accessibility review and independent incident history remain open.

## Phase 70 · Hardware incident status and licence changes

All 16 workflows and all 20 architecture jobs passed on f52c1c6e6a8b2e03fc483b0d44e28b264b47effb. The Operations job passed 15 backend and 16 Flutter cases. The independent Hardware test initially accepted a saved retirement after the licence lost read access. Both reviewed confirmations now enforce the current read entitlement. The new scoped status read reconciles the stored acknowledgement against the incident and actor in a single snapshot. A mismatched actor is refused. A simulated change of severity requires a fresh review. The existing direct management endpoints retain their contracts.

All 13 Hardware backend cases passed locally. The separate [two-account session test](ISOLATED_OPERATIONS.md#review-an-open-hardware-incident) verified current licensing, status during an outage, independent sign-out and one actor-bound acknowledgement. Four competing confirmations produced one success and three conflicts. The native PostgreSQL exercise compared five tables and 12 rows after restore and checked the resolved incident on retired equipment. Starlette's TestClient deprecation warning remains. Check the Flutter cases on the draft revision. Historical evidence, live directory acceptance and assistive technology review remain open.

## Phase 70 · Keyboard correction and uncertain delivery saves

Business Documents now focuses Edit details before the first save and returns to review on Escape without clearing the draft. A malformed revision or lost receipt keeps the original request and focuses the warning. A retry remains explicit. The local 12 backend cases, four-writer creation check, seven-table restore with 35 rows and separate delivery import replay and rollback passed. Verify the new keyboard tests in CI. No live deliveries, financial activity or score changes.

## Hardware regression correction

The architecture boundary job on 914f981 rejected a direct import of shared licensing internals from a product test. Dependent jobs were skipped. The unchanged Python import checker reproduced the error locally and then passed across 377 available sources. The product test now supplies the public permission check while the PostgreSQL integration runs both denials against ProductLicenses, followed by concurrent confirmation with valid permissions. The local 13 Hardware cases, two-user session test and native five-table restore passed again. Require fresh workflow results on the corrected head.

## Phase 70 Mail Operations decision lookup and Phase 71 restored evidence

At [86a7bba](https://github.com/ithute-stak/ithute/commit/86a7bba4c83c0c06e78ff7dd5f91c2164aaa215f) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52736457000) passed after the 914f981 import correction. The Hardware job passed 13 backend and 30 widget tests. The persistence job enforced both licence denials. Operations passed 15 backend and 16 widget cases. Business Documents passed 12 backend and 19 widget cases. Accounting passed 114 cases against PostgreSQL and the restricted restore. The full backend regression recorded 1,168 passes with three warnings. The main Flutter regression passed 18 native and 117 browser cases. The local seed runs covered 16 mapping modules plus notification imports across 14 products. These are synthetic exercises.

Mail Operations now retains the snapshot, item and action after an uncertain decision so a separate reviewer can read the saved outcome without dispatch or another write. Before implementation the new test returned 404. The 13 local backend tests passed after the change. Four simultaneous offline reads agreed. Duplicate or backdated decisions were refused. A nine-table, 14-row restore passed, and a separate interrupted-restore test checked both decisions before replay. Two local accounts verified feature withdrawal, expiry and logout. Require CI on this change for keyboard and malformed-reply coverage. Live queue outcomes and historical source authority remain unverified.

## Phase 70 Domains order review and isolated recovery

[011773c](https://github.com/ithute-stak/ithute/commit/011773c59a262e6791be4b75e7dc784207224915) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52738412195). Mail Operations passed 13 backend and 12 Flutter tests including keyboard recovery. The PostgreSQL job confirmed concurrent offline reads and rejected damaged decisions. The separate two-account drill passed again locally, with p95 134.35 ms on the second 40-read sample. The three backend warnings and the lightweight test exclusions remain visible. The dedicated Accounting PostgreSQL, restore and iMail persistence jobs passed.

Domains previously fetched full order and claim lists and loaded zone contents to count draft records. The new lookup reads only the requested name in the authorised tenant. A single statement returns up to eight recent orders with the total, independent claim status and an unpublished draft count when eligible. Existing APIs remain available. Two new tests initially hit 404. Fourteen backend cases then passed, including malformed older orders outside the visible eight and missing verification evidence. Concurrent reads during competing draft edits and the simulated subscription outage passed. The native eight-table restore matched 23 rows. The closed registration rehearsal passed again with two order IDs, audit rollback, ownership checks and replay. The separate 1,024-order test restored only product data and used a distinct local authentication database. No historical owner was activated. Check Flutter and workflow outcomes on the new head. Actual ownership evidence and independent acceptance remain open.

## Phase 70 Billing trial boundaries and restore checks

[ca489e7](https://github.com/ithute-stak/ithute/commit/ca489e7dd3bc1afec365d1ae702681ad8cf13666) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52740011899). The Domains checks included 14 backend and 12 Flutter tests plus the provider outage and competing draft edits on PostgreSQL. The backend regression passed 1,168 cases with three warnings. The authentication job passed both sets of 196 audience checks and 14 independent security and SSO MFA flows.

An expired trial allowed a metered mailbox 30 days past the end of its stored period. The policy now checks the trial interval before allowing either included or metered capacity. The status and dates remain unchanged. The shared host adapter consumes the same decision function. Seven local unit tests passed, including a UTC boundary after a SQLite reload and the distinct past-due grace rule. The initial PostgreSQL test compared the race helper's list with a tuple. After correcting that assertion, both readers denied all nine resources and returned unchanged tenant summaries. The native five-table restore confirmed the start, expiry and current-time results again. No checkout, renewal, communications or real financial activity. Verify the new code in CI and keep independent approval of historical terms and dates open.

### Billing trial review during meter outages

The preceding draft head `3d57b7f6451c11888f7ba41f6b12bce3192e9130` passed 16 workflows and all 20 Product architecture jobs. This increment reuses the entitlement time rule in a tenant-scoped trial read. The signed-in panel shows UTC boundaries, distinguishes absent and non-trial subscriptions and clears stale information before a retry. No changes to payment grace, enrolment, provider configuration or historical scores.

Nine local Billing tests passed. Concurrent reads with the meter unavailable, foreign-tenant rejection and native restore (five tables, 20 fixture rows) passed on disposable PostgreSQL. The separate signed-in exercise passed with MFA both enabled and disabled. Verify the new Flutter cases and full regressions against this change's own SHA. Operator assistive-technology validation and independent plan administration remain open.

## Phase 71 Multiple disabled Developer clients for one owner

[752ebef](https://github.com/ithute-stak/ithute/commit/752ebef1c304c870f1bfd246f1ebd718b79ba3fd) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52744248322). Nine Billing backend and ten Flutter cases passed along with concurrent meter outage checks. The host suite passed 1,168 tests with three warnings. Native and Chrome regressions passed 18 and 117 tests. The initial Accounting and iMail runs skipped 71 and 32 service-dependent tests respectively. Separate CI jobs exercised PostgreSQL, restricted Accounting recovery, Redis and disposable Dovecot. Local authentication passed 196 audience checks per security mode. Common restores passed for 14 products and native restores for 13 locally. The local PostgreSQL installation lacks the btree_gist extension needed for Accounting.

One reviewed Developer client did not cover sibling records. The [owner inventory rehearsal](PHASE_71_SEEDS.md#complete-disabled-client-inventory-for-one-owner-v1) checks all source IDs before filtering, refuses partial targets and writes the full set under one savepoint. A negative case exposed a preview accepting mixed audit operators. Preview and replay now both reject that case. Running `python -m scripts.independence.test_developer_client_seed` with only Developer and shared sources passed for a single client and a two-client owner. The race inserted two rows once. A forced second audit failure left zero clients and zero audit rows. After restore, both clients matched with zero inserts. Eleven Developer unit tests and the isolated approval and quota regressions passed locally. Verify the new head separately.

[Two workflow orders](PERFORMANCE.md#workflow-repeat-at-752ebef) covered all products. Keep the Accounting variance and earlier timing exceptions open. No ownership proof, grants or score increases follow from the synthetic evidence.

## Phase 70 Operator browser verification and keyboard sign-in

[The Developer inventory revision](https://github.com/ithute-stak/ithute/commit/b6f3915b9250e12974f9164c90e87ac0f3e02c96) passed 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52746086256). Previous native-only widget checks for eleven products left a gap against criterion 14. Run their complete standalone Flutter test directories in Chrome as well as on the native test runner. Retain the dedicated iMail, Office and Accounting browser suites.

In the shared sign-in screen, submitting the password now moves focus to the optional authenticator field when security is enabled. Without that field it still submits immediately. A 320-pixel test exercises both paths, preserves a leading zero in the code and checks a single request, session verification and sign-out with simulated responses. Local Dart syntax, workflow selection, architecture and readiness checks passed. Record actual browser and native results only after checking the new SHA. No score change pending that review.

## Phase 70 Browser response integrity and sign-in recovery

The [b78cc48 run](https://github.com/ithute-stak/ithute/actions/runs/52750373325) passed 1,168 host cases with three warnings, 18 native and 117 Chrome host tests, 64 shared backend cases, 44 native shared cases and both new shared Chrome cases. Nine of eleven newly covered products passed both platforms. The delivery receipt and domain order accepted ambiguous decimal fields on Chrome. The correction checks integer-only responses for the two exact routes before displaying success. Keep uncertain delivery requests available for deliberate retry. Failed local sign-ins restore the same product's login choices and identifiers only, clearing the password and authenticator code.

The isolated local reruns passed 354 shared and product backend cases, with 71 Accounting PostgreSQL and two iMail Dovecot cases skipped locally. The first local run lacked the Accounting contract and used an incomplete disposable Redis URL. Reruns used the repository contract and the isolated instance's own connection settings. The PostgreSQL suite passed 114 cases in CI. Both authentication modes checked all 196 audience pairs each. Local role approval, scope, provider isolation, restored ticket assignment and queue decision replay also passed. The local harness emitted a Starlette test client deprecation warning. No local Flutter SDK was available. Check both Flutter platforms and all workflows on the correction before updating the evidence matrix.

## Phase 70 Accounting directory isolation and reviewed browser evidence

At [89a0dad](https://github.com/ithute-stak/ithute/commit/89a0dadb1acff2c1ad8b178c3e9d25a63b0151d7) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52751705949) passed. The eleven additional standalone suites passed 142 product-specific widget tests on each platform. The shared login suite also passed all eight Chrome cases, including both security modes, failed requests and cross-product cancellation. The focused browser tests exercise the same product screens and interactions as the native tests. This meets the existing 8-point description for criterion 14. The earlier 7-point rating reflected narrower native coverage. iMail, Accounting and Office already held 8 and remain unchanged. No other criterion changed. Simulated responses do not establish live delivery, manual accessibility or device acceptance. See [per-product job links](READINESS.md#browser-evidence-at-89a0dad). The preceding b78cc48 run finished with 14 passing workflows, one architecture failure and one cancelled security workflow. The successful replacement run covers both. Local checks at 89a0dad passed 14 role recovery drills, 14 common restores and 13 product restores comparing 95 tables and 433 synthetic rows in total. The separate Accounting PostgreSQL job passed 114 tests.

Changing the Accounting directory now discards the existing company selector and pending results. Duplicate company IDs, changed selection metadata and duplicate account codes fail closed. A scoped operator can search by code, name or type and page through 20 accounts at a time. The new narrow test checks a 21-account chart and access withdrawal. The job summary now computes both gaps from the reviewed matrix. The persistence job adds five [offline rehearsals](PHASE_71_SEEDS.md#repeatable-offline-evidence-in-the-architecture-job). These changes need their own exact-revision checks.

## Phase 70 Repeated product loads and scoped Accounting access

At [7ffe272](https://github.com/ithute-stak/ithute/commit/7ffe272142e361efc50b413b1946bf4dc9acb790) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52753553003) passed. The Accounting suite passed 19 native and 19 Chrome checks, including directory replacement during a pending response, lost access during refresh and a 21-account filter. All 114 PostgreSQL tests passed. The new offline checks passed chart mapping, two-owner Office recovery, separate domain and mailbox approvals, two Maildirs and disconnected queue recovery. The draft summary reports the two point gaps from the current matrix.

The static Accounting directory now indexes exact subject and canonical tenant ID instead of scanning every configured grant. Existing credential checks and database verification remain in place. See the [performance record](PERFORMANCE.md#extended-product-reads-and-accounting-directory-review) for both extended runs, 12,040 timed reads and the separate 2,048-member sample. Test the new head against PostgreSQL and the full regression suite before relying on these changes.

## Phase 71 Domains creator and order reconciliation

At [3a17b84](https://github.com/ithute-stak/ithute/commit/3a17b846b5ada8b1bf334a95f0ee7389c1dd5a7e) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52755392975) passed, including 115 Accounting PostgreSQL tests.

The local [Domains v2 rehearsal](PHASE_71_SEEDS.md#complete-closed-registration-history-v2) preserved three orders across two creators. A second audit failure left zero rows and competing imports inserted three orders in total. The separate signed-in review exercised 1,024 orders, licence denial, logout and 40 restored lookups with four readers (p95 149.44 ms). The fixtures cannot prove historical authority or independent acceptance. Domains remains at 120/160. The architecture persistence job now runs both Domains modules. Verify them against the new commit before crediting CI.

## Phase 70 Cross-tenant sign-in during session expiry

At [717963a](https://github.com/ithute-stak/ithute/commit/717963a6021a99d3419e5b915415584ba8ae7003) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52758005020) passed. The [PostgreSQL job](https://github.com/ithute-stak/ithute/actions/runs/52758005020/job/163292099653) verified the three-order Domains history with two creators, rollback, concurrent import and restore. It also confirmed the 1,024-order review with 40 restored lookups at p95 50.86 ms.

A sign-in on a different tenant timed out when a transaction held an expired session. The shared login now skips busy rows and removes at most 128 expired sessions per issue. The [local regression](PERFORMANCE.md#session-cleanup-under-contention) passed on all 14 product databases with security off and on. Two Hardware logins exceeded two seconds during overlapping tests. All 84 sign-ins in the separate repeat stayed below two seconds. The cause of earlier latency remains open. No performance points changed. Verify the new architecture step at the next exact draft SHA.

## Phase 70 Consistent Hosting usage during cancellation

At [f7ac53c](https://github.com/ithute-stak/ithute/commit/f7ac53c9258dade0b5e5ee93376d3b931e67e84d) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52759739667) passed. The [session expiry checks](https://github.com/ithute-stak/ithute/actions/runs/52759739667/job/163298031302) passed for all 14 product stores with security off and on. Their locked-row logins ranged from 399.72 to 420.06 ms. These samples cannot establish sustained capacity.

Local Hosting checks reproduced a database count and storage discrepancy during cancellation. The [single statement](PERFORMANCE.md#hosting-usage-during-reservation-cancellation) preserved a consistent view during the same race. The new disposable restore matched five tables and 16 rows. The unplaced project still counted toward storage and stayed suspended. Provider reconciliation, independent placement and historical ownership remain open. No points changed. Confirm the new Hosting regression on the next draft SHA.

## Phase 71 Hosting inventory under a single approved plan

At [724c62e](https://github.com/ithute-stak/ithute/commit/724c62eef3df436eea5178d115411306f7a4b1e3) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52761885216) passed. The [PostgreSQL job](https://github.com/ithute-stak/ithute/actions/runs/52761885216/job/163305523773) confirmed consistent Hosting usage across a concurrent cancellation and session cleanup with both security modes on all 14 products.

The local [Hosting capacity rehearsal](PHASE_71_SEEDS.md#hosting-suspended-inventory-v2) staged two projects totalling 1,536 MB, rejected a 1,535 MB limit and rolled back both after a second audit failure. Competing imports inserted two rows in total. Restored replay inserted none. Independent historical authority and provider placement remain unverified. Hosting stays at 120/160. Confirm both Hosting rehearsals on the new SHA in the architecture persistence job.

## Phase 70 iMail acceptance for every scheduled recipient

At [6f7c189](https://github.com/ithute-stak/ithute/commit/6f7c18995b52d8ce2321a5cf3aacbdf0a40c9c51) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52764542217) passed. The [PostgreSQL job](https://github.com/ithute-stak/ithute/actions/runs/52764542217/job/163314732144) confirmed the two-project Hosting inventory, all 11 v1 dependency vetoes, rollback, concurrent import and restored replay.

The local [iMail recipient rehearsal](ISOLATED_OPERATIONS.md#per-recipient-imail-acceptance-v2) checked two primary recipients, one copy and one blind copy for hosted and relay mail. Each route rejected 13 inconsistent or incomplete signed decisions before reconciliation and again on replay. Expiry rolled back the change. Two simultaneous approvals produced one reconciliation and one match. These synthetic results leave provider acceptance, mailbox provenance and delivery unverified. iMail stays at 131/160. Confirm the signed iMail v1 and v2 rehearsals in the persistence job and verify all 16 workflows and 20 architecture jobs on the new SHA.

## Phase 70 Selective Identity session sign-out

At [fd5c8cd](https://github.com/ithute-stak/ithute/commit/fd5c8cd807106a624ea8fa28cf37fcccaa05a1f8) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52766144804) passed. The [iMail persistence job](https://github.com/ithute-stak/ithute/actions/runs/52766144804/job/163320034512) ran both signed approval versions for hosted and relay messages, including incomplete recipient evidence, rollback and replay.

The local [Identity session review](ISOLATED_OPERATIONS.md#verify-the-identity-session-review) preserved the current and unchecked sessions. A concurrent decision based on an outdated list failed after restore. A forced second audit failure in the API test rolled back both selections. The two disposable restores covered nine tables each with 117 Identity and 129 Security rows. Identity remains at 121/160. This expands a local review but adds no external issuer, consent or historical ownership evidence. Verify Identity widget and Chrome coverage, the shared API suite and the restored selection race on the next SHA.

In the local regression, 358 of 431 tests passed. The 73 skips were 71 Accounting PostgreSQL tests needing btree_gist and two iMail tests needing Dovecot. The isolated suite also passed 196 audience checks, session and API scope checks, 14 architecture tests and eight independence tests. The first staged shared run lacked the errors contract. Restoring the draft fixture and repeating all 66 shared tests resolved that setup error. Check the Accounting PostgreSQL and Dovecot jobs separately on the new SHA. Local Dart syntax checks do not cover widget behaviour.

## Phase 70 Role configuration after restore

At [a84bbdd](https://github.com/ithute-stak/ithute/commit/a84bbdd346bee98fe204aa55c62dbd4f436c5ad1) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52768776273) passed. [Identity](https://github.com/ithute-stak/ithute/actions/runs/52768776273/job/163329169764) passed the native Flutter and Chrome selection tests, including a narrow screen, matching device details and a mismatched receipt. The [shared API job](https://github.com/ithute-stak/ithute/actions/runs/52768776273/job/163329169239) passed 66 tests. The [Accounting PostgreSQL run](https://github.com/ithute-stak/ithute/actions/runs/52768776273/job/163329169637) exercised all 115 tests. The [backend job](https://github.com/ithute-stak/ithute/actions/runs/52768776273/job/163327872593) recorded 1,168 passes with three warnings and ran both offline Dovecot cases. Locally the [two-tenant repeat](PERFORMANCE.md#concurrent-tenant-repeat-at-a84bbdd) passed 84 login checks. Sixteen additional independent drills passed, including restored order review, queue decisions, ticket assignment, encrypted Office ownership and restricted Accounting visibility. The local TestClient emitted an HTTP client deprecation warning.

The [policy recovery rehearsal](ISOLATED_OPERATIONS.md#verify-the-restored-role-catalog) checked all 14 product adapters locally against separate pending, granted and withdrawn snapshots. Both copies must match an independent revision and role catalog even when an added role was never assigned. A configuration change during review failed. This covers one synthetic policy version. Historical authority, policy transitions and independent operator acceptance remain open. No criterion changed. Verify the new policy checks on all 14 adapters in the persistence job, then check every workflow and architecture job against the new head.

## Phase 70 Billing plan drafts

At [9e3058c](https://github.com/ithute-stak/ithute/commit/9e3058cbcf8d056298f0cb4230454041e039e506) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52770676559) passed. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52770676559/job/163335361926) confirmed role recovery and catalog drift checks for all 14 adapters.

The [Billing draft rehearsal](ISOLATED_OPERATIONS.md#review-a-billing-plan-draft) passed locally with MFA disabled and enabled. Two concurrent choices created one revision. A stale price, changed usage, mismatched operator, different tenant and missing entitlement each blocked a save. An injected write failure left the first revision intact. A Billing-only restore preserved the second revision and allowed withdrawal with the meter offline. The draft API left subscriptions, plans, usage snapshots, invoices and payment events untouched. Billing stays at 123/160 pending independent review. Verify the Billing draft, trial, Flutter and Chrome cases on the new SHA and confirm 16 workflows and 20 architecture jobs.

The [bc65bcc architecture run](https://github.com/ithute-stak/ithute/actions/runs/52773701038) stopped at the boundary check. SQLAlchemy imports in the new plan draft module prevented the shared, persistence and standalone jobs from running. Draft transactions, catalog row locks and revision inserts now belong to Billing's database adapter. The package and source checks passed locally with the original boundary rule. Verify the corrected SHA for all 16 workflows and 20 architecture jobs, including the previously skipped Billing and persistence tests.

## Phase 71 paired Billing history and Phase 70 verification

At [abbcb89](https://github.com/ithute-stak/ithute/commit/abbcb89493a036e2cc4b84152d2c6ded36998d42) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52774553366) passed. The [Billing job](https://github.com/ithute-stak/ithute/actions/runs/52774553366/job/163348851076) passed 18 native and 18 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52774553366/job/163348850396) covered trial expiry and draft recovery. This clears the bc65bcc boundary failure with the original rule intact. The host regression reported 1,168 passes and three warnings. The shared suite passed 66 tests and the frontend regression passed 18 native and 117 Chrome tests. Local shared and product suites ran 431 cases with 358 passes and 73 local skips for Accounting and iMail. CI ran the separate PostgreSQL and Dovecot suites. See the [12,040 read observations](PERFORMANCE.md#sustained-workflow-repeat-at-abbcb89) for timing limitations.

The new [paired Billing rehearsal](PHASE_71_SEEDS.md#billing-closed-subscription-and-usage-v2) passed locally. Two concurrent imports wrote two rows in total. A failed second insert and failed reconciliation each rolled back both changes. Invoices belonging to other tenants but referencing either original ID blocked import. After restore, replay matched both rows, wrote neither and the cancelled subscription still denied access. Retain the scores pending independent review of the source pairing, full plan administration and meter authority. The persistence job now runs both isolated v1 checks and the paired v2 case. Verify these on the new head separately.

## Phase 71 Customer Operations rejected applications

At [15d3a00](https://github.com/ithute-stak/ithute/commit/15d3a006acddbabdc051b53d5d895371544ee7c3) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52776563511) passed. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52776563511/job/163355554095) verified the separate Billing histories and the new paired final reading, including rollback, replay and restore. The local repeat covered customer profiles, pending applications, assigned support threads, asset records, delivery notes, disabled clients, Maildir history and private inboxes for all 14 products.

The [rejected application rehearsal](PHASE_71_SEEDS.md#customer-operations-rejected-application-v1) preserved both source event IDs and the reviewer separately from the operator. Synthetic conflicts, a failed audit insert, two concurrent writers, a stale target and a separate restore passed locally. No trial, notification or access was created. This does not establish historical reviewer authority or cover approved applications. Verify the four Customer Operations modules in CI against the new SHA. Keep all existing scores.

## Phase 70 Developer client review and Phase 71 Office key change

At [ab01641](https://github.com/ithute-stak/ithute/commit/ab016415a543060ee43c0435b9ac568f497a7a2b) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52778732125) passed. The [persistence log](https://github.com/ithute-stak/ithute/actions/runs/52778732125/job/163362620236) confirmed the four Customer Operations rehearsals, both Billing paths and tenant session checks with security off and on. Host regressions passed 1,168 tests with three warnings. Frontend regressions passed 18 native and 117 Chrome tests. Local shared and product suites passed 358 tests and skipped 71 Accounting and two iMail tests. Their separate PostgreSQL and Dovecot jobs passed in CI.

The local [Developer client review](../../products/developer/README.md#review-and-disable-a-local-client) passed 14 backend cases and a PostgreSQL race. A failed audit rolled back both the client and webhook change. A second submission conflicted and a fresh read confirmed the first result during a simulated policy outage. The [Office key change](PHASE_71_SEEDS.md#office-key-change-rehearsal) reopened seven retained revisions across three formats and two owners using an isolated replacement key. It rejected stale seals, wrong keys and conflicting copies. The original and hosted Office drills still passed. Keep both ratings unchanged pending broader workflow, historical authority and key custody evidence. The first new presentation fixture omitted its required empty cell map. Correcting the fixture preserved the validator. Verify both Flutter platforms and the complete new revision in CI.

## Phase 71 Identity recovery after withdrawal

At [12991f8](https://github.com/ithute-stak/ithute/commit/12991f8798e832150a4f56b1522fd4412f5add74) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52781851828) passed. [Developer](https://github.com/ithute-stak/ithute/actions/runs/52781851828/job/163373237025) passed 14 backend, 21 native and 21 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52781851828/job/163373236622) verified reviewed client disablement and the Office key change with two owners, three formats and seven revisions. Local regression ran 434 shared and product cases with 361 passes and 73 local skips for Accounting and iMail. The separate session, tenant, provider and both 196-pair authentication checks passed.

The new [Identity history comparison](ISOLATED_OPERATIONS.md#identity-links-after-restore) passed locally across all 14 product login stores. One tenant withdrew a link while another retained the same issuer subject. An old snapshot and two identically incorrect copies failed review. A separate restored copy refused the withdrawn binding and still accepted the other tenant's simulated issuer. No password was copied. The original fixture retained its local sign-in. Historical consent and external issuer authority remain unverified. Verify the Identity recovery step on the new head. Preserve the original rollout restrictions and scores.

## Phase 70 Domains address drafts

At [b786def](https://github.com/ithute-stak/ithute/commit/b786defda50dd2644c3f313775659dfcef082f5c) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52783994309) passed. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52783994309/job/163380767787) verified Identity withdrawal, stale restores and the unaffected tenant across all 14 login stores. The [two-tenant repeat](PERFORMANCE.md#two-tenant-repeat-at-b786def) completed 84 sign-ins in isolation. Keep the earlier contention flags.

The [standalone Domains editor](../../products/domains/README.md#add-a-draft-ipv4-address-set) can review and insert a new IPv4 set for a verified managed claim, then check the stored values after an uncertain reply. The local run passed 17 backend tests, the PostgreSQL regression, the closed order rehearsal, 40 concurrent lookups across 1,024 orders and the [draft race and restore](ISOLATED_OPERATIONS.md#domains-address-drafts). Verify native and Chrome behavior and the new persistence step on this revision. Keep claim provenance, renewal and registrar evidence open.

## Phase 70 Hosting cancellation integrity

At [34c6c8f](https://github.com/ithute-stak/ithute/commit/34c6c8f8c496297c5e794fd9d380e138b139ab49) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52787845108) passed. [Domains](https://github.com/ithute-stak/ithute/actions/runs/52787845108/job/163393918943) passed 17 backend, 17 native and 17 Chrome tests. The [persistence drill](https://github.com/ithute-stak/ithute/actions/runs/52787845108/job/163393918321) passed competing address inserts, readback, audit and restore. The earlier Domains job at [ebae8cd](https://github.com/ithute-stak/ithute/actions/runs/52787098348/job/163391778712) stopped at three duplicate constant keys in a test fixture. Separating common fields from before and after values resolved that failure. The repeat retained all assertions. It also passed 1,168 backend cases with three warnings, 18 native and 117 browser regression cases, both sets of 196 product audience checks and the separate PostgreSQL Accounting and Dovecot iMail exercises.

A disposable Hosting restore with a conflicting creation actor accepted cancellation and released quota. After the change both competing cancellations returned conflict and left the quota occupied. Locally 13 backend cases, the PostgreSQL race regression, the [two-copy recovery exercise](ISOLATED_OPERATIONS.md#hosting-cancellation-after-restore) and both suspended project rehearsals passed. Check these on the new draft SHA. Historical placement authority and live provider reconciliation remain outside this evidence.

## Phase 70 Mail Operations request integrity

At [c216bff](https://github.com/ithute-stak/ithute/commit/c216bffa3a9b0675721dde557d6decc09b54e10f) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52790346461) passed. [Hosting](https://github.com/ithute-stak/ithute/actions/runs/52790346461/job/163402698385) passed 13 backend, seven native and seven Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52790346461/job/163402697556) confirmed conflicting creator denial, retained quota and clean cancellation after restore.

In a synthetic queue the pending list, exact lookup and approval returned success even when the requester differed from the creation audit. All three now return conflict and preserve the original audit. Locally 16 backend tests, the PostgreSQL concurrency regression, [session and recovery drills](ISOLATED_OPERATIONS.md#queue-request-evidence) passed. Verify the branch workflows before advancing. Trusted capture, historical routing authority and transport outcome evidence remain open.

## Phase 70 Hardware directory checks

At [91914e8](https://github.com/ithute-stak/ithute/commit/91914e86af6e20e5409121a1d7c5c3813634121c) all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52792588264) passed. [Mail Operations](https://github.com/ithute-stak/ithute/actions/runs/52792588264/job/163410466677) passed 16 backend, 12 native and 12 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52792588264/job/163410466218) verified competing reviewer denial, rollback and offline replay.

Changing a synthetic directory name while keeping the tenant and server IDs fixed caused retirement review to return a conflict while collection and maintenance still succeeded. Now all three return conflict. The [Hardware repeat](ISOLATED_OPERATIONS.md#hardware-directory-changes) passed 15 backend tests, concurrent maintenance and acknowledgement, a mid-observation reassignment and authenticated outage checks. The separate retired Hardware and disabled Operations import exercise passed 18 dependency vetoes, tenant checks, concurrent replay, audit rollback and restored comparison. Check the exact draft head before continuing. Independent site authority and historical telemetry mapping remain open.

## Phase 70 Billing and Operations sign-in timing

At [090bca2](https://github.com/ithute-stak/ithute/commit/090bca28ecb07990f6e5e859bcca6d956426b0a4) 15 of 16 workflows and 19 of 20 architecture jobs passed. [Hardware](https://github.com/ithute-stak/ithute/actions/runs/52795016242/job/163418631483) passed 15 backend, 30 native and 30 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52795016242/job/163418630704) passed the authenticated Hardware outage exercise, then failed at an MFA login in the Billing draft test.

The failure occurred at 16:52:00 UTC, immediately after a code interval changed. A controlled reproduction with the real local verifier rejected the preceding second's code and accepted the new interval's code. The job did not record the code generation time, so timing remains a possible cause. The [isolated repeat](ISOLATED_OPERATIONS.md#factor-timing-in-disposable-sessions) passed draft, trial and incident recovery with MFA disabled and enabled. The change is confined to tests. Repeat the full workflow on the corrected head.

## Phase 71 reviewed membership and closed registrations

[1af6205](https://github.com/ithute-stak/ithute/commit/1af62058d6e0ba71088d0fb258f4b1eebca02250) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52797247526), including the corrected [Billing MFA repeat](https://github.com/ithute-stak/ithute/actions/runs/52797247526/job/163426662506).

The [inactive owner rehearsal](PHASE_71_SEEDS.md#inactive-member-mappings-v1) checked two synthetic members per product, preserved membership and user IDs, and denied password and simulated SSO access after restore. An initial test discovery failure was corrected by deferring fixture imports. The local Domains repeat staged two reviewed creators and three closed orders. A changed membership ID or a source platform grant stopped the exercise before any order was inserted. Rollback and restored replay passed. Check the new persistence step on the next head. Independent source provenance, SSO consent, authority history and activation remain open.

## Phase 71 original operator on replay

[4c541e3](https://github.com/ithute-stak/ithute/commit/4c541e3c64423091f6f3be19d927cc10acc0f8d0) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52801130325). The [persistence log](https://github.com/ithute-stak/ithute/actions/runs/52801130325/job/163439495577) confirms 28 inactive mappings across 14 products and restored replay of three closed registrations.

At that head, synthetic retries using another operator returned matches for disabled servers, retired equipment, suspended projects, closed registrations, customer profiles, pending and rejected applications and support threads. They inserted no duplicate rows. All seven local [operator retry checks](PHASE_71_SEEDS.md#operator-checks-on-retry) now reject that retry before and after restore. Original-operator replay, audit rollback, the competing inventory retries and a single changed actor among two profile receipts passed. No existing audit row is repaired. Verify the full new head, including the additional inventory step.

## Phase 70 lost retirement confirmation and session cleanup

[17411c4](https://github.com/ithute-stak/ithute/commit/17411c4a44780c1cfa4c3a7a26be1a4b66b13b79) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52803229697). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52803229697/job/163446631978) passed all seven operator replay exercises.

The [Hardware retirement status](ISOLATED_OPERATIONS.md#hardware-retirement-after-a-lost-reply) read checks registration and retirement receipts against a single snapshot. It never repeats a write. Local verification passed 17 backend tests, separate signed-in reader and manager sessions, licence withdrawal, concurrent confirmation and a five-table PostgreSQL restore with 12 rows. Recheck the restored audit ID, status and keyboard flow in CI. Historical equipment custody and physical site evidence remain separate.

The [session exercise](PERFORMANCE.md#expired-session-backlog) now has an optional synthetic backlog. Six successful sign-ins in each of 14 product stores removed 768 expired entries per store while preserving unrelated session boundaries. No cleanup runs outside the disposable exercise.

## Phase 71 hosted Office key changes and recovery

The [hosted key change](PHASE_71_SEEDS.md#hosted-office-key-change-with-authority-review) now checks the same authority projection and mailbox lifetime as unchanged-key staging. Both directories must match before decryption. The replacement approval binds both encrypted histories to the original creator records and capture time. Preview writes nothing. Only an empty disposable target accepts new versions.

Local `python -m scripts.independence.test_office_hosted_seed` passed a shared document ID in two tenants, split and single creator checks, owner and role drift, competing writers, rollback, restore and exact replay. A lost reply to the first post-restore edit yielded just one new revision. Cross-owner and stale writes failed. An old import could not overwrite the newer edit. The separate key-change test passed seven retained revisions in three formats. The native Office restore covered nine synthetic rows. The two-Maildir regression passed four messages and eight files.

The existing persistence job now also runs the [14-product session backlog exercise](PERFORMANCE.md#independent-runner-comparison). Compare runner output with local results before evaluating performance. Independent authority, historical changes, key custody and assistive technology acceptance remain open.

## Phase 70 Accounting runtime permissions on restored stores

The [runtime portfolio review](ISOLATED_OPERATIONS.md#accounting-runtime-permissions-after-restore) now checks effective privileges even on empty tables. It compares direct writes to the approved columns, checks row security and rejects excess creation or delegation rights before inspecting any journals. This is a read-only offline check. The application, migrations, roles and operational grants are unchanged.

Local `python -m scripts.independence.test_accounting_visibility` rejected 13 permission changes and a missing history relation. The first combined run kept row security enabled for the later visibility fixtures. A rollback now isolates the privilege test and all 25 visibility checks pass. Four mocked portfolio tests first lacked the new metadata. They retain their original assertions with complete fixtures. The new regression rejects excessive privileges before selecting a reader. The Accounting unit run passed 45 tests with 71 awaiting the dedicated PostgreSQL runner. The corporate chart projection and restored comparison passed locally.

The disposable Accounting restore script exercises five temporary changes under the restricted login and then checks the original coverage again. Verify its result on the exact commit. Unresolved source authority and historical balances remain separate.

## Phases 70 and 71 · Hosting ownership and Mail Operations history

[be91555](https://github.com/ithute-stak/ithute/commit/be915557413bfce03aad936f422ecb92e1caa31f) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52810712997). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52810712997/job/163472649032) passed 116 tests, rejected five temporary permission changes and restored 216 synthetic companies. It verified 211 companies with approved readers. Three had no memberships and two had only inactive memberships.

- [Hosting v3](PHASE_71_SEEDS.md#hosting-suspended-inventory-v3) uses one frozen snapshot to reconcile the complete reviewed roster and two creators sharing 1,536 MB. The local exercise rejected a 1,535 MB allowance, changed membership IDs, unauthorised actors, partial history and a platform owner. Concurrent runs inserted two projects in total. Restored replay inserted none. Projects stayed suspended. V1, v2, cancellation and the five-table native restore with 16 rows passed.
- [Mail Operations v2](ISOLATED_OPERATIONS.md#complete-mail-operations-queue-review-history) checked complete review and audit inventories in two snapshots. The local test restored two decisions, preserved one pending request, rejected orphaned evidence and rolled back on an audit ID collision. The original decision exercise, two signed-in roles, 16 backend tests and the nine-table native restore with 14 rows passed. No dispatch occurred.
- Reproduce with `python -m scripts.independence.test_hosting_project_seed`, `python -m scripts.independence.test_hosting_cancellation`, `python -m scripts.independence.test_queue_recovery` and `python -m scripts.independence.test_queue_session`. Run `python -m scripts.independence.rehearse --native hosting mail_operations` for the separate native checks. Verify CI against the new head. Historical permission changes, real placement authority and transport outcomes remain unverified.

## Phases 70 and 71 · Repeated canceled registrations

[76bc0e2](https://github.com/ithute-stak/ithute/commit/76bc0e2886f8d3efb7d8b4a8c6a2b755ae385e81) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52815480005). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52815480005/job/163488583833) restored the suspended Hosting inventory with two reviewed creators and Mail Operations history with two decisions and one pending request. Both 196-pair authentication runs passed.

- The [Domains v3 rehearsal](PHASE_71_SEEDS.md#customer-cancellations-v3) matched three canceled orders and six original audit IDs. Two creators requested the same name in sequence. The local test rejected overlapping dates, changed actors, missing events, tenant drift, an existing claim and unreviewed dependencies. A failed audit insert left both stores empty. Two concurrent imports inserted three orders in total and replay after restore inserted none. After restore both attempts rejected a delayed simulated completion with HTTP 409.
- Reproduce with `python -m scripts.independence.test_domain_order_seed`, `python -m scripts.independence.test_domain_review`, `python -m scripts.independence.test_domain_addresses` and `python -m scripts.independence.rehearse --native domains`. The local v1 and v2 tests passed. A separate 1,024-order restore verified read isolation, licence denial and logout. Four readers completed 40 lookups with a p95 of 275.29 ms and a maximum of 290.23 ms. The draft address race, lost reply and outage tests passed. The native restore compared eight tables and 23 rows. The synthetic source does not establish historical grants, registry acceptance or trusted closure chronology. No registrar calls or DNS changes occurred.

## Phase 70 · Identity session status after a lost reply

[4a8c9e8](https://github.com/ithute-stak/ithute/commit/4a8c9e8354bf0200f706a445b811d780414e757e) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52817438881). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52817438881/job/163495204301) confirmed three canceled Domains registrations, two attempts on one name, six original audit records, denial of late fulfillment, rollback, concurrency and replay after restore. The 1,024-order and draft address tests passed.

- The [Identity status check](ISOLATED_OPERATIONS.md#check-identity-sign-out-after-an-interrupted-reply) compares selected devices with the same account's active sessions. The route returns only opaque device IDs and scope after checking the current session and account. The panel distinguishes present sessions from absent ones without attributing the cause. A status check never retries revocation.
- Six focused shared tests passed locally, including an incomplete inventory, the 256-device boundary, foreign tenants, disabled security and repeated reads with one audit event. The disposable Identity restore compared nine tables and 117 rows. Two reads after competing selective revocations agreed on the remaining device. A revoked token and the second tenant were denied. The Security restore compared nine tables and 129 rows.
- Reproduce with `python -m unittest discover -s shared/backend/tests -p test_other_sessions.py` and `python -m scripts.independence.rehearse --native identity security`. The local combined backend repeat passed 375 cases. The lightweight environment skipped 71 Accounting and two iMail cases. The local login matrix passed both 196-pair runs. The new Flutter tests still need native and Chrome execution on this change.

## Phase 70 · Recover a document correction after a lost reply

[d1395fe](https://github.com/ithute-stak/ithute/commit/d1395fe3c21dad90bdafccfc0612b0eb06201118) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52819258752). The [Identity job](https://github.com/ithute-stak/ithute/actions/runs/52819258752/job/163501393618) passed 10 native and 10 Chrome Flutter tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52819258752/job/163501392908) verified the remaining session after selective revocation and both 196-pair authentication runs.

- The [Business Documents revision check](ISOLATED_OPERATIONS.md#check-a-correction-after-a-lost-reply) reads the original document again after a lost or inconsistent save response. Only the next revision with the requested value, matching issuer, party, kind, date and reference counts as a match. A later revision requires a new review even if the value agrees. This comparison does not identify the writer.
- The local disposable restore compared seven tables and 42 rows. Repeated reads matched the complete delivery note and quotation, denied another owner and tenant, rejected a stale revision and left the snapshot unchanged. The five existing encrypted document and PDF checks still ran. The 12 backend tests and the delivery seed rehearsal passed. Reproduce with `python -m scripts.independence.rehearse --native business_documents` and `python -m scripts.independence.test_delivery_seed`. Check the native and Chrome editor tests on this revision.

## Phase 70 · Verify recorded decisions without repeating approval

[c8e1170](https://github.com/ithute-stak/ithute/commit/c8e1170646b32f62da63560acabe9c19d579a948) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52822854935). The [Business Documents job](https://github.com/ithute-stak/ithute/actions/runs/52822854935/job/163514213828) passed 12 backend tests and 25 Flutter tests each on native and Chrome, including keyboard recovery from a lost save reply.

- The [Customer Operations decision check](ISOLATED_OPERATIONS.md#verify-a-customer-operations-decision-after-an-interrupted-reply) requires an independent reviewer with both licensed permissions. A read under the tenant lock reconciles the local application, trial and audit rows. The panel can compare a lost reply with the recorded account, outcome and duration. It discards the rejection text and never repeats the decision.
- The 16 local Customer Operations tests passed, including missing permissions, licence denial, missing or changed trials, a different reviewer and duplicate or absent events. The disposable restore verified the two approval routes without any provider. Two reads per tenant preserved ten tables and 19 rows. The profile, pending, rejection, support thread and ticket assignment rehearsals passed. The local combined backend repeat passed 377 tests and skipped 71 Accounting and two iMail cases. Both 196-pair login checks passed.
- Run `python -m scripts.independence.rehearse --native business_documents customer_operations`. The combined local command also restored seven Business Documents tables with 42 rows. The existing persistence job now includes this command. Verify both output lines and the new Customer Operations browser cases against the next exact head. Keep historical approved application imports, staff authority and subscription reconciliation separate.

## Phase 70 · Verify the last Billing decision and repair the restore check

[ef38791](https://github.com/ithute-stak/ithute/commit/ef387912996be4ebf678ef0ab20a5a4b297ccf3c) passed 15 of 16 workflows and 19 of 20 architecture jobs. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52825045432/job/163521205616) failed in the new combined restore step. The database refused deletion through the archive mailbox constraint, but the fixture expected only foreign key violation 23503 and received RESTRICT violation 23001. Six later verification steps were skipped. The [Customer Operations job](https://github.com/ithute-stak/ithute/actions/runs/52825045432/job/163521205845) passed 16 backend, 15 native and 15 Chrome tests. Across the standalone products 217 native and 224 Chrome tests passed. The host passed 1,168 backend tests with three warnings and 18 native and 117 Chrome tests. The lightweight Accounting job skipped 71 tests before passing all 116 with PostgreSQL. The lightweight iMail job skipped 32 cases.

- Check the actual referencing column, referenced table and column, RESTRICT rule and exact constraint name in addition to the database diagnostic. Confirm the four original archive IDs and tenant ownership after rollback. The corrected local restore matched 42 rows in seven document tables and 19 rows in ten customer tables.
- The [Billing receipt check](ISOLATED_OPERATIONS.md#review-a-billing-plan-draft) requires the same manager, tenant, latest revision and unaltered public plan, or an exact withdrawal. Local rehearsal passed with MFA on and off. Two receipt reads against the restored database preserved the snapshot with the meter offline. Changed prices and hidden plans withheld the receipt. Billing and Customer Operations concurrent PostgreSQL regressions passed. No subscription or notification replay was required.
- The local repeat passed 377 backend tests. The 71 Accounting and two iMail cases needing additional services were skipped locally. The Starlette test client emitted its existing deprecation warning. Both security modes passed all 196 audience pairs and the 14-product MFA, session, permissions and scope checks passed. All 14 architecture and eight packaging and readiness tests passed. Local syntax checks covered 99 Dart files. Flutter execution is reserved for CI in this workspace.
- Verify both signed-in clients with integer-only responses on the specific draft and application review routes. Check native and Chrome recovery, lost replies, changed receipts and revoked rights in CI. Repeat the six skipped checks including the backlog login sample. Keep catalog authority, historical subscription reconciliation and manual assistive technology review open.

## Phase 70 · Compare original and restored application responses

[c31333b](https://github.com/ithute-stak/ithute/commit/c31333ba0497e3cedd4322ed95e87ae76aaed169) passed 15 of 16 workflows and 19 of 20 architecture jobs. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52827052168/job/163527669407) matched the archive constraint and restored all 42 Business Documents rows. The Customer Operations response then differed from a hand-built expectation. The assertion did not isolate a field. Six subsequent recovery and session checks were skipped. [Billing](https://github.com/ithute-stak/ithute/actions/runs/52827052168/job/163527669687) passed 28 native and 28 Chrome tests and [Customer Operations](https://github.com/ithute-stak/ithute/actions/runs/52827052168/job/163527669662) passed 16 on each platform. The 14 standalone suites passed 228 native and 235 browser cases.

- The old fixture rebuilt creation timestamps using a fixed UTC spelling. Read the application status twice per tenant on the original store and twice on the restored store. Compare the entire response, including the exact timestamp string, across copies. Independently require the stored offset and instant to microsecond precision, the full key set and each field's type and value. Keep the provider offline, reject applicant and other-tenant access and verify the complete snapshots before and after reads.
- Locally run `PGTZ=UTC python -m scripts.independence.rehearse --native business_documents customer_operations` and repeat with `PGTZ=Africa/Maseru`. Both runs passed with 42 document rows and 19 customer rows. A separate local synthetic response check accepted a consistent numeric UTC suffix. It rejected one microsecond of drift, a missing offset, a numeric reviewer flag and a different spelling of UTC on only the restored side. The original CI mismatch remains unclassified pending verification.
- Check both restored results and all six subsequent steps on the next exact head. No product runtime, API or stored data changes are required by this test correction.

## Phases 70 and 71 · Review restored roles across policy changes

[a009576](https://github.com/ithute-stak/ithute/commit/a00957629ec14a0d3340461742c40ff9c7f85392) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52828841305). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52828841305/job/163534080303) verified 42 rows across seven Business Documents tables and 19 rows across ten Customer Operations tables, including exact original and restored responses. All six previously skipped steps passed.

- The offline [role policy timeline](ISOLATED_OPERATIONS.md#verify-roles-across-policy-changes) compares explicit event boundaries, complete definitions and authority by tenant. The existing single-policy and history checks remain available. Neither a role name nor matching source and restored data can replace independent review. The check cannot approve a grant or authorize a migration.
- Local `python -m scripts.independence.test_role_recovery --catalog` passed once per catalog entry. For each product the fixture reviewed four accounts, five requests and four decisions in two periods. A fresh approval after withdrawal delivered only the replacement managed permission. Direct grants and a second tenant were preserved. Invalid boundaries, split decisions, authority drift, changed historical roles, a configuration reload during comparison and stale copies failed as expected.
- Across all products the local backend repeat passed 377 tests and skipped 71 Accounting and two iMail service cases. The Starlette client deprecation warning remains. Both security modes passed 196 audience pairs each, including simulated Identity flows. Role approval races, session revocation, API isolation and MFA passed. Local checks passed 14 architecture tests and eight packaging and readiness tests. Both modified Python files passed the formatting check.
- Verify the new catalog run on the next head. Historical authority records, unsupported transitions and direct role imports remain open. Reconcile a lost submission for a requester without permission to see the reviewer queue. Keep the original single-policy rejection and the manual evidence requirements.

## Phase 70 · Check an interrupted role submission without reviewer access

[e9fd112](https://github.com/ithute-stak/ithute/commit/e9fd1120d0bd566a5f5872ee138730885c51e9cb) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52832335580). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52832335580/job/163545748826) confirmed both single-policy and two-period recovery for all 14 products. The 14 standalone suites passed 228 native and 235 Chrome cases. The host passed 1,168 backend tests with three warnings and 18 native and 117 browser tests. Accounting passed 116 PostgreSQL tests after 71 were skipped in the lightweight job. The lightweight iMail run skipped 32 cases. The shared backend passed 68 tests. The highest of 84 backlog login samples was 389.29 ms. Keep the historical performance exceptions.

- The [pending role check](ISOLATED_OPERATIONS.md#check-a-pending-role-proposal) compares only the requester's own submission under a current local MFA session. The dedicated check body cannot enqueue an action. The client can check or dismiss an uncertain response. Neither path accepts a decision or reveals the review queue.
- In the disposable security regression, eight concurrent checks left the request and audit counts unchanged. The requester could not view the queue, see audit history or approve the change. Conflicting audit entries, multiple pending rows, expiry, licensing restrictions, revocation and a changed assignment or catalog blocked verification. A pending withdrawal did not remove access.
- The 14-product rehearsal confirmed the receipt twice, refused the other operator and rejected the lookup after approval. The local repeat passed 377 backend tests and skipped 71 Accounting and two iMail service cases. Both security modes passed 196 audience checks each with simulated Identity. Session, role and tenant checks passed. The local Starlette test client still emitted its deprecation warning.
- Verify the standalone Security tests in native Flutter and Chrome, plus both security regressions in CI. A pending receipt does not establish eventual approval, identity of the originating device or historical authority.

## Phase 71 · Original customer approvals and trial terms

[1bdd927](https://github.com/ithute-stak/ithute/commit/1bdd92715d7ae63dd6d6c639493de252ccd19d27) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52834479013). The [Security client](https://github.com/ithute-stak/ithute/actions/runs/52834479013/job/163553178888) passed 14 native and 14 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52834479013/job/163553178366) verified pending receipt isolation across all 14 products. Standalone Flutter passed 233 native and 240 Chrome tests in total. The host passed 1,168 backend tests with three warnings, 18 native and 117 Chrome tests. Shared backend passed 68. The lightweight runs skipped 71 Accounting and 32 iMail tests. Separate service jobs exercised PostgreSQL and mail persistence.

- The local [approved trial review](PHASE_71_SEEDS.md#approved-application-review-v1) checked one customer application, two original audit events, all 52 plan fields and one unchanged trial. Destination history and independent evidence of authority remain open. The host commits Billing before saving the decision event. A missing event blocked reconciliation even when the tenant and trial agreed. No target connection, trial request or notification is possible through this check.
- Run `python -m scripts.independence.test_approved_application_seed`. Eight concurrent reads and an isolated restore matched. A concurrent cancellation stayed outside the current snapshot and blocked the next check. Changed ownership, plan conflicts, filtered sources, dependent records and inconsistent dates failed closed. A separately reviewed 17-day interval exercised the duration check with a second synthetic fixture.
- The local profile, pending and rejected applications, support, plan, closed subscription and usage rehearsals passed. Billing trial and draft checks passed with MFA off and on. Separate native restores matched 19 rows across ten Customer Operations tables and 20 rows across five Billing tables. Both restored decisions matched without contacting a provider.
- The local repeat passed 377 backend tests and skipped 71 Accounting and two iMail service cases. The Starlette test client deprecation warning remains. Both security modes checked 196 product pairs with simulated Identity. Local checks passed 14 architecture and eight packaging and readiness tests. All 224 ratings remain unchanged.
- Verify the source-only approval check in the architecture workflow. Never convert an existing trial to a new request. Next, cover an interrupted Mail Operations request when the queue snapshot changes or the provider is offline. The requester needs a way to check the original saved review without approval authority or another submission. Preserve the separate reviewer and keep transport disconnected.

## Phase 70 · Recover a queue request without submitting twice

[93544ca](https://github.com/ithute-stak/ithute/commit/93544cac1565226f2f4a324a5b01eae47448134b) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52836559019). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52836559019/job/163560148390) verified the [source trial review](PHASE_71_SEEDS.md#approved-application-review-v1), including the split transaction, terms changes, concurrent replay and restored copy. No target subscription was created. Historical terms, authority and destination mapping still require review.

- The new [requester receipt](ISOLATED_OPERATIONS.md#requester-receipt-after-an-interrupted-response) reads only the current operator's local request. The tenant, snapshot, canonical queue ID and action must match. Reviewers retain their existing endpoint. A saved decision does not establish dispatch.
- The local Mail Operations suite passed 16 tests. Eight parallel receipt checks, 40 independent reviewer reads, removal of each required feature, a two-person race, revocation and foreign access tests passed. The offline restore kept a pending deletion separate from an earlier approved retry on a reused ID. Missing or inconsistent audits and backdated decisions blocked confirmation. No queue action was taken.
- Local regression passed 377 backend tests with 71 Accounting and two iMail service cases skipped. The Starlette deprecation warning remains. Both security modes passed 196 audience checks apiece with synthetic accounts and simulated Identity. The architecture and readiness suites passed 14 and eight tests respectively. No point changes across 224 entries.
- Verify the Mail Operations [requester receipt](ISOLATED_OPERATIONS.md#requester-receipt-after-an-interrupted-response) under native Flutter and Chrome, and check both requester and reviewer reads after restore in the persistence job. Keep the queue disconnected. Next, test sustained sign-in under contention for Domains, Hardware, Hosting and Mail Operations with a comparable workload for all 14. Preserve prior timing exceptions and the existing password and concurrency controls. Never convert a historical trial into a new request.

## Phase 70 · Separate account expiry cleanup from tenant access

- [2153d91](https://github.com/ithute-stak/ithute/commit/2153d911ce99eebcdec35aaa2c0b9c7e67c4eca9) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52838664399). The [Mail Operations client](https://github.com/ithute-stak/ithute/actions/runs/52838664399/job/163567499110) passed 15 native and 15 Chrome tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52838664399/job/163567498541) checked requester and reviewer reads after restore with the queue disconnected. The 40 reviewer reads had a p95 of 41.92 ms. Standalone Flutter passed 236 native and 243 Chrome tests across 14 clients. Host regressions passed 1,168 backend tests with three warnings, 18 native and 117 Chrome. Shared Python passed 68. The short backlog peak was 532.19 ms.
- A disposable Hosting reproduction on 2153d91 timed out with PostgreSQL 55P03 for both an invitation and SSO start while another tenant's expired row was locked. Both succeeded with the same 350 ms lock timeout after sharing bounded cleanup across sessions, lifecycle tickets and SSO state. No change to targeted consumption, replacement or revocation.
- The [expiry exercise](ISOLATED_OPERATIONS.md#expired-invitations-and-sign-in-state) passed on all 14 disposable stores with security off and on, including a consumed state replay with the original browser binding. [Long and short sign-in results](PERFORMANCE.md#sustained-paired-sign-ins) separate the pre-change runtime and the revised local short run. Keep the 84-login persistence check and run 1,400 paired login requests in the shared job.
- Local Python regressions passed 377 with 71 Accounting and two iMail service tests skipped. The Starlette test client deprecation remains. Both login modes passed 196 audience checks each. No changes to the 224 scores. Review the new checks on the exact pushed commit and retain the independent load and recovery evidence requirements.

## Phases 70 and 71 · Restricted Accounting routines and inactive customer identities

- [41d42b6](https://github.com/ithute-stak/ithute/commit/41d42b655a018adb8dae81a7db0df3c20c984af1) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52842867456). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52842867456/job/163581517371) verified locked-row cleanup for all products with security off and on. The [shared job](https://github.com/ithute-stak/ithute/actions/runs/52842867456/job/163581517390) verified 1,400 sign-ins across 14 disposable stores. The [timing comparison](PERFORMANCE.md#bounded-cleanup-repeat-at-41d42b6) preserves both old and new measurements. Standalone Flutter passed 236 native and 243 Chrome tests. Host tests passed 1,168 backend with three warnings, 18 native and 117 Chrome. Shared Python passed 68. The Accounting job ran 116 tests with the database available after skipping 71 in its lightweight run.
- The offline portfolio verifier now checks 23 Accounting routines in the same read-only transaction as the table and reader checks. It consults the PostgreSQL catalog before selecting a company, never runs a command and makes no grant changes. The [restore drill](ISOLATED_OPERATIONS.md#accounting-runtime-permissions-after-restore) adds seven reversible negative cases in the disposable restore only.
- Locally, 12 journal tests passed. A separate temporary PostgreSQL fixture used the migration signatures and grants with inert function bodies. It rejected all seven planned changes and six additional deviations including a missing routine. Tighter rights on a public trigger passed. The existing empty-table check rejected 13 permission changes and a missing table. Verify the full migrations and restore in the Accounting job, including the extension-owned routines.
- The [Customer Operations rehearsals](PHASE_71_SEEDS.md#customer-operations-destination-evidence) exposed three missing checks. Pending applications accepted a linked account, assigned threads accepted a linked reviewer, and a rejected application accepted a recovery ticket with a matching account ID. Each new regression failed before the fix. The shared participant check now blocks these cases during preview and staging. Isolated profile, pending, rejected, approved source and support history tests passed locally, including two-writer replay, rollback and restored reads. No identities, grants or trials were activated.
- Local regressions passed 378 tests with 71 Accounting and two iMail cases skipped for unavailable local services. The Starlette test client warning remains. Both security modes passed 196 audience checks apiece. The 224 scores remain unchanged.

## Phase 71 · Preserve an original approved trial as inactive history

- [5bd8427](https://github.com/ithute-stak/ithute/commit/5bd8427a6e2141a9d8ba7a11e5cc61686ec4089c) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52845513795). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52845513795/job/163590891281) ran 117 tests with database services, rejected seven routine changes and reverified reader coverage. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52845513795/job/163590890866) checked pending and rejected applications and both support thread versions. The [1,400-request sign-in check](https://github.com/ithute-stak/ithute/actions/runs/52845513795/job/163590890817) recorded 0 requests above two seconds and a maximum of 515.26 ms. Retain prior exceptions. Standalone clients passed 236 native and 243 Chrome tests. Host regressions passed 1,168 backend tests with three warnings, 18 native and 117 Chrome.
- The separate [inactive trial archive](PHASE_71_SEEDS.md#inactive-approved-trial-history-v1) uses explicit preparation on a disposable Customer Operations store. It preserves the subscription, dates, both source events, original participants and all 52 plan fields. It never writes a native decision, subscription, grant, trial request or notification.
- The new local rehearsal verified rollback on audit failure, caller rollback, two concurrent writers with exactly one insertion, restoration, changed source rejection and replay without writes. It rejected conflicting events, filtered or altered tables, changed owners, changed terms and changed period boundaries. The source-only test still runs against its original synthetic profile. Both source snapshots remained unchanged during import.
- Profile, pending application, rejection, approval and support thread tests passed locally. The local suite passed 378 with 71 Accounting and two iMail service tests skipped. The Starlette warning remains. Both security modes passed all 196 audience checks. The 224 scores remain unchanged pending independent review.

## Standalone iMail inbox paging

- [6207099](https://github.com/ithute-stak/ithute/commit/6207099458c3b4b98db36fdd7fb65b87ab6cf3d6) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52847332622). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52847332622/job/163596972907) verified read-only reconciliation of approved applications and preserved both events, terms and dates of an inactive trial through concurrent import, rollback and restore.
- Standalone ordinary pages now fetch bounded groups of UIDs and retry missing, ambiguous or large results individually. The original host adapter keeps individual reads on ordinary pages.
- The [archive drill](PERFORMANCE.md#standalone-imail-inbox-paging) checked 1,028 synthetic messages across four accounts, repeated UIDs, unread flags, offsets, attachment isolation, logout replay and provider failure. Two disposable Dovecot mailboxes require confirmation in backend-regression.
- Local shared and product tests passed 380 of 454, with 71 Accounting and three iMail service skips. Both login modes passed all 196 audience checks each, including separate MFA coverage for 14 products. The Starlette TestClient warning remains. No score changes.

## Phase 70 · Restored Office revisions, Billing receipts and Domains ownership

- [5f7db12](https://github.com/ithute-stak/ithute/commit/5f7db1264053da9660a5b1a5ce5eecd5f3a43293) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52850965282). The [backend job](https://github.com/ithute-stak/ithute/actions/runs/52850965282/job/163608221703) passed 1,168 host tests with three warnings and seven standalone iMail tests, including concurrent Dovecot paging and attachment isolation. Across the 14 standalone apps, 236 native Flutter and 243 Chrome tests passed. The host passed 18 native and 117 Chrome tests.
- [Office](ISOLATED_OPERATIONS.md#restored-office-revision-and-format-checks) previously selected the wrong revision when a clock moved backwards and relabelled local time as UTC. The new query selects the highest revision per owner, format and document. A write can no longer reuse a retained document ID in another format after revision 1 ages out. Mixed histories stop removal. The local nine-row restore, two-owner key changes, hosted authority drills and full-library reads passed.
- Billing now checks the current visible plan on an exact save retry just as it does on receipt lookup. The local restored draft refused changed, hidden and retired choices with no extra meter reads or history writes. An unchanged retry and withdrawal succeeded during meter outage in both MFA modes.
- [Domains](ISOLATED_OPERATIONS.md#domains-ownership-checks-after-restore) refused reads and writes with incomplete claim evidence. The fixture originally left an updated timestamp behind. Restoring that fixture field preserved the full equality check. Local runs passed the 1,024-order lookup, closed order import and eight-table native restore.
- Local shared and product discovery passed 383 of 457. The local PostgreSQL build lacks btree_gist for 71 Accounting cases and the local environment lacks Dovecot for three iMail cases. The Starlette TestClient warning remains. Both login modes passed all 196 audience pairs. Require service-backed CI on the new SHA. No score changes.

## Phase 71 · Complete retired inventories in Hardware and Operations

- [4449f3d](https://github.com/ithute-stak/ithute/commit/4449f3daaaa7599bf853245785cf738a43b41a45) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52853395208). The standalone jobs ran 15 Office, nine Billing and 17 Domains backend tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52853395208/job/163617249145) exercised restored stores and tenant isolation. The host suite passed 1,168 tests with three warnings, plus seven Redis and Dovecot cases. The 14 standalone apps passed 236 native and 243 Chrome tests.
- The [v2 inventory rehearsal](PHASE_71_SEEDS.md#complete-retired-inventory-v2) reads one frozen tenant allocation set, ties every audit receipt to that set and verifies both creators. A reversed concurrent retry produced one insert of two assets and an exact match of two. Extra, partial and conflicting inventories stopped. The second audit failure rolled back both assets. Both the v1 and v2 source and restore checks passed locally.
- Hardware reader and manager checks, Operations MFA on and off, and native restores passed with 12 rows in five Hardware tables and 20 rows in six Operations tables. Shared and product discovery passed 383 of 457 locally with the same 71 Accounting and three Dovecot service skips. The Starlette warning persists. Both security modes passed 196 audience pairs each.
- The initial Domains timing fixture lacked ownership evidence. After correcting the fixture, both orders of the [14-product read sample](PERFORMANCE.md#product-reads-with-verified-domains-fixtures) passed with 12,040 measurements. No readiness scores changed.

## Phase 70 · Accounting company password access

- [eb5e607](https://github.com/ithute-stak/ithute/commit/eb5e60724ec5ab0c0e0d14bb800d88ec3bc02e7b) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52855503703). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52855503703/job/163624248241) verified the 18 dependency vetoes and the two-creator inventory rollback, concurrent replay and restore for Hardware and Operations. Before the new form the Accounting job passed 19 native and 19 Chrome tests and 117 backend tests with services.
- Added a separate local password option to the Accounting selector. Existing directory token access stays available. The form checks the configured login method, submits an optional authenticator code, requires an Accounting session and exactly one matching company, and clears access on expiry. Manual password sign-out requests server revocation.
- The [local API rehearsal](ISOLATED_OPERATIONS.md#accounting-password-session-verification) passed both security modes with two synthetic companies, an unchanged username, explicit grant denial, cross-company checks and rejected logout replay. It exercises actual local sign-in and a synthetic directory, without the ledger or external services.
- Local product and shared discovery passed 383 of 457. The same 71 Accounting database and three iMail Dovecot service cases skipped locally. Both 196-pair login checks passed. The Starlette warning persists. Require native and Chrome evidence on this change. The authentication score remains 8/10 pending integrated lifecycle and optional Identity flows. No changes to provider, account or grant data.

## Phases 70 and 71 · Restored chronology and closed Billing periods

- [2f97b2b](https://github.com/ithute-stak/ithute/commit/2f97b2b90442b0d391870e28dbe22a607c411208) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52857363251). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52857363251/job/163630921889) passed 29 native and 29 Chrome tests, including password and MFA access, plus 117 backend tests with services. The optional Identity flow and full account lifecycle still need integrated Accounting evidence.
- Before these changes a future-dated queue request could be approved, an earlier creation audit could allow reservation cancellation, a delivery preview accepted an incoming archive dependency and a usage preview accepted an organisation without its key. The new [restore checks](ISOLATED_OPERATIONS.md#time-checks-after-a-mail-operations-or-hosting-restore) and [staging checks](PHASE_71_SEEDS.md#billing-ownership-checks-for-usage-and-closed-subscriptions) passed locally. Keep all external services disconnected.
- The queue replay used a reviewer transaction opened before submission. A later approval replayed safely and rolled back. Damaged restored times blocked decisions and reads without changing the fixture. Hosting checked the claim, completion and audit instants, preserved quota on refusal and bound each new outcome to one database instant. The native restore drills compared 16 Hosting and 14 Mail Operations rows. Queue login, queue history, Hosting cancellation and suspended inventory tests passed separately.
- Delivery v1 checked nine declared references and blocked concurrent organisation, login and issuer activation. Local native restore covered 42 Business Documents and 19 Customer Operations rows. The Billing ownership checks blocked concurrent activation on separate and combined imports. The [v3 rehearsal](PHASE_71_SEEDS.md#billing-complete-closed-periods-v3) preserved a closed subscription and three explicitly associated readings. Two writers inserted four and zero rows, replay after restore inserted none and entitlement stayed denied. Separate plan, usage, subscription and one-period tests passed.
- Local discovery passed 383 of 457, with 71 Accounting database tests and three Dovecot tests skipped locally. Both sets of 196 audience checks passed along with security, sessions and API scope. The Starlette warning remains. Require exact revision CI for the new work. Retain all scores and earlier timing exceptions. Independent issuer, meter, node and transport evidence remains open.

## Phase 70 · Login writes and isolated backend installations

- [e23c995](https://github.com/ithute-stak/ithute/commit/e23c995c4fbe603e8d480f1fed1c447eaad26c51) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52861118560). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52861118560/job/163643727812) verified the three closed Billing periods, Hosting cancellation and both Mail Operations restore formats. The two 196-pair access matrices, MFA, seven Dovecot tests, 117 Accounting service tests and 1,168 backend regression tests passed. The backend regression reported three warnings. Keep lightweight skips separate.
- A clean password login rewrote the same account values under lock. The new check reproduced that change in PostgreSQL's row version. The corrected path retains the lock and resets only nonzero failure or retry state. All 14 products passed the [two security modes](PERFORMANCE.md#paired-sign-ins-over-local-http), failed password recording, clearing a past retry, session survival, cleanup, isolation, logout and simulated Identity checks locally.
- Each of the two local HTTP orders passed 84 sign-ins, with peaks of 1,193.88 and 1,218.25 ms. No earlier timing exception is cleared by these samples. The in-process timing gates remain intact.
- All fourteen [installed backend checks](ISOLATED_OPERATIONS.md#offline-installed-backend-verification) passed locally after correcting a file count reporting error. The architecture job now also reruns the delivery seed challenge, wheel checks and reverse HTTP sample. No new job, deployment step, workflow event or write permission.
- Local discovery passed 383 of 457. The same 71 Accounting and three Dovecot service cases skipped locally. Both login matrices, roles, sessions, API scope, 14 architecture tests and 10 packaging and readiness tests passed. The Starlette warning persists. Verify the new revision separately.

## Phase 70 · Accounting invitation and recovery

- [86118e5](https://github.com/ithute-stak/ithute/commit/86118e53142a5df0d6ff7e8645150e9739d46108) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52862860880). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52862860880/job/163649296259) verified all 14 backend installations, clean-account checks, reverse HTTP samples and delivery recovery. A separate [1,400-request HTTP run](PERFORMANCE.md#sustained-local-http-at-86118e5) drained all 14 backlogs. Keep the earlier slow samples.
- The [Accounting account setup](../../products/accounting/README.md#accept-an-invitation-or-reset-a-password) uses the existing one-time redemption route. It checks capability before displaying the form and again before submitting. Issuance and membership stay with a trusted operator. The tests include loss of a reply, policy changes and replacing the directory during submission.
- The [PostgreSQL drill](ISOLATED_OPERATIONS.md#accounting-invitation-and-recovery) passed locally with security off and on. Each code had one winner in two concurrent requests. Expired, replaced, wrong-purpose, foreign-company and replayed codes failed. New accounts had no company access. Recovery preserved MFA and left the other company's live session valid. The existing persistence job now runs this drill.
- Local discovery passed 383 of 457 tests. The 71 Accounting extension cases and three Dovecot cases need separate service runs. The Starlette warning remains. Both 196-pair matrices, security, sessions, API scope, 14 architecture and 10 readiness and packaging tests passed. Local syntax checks covered 100 Dart files. Verify native Flutter, Chrome and services on the exact new commit. Keep authentication at 8/10 pending the optional Identity workflow and independent review.

## Phases 70 and 71 · Accounting Identity and Customer Operations profile checks

- [8f87346](https://github.com/ithute-stak/ithute/commit/8f87346d3b826cd4bd65e8b0de7dcc19d7ee7742) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52865666898). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52865666898/job/163659082471) passed 38 native, 38 Chrome and 117 service tests. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52865666898/job/163659082003) verified invitation and recovery replay in both security modes. Both 196-pair checks passed. The backend passed 1,168 with three warnings. The 1,400 in-process sign-ins peaked at 389.10 ms. The two short samples peaked at 443.06 ms in process and 477.64 ms over HTTP.
- The [Identity exercise](ISOLATED_OPERATIONS.md#accounting-identity-return) passed locally with and without MFA. It rejected an unavailable provider, wrong audience, unlinked subject and foreign company, checked the exact final redirect, and verified local revocation. The browser code rechecks the requested company and uses an in-memory session. Browser navigation and the issuer are simulated in the tests.
- A changed city with matching profile IDs reproduced a three-record approval import on the prior code. The corrected [inactive trial rehearsal](PHASE_71_SEEDS.md#inactive-approved-trial-history-v1) checks all 12 fields using the approval source transaction. It rejected separate source and destination edits, and matching edits after the cutoff. Profile, pending, rejected and approved application drills passed on disposable stores, including rollback and restored replay.
- Local discovery passed 383 of 457. The same 71 Accounting and three Dovecot tests require service runs. Both 196-pair matrices, security, sessions, API scope, 14 architecture tests and 10 packaging and readiness tests passed. The Starlette warning remains. Syntax checks covered 103 Dart files. Check the new Flutter cases and persistence suite on the new head.

## Phases 70 and 71 · Accounting browser and retained role recovery

- [80b8529](https://github.com/ithute-stak/ithute/commit/80b85299be65e65700fe8eeff2403f244ce970c1) passed 16 workflows and all [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52868022146). The [Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52868022146/job/163666624135) passed 45 native, 45 Chrome and 117 service cases. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52868022146/job/163666623781) verified Accounting registration, recovery and simulated Identity with MFA off and on, plus Customer Operations approval and profile reconciliation after restore. That revision passed 1,168 backend tests with three warnings, seven Dovecot checks and 18 native and 117 Chrome host tests. The slowest of 1,400 sustained requests took 857.29 ms in the isolated run.
- Added a [compiled Accounting check](ISOLATED_OPERATIONS.md#accounting-compiled-browser-check) for redirect, company scope, one-time completion, MFA and sign-out with loopback services and synthetic Identity. Local HTTPX passed both modes. The local environment lacks Flutter and a working Chromium executable. Verify the actual compiled interactions in the frontend regression job.
- [Role recovery v4](ISOLATED_OPERATIONS.md#retained-role-assignments-across-policies) now requires explicit approval evidence for each retained assignment. The existing v3 rejection remains. All 14 disposable rehearsals passed with valid and conflicting histories. No live grant was read or changed.
- Local regression passed 383 of 457 cases with 71 Accounting and three Dovecot service cases skipped. Check those separately in CI. The Starlette test client warning remains. Both 196-pair login matrices, security policy, sessions, API scope, 14 architecture and ten independence tests passed. The strict readiness gate still rejected all 14. These local results do not attest to production history.

## Phases 70 and 71 · Accounting input synchronization and Developer owner evidence

- [b46d213](https://github.com/ithute-stak/ithute/commit/b46d213b1b284fb11ceae127cc21780889d5bfb4) passed 262 native and 269 Chrome standalone tests. The [compiled Accounting check](https://github.com/ithute-stak/ithute/actions/runs/52871102862/job/163676494877) passed the first simulated sign-in, replay rejection and logout. The second pass timed out before another methods request. This leaves the compiled MFA flow unverified at that revision. On this revision, 15/16 workflows and 19/20 architecture jobs passed. The sole failing job was frontend regression. Results included 1,168 backend passes with three warnings, seven Dovecot cases and 117 Accounting service cases. All 14 retained grant fixtures passed. The sustained run peaked at 453.34 ms over 1,400 requests. The [role comparison step](https://github.com/ithute-stak/ithute/actions/runs/52871102862/job/163677205105) passed in the persistence job.
- Require a focused editable control and stable complete input before submission. Check both methods responses, both start redirects and zero sessions at the MFA challenge. Local HTTPX passed both HTTPS flows. Only the compiled Chromium run tests Flutter input timing.
- The [Developer rehearsal](PHASE_71_SEEDS.md#developer-inventory-across-owners-v2) binds the original membership and role, dates, operator and complete disabled client list in the supplied extract to the audit receipts. Both v1 tests and the three-client v2 test passed locally. A second simultaneous operator attempt inserted nothing. A final audit error left no earlier inserts. A restored replay matched all three and rejected changed evidence. No credentials or active clients were imported.
- The local backend repeat passed 383 of 457 cases with 71 Accounting and three Dovecot service cases skipped and the Starlette warning retained. Both 196-pair authentication checks, security policy, session and API scope checks passed. Retain the failed browser result and verify the new revision with hosted CI.

## Phase 70 · Distinguish pending Accounting sign-in from authenticated access

- [3e14345](https://github.com/ithute-stak/ithute/commit/3e143458d938d92b69b9ef5bf020f285a28554a2) reached both redirects with the complete company ID. The [browser job](https://github.com/ithute-stak/ithute/actions/runs/52872916722/job/163682548086) failed after the expected 401 challenge because the test counted an unfinished SSO exchange as an authenticated session. The earlier zero-row assumption at challenge time was incorrect. Preserve the zero-access requirement. The login service records a pending handoff for up to 60 seconds. The resolver excludes it and the finish route replaces it on successful verification.
- The [Developer inventory and role recovery job](https://github.com/ithute-stak/ithute/actions/runs/52872916722/job/163683502126) exercised two owners, three disabled clients and the role rehearsals. Standalone native and Chrome counts were 262 and 269. The host passed 1,168 backend tests with three warnings, seven Dovecot cases, 18 native and 117 Chrome tests. The service-backed Accounting pass ran 117. On this exact revision 15/16 workflows and 19/20 jobs passed, with only the compiled test failing. All 14 role rehearsals passed. The sustained peak was 379.16 ms for 1,400 requests.
- Local loopback HTTPS with a synthetic issuer exercised both modes. At the challenge and after an invalid factor, a single pending record could not resolve and no device existed. A valid factor rotated the reference, registered one verified SSO device and allowed only the selected company. Replay was rejected. Sign-out removed both records and the resolver refused the previous session. The local backend repeat passed 383 of 457 with 71 Accounting and three Dovecot skips. Both 196-pair matrices, security, sessions, API scope, 14 architecture and ten independence tests passed. Verify the compiled app separately. No production provider or data used.

## Phase 70 · Verify the submitted Accounting factor

- The [8ffdc63 compiled test](https://github.com/ithute-stak/ithute/actions/runs/52874808189/job/163688884649) verified that the pending handoff could not resolve, then timed out comparing the obscured field after typing. The browser never submitted a code in that run. On this revision 15/16 workflows and 19/20 architecture jobs passed. The frontend job alone failed. Keep both earlier failures in the record. No successful browser MFA claim for those revisions.
- Require a focused empty edit control across rendered frames. Compare the exact six-digit input at the input event during a single keyboard insertion and the exact submitted header at the browser request. Do not depend on a later plaintext display in an obscured control. Preserve the challenge, session rotation, device, company, replay and logout checks.
- The isolated HTTPS test passed with and without MFA, including invalid-factor rejection. Synthetic JavaScript checks covered complete, truncated, substituted and repeated events. The local backend repeat passed 383 cases, with 71 Accounting and three Dovecot skips and the Starlette warning. Security, both 196-pair checks, sessions, API scope and 24 architecture and independence tests passed. Only the hosted Chromium step exercises the compiled Flutter app.

## Phases 70 and 71 · Office dependencies and Accounting account setup

- [61381d9](https://github.com/ithute-stak/ithute/commit/61381d9beccbe87263d6b155a091c325a45298b9) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52876599739). The [compiled Accounting test](https://github.com/ithute-stak/ithute/actions/runs/52876599739/job/163694834244) passed both simulated Identity flows, including pending access denial, the submitted factor, company isolation, replay rejection and sign-out. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52876599739/job/163695611525) passed all 14 retained role rehearsals and the disabled Developer inventory for two owners. Host results included 1,168 backend passes with three warnings, seven Dovecot, 18 native and 117 Chrome tests. Standalone Flutter passed 262 native and 269 Chrome tests. All 117 Accounting service tests ran. Across 1,400 sustained synthetic sign-ins the maximum was 372.03 ms. The short HTTP peak was 549.03 ms.
- An Office preview accepted a child table with a cascading foreign key outside the public schema. The new rehearsal failed before the fix and passed afterwards. It checks both directions, an unvalidated reference and deferred keys. A matching sealed restore with six dependent rows was rejected before decoding and those rows were preserved. Both Office suites passed including concurrency, rollback, rotation, hosted authority and restored reads.
- The local Accounting access script passed all six combinations of login, code and Identity exercises with MFA off and on. A separate loopback HTTPS repeat passed both SSO modes, invitation without grants, one-use recovery, old-session revocation, retained MFA and scoped password login. A local browser runtime is unavailable. Verify the new compiled form sequence in the frontend job.
- The local regression repeat passed 383/457 cases. The 71 service-dependent Accounting and three Dovecot skips and the Starlette warning remain visible. Both 196-pair login matrices, security policy, session and API scope tests passed. The 14 architecture and ten independence tests passed and the strict score gate rejected all 14 products.

## Phase 70 and 71 · Equipment reviews and chart identity

- [2ef7867](https://github.com/ithute-stak/ithute/commit/2ef7867c8953abfc15e26ce2b860d93d33847da0) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52879722520). [Accounting in Chromium](https://github.com/ithute-stak/ithute/actions/runs/52879722520/job/163705195359) verified both simulated SSO modes, invitation without grants, recovery with prior session revocation, retained MFA, company scope and logout. [Office recovery](https://github.com/ithute-stak/ithute/actions/runs/52879722520/job/163706176136) rejected foreign dependencies and deferred identity before decryption and passed isolated and hosted key rotation. Host regressions passed 1,168 backend cases with three warnings, seven Dovecot tests and 18 native and 117 Chrome Flutter cases. The standalone runs passed 262 native and 269 Chrome cases. The service-free runs skipped 33 iMail and 71 Accounting cases. The serviced Accounting suite passed 117. Across 1,400 paired sign-ins the maximum was 489.91 ms. The shorter HTTP and in-process peaks were 466.98 and 443.35 ms. Keep earlier contention flags.
- A new Hardware review request initially failed with 404. The disposable tests now exercise the signed-in manager, read-only user, tenant mismatch, withdrawn licence, a later reading and the same deadline after two other changes. Four callers raced each of start and clear. Only one per operation succeeded. A separate two-manager loopback test rejected the old review, checked audit ownership and invalidated the signed-out session. Run the compiled browser path separately.
- The original Accounting snapshot accepted an unmapped company column. The revised local chart test rejects that source and five more drift cases. A separate check accepted the three unmodified 0107 table definitions with empty policy and source-link tables. No existing company or ledger was used.
- The local shared and product regression run passed 384 of 458 with 71 Accounting and three Dovecot skips. The Starlette TestClient warning remains. Both 196-pair checks, the security policy, session and scope checks passed. Local Dart syntax passed after correcting a malformed editor expression. Flutter and Chromium execution require CI.

## Phase 70 · Product reads under concurrent sign-ins

- [2081192](https://github.com/ithute-stak/ithute/commit/2081192e9ed8af23ab88d3a72fe31edf7e11cf95) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52882149997). The [compiled Hardware browser test](https://github.com/ithute-stak/ithute/actions/runs/52882149997/job/163713243047) signed in, cancelled, received a conflict, cleared the refreshed window once and signed out. The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52882149997/job/163714053743) passed concurrent Hardware reviews and the Accounting chart drift, conflict and restore tests. The [Hardware job](https://github.com/ithute-stak/ithute/actions/runs/52882149997/job/163714054099) passed 44 native and 44 Chrome cases. Totals across 14 products were 272 native and 279 Chrome. Host tests passed 18 native and 117 Chrome, 1,168 backend cases with three warnings and seven Dovecot checks. Shared backend passed 68. Service-free jobs skipped 33 iMail and 71 Accounting tests. The dedicated Accounting job passed 117. Both 196-pair matrices and 14 security flows passed. The sustained 1,400 sign-ins peaked at 354.39 ms. Short HTTP and in-process peaks were 561.91 and 420.35 ms.
- The [mixed workload](PERFORMANCE.md#concurrent-operator-reads-during-sign-in) completed locally in both product orders with security off and on. None of 1,600 timed sign-ins or 12,800 reads exceeded two seconds. The tests checked tenant data, product read permissions, post-logout denial, revocation and expiry cleanup. With security enabled they reconciled devices and actor-specific login and logout counts. The earlier exceptions remain open. Recheck the reverse run with security enabled under the persistence job on the next revision.

## Phase 70 and 71 · Billing recovery and annual delivery series

- [75de040](https://github.com/ithute-stak/ithute/commit/75de040dd8969b312976326470e9162d48641778) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52884317025). The [mixed workload](https://github.com/ithute-stak/ithute/actions/runs/52884317025/job/163721210926) verified 400 sign-ins and 3,200 reads in four products with security enabled. The largest times were 504.51 ms for a Domains sign-in and 110.99 ms for a Hardware read. The [compiled browser checks](https://github.com/ithute-stak/ithute/actions/runs/52884317025/job/163720466573) passed Accounting recovery and Hardware maintenance. The 1,400 paired logins peaked at 369.46 ms. Short HTTP and in-process peaks were 489.76 and 443.62 ms. Retain earlier exceptions and assess representative workloads separately. Both 196-pair matrices and 14 security flows passed. Backend regressions passed 1,168 with three warnings, seven Dovecot tests and 68 shared tests. Standalone Flutter passed 272 native and 279 Chrome cases. Host Flutter passed 18 native and 117 Chrome. Service-free jobs skipped 33 iMail and 71 Accounting cases. The serviced Accounting job passed 117.
- The local [annual delivery rehearsal](PHASE_71_SEEDS.md#business-documents-annual-delivery-counters-v2) rejected deferred keys after the old preview accepted a deferrable series primary key. Both v1 and v2 passed. Two writers produced one three-note insertion and one replay. The restored counter for a year with no note preserved its reservation.
- The [Billing draft fixture](ISOLATED_OPERATIONS.md#compiled-billing-draft-recovery) passed over local HTTP. A simulated 503 after commit left an independently readable decision. The meter was offline during the receipt check and withdrawal. Only draft history changed. Draft and trial tests passed with MFA off and on. The compiled browser sequence requires separate CI evidence. The local HTTP repeat also passed the two-manager Hardware conflict and sign-out checks after browser helper extraction.
- Local regressions passed 384 of 458 shared and product cases. The 71 Accounting and three Dovecot skips require service jobs. The Starlette TestClient warning remains. Both 196-pair matrices, security policy, sessions, API scope and 24 architecture and independence tests passed. The checker validated all 224 scores and rejected completion for all 14 products.

## Phase 70 and 71 follow-up on competing Customer Operations decisions

- [32be064](https://github.com/ithute-stak/ithute/commit/32be064d909caf9949181470b59ddb4e3a5d56a3) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52888175691). The [compiled Billing check](https://github.com/ithute-stak/ithute/actions/runs/52888175691/job/163733414328) recovered a committed save after a simulated 503, read the receipt without another save and withdrew the draft with the meter offline. Accounting and Hardware passed in the same job. [Delivery v1 and v2](https://github.com/ithute-stak/ithute/actions/runs/52888175691/job/163734021839) passed replay, concurrency, rollback and restore including three annual counters. Billing and Business Documents remain at 123/160 pending broader administration, independent issuer evidence and manual acceptance. Both 196-pair checks and 14 security flows passed. The backend passed 1,168 tests with three warnings. Seven Dovecot, 68 shared and 117 serviced Accounting tests passed. Service-free jobs skipped 33 iMail and 71 Accounting cases. Standalone Flutter passed 275 native and 282 Chrome tests, including 31 Billing cases on each. Host Flutter passed 18 native and 117 Chrome. The browser job emitted a Cupertino font warning and an initial loopback connection failure before passing. All 1,400 sustained sign-ins stayed under two seconds. The mixed run recorded 400 logins and 3,200 reads with maxima of 627.02 ms and 123.87 ms. Preserve the historical contention flags.
- The Customer Operations tests reproduced three incorrect 200 responses before the fix. A reviewer without current read access could submit a decision, inconsistent history allowed a write and a different reviewer could claim an identical rejection. The [reviewed path](ISOLATED_OPERATIONS.md#verify-a-customer-operations-decision-after-an-interrupted-reply) now checks both grants and licences, original events and decision attribution. The legacy decision API is unchanged. All 19 local backend tests passed. Original and alternate reviewers racing a replay received 200 and 409 respectively with a simulated outage. One trial and one review notice remained. A competing approval and offline status read also passed over loopback HTTP.
- A disposable restore matched ten tables and 19 rows. Both application receipts reopened without a provider. The pending, approved and rejected mapping rehearsals passed separately, as did the support assignment race. The updated load fixture retains the applicant on a real creation event. Across all products 420 sequential and 5,600 concurrent reads passed locally. The Customer Operations concurrent p95 was 108.72 ms with a 388.15 ms maximum. This test uses small local datasets.
- Customer Operations remains at 123/160. Security stays at 8 because one corrected review path leaves central revocation and historical decision authority open. Recovery stays at 8 because the drill covered two synthetic decisions without an independently sourced history of repeated reviews or attachments. UI remains at 8 pending human keyboard, device and screen-reader acceptance. The [compiled competing approval test](ISOLATED_OPERATIONS.md#competing-customer-operations-reviewers-in-chromium) needs its own CI result. No points were added for test counts.
- Local regressions passed 387 of 461 product and shared cases. The 71 Accounting and three Dovecot skips require separate service jobs. The Starlette TestClient warning remains. Both 196-pair matrices, session and scope checks, security policy, 14 architecture and ten independence tests passed. The 103 Dart files parsed. Flutter execution requires CI. All 224 scores are unchanged and the 159-point check still rejects all 14 products.

## Phase 70 and 71 follow-up on Hosting cancellation recovery

- [c9eeefc](https://github.com/ithute-stak/ithute/commit/c9eeefcf5afcb6a1df72366270f1f19f4dd5adfa) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52890393728). The [compiled Customer Operations check](https://github.com/ithute-stak/ithute/actions/runs/52890393728/job/163740742303) verified the second reviewer won, a stale approval returned 409 and an offline receipt identified the recorded decision. The [standalone job](https://github.com/ithute-stak/ithute/actions/runs/52890393728/job/163741286838) passed 19 backend, 18 native Flutter and 18 Chrome tests. [Production Safety CI](https://github.com/ithute-stak/ithute/actions/runs/52890393684) passed on the second attempt after Docker Hub returned 502 while downloading PostgreSQL for the disposable Auth test. Both 196-pair matrices passed. The backend passed 1,168 tests with three warnings. Seven Dovecot, 68 shared and 117 serviced Accounting tests passed. Service-free iMail and Accounting jobs skipped 33 and 71 respectively. Standalone Flutter passed 277 native and 284 Chrome cases, host Flutter 18 and 117. The frontend job recovered from a loopback startup refusal and emitted a Cupertino font warning. All 1,400 sustained logins were under two seconds, with a 477.32 ms peak. The mixed run recorded 400 sign-ins and 3,200 reads with maxima of 383.60 and 98.75 ms.
- The [Hosting cancellation receipt](ISOLATED_OPERATIONS.md#hosting-cancellation-after-restore) matched the original requester and both events after an interrupted reply. Four parallel local reads matched an independently restored copy without contacting the plan or placement services. A second manager received 404. A conflicting cancellation actor returned 409. All product tables remained unchanged during reads. The native recovery matched five tables and 16 rows. All 14 backend tests and the v1, v2 and v3 suspended-project drills passed locally.
- The local regression passed 388 of 462 tests. The 71 Accounting and three Dovecot skips require service jobs. The Starlette TestClient warning remains. Both 196-pair matrices, security, sessions, scope checks and 24 architecture and independence tests passed. All 103 Dart files parsed. All 14 products remain below both milestones. Hosting stays at 120/160. Recovery remains 8 because a synthetic cancellation does not establish historical node ownership or external placement. UI stays at 8 pending manual acceptance. The narrow-screen receipt test still requires CI evidence. Customer Operations stays at 123/160 pending independent staff history, attachments and broader operator coverage. All 224 scores remain unchanged.

## Phase 71 · Hosted creation events and Office source changes

- [b55d0d7](https://github.com/ithute-stak/ithute/commit/b55d0d7d7403f8128e1cc10125168fabb718989c) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52892343374). The [Hosting job](https://github.com/ithute-stak/ithute/actions/runs/52892343374/job/163747865589) passed 14 backend, eight native and eight Chrome tests. [Recovery checks](https://github.com/ithute-stak/ithute/actions/runs/52892343374/job/163747865256) verified four Hosting receipts after restore and rejected a changed actor.
- A second writer changed a membership after the first Office insert. The previous rehearsal accepted it. Hosted preview, copy, replay and key changes now recheck the sealed history, both directories and any authority evidence through fresh snapshots before releasing the savepoint.
- Run the [hosted creation checks](ISOLATED_OPERATIONS.md#hosted-office-and-imail-creation-checks) with synthetic data. The optional [v3 projection](PHASE_71_SEEDS.md#hosted-creation-evidence-v3) reconciles the original domain and internal mailbox creation events against the respective creators. Local Office tests covered two tenants, four original events, separate creators, concurrent changes, rollback, restored replay and key rotation. The iMail rehearsal checked a shared domain, two mailboxes, four multipart messages and eight files, including rejection of a duplicate event and changes during the copy.
- Locally 388 of 462 shared and product tests passed, with 71 Accounting and three Dovecot service skips. Both sets of 196 audience checks and 14 security and SSO MFA flows passed. Keep iMail at 131 and Office at 127 out of 160. Matching creation records and recovery checks still leave historical grants, independent source custody, iMail transport acceptance and Office key custody unresolved.

## Phase 70 · Optional signed Identity logout

- [30e2e14](https://github.com/ithute-stak/ithute/commit/30e2e14762984bec4e3f7432c1dfff16db3de00f) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52895863282). The [offline recovery job](https://github.com/ithute-stak/ithute/actions/runs/52895863282/job/163759221061) verified Office split creators, concurrent changes, rotation and replay. It checked a shared iMail domain, two mailbox events, four multipart messages and eight files.
- [Signed Identity logout](ISOLATED_OPERATIONS.md#verify-signed-identity-logout-in-isolation) now validates the product and tenant in each signed event before the existing local revocation. The disposable PostgreSQL test covers all 14 products with security off and on. It checks the other tenant, password access, pending and completed SSO, duplicate delivery, conflicting claims, a failed audit, expiry and a new sign-in after revocation.
- Local runs of `python -m scripts.independence.test_identity_recovery` verified 14 restored link histories and 14 signed logout exercises. The shared and product suites passed 388 of 462 tests with 71 Accounting and three Dovecot service skips. Starlette warned about deprecated TestClient use of httpx. Both sets of 196 audience checks and 14 MFA and revocation flows passed.
- Retain criterion 3 at 8/10 and criterion 9 at 8/10 for Identity and Security. The new receiver is an optional local component. Simulated delivery leaves provider propagation, key rotation and post-restore receipt continuity unverified. Keep all other scores unchanged.

## Phase 71 · Signed logout receipt recovery

- [4eede05](https://github.com/ithute-stak/ithute/commit/4eede05a427ae3f78a3f103d568596a2bb265b87) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52897954345). The [Identity recovery job](https://github.com/ithute-stak/ithute/actions/runs/52897954345/job/163766150362) confirmed 14 link and withdrawal exercises and 14 signed logout checks with security off and on, including concurrent delivery and replay.
- The old comparison accepted an Identity copy that was missing a signed logout receipt. A redelivery was accepted as new because the original event had no active session to revoke and left no logout audit entry. The [receipt comparison](ISOLATED_OPERATIONS.md#recover-signed-logout-receipts) now requires an independent inventory when the extension exists.
- Locally `python -m scripts.independence.test_identity_recovery` passed 14 stale receipt rehearsals, 14 restored link histories and 14 signed logout exercises with disposable PostgreSQL and a simulated issuer. Each older copy retained one receipt. The [v1 rehearsal](PHASE_71_SEEDS.md#signed-logout-receipts-v1) added only the missing second receipt, rejected conflicting records and source changes, verified rollback and refused a competing writer. Replaying the event preserved a pending exchange and the subsequent signed-in session. A fresh revocation succeeded.
- Keep Identity and Security at 8/10 each on criteria 3 and 12. This covers retained receipts on security-enabled copies. Original consent, unaudited legacy stores, provider ordering and independent capture remain unresolved.

## Verification and continuation

Run the installed shared package tests with `python -I -m unittest discover -s shared/backend/tests`. Use the disposable PostgreSQL setup in the Product architecture workflow for `python -I scripts/regression/product_login.py --security`. Check all PR jobs against the exact SHA. Record any failures before continuing Phase 70 gap remediation. The final audit must distinguish tested isolation from deployment readiness.

## Resume checkpoint — 31 December 2026

- Parent `2d347a7`: 16 workflows and 20 architecture jobs verified. In a reconstructed, blob-verified isolated Hosting workspace, four direct-service invalid-setting cases failed before the correction. All 15 Hosting backend tests and 19 subtests passed after it with two dependency deprecation warnings. The HTTP rejection contract and repository clearing remain unchanged. Five readiness-checker cases passed, and the strict per-product threshold correctly remains unsatisfied for all 14. Current change awaits exact-head CI; no score increase or production action.

## Phase 70 · Hosting cancellation receipt state

- [1436cd3](https://github.com/ithute-stak/ithute/commit/1436cd3c1c57671dc9d9514e3ba832b621549c99) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52915120111). The Identity recovery job confirmed the 14 stale receipt restores and signed logout checks. The Hosting direct-service setting checks also passed.
- The cancellation panel now preserves an unresolved request while the result is uncertain or its receipt conflicts. It disables the request field and blocks a new review until a matching queued or cancelled receipt, or an access denial, resolves the outstanding comparison. A fresh review of a matching queued reservation remains available and still requires confirmation. The narrow widget checks cover changed ownership, storage, extra fields and repeated receipt reads. The new compiled browser exercise restores a queued reservation, cancels it through the real local HTTP service, replaces the successful reply with a synthetic 503, then reads its receipt with the plan provider unavailable. The fixture checks that the second operator cannot read the receipt, quota returns to its prior baseline, exactly two audit events remain, and the original source and committed target are unchanged by subsequent reads. The HTTP-only fixture and all 15 local Hosting backend tests passed. Across the shared and 14 product backend suites, 389 of 463 tests passed; 71 Accounting service tests and three Dovecot service tests were skipped locally. The 14 architecture script and ten independence script tests also passed. Both sets of 196 audience checks, 14 security and SSO MFA flows, independent role and session checks and API scope tests passed locally. The compiled Flutter browser and widget checks await CI.
- Keep Hosting at 120/160 under the existing rubric. Browser automation uses synthetic accounts and an isolated service. Historical placement ownership, operational provider validation, manual assistive technology acceptance and production-volume timings remain open.

## Phase 70 · Exact Domains draft lifetime comparison

- [305d880](https://github.com/ithute-stak/ithute/commit/305d8800189f0574d0e21284335f03d2cc09f9e5) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52919736861) on the exact draft SHA. The [compiled narrow Chromium check](https://github.com/ithute-stak/ithute/actions/runs/52919736861/job/163836731938) verified one committed cancellation, a synthetic 503 reply, a matching offline receipt, sign-out and unchanged audit history. The standalone Hosting job passed all 15 backend tests and native and Chrome widgets. The previous local pending checks are now verified; retain 120/160.

- The reviewed zone and requested lifetime previously disappeared after an ambiguous save response. A narrowly scoped read now compares the exact record key and current revision without listing or exposing DNS contents. The editor retains the original record and requested number until a valid current-state comparison or denial resolves the selection. It does not retry the write, infer the actor or publish DNS. The integer-only response checks reject non-integral wire values and stale or mismatched metadata.
- All 17 Domains backend tests and the extended [address/lifetime restore exercise](ISOLATED_OPERATIONS.md#compare-an-uncertain-domains-lifetime-edit) passed locally. The synthetic restored copy accepted one lifetime change whose successful HTTP reply became a local 503. Subsequent reads confirmed the current revision and retained addresses, even with the plan provider unavailable, with no extra audit or database changes. Missing, inaccessible and foreign records are rejected. Native and Chrome widget tests are pending CI.
- Local shared and product suites passed 389 of 463 tests; 71 Accounting and three Dovecot service-dependent tests were skipped. The two sets of 196 audience checks, 14 security and SSO MFA flows, API scope, role and session tests, 14 architecture and ten independence tests passed. All 103 Dart sources passed local syntax parsing, not Flutter execution. Starlette reported its existing TestClient/httpx deprecation.
- The [1,024-record fixture](PERFORMANCE.md#exact-domains-draft-lifetime-comparison) passed 1,000 measured exact reads with optional security off and on; four-client p95 was 46.98 and 56.07 ms respectively. No request exceeded two seconds and no product records changed. Keep the 120/160 score, prior performance exceptions, historical grant provenance, external registrar and manual acceptance gaps unchanged.

## Phase 70 · Deterministic employee archive privacy regression

- At [1c2e5dc](https://github.com/ithute-stak/ithute/commit/1c2e5dcb26168b62ee231f8ee0312deaa85bdc5e), 15 of 16 exact-SHA workflows and 19 of 20 architecture jobs succeeded; the sole failure is detailed here. The [Domains standalone job](https://github.com/ithute-stak/ithute/actions/runs/52921748019/job/163843919498) passed 17 backend, 20 native and 20 Chrome tests. The [host regression job](https://github.com/ithute-stak/ithute/actions/runs/52921748019/job/163843273466) reported 1 failed, 1,167 passed and three warnings. The existing payslip test failed because the substring `6000` appeared in a synthetic opaque employee ID. The listing returned only ID, revision, timestamp and caption, not the salary. Preserve this failure. The correction deliberately chooses a synthetic mailbox whose stable employee UUID contains those digits and asserts the exact public metadata shape and values. The standalone document-store regression additionally verifies owner isolation and that salary remains available only in the owned detail. There is no change to application privacy behavior. The direct encrypted SQLite archive fixture reproduced the collision and passed the corrected checks. All 13 Business Documents backend tests passed locally. The full host regression requires CI because the local reconstructed workspace lacks the host service tree.
- Repeated the shared and all 14 product suites locally: 390 of 464 passed, 74 service-dependent skips (71 Accounting and three Dovecot), with both 196-audience matrices, 14 SSO MFA and revocation flows, roles, sessions, API scope, 14 architecture tests and ten independence tests passing. The corrected host test compiled; exact host execution awaits CI. Keep all 224 scores unchanged. Verify full host, standalone and recovery checks on the correction before taking another phase.

## Phase 70 · Mail Operations acknowledged request follow-up

- [3e46f97](https://github.com/ithute-stak/ithute/commit/3e46f971e09ecfff2e148f1bb2ae11091784f985) passed the [host backend job](https://github.com/ithute-stak/ithute/actions/runs/52924237008/job/163851388901), including all 1,168 host regressions with three dependency warnings; the deterministic salary-digit collision no longer fails. All 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52924237008) passed on the exact SHA.

- The standalone requester previously had an explicit receipt control only after an uncertain response. A confirmed pending submission now retains the original snapshot, queue ID and action so the requester can check the separate review without replaying the request. Terminal comparisons and explicit dismissal retain their existing behavior. The keyboard widget regression covers both ordinary pending and lost replies at 320 pixels.
- The [local signed-in fixture](ISOLATED_OPERATIONS.md#follow-an-acknowledged-mail-operations-request) passed over HTTP, using separate requester and reviewer credentials, a subsequent disabled queue provider and an unchanged product snapshot with one review and two audit events. All 16 Mail Operations backend cases and the existing queue session and queue recovery regressions passed in local disposable stores. The restored queue history preserves both decisions, a later pending reuse of the queue ID, conflicts, rollback and race evidence. The repeated shared and all-product suites passed 390 of 464 tests with 71 Accounting and three Dovecot service skips; both 196-audience matrices, 14 SSO MFA flows, local role/session/API checks, 14 architecture and ten independence tests passed. The 103 Dart files passed syntax parsing. The new compiled Chromium step awaits CI; no actual messages or queue commands were sent.
- Keep Mail Operations at 120/160. This does not establish historic routing authority, independently trusted transport acceptance or manual accessibility.

- [75b13dd](https://github.com/ithute-stak/ithute/commit/75b13ddd40067242e07639b45c2cab0033629021) passed all 16 exact-SHA workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52926609121). Host backend passed 1,168 cases with three warnings. The [Mail Operations standalone job](https://github.com/ithute-stak/ithute/actions/runs/52926609121/job/163860025657) passed 16 native and 16 Chrome widget cases. The [compiled frontend regression job](https://github.com/ithute-stak/ithute/actions/runs/52926609121/job/163859128212) verified the pending review in isolated Chromium, with a successful sign-in and request, two receipt reads and sign-out, without a repeated request. Host Flutter regression passed 18 native and 117 Chrome cases. No external queue was contacted.

## Phase 70 and 71 · Delivery note receipt and reviewed issuer-group rehearsal

- Added a product-owned, read-only first-revision delivery receipt derived from the reviewed request ID. No number is reserved by the receipt. Its exact owner, document type, revision and canonical quantity-only content must match. The standalone editor can check the saved result without automatically submitting a second write. It retains the reviewed data for missing, changed, denied or malformed replies. Native and Chrome widget cases and a compiled browser step are added; Flutter is not available in the local reconstructed workspace.
- The [restored local HTTP workflow](ISOLATED_OPERATIONS.md#compare-a-saved-delivery-note-after-a-lost-reply) passed twice; the final check verified the exact request-derived ID, no second write, two notes, two activity records and no product row changes during receipt reads. All 15 Business Documents backend tests passed, including a read-only original owner, foreign owner, write-only actor, absent request, later revision and nonstandard first-revision projection. Local suite rerun: 392 of 466 shared and product tests passed; 71 Accounting and three Dovecot service-dependent cases skipped. Both 196-audience matrices, 14 SSO MFA and local revocation flows, session, scope, role and architecture checks passed. The 103 Dart files passed syntax parsing only. Separate Accounting access checks passed scoped sign-in, invitation, recovery race, tenant isolation, simulated SSO and revocation in both security modes; the visibility fixture rejected 13 policy mutations and a missing table, and passed scope and membership checks across 25 synthetic tables. Full restricted Accounting database evidence still requires CI. The [512 encrypted-note fixture](PERFORMANCE.md#exact-delivery-receipt-comparison) passed all 1,000 measured reads, with p95 66.93/97.97 ms for four clients with optional security off/on. No earlier exception is removed.
- [Delivery v3](PHASE_71_SEEDS.md#business-documents-complete-issuer-group-v3) passed with two independently specified inactive issuers, three notes and three annual counters. It preserved ID, encrypted content, audit evidence and unused reservations, rejected conflicting or partial inventory and membership, and passed group rollback, race and restored replay. The original v1/v2 rehearsals passed again. A separate persistence check is appended to the existing architecture job. All 224 readiness scores remain unchanged; Business Documents remains 123/160. This is not a production migration, independent historical review or manual accessibility acceptance.

## Phase 71 · Delivery group discovery correction

- At [ceb4907](https://github.com/ithute-stak/ithute/commit/ceb4907ac0d7e1319edb6a42291cb64f29ccb38b), the [lightweight architecture job](https://github.com/ithute-stak/ithute/actions/runs/52928771375/job/163866192440) failed when unittest discovery imported the new database rehearsal before the product dependencies were installed. The earlier 14 architecture tests and static Dart analysis passed; the discovery error was a missing cryptography dependency, not a failed data-authority assertion. Dependent jobs were skipped. Move all database, cryptography and product imports into the explicitly invoked rehearsal, as in the existing v1/v2 script. No test is removed or relaxed, and the workflow still runs the full v3 exercise with the product packages installed.
- The dependency-free complete discovery rerun passed all 10 tests. The explicit disposable PostgreSQL issuer-group exercise passed again (three notes and annual counters, two inactive issuers, atomic rollback, concurrent replay and restore). Other original workflow results were still pending when the correction was prepared. Recheck all 16 workflows and 20 architecture jobs against the corrective SHA. Keep all readiness scores unchanged.


## Phase 70 · Delivery note browser keyboard correction

- At [0771524](https://github.com/ithute-stak/ithute/commit/07715242dcaad72d0958f1830c93be8ef5573fe3), 15 of 16 workflows and 19 of 20 architecture jobs passed on the exact SHA. The dependency-free boundaries job and [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52929274206/job/163868908602) passed, including all three delivery seed versions. The [Business Documents standalone job](https://github.com/ithute-stak/ithute/actions/runs/52929274206/job/163868908780) passed 15 backend and 36 native and 36 Chrome widgets. Preserve the unresolved [compiled frontend regression](https://github.com/ithute-stak/ithute/actions/runs/52929274206/job/163867843430): sign-in succeeded, but the first delivery field's mirrored semantics input was not visible after opening its automatically focused editor. No delivery POST occurred.
- The corrected browser exercise types into the actual active editing control and follows the text fields by Tab rather than clicking the hidden mirror. It still waits for exact text before and after rendering each field, expects the original HTTP method/status sequence, asserts the exact submitted content and read-only receipt, and compares restored product records and audit events. Shared sign-in click behavior is unchanged. An additional narrow widget case checks initial issuer focus, each Tab destination, the default quantity and the submitted reviewed fields. The local loopback HTTP restore/receipt exercise passed again; 103 Dart source files parsed without syntax errors. Compiled keyboard behavior and the new widget case remain unverified locally because Flutter and Playwright are not available in the reconstructed workspace. Recheck the entire CI gate before advancing. Keep all scores unchanged.

## Phase 70 · Delivery form heading and compiled input correction

- At [05e5ba9](https://github.com/ithute-stak/ithute/commit/05e5ba96d10dfcdb0d44235a15e69a5bdeb77616), the [standalone Business Documents job](https://github.com/ithute-stak/ithute/actions/runs/52934306695/job/163885047367) passed 15 backend and 37 native and 37 Chrome cases, including the new widget keyboard traversal. Nevertheless the [compiled signed-in Chromium exercise](https://github.com/ithute-stak/ithute/actions/runs/52934306695/job/163884529822) still failed before any delivery POST, timing out on the actual editing-control readiness wait. The native and widget Chrome result is not evidence that the compiled renderer attached a DOM editor after programmatic focus. At review, 15 workflows had passed, the architecture workflow remained open, and its frontend regression had failed. Retain the full failure and recheck the persistence result on that exact SHA.
- On opening the standalone delivery editor, focus its accessible form heading rather than the first text input. This also avoids prematurely opening a mobile keyboard. The narrow widget exercise verifies heading focus, each Tab destination, exact fields and reviewed payload including the default quantity. The compiled browser exercise uses the signed-in browser's real labelled field interaction instead of relying on a programmatic HTML editing focus; its labels (not values) are logged for failure diagnosis. Keep all exact POST, receipt, no-replay and restored audit/content checks unchanged. The local HTTP restore exercise, 15 backend tests and ten dependency-free discovery tests passed; 103 Dart sources parsed. Both compiled interaction and revised widget focus await hosted execution. Preserve the readiness matrix.
- The separate Operations candidate remains unpushed until the entire gate passes. Its local backend, two MFA-mode restore and lost-reply exercises, 512-server threshold comparison in both security modes and isolated HTTP fixture have passed; the narrow widget and compiled browser checks have not been executed locally. No production action.

## Phase 70 · Complete the delivery interaction regression

- At [e140773](https://github.com/ithute-stak/ithute/actions/runs/52936159370), 15/16 workflows and 19/20 architecture jobs passed. The 15 Business Documents backend and 37 native and 37 Chrome widget cases passed. The [compiled frontend regression](https://github.com/ithute-stak/ithute/actions/runs/52936159370/job/163890731191) reached and typed the issuer, but the Recipient click was intercepted by Sign out before any delivery POST. The correction traverses the remaining fields from real editing focus using Tab, preserving every exact posted value, saved receipt, no-replay and restored audit assertion. Local HTTP rehearsal and 15 backend tests passed; compiled interaction must still pass on the next exact SHA. No score change.

The next independent work remains staged, not yet credited. Resolve the red browser regression before submitting unrelated work.

## Phase 70 · Stable delivery form traversal and focus visibility

- At [0a8d27e](https://github.com/ithute-stak/ithute/actions/runs/52942406253), 15/16 workflows and 19/20 architecture jobs succeeded. The [actual compiled delivery browser](https://github.com/ithute-stak/ithute/actions/runs/52942406253/job/163911601985) typed issuer, recipient and address using real click/Tab, then timed out waiting for the editing control at Issue date before a delivery POST. All six preceding compiled browser exercises, persistence and every standalone job passed. The new product form groups traversal in stable widget order and retains the actual focused field in the Flutter scroll area after layout; the browser continues real Tab through the default quantity and deliberate Review, with non-value focus diagnostics on failure. The narrow widget regression now checks backward/forward traversal and keyboard review. No weakened data, receipt, replay or restore assertions. Local HTTP receipt rehearsal, 15 Business Documents backend tests, 10 dependency-free independence tests, 14 architecture tests and Dart syntax passed. The broader local sources reported 324/398 product cases passed (74 service skips), 68 shared tests plus five subtests, product login/security/196 audience pairs and product/session scopes passed. Hosted compiled interaction and updated widgets remain pending; do not award readiness points.

The register and paired installation acceptance work is staged independently while this red gate is resolved. It has not been added to the draft or scored.


## Phase 70 · Delivery quantity editing and keyboard Next action

- At [90b6441](https://github.com/ithute-stak/ithute/commit/90b644100d338807d06c0dfbeac19e80c1d428d7), 15/16 workflows and 19/20 architecture jobs passed on the exact SHA, including all 14 standalone jobs, including the [Business Documents job](https://github.com/ithute-stak/ithute/actions/runs/52944439042/job/163919457020) with 15 backend and 37 native and 37 Chrome widget cases. The [compiled frontend regression](https://github.com/ithute-stak/ithute/actions/runs/52944439042/job/163918404979) advanced through all five required text fields, but timed out waiting for the prefilled quantity editing control. The delivery POST was never executed. The correction uses the normal explicit Next input action to advance from item description to quantity and then the existing deliberate Add-item/Review keyboard path. The native/Chrome narrow widget case now checks both Tab and Next paths, updates quantity from one to two, and verifies exact reviewed data. The compiled browser exercises a genuine quantity edit and requires the changed quantity in the visible review, exact submitted request and exact matched receipt. It still checks the original unavailable reply, separate actor denial, no replay, sign-out, unchanged product snapshots and preserved numbering/activity.
- Local 15 Business Documents backend, 10 dependency-free independence and 14 architecture unit tests passed; 103 Dart syntax trees and 14 mutually exclusive browser selections checked. No local Flutter or PostgreSQL executable is available in this execution environment, so the updated disposable PostgreSQL HTTP and compiled browser exercise must run in CI. No scoring change. Keep the staged paired candidate packaging/224-cell register separate until the exact red gate is resolved.

## Phase 70 · Accessible delivery review line

- At [76d06c1](https://github.com/ithute-stak/ithute/commit/76d06c1d172525777123976683a8e5757893ec30), all 16 workflows were terminal, with 15 successful and 19 of 20 architecture jobs successful (including persistence and all 14 standalone jobs). Business Documents passed 15 backend and 37 native and 37 Chrome widget cases. The [compiled frontend job](https://github.com/ithute-stak/ithute/actions/runs/52947273822/job/163927856171) entered all five text values, explicitly changed the quantity to two, and successfully performed the keyboard review GET (200). It then timed out while finding the reviewed item in the compiled accessibility tree, before any delivery POST. The correction preserves keyboard traversal and gives each reviewed line a separate accessibility node with its exact visible quantity and description. The narrow widget test now checks the visible and semantic quantity, and the compiled browser requires the exact semantic line before saving. POST body, unavailable reply, read-only receipt, denial, no replay, numbering and unchanged source comparisons remain unchanged.
- Local 15 backend, 10 independence and 14 architecture cases passed; 103 Dart syntax trees checked. This host still lacks Flutter and PostgreSQL; exact expanded native, Chrome and compiled receipt verification must run in CI. Do not adopt unrelated packaging/Identity/Operations changes until the latest compiled gate is green. All 224 scores unchanged.

### Review heading and semantics handle correction

At [959250c](https://github.com/ithute-stak/ithute/commit/959250c50fd0799082377ab909cac88cc0b8a2d2), all 15 non-architecture workflows passed. The [Business Documents standalone job](https://github.com/ithute-stak/ithute/actions/runs/52950908199/job/163940765457) passed the backend and analysis but failed one of 37 native widgets because the new semantics handle was disposed after Flutter's invariant check; Chrome/build in that job was skipped. The [compiled frontend job](https://github.com/ithute-stak/ithute/actions/runs/52950908199/job/163940054388) built the actual web app, entered all five text values, changed quantity and completed the review GET, but still could not find the visible reviewed line; no delivery POST occurred. The remaining persistence job passed; all 16 workflows were terminal, 15 successful, and 18 of 20 architecture jobs passed. The corrective code disposes the semantics handle in a finally block before the widget exits, focuses and scrolls the review heading (instead of the edit button below the summary), and keeps keyboard order and Escape correction available from the review. The compiled browser accepts the exact same reviewed content when represented as accessible text or aria-label and permits ordinary viewport scrolling. It still requires the exact new quantity and rejects the old one before sending, then checks the exact POST body, unavailable reply, read-only first-revision receipt, no replay, restored counts and unaffected source. The edited Flutter widgets and compiled browser require exact corrective-SHA CI; no points awarded.


### Compiled review boundary and browser evidence

The exact [755b564 run](https://github.com/ithute-stak/ithute/actions/runs/52953491299) is terminal: 15 of 16 workflows and 19 of 20 architecture jobs passed. All standalone jobs including Business Documents passed. Its 15 backend, 37 native and 37 Chrome widget cases, analysis and release web build passed. The [frontend failure](https://github.com/ithute-stak/ithute/actions/runs/52953491299/job/163948598273) remains before any delivery POST: five fields and explicit quantity entry, then review GET 200, followed by a missing visible heading. The corrected summary establishes an explicit accessibility boundary so the heading and exact immutable lines remain separate from action controls. A native/Chrome widget assertion also requires the heading semantics. The compiled check now first waits for the actual review action, checks exact visible text/ARIA or the actual nonignored Chromium accessibility-tree node with an onscreen DOM box, rejects the old quantity, and uses bounded ordinary scroll positions. It logs known fixture matches, semantic-node roles/bounds and a bounded synthetic review-only crop if the exact review fails, not password/token values or real records. This is diagnostic evidence until the compiled gate passes: the heading timeout alone does not prove whether values, clipping or semantics caused it. Exact outgoing request, committed unavailable response, read-only receipt, scope, no replay, counts, original source and sign-out checks remain intact. Local 15 Business Documents backend cases, Python compile and 22 Business Documents/shared Dart syntax trees passed; Flutter and PostgreSQL are unavailable locally. All 224 criterion scores remain unchanged; the previously staged packaging/register, Identity, Operations and representative workload packages remain independent and unpublished.


### Offline font rendering correction

The exact [8c276e9 frontend job](https://github.com/ithute-stak/ithute/actions/runs/52959730301/job/163969357565) reached the real review after typing all synthetic fields, replacing quantity and receiving GET 200. The new diagnostics observed Edit details and Save delivery note, with the central panel at y708–812 and neither expected heading nor line in the actual Chromium DOM or AX tree. All five viewport samples had identical geometry. The bounded synthetic screenshot was decoded and inspected: only colored control backgrounds were visible, with no text at all (including button labels). No delivery POST was sent. This distinguishes missing rendered text from an assumed wrong quantity or an offscreen review. The Business Documents pubspec had no local font family, while its compiled browser deliberately blocks external assets. The correction reuses the four existing licensed Roboto files and Apache license from the repository's iMail frontend as identical Git blobs, declares them in the Business Documents package, and explicitly opts this product's shared session shell into the packaged family without changing the default for other products. The compiled test verifies all four manifest entries, exact built/source asset hashes and license, and that the actual browser fetches the regular face from its loopback origin. External font requests remain blocked. Preserve the immutable exact heading/line and old-quantity rejection, exact POST, 503 recovery, receipt, source and restore checks and sign-out. This font fix still requires real compiled verification; a missing-text screenshot does not prove the reviewed value itself.

Local 15 Business Documents backend cases, 22 shared/Business Documents Dart syntax trees, Python compile and YAML checks passed. All four TTFs match the source blob SHAs and their character maps include each exact review character, including multiplication sign. Native/Chrome/build/compiled acceptance cannot run on this local host. No points awarded.

## Phase 70 · Criterion closure across the catalog

- The 224-cell register now derives next acceptance exercises and product-specific priorities from the validated matrix. At the current unchanged scores, 176 next-level cells are local candidates, 17 are mixed and 31 require external evidence. These are candidate reviews, not earned points or a guarantee that the 499 missing points to the individual 159 targets are locally attainable.
- Criterion 11's first shared acceptance exercise combines each product's selected first-party wheels and compiled web assets into an unpublished candidate, rejects mismatched inventories, checks a fresh install and runs the unchanged installed backend tests in an isolated process. All 14 local first-party installs and test suites passed using synthetic static assets; 294/398 cases passed and 104 skipped. The actual compiled web assets and all exact-SHA workflows must pass before review. Keep the existing source-kit, wheel-only, operator browser and persistence tests.
- Refer to [GAP_REGISTER.md](GAP_REGISTER.md) for the candidate-level definition and [ISOLATED_OPERATIONS.md](ISOLATED_OPERATIONS.md#unpublished-installed-release-candidate-rehearsal) for reproduction. The scope excludes publishing, live deployment, real providers and production migration; no score changes are recorded here.

## Phase 70 · Representative four-product mixed performance acceptance

- New synthetic Domains TTL, Hardware maintenance, Hosting reservation cancellation and Mail Operations separately reviewed request workloads have 512 records per tenant, 24 workflows per tenant, real API receipts and replay/permission/state checks. No real DNS, agent, database provider, or mail operation.
- The sequential fixture rehearsal passed all four products with 192 complete reviewed workflows and 1,536 read batches. Reconciled 4,096 records and 4,240 audit events. Real concurrent PostgreSQL loopback timing with optional security on/off is pending; all scored points retained.


## Phase 70 · Identity account lifecycle and reviewed selective session closure

- Extend the Identity factory with an explicit opt-in lifecycle bound to the exact Identity verifier. Existing callers and default routes are unchanged; no public ticket issuance is added. The actual API tests cover a complete invitation/recovery/account sign-in and sign-out sequence with security disabled and enabled, tenant and replay rejection, unprivileged new registration, recovery preserving original grants and revoking only that account's sessions, plus an enrolled factor preserved and replay rejected after recovery. Seven Identity backend cases passed locally using disposable SQLite fixtures, including both security modes. Test security tables do not establish PostgreSQL audit-trigger evidence.
- Keep the uncertain selective sign-out selection until a read-only comparison or deliberate dismissal; the expanded compiled fixture checks a committed unavailable reply after restore, exact selected/remaining devices, untouched other tenant and source, then accepts a synthetic invitation and recovery through real product UI. Verify it in the existing isolated Chromium job. The standalone widget cases and amended hosted browser/restore exercise are unexecuted locally because Flutter and PostgreSQL executables are unavailable. No criterion points credited; independently reviewed historical authority, real issuer and actual operator acceptance remain required.


### Accounting restricted statement workload candidate

Prepare the Accounting Performance criterion's next complete acceptance benchmark using the existing frozen synthetic source and recovered databases. Preserve all existing role, migration, archive, inventory and runtime verification, compare actual restricted statements and independent financial reports for every granted posted company, include three existing negative grant cases in the same six concurrent lanes, alternate both database and traversal orders, and report quantitative pass/fail at the declared local bounds. See PERFORMANCE.md. Four harness cases and the full local Accounting suite passed (50 executed, 71 PostgreSQL-only skipped out of 121). PostgreSQL, actual fixture size, timings and exact branch CI are pending; no points or production actions.


### Office full encrypted content recovery candidate

Stage a complete bounded content/history/denial workload beyond the existing list-only performance case. All three document formats, two owners with reused IDs, 180 retained encrypted revisions, actual backup and source-to-restore ciphertext comparison, 360 measured batches, unavailable-response recovery, retention, idempotent replay and conflict checks. See PERFORMANCE.md. Local SQLite fixture with simulated session verifier passed; PostgreSQL archive/native authentication and hosted acceptance remain pending. No production actions or score change.

### Integrated six-package candidate — local prepublication verification

- Base bf22deb separates bundled font paths from the source database in the existing Business Documents compiled receipt regression; the preceding dcf6b74 run proved the exact review text and POST/503/receipt but failed at source reconciliation. The integrated draft candidate preserves that correction and combines the release packaging/register, representative workflow timings, Identity lifecycle, Operations receipt, restricted Accounting statement and full Office encrypted recovery packages.
- Preserve the proven local Roboto font faces and license in the two new compiled browser products (Identity and Operations). Verify their actual compiled manifest, content hashes and loopback font response; reuse the exact prefilled numeric editing interaction that succeeded for Business Documents, rather than an intermediate empty Flutter frame. The archive test rejects changed and missing font assets. No real provider is called.
- On disposable PostgreSQL 16.2, Business Documents HTTP-only restore/receipt, the fourteen-product Identity restore suite, signed-in Operations recovery in both security modes, both Operations timing modes, full Office encrypted source/restore reads and both mixed representative modes passed. Mail Operations still flagged 25/48 and 27/48 workflow batches above two seconds. Accounting local extension btree_gist is unavailable (six test-class initialization errors); the four local workload harness tests passed and the hosted Accounting job must run the full restricted comparison. See PERFORMANCE.md for timings. Keep all 224 scores, 152 milestone and 159 completion target intact until complete exact-SHA criterion acceptance and review.

- Exact bf22deb Business Documents acceptance: frontend job 163997941311 and standalone job 163998710758 both passed. The locally repeated Identity HTTP-only lifecycle initially exposed a test-scope client shadowing the client factory; the name was separated and the full selective sign-out, invitation, recovery and tenant-isolation fixture then passed. Operations HTTP-only restore and unavailable-reply comparison passed. Offline wheel installation initially lacked setuptools in the inherited test venv; an isolated new venv reused already installed build tools (no dependency purchase or live service). All fourteen first-party wheel kits then passed the import boundary/factory checks (27 selected wheels, 653 compared files). No Flutter or compiler was available locally.

- Integrated prepublication source backend: 405 total cases across all fourteen products, 331 passed and 74 explicit skips (iMail 3, Accounting 71). Installed archive fixture: all fourteen actual first-party kits, 27 selected wheels, 653 compared installed files, synthetic (not compiled) web assets, 405 cases (301 passed, 104 explicit skips: iMail 33, Accounting 71). Separate 14 architecture Python, 5 archive/font, 3 gap-register and 4 Accounting harness cases passed. Actual compiled archive integrity/runtime and full native CI evidence remain required before awarding points.

The local disposable integration regression also passed the catalog login/optional SSO and security-enabled audience checks, product security policy, product session isolation and product API scope scripts. Explicit product test skips and the Accounting extension failure remain recorded above.

- Publication prerequisite satisfied at exact bf22deb1cbd8a11288ffd37657ab767a390cfe04: all 16 workflows and all 20 architecture jobs passed; run 52968355014. The single coherent draft batch is eligible for publication; repeat all 16/20 checks on the new exact head before awarding any new points.

### Integrated acceptance regression correction

At exact af5e987, 15/16 workflows passed, Product architecture run 52971138006 failed boundaries (164007138579) and frontend-regression (164007138291). Backend and desktop passed, standalone/shared/persistence skipped as a consequence. Business Documents compiled keyboard receipt and restoration passed within that frontend run; Identity selective-session response recovery reached signed-out state, but invitation form count failed before any browser redemption POST. The correction waits for the actual redemption controls and verifies exact transmitted input, with bounded label-only diagnostics and no changed threshold or waived assertion. The explicit shared Lifecycle composition boundary and tightly scoped fixture-only imports address the Python checker while adding negative tests; confirm all real runtime and cross-product restrictions remain intact. 15 boundary unit tests, 68 shared, 4 Accounting workload, 3 Identity lifecycle tests passed locally. The workflow's trigger, permissions, jobs and existing steps remain unchanged. Re-run the actual compiled Identity/Operations workflows and 14 unpublished kit installations; no point award until evidence reviewed. No live action.

### Integrated offline kit and Operations wire-format repair

Exact 19bfd97 architecture run 52976236820: boundaries, backend-regression, imail-desktop, imail-persistence and shared green. All thirteen completed product builds failed the offline kit path guard; Operations first failed two malformed numeric wire-value widget cases (25 passed) before build. Restrict the kit exclusion to the pinned Flutter-generated root-only regular 32-hex marker, report the name of any other rejected path, keep all runtime files and digest/install/revision assertions, reject malformed/linked/nested/hidden input (seven synthetic local tests passed). Distinguish Operations invalid wire format from valid mismatched receipt, preserve the original no-resend/disabled editor and review/dismiss focus guard (Dart syntax checked, hosted native and Chromium evidence pending). The Accounting extension-backed run compared 896 source/restored restricted statement batches, maximum 59.56 ms and no two-second breaches, 216 companies and 294 accounts with privilege/routine negative checks, before the unrelated candidate path error. No points changed; repeat exact full gate and review new criterion evidence before assigning points.

Exact 19bfd97 compiled frontend passed all preceding browser workflows including Business Documents and Identity lifecycle (invitation/recovery/selective sign-out) and failed the final Operations hostname locator before threshold GET. Correct real editor selection via the pinned form order and actual GET/POST assertions, enable the real threshold integer wire decoder and preserve strict comparison. All fourteen actual wheel fixture installs passed with the corrected root marker handling, 405 installed test cases (301 pass, 104 explicit DB skips), synthetic static assets only; exact native, Chrome and actual compiled artifact tests remain required.

Terminal 19bfd97: 15/16 workflows, 5/20 architecture jobs. Persistence job 164024690095 passed four representative two-tenant workloads in both security modes/orders with no two-second breaches and the encrypted Office source/restored exact ciphertext and revision reconciliation (180 records; 360 measured read batches, zero breaches). Preserve earlier local timing flags; independently review bounded synthetic evidence, not live acceptance.

### Compiled offline kit transport regression

Exact draft ad1c0dd, architecture run 52985551187: eleven standalone jobs green (native, compiled web kit and Chrome); 375 installed tests, 271 pass, 104 explicit DB skips. The test checkout f1dc6f8 has the identical full tree and draft parent (no actual merge). Billing/Security/Office reached the corrected artifact guard and then failed at the same TestClient import due to no installed test transport, not an artifact-content or product-runtime dependency conflict. Add the existing httpx 0.28.1 pin to the test runner for all fourteen, preserving the Starlette deprecation warning, product runtime declarations, and all previous jobs/conditions/checks. Branch-level terminal check and readback required before publication. Review the exact artifact and restricted Accounting evidence in READINESS; do not allocate points ahead of the gate.

The compiled frontend at ad1c0dd moved past the exact threshold GET, then timed out checking the prefilled value after the numeric-index click (164055051290; no browser threshold write). Source evidence supports replacing implicit semantics DOM ordering with explicit product keyboard focus and a separately exposed accessible review label. Add narrow keyboard traversal test; preserve exact request/response, 503 and isolation/restore checks; bounded diagnostics retain only known labels and boolean synthetic value matches. Native/Chrome execution pending; no score change.

Terminal exact ad1c0dd CI: 15/16 workflows and 16/20 architecture jobs passed; persistence 164055835819 eventually passed every step. No pending. Revalidate the four failures on the corrective SHA, not on a historic green build.

### Actual fourteen-product installed candidate acceptance evidence

Exact 0a5a41c, 52988718852: all 14 standalone native/build/installed-artifact/Chrome gates passed, 405 installed cases (301 passed, 104 explicit DB skips); exact checkout tree parity. All persistence steps passed. The only failing architecture job was frontend-regression 164065597033 (15/16 overall, 19/20 architecture, all terminal). Business Documents and Identity compiled workflows passed; Operations exact threshold GET, four keyboard values and replacement passed, but the exact summary label was not attached, with no threshold write. Add a focused accessible review heading with a separate semantics group, real keyboard review activation, exact DOM/AX/viewport summary checks and bounded diagnostics from the successful delivery pattern; require real compiled proof. Preserve existing POST/503/read-only receipt, restore, tenant and sign-out assertions. Readiness scores unchanged pending integrated gate and independent review.

### Phase 70 · Full offline wheel closure and mixed reviewed workflow acceptance

The exact 326a70d compiled browser regression closed the Operations review-transition failure without removing the accessible exact-change, confirmation, committed unavailable reply, restore or isolation checks. All fourteen standalone compiled candidate validations are recorded per product in READINESS. The exact 326a70d integrated gate succeeded (16/16 workflows, 20/20 architecture jobs, including persistence 164084876003). Each product's first-party installation proof was separately reviewed against its pre-existing criterion 11 7→8 acceptance, closing fourteen points (one per product). The full third-party/rollback and external operation evidence is not yet accepted.

The next coherent acceptance batch keeps existing workflow jobs/triggers/steps and adds first-party plus exact active third-party wheel replay into base-only and explicit probe/test clean venvs, real loopback API/assets, exact installed dependency inventory, and Operations and Business Documents mixed reader/writer reconciliations in both security modes/orders. Existing four-product workload samples now include process peak RSS. Local synthetic closure tests (7), mixed workload tests (6), prior archive and planning checks, Python and YAML checks passed; actual hosted 14-product wheel closure and PostgreSQL work remain pending. Keep the 152 and 159 gates and independent operating/rollback evidence limitations.

### Phase 70 · Correct the discovery gate on the combined package

Exact 5aa0565 run 52997102469 failed only the architecture boundary discovery import (15/16 workflows; three architecture jobs passed, boundaries failed, three dependency job entries skipped before standalone expansion). Correct the reviewed workload test module to support existing top-level discovery and actually execute its six cases when invoked directly. Local exact discovery 33/33, direct six cases and architecture Python 15/15 passed; readiness and register checked. Preserve the already earned 14 first-party installation points; full closure and mixed-workload acceptance remain pending at the corrective revision.

### Phase 70 · Mixed operational recovery acceptance for Office and Accounting

Preserve all prior read-focused recovery tests. Add a complete mixed post-restore maker/checker and stable-period statement workload in separate disposable Accounting databases, and an Office encrypted three-format, two-owner edit/receipt/replay workload in both security modes and both orders. See [acceptance definitions and bounds](PERFORMANCE.md#mixed-post-restore-accounting-and-office-workflow-acceptance). Local pure raw-revision reconciliation negative tests, syntax and discovery are checked; actual PostgreSQL runner evidence remains required before any criterion review. No earned points change merely for writing acceptance code.

The Office standalone owner resolver previously checked the document permission and owner binding but did not honour an explicitly installed product licence; it now also checks the configured entitlement before reaching the owner directory. Default local access without a licence adapter and permission denial remain unchanged. Two lightweight actual FastAPI tests passed locally (including permitted, expired/denied and missing-role paths; the test policy adapter is simulated). The mixed native PostgreSQL run uses actual ProductLicenses with a synthetic expired subscription, real loopback HTTP and API sign-out. Full hosted verification remains required.

### Exact terminal 77d5617 — six criterion-13 closures and next recovery batch

Exact `77d56172ab0a1ce3ae17a323d4834ae8ba3da3a2` completed [16/16 workflows, 20/20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53003134744), including both Business Documents jobs and persistence. Review of the exact hosted six-product mixed timings, separate login contention and full reconciliation closed six individual criterion-13 points, recorded in READINESS and PERFORMANCE. Remaining per-product target is unchanged at 159/160 (152 milestone), aggregate remaining deficit 479. Complete wheel closures retain 104 explicit DB-dependent skips. Next integrated batch adds the two independent mixed restored-workflow rehearsals and the optional explicit Office licence check; local focused reconciliation, direct and installed Office checks passed; native PostgreSQL confirmation remains necessary on that next exact revision. No deploy, release, production migration or provider action.


### Independent iMail reviewed batch candidate

Following the Accounting/Office restored-workflow integration, add explicit bounded v1 atomic receipt reconciliation for a reviewed tenant with one frozen source snapshot, deterministic target lock ordering and one savepoint. New synthetic native fixture covers complete schema/table transfer in two independent restoration orders, restricted-role hosted and connected sender recovery, 96 messages and 192 attachments, 48 approved receipts, 48 unchanged queued/interrupted rows, duplicate and conflicting approval rejection, late sender/attachment rollback, caller rollback, exact concurrent replay and 384 reader samples per order. An added isolated architecture step retains all previous jobs, triggers, permissions and checks. Five focused pure delta tests and broad discovery passed locally; native PostgreSQL and actual product import tests are not available locally and require exact hosted CI. No score increase yet.

### Exact a7d78b4 terminal acceptance and approved iMail batch

- [Exact integration](https://github.com/ithute-stak/ithute/actions/runs/53012235638) passed 16/16 workflows and 20/20 architecture jobs; independent criterion 13 review of the actual restored Accounting and Office mixed workloads awards exactly two points as detailed in READINESS.md and PERFORMANCE.md. Both orders and explicit scope, state/replay, time/error/memory bounds passed. Accounting 132→133, Office 128→129. No other cell changed.
- Next coherent iMail package adds a caller-owned, bounded atomic batch of explicitly approved delivery receipts across a frozen newer snapshot and isolated restore, without dispatch or startup changes. Native acceptance requires four fresh stores, all modeled tables reconciled, exact recorded attachment bytes, explicit rollback/replay, separate non-superuser role, pending receipt holdback, both execution orders and bounded concurrent readers and writers. Only synthetic cases; no runtime provider, authoritative live records or approval of restart. Local pure checks do not substitute for native PostgreSQL. No further point until exact integrated gate and manual evidence review.

### Hosting reviewed reservation and receipt acceptance candidate

Prior release-kit, cancellation and representative timing packages remain intact. Added product-local reviewed reservation and read-only exact receipt paths, complete standalone Flutter review, safe one-time credential handling, no automatic POST replay, and a separate disposable PostgreSQL/compiled browser acceptance. Both lower-level backend and widget contracts and five pure append-only reconciliation negative cases accompany it. It does not choose a live node, alter DNS, dispatch work, create actual hosting services or change the matrix. Local dependency/Flutter gaps require actual hosted regressions before scoring.

### Exact 74fadfa terminal mixed iMail review and Hosting next acceptance

Exact `74fadfa55522e59767c9a65ffe65546f00a6dece` passed all 16 workflows/20 architecture jobs, including the native approved iMail queue batch and both Business Documents gates. [Performance evidence](PERFORMANCE.md#exact-74fadfa-mixed-imail-queue-acceptance-review) supports iMail criterion 13 6→7 (132→133). No other value changed; no actual dispatch or production migration. All 14 offline closure jobs passed with 104 explicit service-dependent installed skips and 303 passed of 407 cases; native Accounting all 121 passed. Backend regression 1168 passed, 3 warnings. Next integrated Hosting complete reservation package retains the previous cancellation path and exact 201 API, adds explicit reviewed reservation, exact read-only recovery, concurrent duplicate rejection and late audit rollback. Recheck all actual regression results before reviewing its criterion scores; local package/test success is not a native acceptance.

### Hosting boundary and compiled frontend regression correction

Exact 2c69549 architecture boundary job 164199025987 rejected the internal private shared licensing import added by the Hosting test. The exact same denial assertion is retained via the public access contract, with a real expired ProductLicenses denial moved to the explicitly isolated browser composition fixture, with active-licence missing-role and foreign-tenant denial. Actual Python boundary/package checks across all 14 products and the shared manifests pass locally; no boundary whitelist changes. The separate frontend job 164199026002 passed the prior cancellation flow and returned an exact 404 review preflight for creation, but the exact accessible summary was not observed and no browser POST occurred. Added explicit real review/receipt headings and focus/scroll, native focus assertions and exact visible DOM/AX reconciliation with bounded synthetic diagnostics. The full original saved-body/503/GET-only and state assertions remain mandatory. The skipped downstream standalone, persistence and shared jobs require actual rerun on the corrected exact draft. No new readiness point.

### Hosting offline rendering correction after exact e354393

Exact e354393 terminal 15/16 workflows, 19/20 architecture jobs, frontend job 164204503745 red on the exact review heading and 512 MB line, no browser creation POST. All fourteen native/installed standalone jobs succeeded; the corrected boundary and persistence also succeeded. Downstream compiled Mail Operations, Business Documents, Identity and Operations steps skipped. The real preceding cancellation and review GET succeeded; the actual diagnostic contained review buttons but neither expected text in visible semantics or AX. The prior green delivery gate demonstrably loaded local Roboto, whereas Hosting lacked bundled typography under the loopback-only browser. Add the identical licensed product-local fonts and actual byte/HTTP font checks, exact visible accessibility-DOM text matching with hidden nodes excluded, and retain all original creation/reconciliation assertions. This addresses an observed offline dependency gap; not yet proof of the sole cause or an accepted workflow. No rubric/score or workflow-trigger changes.

### Domains standalone reviewed manual order candidate

Prepared a complete independent manual order request, immutable reference and exact receipt workflow, with explicit read/manage permissions, optional licence enforcement, no automatic resubmission after an unknown result, and no registrar/provider dispatch. The native and narrow compiled browser acceptance requires exact source/restore/audit under a separate non-superuser role with no UPDATE or DELETE on audit/order/draft history, explicit account-row-lock column grant, visible exact review/receipt and native focus, conflicting and concurrent order handling, late rollback, provider outage and fresh signed-in recovery. Preserve the previous API and independent draft/claim history. This candidate requires actual native test and hosted regression verification before any criterion review.

- Mail Operations acceptance candidate: explicit reviewed request/decision, read-only recovery by exact snapshot/action/queue reference after unavailable replies and fresh sign-in, separate authorized reviewer, scoped restore runtime, native rollback and concurrent terminal replay. Local comparator and syntax/boundary checks only until the actual hosted restored PostgreSQL and compiled Chromium run passes. Existing legacy API contract and original tests retained. No score changes; no production actions or queue dispatch.


- Exact ec56371 Hosting acceptance review: run 53036095829 all 16 workflow and 20 architecture jobs passed; standalone 164224719684, browser 164224012200 (real four offline fonts, exact visible review and receipt, 404→committed 503→GET 200, no repeat creation) and the actual restored data/rollback/concurrency/permissions fixture meet criteria 6 7→8 and 8 6→7. Hosting 122→124, 222 other cells unchanged; preserve earlier failure/skips. Domains and Mail Operations independent candidates require their own hosted native/compiled acceptance before review. No external acceptance or production actions.

### Domains restored rollback acceptance correction

Exact `15cf42ece73e51854effc5aa584518c316a7b3e5` architecture run 53039762945,
frontend job 164236081260: the Domains wheel, compiled standalone web bundle and
five comparator tests succeeded. The new PostgreSQL fixture reached its late
audit failure setup but validated an overly broad CHECK against already
restored same-tenant history. It therefore failed before any compiled domain
order POST. Narrow the test's deliberately injected CHECK to the new synthetic
order UUID, still validating all existing rows, preserving the actual late
audit failure, exact 409 and absent receipt/full-table rollback assertions.
Previous same-name terminal order and foreign history remain intact. No
score change; rerun all required gates including previously skipped downstream
compiled Mail Operations, Business Documents, Identity and Operations.

### Developer independent disabled client workflow candidate

Prepared a product-local reviewed disabled client workflow, independent
approval and scoped audit-bound receipt, explicit licence and elevated role
checks, recoverable lost reply with fresh signed-in GET-only lookup, with
installed backend, narrow widget and restricted PostgreSQL/compiled browser
acceptance. Legacy registration and disable APIs remain compatible; no active
client, key, webhook or provider request is created. Local pure comparison
covers all restored tables and rejects contradictory histories. The exact
native and compiled gate and independent criterion review are required before
changing any scores. The 224-cell matrix and threshold are unchanged.

- Hardware criterion-closure candidate: owner-reviewed standalone inventory registration, single atomic append-only audit receipt, conflict and same-operator replay, fresh read-only recovery during directory outage, and a synthetic restricted restored PostgreSQL plus compiled browser gate. Existing legacy registration remains unchanged. Exact acceptance and criterion 6/8 review pending; no provisional credit.

- Exact a718fa0 full terminal validation: run 53043266553, 16/16 workflows and 20/20 architecture jobs; Domains and Mail Operations criteria 6 (7→8), 8 (6→7) accepted against exact compiled and restored evidence. 122→124 each, 220 remaining cells unchanged. New Developer and Hardware registration candidates remain independently unscored pending their exact gates.

- Exact ebce0cb boundary failure (53051738460 / 164275531753):
  forbidden `test_workflows` import in new Hardware test module before
  downstream standalone/persistence matrix expansion. Move the two unchanged
  test cases into the existing Hardware Workflows class and rerun the full
  existing import/architecture and all dependent gates. No rule exceptions,
  test removal or score changes.

- Exact ebce0cb frontend 164275531658 additionally failed on psycopg's literal
  LIKE percent parsing in the Developer rollback constraint before browser
  staging. Replace only the prefix predicate with equivalent left/length
  equality, retain exact tenant-specific rollback and prior foreign audit.
  Hardware compiled registration passed. Current terminal 15/16 workflows,
  2/20 expected architecture jobs successful, 2 failed, 16 dependent not run.
  Delivery note, Identity and Operations later browser steps skipped; repeat
  on the corrective SHA. No points awarded for either newly implemented workflow.


### Developer registration standalone analyzer correction (1 January 2027)

Exact `2bfdd6650073e045aabfa0e3ce9d6c8520a79c37`, [Product architecture 53053643476](https://github.com/ithute-stak/ithute/actions/runs/53053643476), completed 15/16 workflows and 19/20 architecture jobs. Boundary, backend, persistence, shared and compiled frontend jobs succeeded. The actual compiled frontend [164281712552](https://github.com/ithute-stak/ithute/actions/runs/53053643476/job/164281712552) confirmed Hardware's exact visible reviewed registration and stored receipt and Developer's exact visible staged client receipt, fresh session, restored append-only history and isolated races after the prior rollback fixture fix. Hardware standalone [164282384149](https://github.com/ithute-stak/ithute/actions/runs/53053643476/job/164282384149) passed 47 native and 47 Chrome widgets, 20 installed service tests, analyze and build. Business Documents standalone and its compiled browser regression passed. However Developer standalone [164282384103](https://github.com/ithute-stak/ithute/actions/runs/53053643476/job/164282384103) failed analysis at `test/staged_client_test.dart:16:5` with `equal_keys_in_const_map` after 15 installed backend cases passed; the subsequent native/Chrome/build cases did not execute. The corrective test uses one immutable identity binding and separate approved/requested scope lists, preserving every widget assertion and all application code. No score changes: rerun all required workflows/jobs and review the full acceptance evidence before closing criteria 6 or 8. No production, release, deployment, credentials, payments or real communications.

- Billing internal catalog proposal acceptance prepared: separate opt-in
  versioned tenant-private proposal and independent decision records; receipt
  recovery across fresh session; no public catalog, subscription, usage or
  financial mutation. Exact restored PostgreSQL, both authentication modes,
  concurrent replay/decision, stale source, injected rollback, browser and
  all previous checks are required on the eventual published revision. No
  additional readiness points assigned from local source or syntax checks.

- Identity uncertain-redemption acceptance prepared: retain the original
  normal invitation/recovery browser; add two committed unavailable replies,
  explicit visible unconfirmed guidance, deliberate fresh sign-in, private
  storage-error response and no replay. The restricted source/restore exercise
  retains original pre-issued synthetic tickets, isolates runtime from source,
  tests both security modes, late rollback, scope/expiry, concurrent single
  redemption, exact account/session/device/request/audit delta, enrolled
  factor replay and sign-out. Actual hosted PostgreSQL and compiled Flutter
  evidence required; no points assigned from local syntax and pure oracle.

### Exact 1736972 terminal acceptance review — Hardware and Developer

[Product architecture run 53057987699](https://github.com/ithute-stak/ithute/actions/runs/53057987699) for exact draft 1736972c9a9b93b7d31e58c3d51e44a7a0cd0a3d completed 16/16 workflows and 20/20 architecture jobs, checked 1 January 2027 02:16 Maseru. [Persistence 164296580376](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164296580376) succeeded including all restored workloads, restricted offline comparisons, all fourteen Identity link/withdrawal rehearsals and disposable wheel sign-ins.

[Frontend 164295777209](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164295777209) completed the real compiled Chromium steps. Hardware exact visible review “Reviewed station · LAB-NEW” and fresh-session “Stored registration for LAB-NEW.” appeared with all four local Roboto faces and no external font host. Developer exact visible “Check disabled client details”, “Name · Synthetic stage”, “fixture.stage · email · mail.read” and “Staged client receipt: fixture.stage · email · mail.read” appeared together across review and fresh receipt. Both completed the actual synthetic unavailable-response and restricted PostgreSQL append-only restoration and actor/tenant isolation checks, including prior rows, replay/concurrent single commit and late rollback tests. Business Documents explicitly confirmed DOM and accessibility tree “2 × Parcel” and not “1 × Parcel”, exact reviewed delivery after one committed unavailable reply and restore; Identity and Operations later browser steps also passed.

[Hardware standalone 164296580574](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164296580574): analyzer clean, 20 installed backend cases (zero skipped), 47 native and 47 Chrome widgets, compiled web build and first-party offline closure. [Developer standalone 164296580652](https://github.com/ithute-stak/ithute/actions/runs/53057987699/job/164296580652): analyzer clean after the duplicate const map correction, 15 installed backend cases (zero skipped), 23 native and 23 Chrome widgets, compiled web build and offline closure. Business Documents standalone also passed (15 installed backend, 37 native, 37 Chrome, analyze/build).

- Hardware criterion 6 **7 → 8**: substantial standalone registration editor with reviewed corrected input, accessible visible description, explicit save and fresh receipt recovery; criterion 8 **7 → 8**: existing product-owned equipment/telemetry/maintenance plus actual standalone inventory creation, exact restricted restored history, operator and tenant isolation, conflict/replay and rollback, without external device effects.
- Developer criterion 6 **7 → 8**: substantial standalone disabled client staging editor with separately reviewed intent and approved binding, accessible visible reviewed name and scopes, exact fresh receipt; criterion 8 **7 → 8**: existing access approval/revocation plus actual scoped disabled client inventory workflow, conflict/replay/rollback and restored local product-owned history, without issuing client credentials or executing a provider operation.
- **Hardware 123 → 125/160; Developer 123 → 125/160.** Exactly four of 224 matrix cells change; other 220 unchanged. This is local workflow evidence, not physical inventory acceptance, credential issuance, independent historical source mapping, human accessibility or live operator/provider acceptance. All 14 remain below 152 and 159.
- Backend host regression 1,168 passed with three warnings plus seven additional tests. Shared backend ran 68 and shared frontend ran 50 native and 8 Chrome cases. Across all 14 source-free installed backend suites, one identical repeat counted: 413 cases, 309 passed, 104 explicit service-dependent skips (Accounting 71; iMail 33). Accounting's separate disposable PostgreSQL suite ran all 121. These build/test counts do not independently award points. Existing Node.js action deprecation, Starlette/httpx and punycode warnings remain visible in the exact logs.

The two new Billing and Identity candidate acceptance packages are integrated as one reviewable batch; their own points stay unchanged pending exact hosted results. Keep the 152 and 159 gates unchanged.

### Exact 927e967 discovery correction (1 January 2027)

Exact draft 927e9676c00efa4672f3e42478426b7c3a7d80a9 ended 15/16 workflows. [Product architecture run 53060998402](https://github.com/ithute-stak/ithute/actions/runs/53060998402) had three successful jobs (frontend-regression 164305703404, imail-desktop 164305703618, backend-regression 164305703651), one failing boundaries job 164305703737 and skipped shared 164306257083, persistence 164306257063 and standalone matrix 164306255698 (14 product jobs not expanded). The architecture boundary unit tests passed all 15 cases before broad independence discovery failed: test_identity_lifecycle_delta imported its oracle using a package-relative import while unittest discover -s scripts/independence imports tests as top-level modules. This produced one import error among 76 discovered cases. Correct only the import to the existing absolute scripts.independence namespace; preserve test bodies, oracle, app code, conditions, workflow triggers and permissions. The exact failure was reproduced locally, then all three oracle tests passed both discovery and module invocation, and the entire exact 78-test independence discovery passed (including existing offline dependency-closure checks). The 224-cell checker and gap register also passed without changing scores. A local architecture fixture invocation could not run in the partial source workspace because products/imail was absent; the previous hosted architecture unit tests had passed. Hosted full gates must rerun.

The actual compiled frontend job succeeded, including the new Billing reviewed terms (“4 mailboxes · 2 domains · 12 months”, “Reviewed internal plan · LSL 12500 minor units”), synthetic whole-table reconciliation and receipt, and both new Identity committed-redemption unavailable-response notices with deliberate fresh login. Business Documents remained green, including DOM/AX “2 × Parcel” and absence of “1 × Parcel”. No score change yet: the full restored Identity lifecycle fixture, shared, native/Chrome and offline packaging suites were skipped downstream of the discovery error. Require 16 workflows and 20 architecture jobs on the corrective SHA before reviewing new points. No production migration, deployment or provider/commercial/physical acceptance.

### Exact 43854f5 terminal acceptance review — Billing and Identity

On 1 January 2027 the exact draft [43854f5c4bcfef7c4fd8d899f980573073350e71](https://github.com/ithute-stak/ithute/commit/43854f5c4bcfef7c4fd8d899f980573073350e71) passed all **16/16 workflows and 20/20 architecture jobs** in [Product architecture run 53064585289](https://github.com/ithute-stak/ithute/actions/runs/53064585289). The prior discovery failure at 927e967 is retained above. The corrected [boundaries job 164317420758](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317420758) actually ran 78 independence discovery cases and 15 architecture tests. The [frontend job 164317420912](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317420912) passed Billing private catalog proposal lifecycle twice (HTTP-only and compiled Chromium), restricted whole-table reconciliation, actual isolated actor/tenant and licensing checks, immutable decisions and rollback/race exercises. Actual exact visible labels “4 mailboxes · 2 domains · 12 months” and “Reviewed internal plan · LSL 12500 minor units” were matched before the proposal, after the committed synthetic 503 and in a fresh session; a separate decision also committed once with a simulated unavailable reply. The existing draft withdrawal path also passed. These internal proposals are deliberately non-applying: no public catalog change, subscription, invoice, provider payment or commercial approval was executed.

The same compiled job ran Identity invitation and recovery normally and again with both successful redemption replies replaced by synthetic 503s. It verified the visible exact notice “Password result unconfirmed. Sign in with the new password before requesting another code. Do not resubmit the same code.” twice, followed by fresh sign-in, separate session sign-out and unchanged unrelated state. The [persistence job 164317917672](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917672) explicitly passed the new **restricted restored** invitation/recovery exercise in both security modes (rollback, one-winner race, exact whole-table reconciliation, separate tenant and fresh sign-in). The existing fourteen-product locked invitation/reset/simulated SSO and recovery regressions passed. These are local issued synthetic codes, not provider or real issuer acceptance.

[Billing standalone 164317917949](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917949) ran 13 installed backend cases, 33 native and 33 Chrome widgets, analysis and build. [Identity standalone 164317917945](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917945) ran 7 installed backend cases, 11 native and 11 Chrome widgets, analysis and build. All fourteen offline candidate jobs passed: one installed-source-free repeat totaled 417 cases, 313 passed and 104 explicit service-dependent skips (Accounting 71, iMail 33; the repeated identical installation is not double-counted). Accounting separately ran all 121 disposable PostgreSQL native tests. [Host backend 164317420561](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317420561) passed 1168 tests with 3 warnings and another 7 targeted tests; [shared 164317917714](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917714) passed 69 backend, 54 native Flutter and 8 Chrome cases. Both Business Documents red gates remain closed: exact visible DOM/AX “2 × Parcel”, not “1 × Parcel”, one committed unavailable reply and restored receipt in frontend; [standalone 164317917992](https://github.com/ithute-stak/ithute/actions/runs/53064585289/job/164317917992) 15 backend, 37 native and 37 Chrome passed. No failed or pending job in this exact gate.

Criterion review, not a CI-based score increase:

- Billing criterion 6 Frontend **7 → 8**: substantial independently usable tenant-private catalog proposal review, correction, deliberate submission, independent decision and exact persisted recovery in the compiled standalone client. Billing **124 → 125**. Criterion 8 stays 8: a non-applying proposal does not complete actual catalog administration, commercial lifecycle or authoritative prior plan evidence. No other Billing cell changes.
- Identity criterion 5 Backend **7 → 8**: actual independently configured local account lifecycle API in both security modes, including persisted outstanding codes on restricted restored stores, validation, one-winner redemption, rollback, replay and exact unrelated-state reconciliation. Criterion 6 Frontend **7 → 8**: complete compiled standalone selective sign-out, invitation and recovery, explicit uncertain-result feedback and successful fresh authentication after the committed unavailable response. Criterion 8 Business functionality **6 → 7**: locally usable invitation and password recovery lifecycle with preserved accounts, enrolled factor continuity, selective session handling, failure recovery and durable state; real issuer/policy administration and historical consent are still outside the proof. Identity **122 → 125**. No other Identity cell changes.
- Exactly four earned cells changed; all 220 other cells, sixteen criteria, weights, evidence standards, 152 milestone and 159 target remain. Aggregate engineering evidence 1760 → 1764/2240, 48 points above d5c7b5f (1716); 462 points below the sum of individual 159 thresholds. None of the 14 products reaches either 152 or 159. Independent human, provider, commercial and historical authority reviews remain separate; no real payment, communication, production infrastructure, data or migration, release, deployment or merge.

### Security historical decision receipt acceptance candidate

The existing explicit tenant-local role proposal and independent review are preserved. A lost decision response previously discarded the reviewed selection and required reloading the queue, which cannot tell a reviewer whether their own decision committed. Security now opts into a historical GET-only receipt for the exact request ID. Only a currently authenticated MFA-verified independent reviewer with direct review permission (and the applicable configured licence) can recover their own approved/rejected history. Request ownership, version, role/rights, original requester, independent reviewer, tenant, two ordered append-only role events, exact reference and time are checked; pending, cancelled, missing, contradictory and other-reviewer history is not a receipt. The receipt never asserts current permissions, contacts an issuer or changes an assignment. No new shared surface is enabled for other products and the legacy decision POST is unchanged.

The standalone Security reviewer keeps the reviewed ID, subject, requester, role and permissions during an unavailable reply, checks the stored receipt explicitly without repeating the decision, and allows a fresh signed-in historical lookup. The complete acceptance gate is in [the disposable rehearsal](ISOLATED_OPERATIONS.md#security-historical-decision-receipt-after-an-unavailable-reply). Targets are criteria 6 and 8 (currently 7/10 each); **no Security point is awarded** pending actual exact hosted restricted PostgreSQL, native and Chrome widget tests and compiled browser. Physical accessibility, independently approved historical source/actor authority and real operator acceptance remain open.



### Exact 1346c40 terminal Security acceptance

The exact draft [1346c40f9257d199610231bbcaaaed08153dad0f](https://github.com/ithute-stak/ithute/commit/1346c40f9257d199610231bbcaaaed08153dad0f) passed all [16 workflows and 20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53072250977). Security actual restricted PostgreSQL rollback/race/whole-store proof and compiled MFA independent decision, committed synthetic unavailable reply, fresh historical receipt and withdrawal passed (frontend 164342215269). Security standalone 6 installed/14 native/14 Chrome and shared 73 backend/56 native/8 + 2 Chrome passed. Business Documents both original gates remain green. See the [criterion-level review](READINESS.md#exact-1346c40-terminal-acceptance-review--security): criteria 6 and 8 each 7→8, Security 124→126; all other cells unchanged. Retain the 104 explicit installed-kit service-dependent skips and 3 host warnings. No actual historical authority, provider, operator or production acceptance claimed.

### Customer Operations exact support assignment acceptance candidate

The existing open-ticket claim review, current staff adapter checks, tenant-account serialization, immutable claim audit and legacy API contracts are retained. A versioned deterministic claim audit identifier binds a new exact reviewed snapshot without modifying original events or schemas. A separately scoped GET receipt checks only the signed-in actor's unchanged current open claim against that recorded identifier. It does not contact the staff adapter or retry the write. The standalone app preserves and compares the reviewed values after an unavailable reply and supports fresh-session lookup with explicit claim proof, not ongoing directory authority. Existing random-ID history and intervening changes fail closed.

The acceptance package includes native and Chrome widget negatives, source-free API tests, a synthetic restricted PostgreSQL restore with one-winner race and late audit rollback, whole-store reconciliation and a real compiled Chromium masked-503/recovery/sign-out step. Four dependency-free whole-store oracle cases pass locally (module and discovery); Python and workflow syntax checks are local, while full native/Chrome/PostgreSQL/compiled acceptance requires exact hosted CI. Criterion 6 is the primary target; no score change pending exact evidence and independent review. Current physical accessibility, historical actor authority and actual operator acceptance remain separate.


### Exact d430211 Customer Operations compiled receipt accessibility regression

The Customer Operations [standalone job 164363130829](https://github.com/ithute-stak/ithute/actions/runs/53078560502/job/164363130829) passed on exact draft [d4302119534a6e49a1ecda594db407be2bf81cec](https://github.com/ithute-stak/ithute/commit/d4302119534a6e49a1ecda594db407be2bf81cec). The [frontend regression 164362595662](https://github.com/ithute-stak/ithute/actions/runs/53078560502/job/164362595662) passed all four pure reconciliation cases, the restricted restored PostgreSQL HTTP-only support-claim exercise (race, rollback, scoped receipt and entirety of stored data), and the prior conflicting approval browser exercise. The actual compiled app verified the exact urgent ticket and revision 2 / two messages, deliberately submitted the exact claim, received the synthetic committed 503, displayed the unconfirmed notice, and read the stored receipt with GET 200. The visible/AX evidence matched the receipt heading, ticket and priority/revision/messages; the **exact immutable assignment reference** did not have an accessible label. Its existing selectable text occupied a visible two-line node without semantic text in the bounded diagnostic. The job failed before fresh sign-in, and the later frontend steps did not run. No Customer Operations point is earned.

The corrective candidate keeps the original selectable visible reference and adds one explicit, exact semantic label with a separate native/Chrome semantics assertion and explicit handle disposal. The existing compiled exact-reference assertion, whole-store reconciliation, replay/negative cases and fresh sign-in remain unchanged. Local compiled Flutter/Chromium are unavailable; the new exact native/Chrome/build and hosted compiled proof must pass before criterion review. The current 1766 total and all 224 cells remain unchanged. No production action.



### Exact 4ed09ca terminal acceptance review — Customer Operations

The exact draft [4ed09ca0af9464a40e3aaaa6772d2ba0ec6bdf29](https://github.com/ithute-stak/ithute/commit/4ed09ca0af9464a40e3aaaa6772d2ba0ec6bdf29) passed **16/16 workflows and 20/20 architecture jobs** in [Product architecture run 53080317458](https://github.com/ithute-stak/ithute/actions/runs/53080317458). The prior d430211 frontend failure remains recorded; its persistence job subsequently completed successfully (19/20 architecture jobs, 15/16 workflows). The corrected [frontend job 164368281518](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368281518) passed four reconciliation tests, the restricted restored PostgreSQL HTTP-only exercise and the actual compiled customer support claim. The visible exact assignment reference, exact ticket, urgent priority, reviewed revision 2 and two messages were observed both immediately after the unavailable committed reply and after deliberate fresh sign-in. One exact claim POST committed and returned synthetic 503; the read-only receipt was GET 200, directory unavailability, distinct actor/tenant/role/licence denial, one-winner race, rolled-back late audit and unchanged whole-store data were asserted. No second claim POST was sent. The [standalone job 164368764183](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368764183) passed 22 installed API cases (0 skipped), 20 native and 20 Chrome widgets, clean analysis, compiled web build and offline dependency-closure verification. Both Business Documents gates remain green, including actual DOM/AX “2 × Parcel” (not “1 × Parcel”), one committed 503 and read-only recovery in the frontend, and [standalone 164368764090](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368764090) 15 backend, 37 native and 37 Chrome cases. Downstream Identity, Security and Operations compiled steps and [persistence 164368763896](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368763896) passed; no overall job failed, was pending or skipped on this gate.

Criterion review: Customer Operations criterion 6 Frontend **7 → 8**, consistent with the rubric's substantial independently usable local editor and existing application review, new support ticket workflow with deliberate review, accessible exact persisted receipt and independent scoped recovery. Customer Operations **124 → 125/160**. Criterion 8 remains 8: the workflow is a current open assignment with a synthetic directory, not a full commercial support lifecycle, authoritative historical assignment proof or independently signed operator review. The other 223 cells are unchanged. Aggregate engineering evidence **1766 → 1767/2240**, 51 points above the original d5c7b5f (1716); the sum of individual 159 gaps is 459. All 14 remain below 152 and 159. The existing rubric and evidence requirements are unchanged.

Regression detail: [boundaries 164368281890](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368281890) ran 15 architecture unit and 85 independence discovery tests and checked all 224 entries. [Backend 164368281981](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368281981) 1,168 tests passed with 3 warnings plus 7 targeted cases. [Shared 164368763930](https://github.com/ithute-stak/ithute/actions/runs/53080317458/job/164368763930) passed 73 backend, 56 native and 8 + 2 Chrome cases. Across the 14 source-free installed backend packages, one repeat counted 420 cases, 316 passed and 104 explicitly skipped for unavailable dependent services (Accounting 71; iMail 33); Accounting independently ran its 121 disposable PostgreSQL cases. Repeated package installs are not double counted. Existing runner Node action deprecation and Starlette/httpx warnings remain visible in exact logs. No production data, deployments, migration, outside providers, real payments or communication. Independent source mappings, operator/human/physical acceptance and commercial/provider evidence remain open.

### Accounting manual-journal standalone acceptance candidate

The previously read-only Accounting UI now has an explicitly opted-in, local two-line journal preparation and independent approval/rejection workspace, default disabled. It preserves the original directory and statements APIs, SQL migrations, role ownership and existing native ledger callers; no production composition is changed. Current local session, direct product permission, active database membership, distinct reviewer and optional explicit licensing mappings are required. The operator may search and page the configured chart in the draft, selecting exact account codes without discarding other reviewed fields. The exact minor-unit strings, reference, account IDs, posting date and review actor are verified before displaying an immutable receipt. Both unavailable submission and decision replies require a deliberate GET-only reconciliation; no POST retry. The [disposable rehearsal](ISOLATED_OPERATIONS.md#accounting-restricted-standalone-manual-journal-review) exercises native restricted restored PostgreSQL in both security modes, exact whole-store reconciliation, rollback, one-winner races, conflicting retries, live fixture permission withdrawal, invalid scopes and licence, closed periods, rejected entries excluded from statements and real compiled separate-actor preparation, decision and fresh receipt. No production connection or migration.

Criterion 6 is currently 7/10 and Accounting remains 133/160. Genuine hosted proof, including all existing required regressions, is pending. No provisional score. Multi-line entry, source/reversal, receivables/payables and inventory UI, independent chart/opening balance/owner authority, human accessibility and actual operator acceptance remain outside the narrow scope. The Customer Operations correction is now fully green at 4ed09ca; this independent candidate may enter the new draft-only CI gate. Accounting's own criterion remains unchanged pending its exact hosted proof.

### Exact f465718 Accounting architecture boundary regression

The [Product architecture boundaries job 164377206641](https://github.com/ithute-stak/ithute/actions/runs/53083101154/job/164377206641) rejected exact [f46571856bdeefad2a40ea4ff7c91e25a3180c67](https://github.com/ithute-stak/ithute/commit/f46571856bdeefad2a40ea4ff7c91e25a3180c67): the new Accounting API directly imported four psycopg exception types, contrary to the existing product boundary. Standalone, shared and persistence jobs were skipped downstream of that failure; the independent frontend regression was still running at diagnosis. Move these exact expected database rejections into the existing Accounting persistence adapter and translate only the specified permission, check, foreign-key and uniqueness cases to domain errors around the entire new journal transaction, including deferred commit. Preserve the same API 403/409 outcomes, original ledger and connection contracts and generic unexpected outage propagation. Add a source-free targeted mapping test and retain all original architecture checks, tests, workflow conditions and acceptance assertions. No new Accounting point, no production actions. The previously verified Customer Operations point belongs to the fully green 4ed09ca gate and is retained.
The actual repository architecture import checker was run locally against exact original and corrected paths: it reproduced all five original forbidden-import diagnostics and reports zero for the corrected API, persistence adapter and existing PostgreSQL test module. The new test exercises expected business rejection mapping and verifies an unexpected connection failure is propagated unchanged, including no exposure of internal error detail in the mapped exception. Local Python syntax passed; psycopg, PostgreSQL and Flutter are unavailable in this executor, so actual native and browser proof requires the corrective hosted run. Keep all workflow definitions unchanged and the 224 matrix entries intact.

### Exact 0b0b5b2 Accounting manual journal acceptance

Exact [0b0b5b2bd88ff5010c6ed6ba7b96b2a62ba68383](https://github.com/ithute-stak/ithute/commit/0b0b5b2bd88ff5010c6ed6ba7b96b2a62ba68383) passed all **16/16 workflows and 20/20 architecture jobs** ([architecture 53083478671](https://github.com/ithute-stak/ithute/actions/runs/53083478671)). The direct database-driver API import failure at f465718 remains recorded; no failed or pending job at the corrected exact SHA. The [compiled frontend job 164378417752](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164378417752) ran the restricted restored manual journal gate with security disabled and enabled (two decided journals, four lines, eight audit records; original source unchanged in both modes). In real isolated Chromium at 03:46–03:47 UTC, the native review showed literal amount 9007199254740993 minor units on both selected debit and credit accounts, date, reference and description; an exact pending journal was recovered by GET after a committed synthetic 503 and independently approved by a separate local reviewer. A second committed unavailable reply was recovered by GET, followed by a fresh clerk sign-in, exact posted receipt, preserved original journal ID, and visible independently computed Assets 18014398509482086 and Profit 18014398509481986. Both scopes retained current permissions, foreign records, rollback and concurrency/replay gates. The actual compiled local fonts loaded without external font requests; Business Documents exact 2 × Parcel stayed green. These are disposable loopback rehearsals, not real postings or customer transactions.

Criterion review: Accounting criterion 6 Frontend **7 → 8** for a substantial independently usable local editor, from focused company/chart and statements selection to complete two-line journal preparation, deliberate review, independent decision, and immutable exact receipt recovery even after two lost write responses. Accounting **133 → 134/160** (83.8%, 25 short of 159). Criterion 8 was already 9 and is unchanged; no other criterion, product, rubric, weight, or evidence threshold changes. Multi-line and source/reversal workflows, full receivables/payables, stock UI, real operator acceptance, human/physical accessibility and independently approved historical chart and opening balances remain separate unmet evidence.

Regression evidence: [Accounting standalone 164379088574](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164379088574) passed native analysis, 50 native widgets, 45+5 Chrome widgets, compiled release build, 126 actual disposable PostgreSQL cases and offline package dependency closure. Across one exact source-free repeat of the 14 installed suites, 425 cases = 321 passed + 104 explicit dependent-service skips (71 Accounting, 33 iMail; other products 0); the Accounting disposable PostgreSQL run had no skips. Repeat installs were not counted twice. [Boundaries 164378418186](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164378418186) passed 15 architecture and 86 independence discovery, all 224 entries, and targeted 3+7+7+2 checks. [Backend 164378417978](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164378417978) passed 1168 tests with three warnings and seven separate tests. [Shared 164379088363](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164379088363) passed 73 backend, 56 native and 8+2 Chrome cases, with paired tenant sessions. [Persistence 164379088374](https://github.com/ithute-stak/ithute/actions/runs/53083478671/job/164379088374) also passed the full isolated restores, restricted iMail queue rehearsal, bounded seeded loads and 14 kit checks. Retain dependency, font-family, Starlette/httpx and action runtime warnings; do not count service skips as passes. The scope remains synthetic; no production data, migration, deployment, integration delivery or payments.

### Private Office standalone encrypted editor — acceptance candidate

The existing local file editor and hosted Office APIs remain compatible. An explicitly configured, default-disabled standalone private session now supports a product-owner-bound library and real editing of documents, sheets and slides without an iMail host. Every read uses the verified tenant and trusted owner, permission and configured licence; the new version-save route does not expose deletion. Uncertain saves preserve their exact attempted content until a GET-only stored version confirms all fields. Sign-out clears decrypted editor/navigation state; pending later edits are distinct and never automatically replay the uncertain save. The [disposable acceptance gate](ISOLATED_OPERATIONS.md#private-office-standalone-ownership-and-exact-version-recovery) adds native API/Chrome widgets and native restored PostgreSQL in both security modes, actual compiled local sign-in, three encrypted format saves with a committed synthetic unavailable reply, fresh read-only recovery and another owner's retained library. Historical owner/key authority, human usability and live operation are separate. Criterion 1, 6 and 8 evidence requires exact hosted inspection against the existing rubric; no provisional point is awarded. The matrix is unchanged by this candidate.

### Exact d8f4250 integrated iMail packaging regression

[Private Office standalone job 164402569155](https://github.com/ithute-stak/ithute/actions/runs/53090958553/job/164402569155) on [d8f425097db2042d150bd2517bc3e4c1c36742ae](https://github.com/ithute-stak/ithute/commit/d8f425097db2042d150bd2517bc3e4c1c36742ae) passed analysis, native and Chrome tests, restored restricted encrypted owner and version receipt checks, actual compiled local sign-in/three committed synthetic unavailable save replies with GET-only recovery, fresh sign-in and offline package closure. However, [iMail Flutter validation job 164402136638](https://github.com/ithute-stak/ithute/actions/runs/53090958527/job/164402136638) failed at the existing integrated Docker build (Flutter dependency resolution exit 66): the Office package now references the shared frontend, which was excluded from the narrow Docker context and not copied into the build stage. Earlier integrated analysis, tests and direct Flutter web build had succeeded. The corrective change adds only the shared frontend allowlist and matching workspace COPY to the existing iMail mobile Docker build; final-stage public assets, cache and environment exclusions, validation steps and workflow triggers are unchanged. Local exact dependency/context paths and exclusions were verified; Docker and Flutter are unavailable locally, so the real integrated image build and browser health/route/offline-reader checks must pass on the new exact hosted revision. The original failure remains visible. No Office point is awarded until the complete 16-workflow/20-architecture-job gate passes. All 224 earned cells and the 1768 total are unchanged. No release, deployment or production actions.

### Operations disabled inventory registration — acceptance candidate

The next focused Operations acceptance package adds a complete reviewed local
disabled inventory workflow beyond the existing threshold and incident editors.
A canonical name, hostname, region and one role are explicitly reviewed and
saved once to the existing product tables using an actor/tenant-scoped reference
and atomic audit. An uncertain committed response can only be checked by GET;
the same owner can look up the receipt after fresh local sign-in. The package
does not contact the observation provider, provision a server, change legacy
APIs, or require a schema migration. A later audited metadata change prevents
misrepresenting the current record as the original registration. The
[disposable rehearsal](ISOLATED_OPERATIONS.md#operations-disabled-inventory-registration-and-exact-receipt)
covers exact data and audit reconciliation, two tenant inventories, restricted
runtime, duplicate and one-winner race, late audit rollback, both security
modes, cross-product/tenant/role/actor/licence and revoked grants, actual compiled
review and one synthetic unavailable committed reply with fresh GET-only
recovery. The new workflow adds one Operations-only step without deleting or
changing existing jobs, steps or triggers. Local pure contract and whole-store
delta tests, exact Python boundary checking and offline source wheel build
with the new API and contract verified inside the archive passed; actual PostgreSQL,
Dart/Flutter build and compiled browser tests require the hosted gate.
Operations criteria 6 and 8 remain **7/10** and its earned score **124/160**
until actual exact-SHA acceptance is reviewed. No provisional points or
production actions. Historical ownership, incident attribution, independently
accepted provider/physical review and wider operator workflows remain open.

The Operations registration requires the operator to enter the region explicitly; it is not prefilled with a geographic or provider assumption. A missing region is rejected in the added narrow widget test. The compiled test enters the actual region before reviewing the resulting canonical metadata.


### Exact 82683ad private Office frontend acceptance

**Verified terminal gate (1 January 2027):** exact 82683ada257142490fddf66c4ef8d66c9b6d9d26 passed all 16 PR workflows and all 20 jobs of [Product architecture 53091841879](https://github.com/ithute-stak/ithute/actions/runs/53091841879). Corrected mobile push 53091832646 also passed; exact head and draft checked before the conditional point review.

[Office standalone job 164405795108](https://github.com/ithute-stak/ithute/actions/runs/53091841879/job/164405795108) on [82683ad](https://github.com/ithute-stak/ithute/commit/82683ada257142490fddf66c4ef8d66c9b6d9d26) passed clean analysis, one native and fifteen Chrome Office widget tests, actual compiled web build, nineteen source-free installed API cases with no skips, and actual native restricted restored PostgreSQL with security enabled. The real compiled local-owner editor checked new Word, Excel and PowerPoint documents, deliberately saved each once, recovered all three committed synthetic 503 responses by GET only with exact reference, scope, title and content; fresh local sign-in reopened all three formats and checked actual editing control values, separate owner library stayed isolated, sign-out revoked local sessions. Exact encrypted rows matched the restored source, concurrency yielded a single winning revision, rollback/replay preserved history and unrelated owners, licence and role checks remained active. Four actual bundled Roboto font files loaded from loopback with no outside font fallback. The existing offline editing mode and downstream iMail mobile integration were preserved: [mobile PR validation 164404910261](https://github.com/ithute-stak/ithute/actions/runs/53091841775/job/164404910261) and [mobile push 164404879662](https://github.com/ithute-stak/ithute/actions/runs/53091832646/job/164404879662) both succeeded including actual Docker Flutter dependency resolution, image-local health and offline reader/routing; export and upload skipped by the existing branch guard. No artifact publication, deployment or live action. The previous exact d8f4250 packaging failure remains recorded.

**Rubric review after complete gate passed:** criterion 6 Frontend, **8→9** (from substantial local editor to a complete independent standalone application for the three supported document editor workflows, with offline operation and independently authenticated private ownership, editable values, exact persisted readback and recoverable error rather than a host mailbox/portal). Office 129→130/160 (81.3% displayed, 29 more points to 159); the other 223 cells unchanged. This is not an increase for a generic green build, and does not award criterion 2, 8, 14, or any other criterion. Optional SSO root handoff usability/lifecycle is staged separately; independently approved historical ownership/key custody, manual physical and accessibility evaluation, full operator/feature acceptance, release and live provider/commercial evidence remain unresolved. The 152 milestone, exact 159 completion floor and all risk/evidence standards remain unchanged. No production evidence claimed.

Exact correction regressions: all fourteen standalone jobs passed; one installed dependency-closure pass 428 cases, 324 passed and 104 explicitly skipped service-dependent cases (Accounting 71, iMail 33), not double-counting repeated installs. Accounting independently ran 126 PostgreSQL tests, all passed. [Frontend 164404910735](https://github.com/ithute-stak/ithute/actions/runs/53091841879/job/164404910735) terminal success, actual Business Documents DOM and AX exact `2 × Parcel`, not `1 × Parcel`, reviewed committed unavailable reply, restored receipt, standalone Business Documents 164405795005 15 backend + 37 native + 37 Chrome. Accounting exact integer 9007199254740993, two committed unavailable replies and independently posted statements, both restricted security modes, 2 decided journals/4 lines/8 audits each with unchanged source. Customer, Hardware, Billing, Hosting, Domains, Mail Operations, Developer, Identity, Security and Operations compiled steps passed. Host 1168 passed, three warnings, another seven targeted tests; boundaries 15 architecture +86 independence discovery, 224 cells, 3+7+7+2 targeted; shared 73 backend +56 native +8+2 Chrome and paired 100 synthetic sign-ins per product with reported p95 and zero over two seconds. Runner Node action and Starlette/httpx warnings retained. [Persistence 164405794801](https://github.com/ithute-stak/ithute/actions/runs/53091841879/job/164405794801) passed; exact Office encrypted source/restore included 180 rows across three formats and two owners and 180 revision reads. Four bounded workload combinations each performed 48 writes/384 reads with zero unexpected failures; reviewed maximum p95 184.43 ms, peak RSS 251.03 MiB (512 MiB bound). Other persistence, restricted runtime, simulated identity lifecycle and representative workloads passed. Runner warnings include isolated initdb trust and Redis memory settings; no real provider or production evidence. 

### Office optional authentication and local lifecycle acceptance candidate

The Office shell now opts into private mode on the exact Office callback marker only, so the existing one-use, server-validated SSO handoff actually finishes in compiled Office. Other product markers and ordinary offline starts do not activate private session code. The new isolated HTTPS Chromium step uses generated certificates, keys, synthetic accounts and disposable PostgreSQL; the issuer exchange is simulated. It checks both security modes, callback rejection/replay, same-owner private Word library and sign-out, then local invitation and recovery forms, no inherited permissions, replay denial, password replacement, old-session revocation and retained enrolled security. External requests are prohibited by the fixture. Run after the standalone Office web build with `python -m scripts.independence.office_sso_browser`. Python syntax checked locally; actual compiled/service acceptance is pending on this integrated draft. C2 stays unchanged; independent linked-account lifecycle, expiry/revocation and human review are still required. No live provider or migration evidence.


### Integrated candidate discovery correction (88e5357)

[Product architecture 53097187800, boundaries 164421732876](https://github.com/ithute-stak/ithute/actions/runs/53097187800/job/164421732876) ran 15 architecture tests successfully, then 87 independence discovery cases with one import error: the new Operations delta test used a package-relative import while discovery loads it as a top-level module. Shared, standalone and persistence jobs were consequently skipped by their existing dependencies. Use the repository-root absolute import, retaining all assertions. Both `python -m unittest discover -s scripts/independence -p 'test_operations_inventory_delta.py'` and `python -m unittest scripts.independence.test_operations_inventory_delta` pass locally (three tests each). Exact new hosted regressions are required; no Operations or Office authentication point is awarded by this correction. The earlier Office frontend point remains tied to the terminal green 82683ad revision.

### Operations Flutter analyzer correction (5046dec)

[Product architecture 53097604615, standalone (operations) 164423590087](https://github.com/ithute-stak/ithute/actions/runs/53097604615/job/164423590087) passed all 19 installed backend cases, then Flutter 3.32.8 rejected two non-const Semantics constructor invocations at inventory.dart:253 and :270. Remove only the invalid outer const qualifiers, retaining both header/focus and live-region semantics and constant Text children. No keyboard, review, payload, receipt, rollback or isolation assertions are changed. The exact prior boundary job 164423047569 passed after the discovery correction. Actual native/Chrome widgets, compiled build and restored Chromium acceptance had not run for Operations on that revision; they remain required on the corrected head. Flutter is unavailable locally, so no point is claimed before actual hosted proof.

### Office optional authentication test dependency correction (5046dec)

[Product architecture 53097604615, standalone (office) 164423590112](https://github.com/ithute-stak/ithute/actions/runs/53097604615/job/164423590112) passed standalone API, Flutter analysis/native build, Chrome editor, unpublished candidate and restored private three-format compiled receipt. The new optional SSO acceptance stopped at import before any browser/provider request: `ModuleNotFoundError: No module named 'jwt'`. Install the repository's existing `shared/backend[sso,security]` extras in the Office SSO-only step (the declared SSO extra supplies PyJWT[crypto] and httpx). No runtime dependency, trigger, prior step, assertion, timeout or permission changes. Actual compiled authentication/lifecycle acceptance and complete wheel closure are still required. No new Office C2 points.

### Operations narrow review accessibility correction

Exact 50531c38bc0430dd7639c0a5666490a1c961b0e6 Product architecture run 53098160577, standalone Operations job 164425655297: analysis passed; 36 native widgets passed and one failed at inventory_test.dart:71. The visible exact review Text assertion passed, but the individually named semantics node was missing. The other eight new inventory receipt/recovery tests passed. Give every displayed review value an explicit, non-duplicating semantics container, as already used for exact references; the narrow-screen test scrolls each value into view and retains all exact value, semantics, focus, cancellation, reference and payload assertions. Also retain the exact receipt label assertions after scrolling. No test removed, no timeout change. Actual native/Chrome/compiled PostgreSQL workflow and full exact CI are required; no score awarded. The Office SSO optional-extra fix at 3e5cf37 remains pending hosted acceptance.


### Operations compiled exact-reference review correction (a5de998)

Exact draft a5de998b398fb9bb9893a874c84571bfbd7c02dd finished 15/16 pull-request workflows and 19/20 Product architecture jobs (run 53098993896). Business Documents standalone 164428425751 (15 installed backend, 37 native and 37 Chrome) and compiled frontend-regression 164427440204 passed. Office standalone 164428425787 passed, including the actual isolated compiled optional SSO and local account lifecycle, three-format recovery and unpublished package; independent rubric/full gate review remains required.

Operations standalone 164428425857 passed 19 installed backend cases, analysis, 37 native and 37 Chrome widgets, web build, offline kit, three exact-delta tests, and the real restricted PostgreSQL restore, one-winner race, audit rollback and zero-provider-call checks. The compiled Chromium flow entered all fields and proved the exact visible review heading/name/hostname/region/role/disabled state, but failed before any inventory POST while waiting for a visible flt-semantics aria-label beginning with "Reference · ". This establishes the narrow selector failure, not that the accessible reference is missing everywhere. Discover a complete canonical UUIDv4 from the rendered accessible DOM or Chromium AX name/value, rejecting ambiguous or malformed references, then require the exact discovered label to be visibly accessible using the existing review helper and real scrolling before confirmation. Preserve exact POST body, unavailable-after-commit response, read-only receipt, replay, isolation, restricted restore and sign-out assertions. Three pure reference-matcher cases pass both module and discovery; Python syntax passes. Local actual Chromium launch fails because the installed launcher lacks its executable, and Flutter/PG are unavailable; the full compiled proof remains required, not skipped in CI. Existing 35 workflows and all triggers remain unchanged. No points awarded pending actual exact full green gate; 1769/2240 and 457-point deficit unchanged.


### Operations exact live-region notice after committed unavailable response (d7b134e)

[Exact d7b134eab693abde7f45756bacd33ca7e6c1f1f7 Product architecture 53103512852, Operations standalone 164441990986](https://github.com/ithute-stak/ithute/actions/runs/53103512852/job/164441990986) passed native backend, Flutter native and Chrome tests, build and package steps, exact delta and restricted PostgreSQL security-enabled rollback/race. Actual compiled Chromium passed all five exact reviewed values and the canonical UUIDv4 reference (visible and in AX), then sent the intended exact POST and received the deliberate committed synthetic 503. The next required assertion failed: the exact unconfirmed-registration warning was not separately visible in the actual accessibility sources; the reference remained visible and AX-confirmed. No browser receipt GET or later steps ran on that revision. The page had the accessible "Check stored registration" control; the warning's existing plain Text under a non-container live region was not separately labeled. Expose the actual visible full warning in an explicit, uniquely named live-region semantics container, and the stored receipt heading in an equivalent header/live-region container. Keep all original display, focus, exact reference, exact POST, loss recovery, restore, isolation and sign-out assertions. Extend native/Chrome widgets across every exact, mismatched and unavailable receipt case to require the full visible, individually named live region, disposing the semantics handle before framework verification. The original compiled exact warning assertion is unchanged; no timeout or workflow edit. Local Flutter/Chromium are unavailable, so actual corrected full hosted evidence is required. No points awarded. Hosting and Domains independent packages remain prepared pending a green gate.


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

Local isolated Pydantic contract tests (3), pure Hosting delta (3), Domains delta (4) and exact browser reference matcher (3) pass. Standard backend test discovery cannot import the full package in this worker (shared backend dependencies unavailable); pure contracts were deliberately loaded in isolation. Full backend discovery is still required in CI. All Python syntax, YAML additive-equality, exact blob/patch and 224-cell register checks are required. These are not native Flutter, Chromium, PostgreSQL or live acceptance; those hosted checks remain required before any score change. The two packages themselves earn no points pending their own exact proof; the separately reviewed parent Office/Operations gate below establishes 1772/2240.


### Exact d388d67 Office authentication and Operations inventory criterion review

Exact draft d388d676473f6ed9bbd08576109ad48443e106c4, architecture run [53104305134](https://github.com/ithute-stak/ithute/actions/runs/53104305134). The GitHub temporary PR checkout 858e86fc10c23a7af5523f3028514b425e9104f1 has the exact draft as second parent and tree 81715b3fa4751ef3782c869f8ed750a53008380b identical to the draft. Actual [Operations standalone job 164444670360](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164444670360) ran 19 installed backend cases, 37 native, 37 Chrome, 3 pure exact-delta cases; restricted real disposable PostgreSQL security-enabled native and local-login compiled exercises. Chromium displayed all exact name/hostname/region/role/disabled status, real accessible UUID4, sent the exact reviewed payload once with a committed synthetic 503, exposed the exact live warning and recovered the original disabled registration and audit reference by GET 200. Fresh local sign-in recovered the same receipt without another registration; source/restore complete tables, scope, one-winner race and rollback matched, no provider call. This directly closes the original red reference/warning gates at a5de998 and d7b134e. [Office standalone 164444670303](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164444670303) passed 19 installed backend cases, widgets/compiled web, restored three-format owner's private receipt workflow, simulated opt-in identity callback, independent local invitation/reset lifecycle, exact owner, replay rejection, sign-out and offline return both with and without enrolled security. Both products' actual loopback fonts loaded with no external font requests. All 14 standalone jobs passed; 432 unique installed discovery cases (328 passed/104 service-dependent skips: Accounting 71, iMail 33), separately all 126 Accounting PostgreSQL cases passed. Both Business Documents gates are required. All 16 exact pull-request runs and all 20 Product architecture jobs completed successfully on 1 January 2027 (09:34 Maseru); every raw workflow head and matching architecture job ID were reviewed, with zero failed or pending jobs. Previously rejected Standalone CI at d7b134e due transient Docker Hub 502 was resolved on the new exact revision, not ignored.

Rubric review after confirmed full gate: Office criterion 2 Authentication 8→9, total 130→131/160, because local sign-in, optional SSO, lifecycle API and shared UI are independently usable with compiled proof, with simulated identity still explicitly distinguished from live issuer acceptance. Operations criterion 6 Frontend 7→8 and criterion 8 Business functionality 7→8, total 124→126/160, because the partial threshold/incident workflows now include independently usable local reviewed disabled inventory registration, exact audit-linked recovery and restored actor/tenant scope; no external monitoring or command is claimed. All other 221 cells remain unchanged, 1772/2240 reviewed (56 above d5c7b5f baseline 1716), sum of separate deficits 454. All fourteen remain below 152 and 159. No new score for the Hosting/Domains package or workload yet. Actual external operator acceptance, historical server and incident authority, real issuer events/authority, full physical accessibility, Office key custody and production release/provider evidence remain outside this rehearsal's proof.

Exact d388d676473f6ed9bbd08576109ad48443e106c4 frontend-regression
[164443929061](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164443929061)
terminal success. Actual Node suites 17/17 and 18/18 (zero skipped),
Chrome 18/18, Flutter 117/117. The compiled 360x1500 Business Documents
form entered six actual keyboard fields, reviewed actual DOM and AX
`2 × Parcel` (explicitly not `1 × Parcel`), matched the reviewed original
receipt after one committed unavailable reply, compared the restored state,
and signed out; the standalone companion 164444670312 ran 15 installed
API, 37 native and 37 Chrome, no application-test skips, build and closure.
The Accounting compiled flow verified independently approved exact two-line
journal, both committed 503 replies, recovered immutable receipts and
posted statements in both modes; source unchanged. Further compiled Hardware,
Billing, Customer Operations, Hosting, Domains, Mail Operations, Developer,
Identity and Security acceptance steps passed including original scope,
exact receipt and replay checks. Retain Node typeless-module/punycode and
runner Node 20 deprecation warnings, Flutter undeclared test-tag notices,
Starlette/httpx deprecation and initial loopback startup connection retries;
no final failed test from these warnings. Workflow setup/cache condition skips
do not count as tests.
Boundaries ran 15 architecture, 92 independence discovery and 3+7+7+2 focused
cases plus the 224-cell score/register checks; host backend ran 1168 cases
(three warnings) plus seven targeted. Shared ran 73 backend and the existing
native/Chrome regressions plus 1400 paired synthetic login samples with no
two-second flag. All fourteen offline compiled closures used the exact
synthetic merge checkout and verified first-party package/assets; counts
recorded in CURRENT_d388d67_STANDALONE.json. Separate Accounting restricted
PostgreSQL 126/126. All prior 104 service-dependent installed skips
(71 Accounting and 33 iMail) remain explicit; do not count those as passes.

Actual persistence [164444670183](https://github.com/ithute-stak/ithute/actions/runs/53104305134/job/164444670183) terminal success, all 40 main steps and cleanup successful (no skipped job). All fourteen restored role stores passed MFA, independent approval/rejection/cancellation/withdrawal, policy drift, pending receipt isolation; all fourteen Identity link/logout/withdrawal/stale-restore suites passed, including signed logout in both security modes. Exact inactive directory rehearsal preserved 28 owner mappings across 14 rosters; disabled Operations and retired Hardware passed 18 dependency vetoes, concurrent replay, rollback and restore. iMail two distinct restricted restored orders each reconciled 48 approved receipts, exact replay 48, retained 48 unapproved of 96 jobs, 0 dispatch attempts, full-store comparison and atomic batch rollback. Office 180 source/restored ciphertext revision rows across three formats/two owners and 180 read batches per order, all under two seconds. Operations, Business Documents and Office each completed four real PostgreSQL security/order configurations with 48 reviewed writes and 384 checked concurrent reads per mode (576 writes, 4608 reads across 12 modes); zero above-two-second flags, all memory ceilings met, largest reviewed max 285.12 ms and peak RSS 253.08 MiB. Eight further representative mixed modes across Domains, Hardware, Hosting and Mail Operations (1024 records, 48 writes, 384 reads and 48 logins per mode) all reconciled exact audits (8480 comparisons) and had zero two-second flags; slowest reviewed maximum 1067.56 ms, peak RSS 394.20 MiB. Short 84 signed-in loopback checks passed, each product six logins, max 480.88 ms, no two-second flags. These are repeat synthetic results, not additional readiness points or actual provider/physical evidence. Retain the prior local performance exceptions, setup-java and runner Node deprecation, disposable initdb local trust and Redis default-config/memory-overcommit warnings; no failed or pending job on this parent. iMail mobile validation skipped only staging image export/upload on the intentionally non-staging branch. Applicable per-product conditional matrix steps are not counted as executed tests.

Raw exact PR run IDs (16): 53104305195, 53104305234, 53104305232, 53104305165, 53104305276, 53104305155, 53104305189, 53104305157, 53104305192, 53104305210, 53104305153, 53104305133, 53104305127, 53104305261, 53104305160, 53104305134. Architecture job IDs (20): 164443928992, 164443929061, 164443929131, 164443929197, 164444670111, 164444670183, 164444670256, 164444670285, 164444670290, 164444670297, 164444670303, 164444670312, 164444670316, 164444670323, 164444670331, 164444670357, 164444670360, 164444670364, 164444670367, 164444670413.


### Exact 5b81f9b Hosting compiled lookup regression (1 January)

The [Domains standalone job](https://github.com/ithute-stak/ithute/actions/runs/53107992437/job/164455870181) completed successfully: 23 installed API cases, 25 native/25 Chrome widget cases, analyzer/build, four exact delta cases, actual restricted PostgreSQL rollback, one-winner race and compiled local sign-in with eight exact review values, committed synthetic 503, exact warning and read-only receipt including requested timestamp, fresh session receipt and sign-out. Four licensed Roboto fonts loaded over loopback; no real certificate or provider operation. The separate [Hosting standalone job](https://github.com/ithute-stak/ithute/actions/runs/53107992437/job/164455870190) passed native backend, widget/analyzer/build, three strict delta tests and the native restricted PostgreSQL rollback/race/quota/ownership check. The compiled browser successfully entered the project lookup value and obtained actual GET 200, but failed on the exact visible project name/status, ID and slug/reserved-storage labels before a review or any browser status-change POST. The diagnostics exposed no exact matching DOM/AX label. Existing native lookup coverage confirms the component renders a single newline-joined Text result; absence of separately named fields is a concrete accessibility issue, but not proof the compiled data was correct. The focused correction opts this one Hosting lookup into explicit individually labeled visible result nodes within the existing live-region component, leaving other callers on identical default presentation. The browser now checks exact actual listed project name, ID, slug, status, storage, node and optional domain before retaining all original exact visible/AX review, two deliberate committed-503, read-only receipt/fresh login/restore/scope and sign-out assertions. Native tests preserve all five exact displayed lookup lines, independent accessible labels, no source configuration and default/opt-in/empty-result behavior; semantics handles disposed in test bodies. Actual Flutter/Chromium are unavailable here; hosted retest is mandatory, not an inferred pass. No workflow trigger or assertion relaxation, no new score before complete exact hosted gate; Domains evidence preserved.

### Exact e642d3c Hosting offline glyph regression (1 January)

The [Hosting standalone gate](https://github.com/ithute-stak/ithute/actions/runs/53108961743/job/164458925224) passed 20 installed backend, 16 native and 16 Chrome widgets, Flutter analyzer/build, three exact delta cases and native restricted restored rollback/race/quota/ownership. The prior lookup correction succeeded in real compiled Chromium: exact actual GET project metadata and all three named visible/AX lookup values matched. Both transitions then displayed every exact review value, deliberately submitted the reviewed payload once per action with a committed synthetic 503, displayed the exact unconfirmed warning, recovered the full original receipt via GET, checked the first receipt again after a fresh login, checked exact restricted table deltas and signed out. The job nonetheless failed at the existing no-external-font gate: all four bundled Roboto faces loaded but the browser attempted a blocked fonts.gstatic.com fallback. The final source/restore and aggregate check after that assertion were not reached. Do not count the job as passed. The other 19 architecture jobs and 15 other workflows passed, including both Business Documents gates and Domains.

The exact four licensed font blobs were examined with their actual cmap tables: all four lack U+2192 (right arrow), which appears in the new visible Hosting transition label and was actually exposed in the failed browser log. All four include the characters in the replacement English transition phrase, so express the same ordered from/to status with the word "to", including the accessible label. This removes the identified missing-glyph dependency without changing backend fields, stored status, payload, or any scope; the browser continues to require the full exact ordered transition in review and receipt, all other visible/AX fields, exact request body, committed-503/read-only recovery, source/restore comparisons, and actual bundled-font/no-external-fallback assertion. Preserve the font gate and block external requests. Native widgets additionally cover the reverse ordered transition, both review and receipt accessibility, exact payload, one save and no additional submission. Local font cmap and Python syntax checks are not compiled Flutter/Chromium proof. The exact new hosted full gate is required before scoring or integrating the dependent workload package. No points awarded.

### Exact 76bff22 acceptance and criterion review (1 January 2027)

The actual draft `76bff224f0f284f7e84d8cf05c1d738f611151dc` was tested by architecture [53115619527](https://github.com/ithute-stak/ithute/actions/runs/53115619527), checkout `7d652d521ea3c7b3dd27b9dce2403584735a7309` with parents `d78b7c766800af99b099c27d7991cecadd243acb` and the exact draft, identical tree `a7bb77d8153cd5a527b2d93dded79ff27ec7d0bb`.

[Hosting standalone 164479959185](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479959185): 20 installed API cases, 17 native and 17 Chrome widgets, analyzer/build, three strict delta cases, restricted disposable PostgreSQL native gate (scope, rollback, one-winner race, rights and quota), actual compiled narrow Chromium with exact individually visible and accessible lookup fields, 13 exact ordered review labels and deliberate status changes in both directions. Each returned a committed synthetic 503, exposed the exact unconfirmed warning/reference, and recovered the original read-only receipt by GET 200. Fresh sign-in recovered the same first receipt; full source/restore equality except declared exact deltas, no additional write on replay, sign-out, complete installed wheel closure and repeated original 20 tests passed. Actual four loopback Roboto faces loaded; external fallback hosts empty. The legacy U+2192 font failure and earlier combined multiline lookup label failure are closed, not bypassed.

[Domains standalone 164479959115](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479959115): 23 installed API cases, 25 native and 25 Chrome, analyzer/build, four strict delta cases, restricted native rollback/one-winner race and exact durable pending local review; actual compiled local sign-in with eight exact review fields, deliberate POST committed synthetic 503, exact live warning/reference, authenticated GET-only receipt (including original requested timestamp), same exact fresh-session readback and sign-out. Full source/restore exact checks in both security modes and original 23 cases repeated in full isolated wheel closure. Four licensed loopback font faces, no blocked external fallback. Neither product contacted a live provider, changed public DNS, issued a certificate, allocated hardware, or touched infrastructure.

[Business Documents standalone 164479959085](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479959085): 15 installed API cases, 37 native and 37 Chrome widget tests, analyzer/build and actual unpublished wheel closure repeated. Narrow multi-item editor tests specifically cover correction before save; missing, changed, denied, foreign-tenant/owner, wrong reference/revision/company/item/quantity receipts retain the original reviewed note. Invalid date/quantity and denied review prevent confirm; no app-test skip. The prior semantics-handle teardown failure is not present.

All fourteen standalone jobs on this exact revision ran a first installed discovery total of 440 unique cases, 336 passed and 104 explicitly skipped (71 Accounting, 33 iMail, service-dependent). Separately the full Accounting PostgreSQL suite passed 126/126. All repeated installed/wheel closure runs remained separate evidence, not additional unique tests. Shared job [164479958830](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479958830) passed all 1400 synthetic paired login samples, no two-second flags. Retain upstream runner Node 20/punycode and Starlette/httpx warnings; existing package update notifications and workflow conditional setup/cache skips are not test passes.

[Frontend-regression 164479088310](https://github.com/ithute-stak/ithute/actions/runs/53115619527/job/164479088310) terminal success. Actual 360×1500 compiled Business Documents form used real keyboard traversal and input, correct amended quantity 2, observed exact visible DOM and AX `2 × Parcel` and rejected `1 × Parcel`; exact reviewed form posted once, simulated committed 503, GET 200 same read-only receipt, full restored state and sign-out. The actual browser log explicitly states “Reviewed delivery note matched after committed lost reply and restore; compiled Chromium.” All other original frontend gates passed, including 18 and 117 Flutter cases and original standalone API/browser cases. The existing Flutter expected-MaterialIcons-family build notices, Starlette/httpx and upstream Node warnings remain recorded; the actual Business Documents loopback fonts all loaded and blocked font host list was empty.

Review against the existing rubric (to be applied ONLY after the full 16/20 exact parent gate): Business Documents C6 Frontend 7→8, 125→126, because its local multi-item editor, correction, error preservation, actual accessible reviewed quantity and persisted exact receipt form one substantial standalone operator workflow. Hosting C8 Business functionality 7→8, 124→125, for independently usable local reviewed project status lifecycle in addition to existing local reservation and cancellation tools. Domains C8 Business functionality 7→8, 124→125, for its independent pending certificate renewal review and receipt in addition to order and draft-zone tools. This is a limited local capability, not broad end-to-end live service delivery or 9/10. All other 221 cells remain unchanged. 1775/2240 reviewed (59 above d5c7b5f baseline 1716), aggregate of individual deficits 451, still 0/14 meet 152 or 159. Historical owner/issuer/numbering, signed node/placement/claim provenance, provider issuance/transport, real operator/device accessibility and release evidence remain open.

Next integrated acceptance package (Hosting, Domains and Mail Operations C12/C13 candidates; NO POINTS for this batch until actual proof): four modes per product; 1024 deterministic prior synthetic rows, exact earlier audit histories, 48 actual reviewed writes and 384 concurrent verified reads per mode; restricted actual restored PostgreSQL, deliberate audit-only incomplete restore quarantined, exact source and correct restore table reconciliation, no extra replay write, role/license/tenant/product/actor scope, enrolled MFA omission and replay denial. Mail Operations remains simulated queue review/decision only, with no transport. Enforce reviewed 2s/512MiB process limits; independent recovery/volume and external provider proof still required. 20 local pure comparator/negative/delta tests passed, Python compilation and exact YAML additive named steps checked. Local runtime attempts blocked by absent SQLAlchemy, psycopg, pyotp, PostgreSQL, Flutter and Chromium binary, not counted as passes. Next: run actual hosted package gate then review C12/C13 only with reproducible exact results; follow with independently staged Customer Operations and Developer acceptance package after reconciling dependencies. Keep the draft branch open and preserve all original checks, criteria, milestones, skips and no-production constraints.

Terminal gate verified on 1 January 2027: exact PR head 76bff224f0f284f7e84d8cf05c1d738f611151dc, all 16 pull-request workflows and 20 architecture jobs succeeded. Temporary CI checkout tree a7bb77d8153cd5a527b2d93dded79ff27ec7d0bb is identical to draft; its parents are d78b7c766800af99b099c27d7991cecadd243acb and 76bff224f0f284f7e84d8cf05c1d738f611151dc. All workflow IDs: Webmail Authentication CI 53115619739; Project Readiness CI 53115619454; Infrastructure Telemetry CI 53115619475; Platform Mail CI 53115619443; Production Safety CI 53115619645; Production Readiness CI 53115619523; Backup Assurance CI 53115619518; Hosting Operations CI 53115619503; Commercial Catalog CI 53115619508; Auth Browser E2E 53115619457; Multi-Engine CI 53115619555; iMail Flutter validation 53115619531; Ithute Standalone CI 53115619524; Adversarial Security CI 53115619502; Security CI 53115619551; Product architecture 53115619527. Architecture jobs: frontend-regression 164479088310; boundaries 164479088528; imail-desktop 164479088560; backend-regression 164479088724; shared 164479958830; imail-persistence 164479958851; standalone (accounting) 164479959060; standalone (hardware) 164479959078; standalone (business_documents) 164479959085; standalone (billing) 164479959108; standalone (domains) 164479959115; standalone (customer_operations) 164479959120; standalone (developer) 164479959143; standalone (imail) 164479959167; standalone (hosting) 164479959185; standalone (identity) 164479959186; standalone (security) 164479959192; standalone (mail_operations) 164479959213; standalone (office) 164479959240; standalone (operations) 164479959245.

Persistence job 164479958851 also passed; 12 modes of Operations, Business Documents and Office exercised 48 reviewed writes and 384 concurrent reads per mode, all within the reviewed bounds, greatest measured write 204.21 ms, peak RSS 251.32 MiB. iMail's two orders each exercised 96 jobs, 48 approved with exact replay and 48 unapproved untouched, batch rollback and full reconciliation, zero dispatch, and 384 concurrent reads. Actual 84 loopback sign-ins all below two seconds (maximum 394.83 ms). These measurements prove restricted disposable fixtures and not production workloads.

### Exact 3b568f8 restored representative workload acceptance

Exact head 3b568f8bd60ef2073581ed8a0a71e641852c86ed, Product architecture [53121387457](https://github.com/ithute-stak/ithute/actions/runs/53121387457). The three terminal standalone jobs ran the new actual disposable PostgreSQL workloads in four security/order modes each. Their checkout 7d887a5e3f9c8584a69fbd12b24038a037ae1852 has the same tree 1dbe5cab9c3f21223998ad8e5dde453fc32c9119 as the draft, not a different tested source. Each mode used two tenants × 512 prior rows, two concurrent writers and two readers, 48 reviewed writes with exact receipts, and 384 checked historical reads. Every mode completed within the predeclared 2-second latency and 512 MiB Python-process peak RSS limits with zero errors; incomplete history archives were rejected and quarantined, scoped restricted restore and complete source/restore table reconciliation and replay assertions all executed. Measurements are local test workloads, not contractual or physical/production capacity.

Worst per-mode p95 and max (ms); peak Python runner RSS (MiB), not total database/container memory:

- hosting: job 164497797379, 4 modes, 192 writes, 1536 reads, write p95/max 179.74/218.10 ms, read p95/max 65.31/98.24 ms, peak RSS 245.14 MiB.
- domains: job 164497797315, 4 modes, 192 writes, 1536 reads, write p95/max 164.15/329.78 ms, read p95/max 64.44/120.39 ms, peak RSS 234.95 MiB.
- mail_operations: job 164497797453, 4 modes, 192 writes, 1536 reads, write p95/max 277.45/350.45 ms, read p95/max 65.97/227.56 ms, peak RSS 235.77 MiB.

The actual Mail Operations modes separately confirm 48 verified new review decisions and exact recovered receipts each, prior terminal decisions retained, two isolated simulated provider outage attempts per mode, separate requester/reviewer and no mail dispatch. Hosting and Domains recovered 48 exact reviewed receipts each per mode. Secured modes actually enrolled five actors for Hosting/Domains and seven for Mail Operations; other modes used local sign-in without Security. Existing unrelated product workflow/API, native/Chrome, compiled and offline package closure steps remain intact. No production provider, purchase, DNS/infra change, certificate issuance, transport or real transaction.

Review under the existing C13 gap-register definition: Hosting C13 6→7 (125→126), Domains C13 6→7 (125→126), Mail Operations C13 6→7 (124→125) only. The new evidence demonstrates representative bounded real local workflows, not only session timing. Retain C12 at 8: prior product-owned service records and history are reconciled, but the exercises provision their authentication stores separately and do not yet prove composite historical account/security/source provenance and all state classes. No live recovery or operator acceptance claimed. Retain all other scores and the original 152 and 159 milestones; resulting 1778/2240, +62 above d5c7b5f baseline 1716, 448 individual target deficits. All fourteen still below 152 and 159.

Next coherent package covers Customer Operations, Developer, Billing and Hardware actual restored workloads under the same rubric. Customer claims and disabled developer registrations, catalog proposals with separate decisions, and local reviewed equipment registrations each run 4 security/order modes with exact source and restore comparison, scoped denials, explicit incomplete archive quarantine, bounded actual loopback measurements and replay. Billing and Hardware include deliberate committed unavailable replies recovered by exact GET-only receipts, no payment or device action. Customer and Developer cover unrelated internal notes/disabled-client history and no external dispatch. The four-workload 12-code/doc-path candidate has 107 exact references/absences, two additive standalone steps preserving all prior YAML and triggers, 33 local pure tests and Python syntax, exact patch application passed. Real local PostgreSQL runs cannot start here because SQLAlchemy/PG and security dependencies are absent; hosted proof pending, no points for candidate yet.

Integrated mailbox composite acceptance adds a separate Mail Operations standalone step and a two-tenant complete service/authentication restore with optional enrolled Security, rejection of a partial pending-sync archive, fresh scoped sign-in, rollback after synthetic audit failure, committed unavailable reply, GET-only desired-state readback and one-winner quota contention. All 36 combined local pure cases passed; tests requiring installed SQLAlchemy/PostgreSQL could not start in the current cloud container and must run in hosted CI. This is a candidate, not additional earned C8/C12 or production evidence. Existing workflow triggers and steps unchanged.

The exact-parent gate is terminal: all 16 pull-request workflows and all 20 architecture jobs passed, including frontend-regression 164497221127 (real compiled exact quantity/description, committed 503, GET-only receipt) and persistence 164497797042 (all 14 inactive roster/owner mappings, locked invitation/reset/simulated SSO with Security disabled/enabled, restored Identity lifecycle, signed logout race/replay, and complete first-party wheel closure). The latest persistence job completed at 10:17 UTC on 1 January. All fourteen standalone jobs passed; installed suites reported 336 passed and 104 explicit skips (71 Accounting, 33 iMail), with 126 separate PostgreSQL Accounting cases passing. Backend regression 1168 plus 7 additional hosted authentication cases and shared 73 passed. Existing warnings remain visible: Starlette/httpx, OpenTelemetry and passlib/crypt deprecations, Node 20/24 and punycode warnings, disposable Redis overcommit and PostgreSQL init trust notice. Negative integrity violations in the disposable database logs are expected assertions, not silently skipped cases. Exact gate and measurements reviewed before this update. No failure or pending job on that parent, no production migration and no new package score until the successor's exact verification.

### 5817f49 acceptance discovery correction

Exact Product architecture run [53127705795](https://github.com/ithute-stak/ithute/actions/runs/53127705795), boundaries job [164516976419](https://github.com/ithute-stak/ithute/actions/runs/53127705795/job/164516976419) failed after 115 discovered tests: the three newly added test modules for Hardware workload, reviewed business workload and Mail Operations mailbox recovery used relative imports. The repository's existing top-level discovery command loads those test files without a package context. The direct named suite had passed but was insufficient; dependent standalone, shared and persistence jobs were skipped by the existing gate. This correction uses repository-root absolute test imports only, preserves every test and existing workflow, and runs the actual discovery command locally against exact current script blobs plus the correction: 123 tests passed with no skips or errors. The broader hosted matrix must run on the corrected exact SHA, and the five acceptance packages earn no additional points until their actual workload/recovery evidence passes. Previously verified C13 points from 3b568f8 remain intact. No production or external provider action.

### Exact 8d22f0a acceptance review — terminal full gate, 1 January 2027

Head 8d22f0a6e00230784cbffab0083665dfa340a001, architecture run 53128628207, checkout f9bac6654fd091d54d3931fa3f427f1537b41866 shares tree adcdfd1359dc977c96cafb35ae345e78814b9e07. All four complete restored workload steps and the composite mailbox recovery step passed in the respective terminal standalone jobs. The complete exact gate passed: 16/16 pull-request workflows and 20/20 architecture jobs, including compiled frontend 164519835309 (actual visible 2 × Parcel review, committed unavailable response and read-only receipt) and persistence 164520387535. Standalone Business Documents 164520387783 passed. Conditional unrelated product steps are skipped by the original matrix; no required job skipped or failed. The earlier 5817f49 discovery failure remains recorded; corrected exact gate is green.

- billing C13 6→7 earned (125→126): job 164520387907, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 172.77/229.97 ms, read p95/max 55.90/67.72 ms, peak Python RSS 238.77 MiB.
- customer_operations C13 6→7 earned (125→126): job 164520387811, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 138.45/184.91 ms, read p95/max 60.24/95.52 ms, peak Python RSS 244.07 MiB.
- developer C13 6→7 earned (125→126): job 164520387829, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 168.93/226.93 ms, read p95/max 67.68/111.51 ms, peak Python RSS 238.39 MiB.
- hardware C13 6→7 earned (125→126): job 164520387920, 4 modes, 192 reviewed writes, 1536 concurrent reads; worst per-mode write p95/max 156.02/212.97 ms, read p95/max 52.08/89.00 ms, peak Python RSS 235.99 MiB.

All 16 new actual workload modes covered 1024 prior records, two writers and two readers, 768 checked writes and 6144 checked historical reads across the four products, zero unexpected errors, no measured sample above 2000 ms, all process RSS below 512 MiB. Billing and Hardware read exact receipts after two committed unavailable replies per mode, with no extra writes or external actions. Customer Operations and Developer checked exact new receipts, unrelated history, incomplete archive rejection and two simulated outage checks per mode. These are representative local workload measurements, not production capacity or human acceptance.

- mail_operations C12 8→9 earned (125→126). Job 164520387843 passed both complete composite service/auth store exercises, withheld pending-sync archive rejection, all populated service tables, restricted service and login credentials, fresh local sign-in, exact after-state and source comparison, late audit rollback, two committed unavailable replies per mode and one-winner same-tenant quota contention. Active sessions/flows are deliberately absent from archived state, security factors are simulated in-memory, no raw credentials exported. The local criterion definition for complete disposable store is covered; trusted historical source mappings, real transport/no actual communications, operator/provider and production-scale recovery remain external. C8 remains 7; no production migration, no actual provider acceptance claimed.

For the next batch, actual Identity account lifecycle workloads and Security role-review/receipt workloads are staged with two additive standalone steps, eight new pure tests, and full 131-case discovery passed locally. These are not new earned points: the actual hosted restricted SQL/loopback workloads and complete successor gate have not yet run. Preserve all existing checks and the original 152 and 159 thresholds.

### Complete Office/iMail composite recovery acceptance candidate

Add an opt-in reviewed, versioned local Office directory and complete disposable
two-store recovery through the actual standalone application in security-off
and security-on configurations, with separately restricted login, directory
and version roles. Extend the existing iMail batch restore using every modeled
SQL table, exact scope/content and separate restricted inventory reads before
and after queue reconciliation; reject an incomplete disposable inventory.
Existing browser, standalone, receipt, queue and persistence checks remain.
Candidate evidence is pending exact hosted PostgreSQL and complete regression
results; no C8/C12 (or other) score change is earned by writing the candidate.
Previously approved historical mappings, real provider/operator acceptance,
release review and production-equivalent key custody remain unverified.

### Exact 7a0c525 representative Identity and Security workload acceptance

At [7a0c525](https://github.com/ithute-stak/ithute/commit/7a0c525a3d31f07c864a93996ecf070716cc3af7), all sixteen pull-request workflows and all twenty [architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53134764797) passed. The tested pull-request merge checkout a0f35829d36448442f63382a5cb665fd2c65a7d8 has identical tree 21ee32a98e9de481ba48b06709826c6b813ee5dd and includes the exact draft head as second parent. The compiled frontend and persistence regressions remain successful.

- identity C13 6→7 (125→126): [standalone 164539660963](https://github.com/ithute-stak/ithute/actions/runs/53134764797/job/164539660963) tested 512 historical accounts and eight historical tickets per tenant, two tenants, two writers and two readers across four ordered/security modes; 96 invitations, 96 recoveries, 192 checked writes, 1536 concurrent reads, eight committed unavailable replies reconciled without duplicate writes. Worst per-mode write p95/max 331.48/338.77 ms, read p95/max 50.66/60.73 ms, peak Python RSS 383.75 MiB.
- security C13 6→7 (126→127): [standalone 164539660929](https://github.com/ithute-stak/ithute/actions/runs/53134764797/job/164539660929) tested 512 requests per tenant, two tenants and two orders with Security enabled; unsecured controls explicitly fail closed, rather than simulating successful policy mutation without Security. 48 approvals, 48 rejections, 24 grants, 24 withdrawals, 96 checked writes and 768 concurrent reads, four committed unavailable replies reconciled. Worst per-mode write p95/max 102.56/105.12 ms, read p95/max 63.85/110.91 ms, peak Python RSS 249.03 MiB.

The six modes used actual isolated restored PostgreSQL/loopback operator requests, with incomplete-archive rejection and exact reconciliation, zero unexpected errors, all samples within two seconds and under the 512 MiB process bound. This evidence closes only the next representative local workload step of C13 for these two products; production capacity, hardware/operator acceptance and independently reviewed historical mappings remain unverified. No live action or production migration. 1785/2240 points, 441 points short across individual targets; no product at 152 or 159. No other criterion or threshold changes. The complete Office and iMail composite recovery candidate is not yet awarded points.

### Criterion closure — composite Billing and Hardware recovery candidate

- Expanded the verified restored local workload to capture and reconcile the
  complete modeled standalone Billing and Hardware service schemas, plus
  independent product-login and optional Security stores; earlier review,
  denial, concurrency, replay, lost-reply and timing assertions retained.
- Adds a real synthetic prior plan-draft workflow and post-restore owner-scoped
  status, restored Hardware reading/incident detail, incomplete login
  quarantine, separately restricted runtime, fresh local credentials, actual
  independent synthetic role decisions, factor replay / provider absence,
  exact audit and policy comparison and explicit logout. No auto-seeding or
  production data/actions. Temporary fixture archives only.
- Local dependency-light reconciliation tests (7) and full discovery (138)
  passed; compile validation passed. Actual SQLAlchemy/PostgreSQL runs cannot
  execute here because SQLAlchemy, psycopg and PostgreSQL are unavailable;
  hosted exact standalone gates and full 16 workflow / 20 architecture-job
  regression required. No points assigned before actual evidence.

### Criterion closure — complete Hosting/Domains composite recovery candidate

- Reused the independently restricted login recovery fixture; all five
  Hosting and eight Domains modeled service tables now populated and compared.
  Previously measured write sets, timing/error bounds, security modes and
  both orders retained. Hosting reopens prior synthetic reservation and usage,
  verifies encrypted generated credential bytes from the restored fixture
  without an external provider, and Domains reopens actual synthetic
  draft-zone, reviewed local-undispatched order and pending certificate receipt
  plus exact retained verification history.
- Scope, licence, logout, missing-factor, prior-token rejection, independent
  policy history, incomplete database quarantine and no provider/write-side
  effects remain hard assertions. No points assigned until full hosted
  standalone and exact full regression evidence. No real DNS, provisioning,
  purchases, release or production access.

### Exact 9e228b2 complete disposable Office/iMail recovery review

At [9e228b2](https://github.com/ithute-stak/ithute/commit/9e228b26bef8034f90c8361462d4a02faa695a44) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53140615651) passed. Tested merge checkout 1126bec13bf022e2a6020f8f187fec0b7c90be4b includes the exact draft as its second parent and has identical tree 3174360b070bc3b308a916e8238f6f79d7b23786.

- Office C12 8→9 (131→132): [standalone 164557859568](https://github.com/ithute-stak/ithute/actions/runs/53140615651/job/164557859568) completed both actual restored modes, with separate product-login and encrypted document stores, two owners, six documents in three formats, 30 retained revisions, two committed unavailable replies and two conflicting races per mode. The new explicit owner directory and separate restricted roles, scoped identity/owner and exact stored bytes, encrypted content and login stores, failed/incomplete recovery, rollback, fresh local authentication and sign-out matched the reviewed rubric. Earlier browser and encrypted receipt acceptance retained. Source unchanged; independently approved historical delegation and real key custody are not established.
- iMail C12 8→9 (133→134): [persistence 164557859377](https://github.com/ithute-stak/ithute/actions/runs/53140615651/job/164557859377) exercised all 15 populated modeled SQL tables and four mailboxes, 96 scheduled jobs per order, 48 approved reconciliations/replays and 48 unchanged unapproved jobs in each of forward and reverse. Full-store reconciliation, distinct restricted inventory and queue roles, exact owner/content and attachment reopening and incomplete snooze-copy quarantine, atomic rollback and zero dispatch attempts passed. Both orders retained prior Maildir/content/queue evidence. Authoritative real recipient/provider outcomes, custody and historical account mapping remain unavailable.

These are complete synthetic modeled recovery rehearsals, not production data migration or real-volume recovery. The rubric gives C12 9 for full synthetic table recovery; remaining external evidence is not silently awarded. Both Business Documents original red checks remain green on this exact revision. No other criterion, weight or threshold changed. The aggregate is 1787/2240 and the individual shortfalls total 439 points; all fourteen remain below 152 and 159. The staged next composite products have no points pre-awarded.

### Exact 9039e43 complete disposable Billing, Hardware, Hosting and Domains recovery

At [9039e43](https://github.com/ithute-stak/ithute/commit/9039e43b6464f25bc6b8eb8196aafae6ed146d2d) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53143374944) passed. Tested checkout 657eb9fc53697309412ac02a890d45209a9d28f5 includes the exact draft as its second parent and has identical tree aa4acb5c0c9b7707958416b253f1bdc1c21c7bc3. Compiled frontend 164565957859 and Business Documents standalone 164566582959 passed.

- Billing C12 8→9 (126→127): [standalone 164566583012](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566583012) passed four modes, all 8 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 285.01/102.51 ms; peak process RSS 244.40 MiB.
- Hardware C12 8→9 (126→127): [standalone 164566583001](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566583001) passed four modes, all 5 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 206.54/93.30 ms; peak process RSS 240.28 MiB.
- Hosting C12 8→9 (126→127): [standalone 164566582970](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566582970) passed four modes, all 5 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 204.69/136.38 ms; peak process RSS 259.68 MiB.
- Domains C12 8→9 (126→127): [standalone 164566583007](https://github.com/ithute-stak/ithute/actions/runs/53143374944/job/164566583007) passed four modes, all 8 populated modeled service tables, separate restricted restored accounts and optional Security history, two exact ancillary history receipts per mode, 48 writes/384 reads each, incomplete service and auth archives quarantined, fresh local sessions and retired source sessions, five or nine actors and (with Security) 38 reconciled events. Worst write/read latency 197.22/134.71 ms; peak process RSS 240.64 MiB.

Full synthetic modeled table and auth recovery meets the same C12 9 evidence precedent as prior complete synthetic store reviews. This is not a production recovery, historical source validation or real commercial/provider acceptance. No external billing, hardware, hosting or DNS action was performed. All four retained their existing C13 workload bounds and C14 acceptance. No other criterion, weight, or threshold changed. Aggregate 1791/2240, 435 points short across the individual targets (75 points above the 1716 extension baseline). All fourteen still below both 152 and 159. The next Customer Operations, Developer and Operations complete modeled recovery candidates are unscored until their own exact hosted evidence and full regression gate.

Next recovery acceptance package (unscored): complete Customer Operations,
Developer and Operations modeled stores with separate restricted local login
and optional Security restore. See [composite acceptance commands](ISOLATED_OPERATIONS.md#composite-customer-operations-developer-and-operations-recovery).
Retain their prior earned points until real disposable PostgreSQL API assertions
and the full exact-SHA gate pass; then independently review C12 for each.

Business Documents complete modeled archive recovery candidate (unscored):
see [seven-table encrypted restore and atomic first-save acceptance](ISOLATED_OPERATIONS.md#complete-business-documents-encrypted-product-archive-recovery).
The first-save database failure now rolls back and returns a non-cacheable
unconfirmed-save response, allowing exact receipt check before retry. Review
the two actual PostgreSQL modes, both Business Documents browser/widget gates
and all workflows before considering the next C12 point. Historical issuer
and operator acceptance remain unresolved.

### Exact 438c234 complete disposable Customer Operations, Developer and Operations recovery

At [438c234](https://github.com/ithute-stak/ithute/commit/438c2349e7c8bd1691136b6401dcce87a9bfe885) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53148494068) passed. Checkout 04f2bfab8fb06ae84b68ab2ae6e7766fabf5f463 includes the exact draft as its second parent and has identical tree f952f9147221b86c2452025911f0fe2ced7cd57f. Compiled frontend 164582112460 and Business Documents standalone 164582619700 passed.

- Customer Operations C12 8→9 (126→127): [standalone 164582619644](https://github.com/ithute-stak/ithute/actions/runs/53148494068/job/164582619644) passed complete synthetic recovery of 10 service tables and distinct restricted login; four modes, 48 writes/384 reads per mode, complete historical inventory and two ancillary receipts, six or ten actors and 42 reconciled Security events with Security. Worst write/read 161.35/101.07 ms; peak RSS 249.84 MiB. No external actions.
- Developer C12 8→9 (126→127): [standalone 164582619617](https://github.com/ithute-stak/ithute/actions/runs/53148494068/job/164582619617) passed complete synthetic recovery of 6 service tables and distinct restricted login; four modes, 48 writes/384 reads per mode, complete historical inventory and two ancillary receipts, six or ten actors and 42 reconciled Security events with Security. Worst write/read 179.28/103.69 ms; peak RSS 244.54 MiB. No external actions.
- Operations C12 8→9 (126→127): [standalone 164582619671](https://github.com/ithute-stak/ithute/actions/runs/53148494068/job/164582619671) passed complete synthetic recovery of 6 service tables and distinct restricted login; both Security modes, four exact incident/threshold audit changes per mode, constrained audit rollback, one committed unavailable reply and one conflicting acknowledgement race, two historical receipts, 5/9 actors and 38 Security events. Disabled inventory, stored pending (not executed) review, observations and incident histories reconciled. No provider action.

Full synthetic model reconciliation, incomplete archive quarantine, fresh scoped login, prior evidence and source preservation meet the existing C12 9 precedent. Historical authority, independently approved mapping, external provider/operator acceptance and production-volume recovery remain unverified. No other scores or thresholds changed; aggregate 1794/2240, 432 points short across the individual targets (78 points above extension baseline). No product at 152 or 159. Business Documents next candidate is unscored until its own full exact hosted gate.


The next unscored complete recovery batch covers Business Documents'
encrypted seven-table store, transactional first-delivery rollback and exact
receipt reconciliation, and Identity/Security's optional authority registry,
historical roles, paused-tenant session/device retirement and rejected
abandoned SSO callback. Run the new bounded disposable standalone gates with
the existing full regression suite. Verify exact hosted results before any
further award. Native Business Documents review/accounting engine assertions
do not substitute for standalone browser workflows or external acceptance.

### Reviewed Mail Operations local mailbox lifecycle (candidate; unscored)

The standalone operator can now explicitly confirm a versioned active/suspended
local mailbox desired-state review and recover the exact historical receipt
without repeating the write. Reuses the existing tenant lock, audited
pending sync and domain checks; does not dispatch anything. Preserve all
earlier queue and mailbox tests. The next review concerns C8 (partial
business workflow → substantial product-owned workflow) only once actual
compiled Chromium, restored PostgreSQL, strict reconciliation, negative
cases, replay/race, Security modes and all mandatory workflows are verified.
See [reproducible acceptance](ISOLATED_OPERATIONS.md#review-local-mailbox-desired-state-and-recover-the-exact-saved-reference).
No points awarded by implementation, mocks or local syntax tests. Real
transport/provider operation and approved historical authority still unverified.

### Exact 9bfe685 complete disposable Business Documents, Identity and Security recovery

At [9bfe685](https://github.com/ithute-stak/ithute/commit/9bfe6850b9951f2217df342f0ac37e82392cb44f) all sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53154820849) passed. Checkout 2f438dcb9461c2d0ed1e3a8a1a5533ddec5e8276 includes the exact draft as its second parent and has identical tree f8a15b1d49a5860b9ad021f5936b4fe6453ce14c. Compiled frontend 164601957132 and Business Documents standalone 164602837683 passed.

- Business Documents C12 8→9 (126→127): [standalone 164602837683](https://github.com/ithute-stak/ithute/actions/runs/53154820849/job/164602837683) passed. Both optional Security modes: all seven encrypted service tables and separate restricted authentication restored, 5/9 fresh actors and 38 reconciled Security events. Source and independent expected inventory unchanged, incomplete archive rejected, two provider-outage checks, rollback after a failed first save, two simultaneous same-request saves, one committed lost reply, two exact deliveries and two prior historical receipts per mode. No extra replay writes or external actions.
- Identity C12 8→9 (126→127): [standalone 164602837682](https://github.com/ithute-stak/ithute/actions/runs/53154820849/job/164602837682) passed. Both optional Security modes: all 6/11 modeled authority tables including organisation registry, prior local accounts and Security history when enabled; two active and one paused synthetic tenant; prior sessions and devices retired, abandoned SSO callback denied before exchange, incomplete registry rejected, source untouched. Restricted fresh login and exact scope/history checked. This complements the earlier verified complete local registration/recovery restore workload; no provider calls.
- Security C12 8→9 (127→128): [standalone 164602837660](https://github.com/ithute-stak/ithute/actions/runs/53154820849/job/164602837660) passed. Both optional Security modes: all 5/10 modeled authority tables including organisation registry, prior local accounts and Security history when enabled; two active and one paused synthetic tenant; prior sessions and devices retired, abandoned SSO callback denied before exchange, incomplete registry rejected, source untouched. Restricted fresh login and exact scope/history checked. This complements the earlier verified complete local role request/decision restore workload; no provider calls.

Full modeled data and authentication recovery, restricted restart, immutable history reconciliation and incomplete-store quarantine meet the existing C12 9 precedent. For Identity/Security this supplements the earlier scoped lifecycle/review recovery with the otherwise missing optional organisation/SSO registry and session/device retirement. There is no claim of real issuer availability, historical authority, independently approved mappings, production-volume recovery or operator acceptance. No other points changed: aggregate 1797/2240, 429 points short across individual 159 targets (+81 vs extension baseline); none at 152 or 159. Mail Operations review is the next unscored candidate.

### Criterion-closure package: Billing local evaluation trial
The existing private catalog proposals, draft selection, trial dates and
entitlement decisions are preserved. Add opt-in trusted tenant-specific free
local trial selection, exact reviewed activation and cancellation with original
identity/period, versioned append-only receipts, whole-store recovery and
actual scoped read-only recovery after a lost response. No invoice, payment,
communications, live actions, production migration or automatic paid
conversion. The acceptance package must pass its actual restored PostgreSQL,
compiled stand-alone client, missing archive, rollback, concurrent duplicate
and conflicting decisions and unchanged historical tables; no scoring change
until exact full gate and independent criterion review. Do not infer historical
mapping or commercial/provider acceptance.

### Exact 69773d8 Mail Operations reviewed local state acceptance

All sixteen pull-request workflows and twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53162823648) passed on [69773d8](https://github.com/ithute-stak/ithute/commit/69773d86cc5f9b2e0b7e6856a1b3956454af64fd). Checkout 402d8c512d1be62dfddf1c3ec777d5c76777e448 has the exact draft as its second parent and the same tree bf439328b6bbf26f14c33517ff49e6b83bd2c855. [Mail Operations standalone job 164627583277](https://github.com/ithute-stak/ithute/actions/runs/53162823648/job/164627583277) exercised actual isolated PostgreSQL with and without optional Security: two tenants, two rolled-back attempts, two concurrent exact replays, one committed lost reply, two historical receipts, separate full modeled restricted service/login recovery with two exact lost replies per mode, no transport activation. Native/Chrome and compiled loopback Chromium recorded exact reviewed mailbox desired state suspended at revision 8, committed synthetic POST 503, read-only GET 200, historical receipt after fresh sign-in and all four bundled Roboto fonts with zero external hosts. No delivery, provider synchronization or production activity. Together with the earlier independent receipt, queue review, quota and separate decision workflow, this is substantial product-owned functionality with limited delivery/provider dependencies under the existing criterion 8 rubric: C8 7→8, product 126→127. Not a broad live-provider workflow or C8=9; no other score changed. Program total 1798/2240, 428 points short of individual 159 gates; 152 milestone retained. Browser and runtime warnings (Node action/punycode and Starlette test-client deprecations) remain visible in the hosted logs. Billing evaluation package is not scored pending its own full acceptance.

### Criterion closure — Identity reviewed local optional-link withdrawal (candidate)
Continue from the existing identity invitation/recovery, selective session
review and full authority restore evidence. Add the explicitly configured
self-withdrawal workflow, bounded fingerprint review and append-only versioned
receipt; keep all existing trusted APIs, role/tenant ownership, local sign-in
and schema initialization rules. The target is end-to-end criterion 8 partial
business-functionality acceptance, not an issuer/provider or historical
authority review. Actual restricted disposable restore in both Security
modes, rollback, duplicate race/replay, exact table comparison and compiled
standalone keyboard/receipt evidence must be green on the integrated exact
head before reassessing the matrix. No new criterion points or production
authorization are claimed.

### Customer-facing reviewed support request candidate

Prepared additive standalone request creation and historical creation receipt,
reusing the trusted tenant-locked ticket transaction and existing schema.
Dedicated disposable actual PostgreSQL and compiled browser tests cover exact
review, conflict, missing history, rollback, same-request concurrency,
Security modes, tenant/product/license scope and one ticket/notification/audit
per accepted request. Exact hosted evidence and criterion review pending; no
score change or external support/communications.

### Exact cf2cd14 Billing local trial enrollment and cancellation acceptance

All sixteen pull-request workflows and all twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53171667112) passed on [cf2cd14](https://github.com/ithute-stak/ithute/commit/cf2cd141f49c8fee62756938f7ac5e9df003c217). The temporary checkout 14864e980c76eeac326a135160a2f26c1b9d8ffa has the exact draft as its second parent and the same tree f71aa0bcffa155db12325dec12dd5802d46d24f9. [Billing standalone 164655611305](https://github.com/ithute-stak/ithute/actions/runs/53171667112/job/164655611305) passed all 20 backend tests, Flutter analysis, native and Chrome widgets, compiled web build, both unpublished offline installation checks (20 cases, zero skips), the existing verified representative workload, and the new restricted restored PostgreSQL trial start/cancel acceptance with and without optional Security. Exact CI exercised tenant/licensing and cross-product denials, prior trial and paid subscription history, missing archive history, failed meter, stale review/entitlement, rollback and competing enrollment requests; one new local trial and cancellation, with other tables unchanged and no invoices or payments. Actual compiled Chromium exercised the exact visible synthetic 14-day evaluation and limits, two committed synthetic 503 replies (start and cancel), exact read-only 200 receipts and historical receipts after fresh sign-in. All four bundled Roboto fonts loaded and no external fallback hosts. The prior d879551 immediate-interaction failure was resolved by waiting for the real receipt control and detached confirmation controls; no requirement skipped or weakened. Product-specific unrelated matrix steps remained explicitly conditional skips, and the Node/punycode and Starlette TestClient deprecation warnings remain visible in hosted logs.

This completes the existing C10 6→7 criterion (identifiable standalone offering with trial controls) for Billing, from 127→128/160. The trial is local, explicitly configured, free and nonrenewing, with a verified cancellation and entitlement lifecycle; it is not real commercial conversion, independent customer/operator acceptance, real subscription/payment/provider interoperability or approved historical migration. C8, C6 and other cells remain unchanged pending evidence meeting their broader rubric. Program total 1799/2240 (+83 vs d5c7b5f), 427 points short across individual 159 completion gates. No product has reached the original 152 milestone or 159 target.

### Exact 5359fb5 Identity and Customer Operations browser acceptance corrections

[5359fb5](https://github.com/ithute-stak/ithute/commit/5359fb5d65d12b4d4e20b50ca664d64dcdf06841) completed 15/16 workflow and 18/20 architecture successes, including frontend-regression and Business Documents standalone. Checkout a3869af9443ef07792c79f08ef75feb063136477 has the exact draft as second parent and the identical tree. The two failing product jobs were [Identity 164668122290](https://github.com/ithute-stak/ithute/actions/runs/53175634088/job/164668122290) and [Customer Operations 164668122275](https://github.com/ithute-stak/ithute/actions/runs/53175634088/job/164668122275). Both actual restricted PostgreSQL restore modes, prior workloads, native and Chrome widgets, builds and offline packaging passed before their compiled acceptance steps failed. Identity's compiled flow displayed the exact two-session review, sent one exact POST with synthetic committed 503, and got exact read-only 200 receipt, then failed the combined snapshot/POST-history assertion. The middleware also records eight explicit preflight denied/malformed POSTs; it cannot legitimately contain only the successful browser mutation. The correction requires the exact preflight status sequence, the full sequence plus exactly one 200 underlying committed save, and separately checks the unchanged full snapshot with bounded table-name-only diagnostics. Customer Operations reached the visible confirmation but timed out selecting an aria-label specifically on a flt-semantics element for selectable request-reference text. The correction reuses the existing successfully exercised Operations exact visible UUIDv4 discovery from actual rendered DOM/AX with bounded real scroll and exact visible-label checks; it does not assume where Flutter puts selectable text, read a reference from API data, weaken the exact reviewed fields or POST/recovery/sign-out assertions, change timeouts or inject DOM. Added pure customer-prefix discrimination test. These are targeted test corrections; no product permissions, runtime, workflow triggers, scores, production or provider actions changed. Full exact new hosted CI including both compiled acceptance steps is required before scoring.


### Developer requester-side local application acceptance (candidate)
The standalone applicant can review and intentionally submit a local access
request, recover an exact historical receipt after an interrupted reply, and
sign in fresh to recover by reference. Existing independent reviewer and
disabled registration remain distinct. Added versioned creation/audit binding
and exact idempotent creation under the existing account lock; no schema
change, client activation, key issuance or webhook action. The targeted
contract, restricted restore, failure/permission/ownership/replay and compiled
browser tests are required in the existing Developer standalone job, alongside
all earlier checks. Evidence pending hosted exact revision; scores unchanged.

### Exact 8ce32ee Identity and Customer Operations reviewed request acceptance

All sixteen pull-request workflows and twenty [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53183085957) passed on [8ce32ee](https://github.com/ithute-stak/ithute/commit/8ce32ee2b13fff3ce0c6b4fa44bec22a5bc86399). The temporary checkout 116be35d392f313f228f0fdf91f4225726eaad10 has that exact draft as second parent and the same tree 948b3e838a4c130c0199358e03920ff3fc71d70f.

- [Identity standalone 164691672503](https://github.com/ithute-stak/ithute/actions/runs/53183085957/job/164691672503): restricted actual disposable PostgreSQL with both Security modes; local sign-in, separate tenant, scope/license/current-session denials, stale review, late audit rollback, concurrent exact replay, complete after-state/source comparison, and fresh receipt. Compiled Chromium reviewed the exact two optional sessions, deliberately submitted one exact mutation with a committed synthetic 503, read the exact 200 receipt, compared the complete database after read and verified receipt after fresh local sign-in. The application no longer depends on the optional issuer to retire this product-owned local binding; local account and other tenant/product state are preserved. Earlier local invitation/recovery and selective sign-out also passed. Native/Chrome analysis/tests and unpublished offline runtime (7 backend cases, zero skipped) passed.
- [Customer Operations standalone 164691672443](https://github.com/ithute-stak/ithute/actions/runs/53183085957/job/164691672443): actual restricted restored PostgreSQL in both Security modes; exact original request receipt survives legacy priority/status change, separate tenant/actor, permission/license and cross-product denials, incomplete audit quarantine, late rollback and concurrent exact replay. Each accepted creation adds exactly one ticket, internal local notification and audit; no communication dispatched. Compiled Chromium exposed the exact fields and actual generated reference, one committed synthetic 503 and exact read-only 200 receipt, then fresh local login and same receipt. Native/Chrome and unpublished offline install (23 backend cases, zero skipped) passed. All four bundled Roboto fonts loaded on loopback in both browser exercises; no external fallback hosts. Node action/punycode and Starlette TestClient deprecation warnings remain visible, as do unrelated conditional matrix skips. The fourteen initial standalone backend suites reported 456 cases, with 104 explicit environment-dependent skips (Accounting 71, iMail 33). Accounting then ran all 126 actual PostgreSQL cases without skips; the separate mandatory iMail persistence job also passed. Do not count initial skipped cases as passes; retain the individual reports and conditional steps.

Rubric review: Identity C8 7→8, 127→128/160. This is a substantial local product-owned optional binding withdrawal workflow integrated with verified independent local invitation/recovery and session lifecycle, not a broad live-provider workflow; C8=9 and all other Identity criteria remain unearned. Customer C6 and C8 remain at 8 and 127/160: the newly accepted requester creation/receipt is meaningful and complements independently verified claim/decision workflows, but not yet a complete full standalone app or broad interactive customer/staff support lifecycle with replies, profile/onboarding and trial follow-through. Do not count simulated issuer/directory/support as live evidence. Total 1800/2240, +84 over extension baseline, 426 individual points to 159. No product has reached 152 or 159. The Developer applicant package is separately unscored pending its exact full hosted gate.

- Developer applicant acceptance regression (exact 7031b8676e9e7aaad6444bbaf3980f3d5b70c2b1, architecture run 53186088467, standalone job 164701228910): restricted PostgreSQL both Security modes passed; compiled exact reviewed request committed with simulated 503 and exact read-only GET 200, but the shared response product discriminator rejected the requested product value before UI receipt rendering. Correct only the two exact Developer v1 application receipt routes, strengthen identity/reference binding and add shared transport regression cases; retain the original compiled acceptance and complete exact full gate. Developer remains 127/160; no score change.

- C4 acceptance candidate — Developer, Customer Operations, Hardware and Operations: native V1 source pin and V2 scoped indexes, explicit reviewed references and transactional version history, replay/rollback/conflict checks, preserved full synthetic rows and grants, actual restricted native reads and restored history. See NATIVE_SCHEMA_MIGRATION_REHEARSAL.md. Pending actual PostgreSQL acceptance and full exact gate; no readiness points awarded.


- Office C4 candidate extends the explicit native migration package to the existing encrypted revision store without changing the original public-table recovery guard or adding a mandatory shared runtime dependency. A separate owner-only migration history namespace preserves Office ciphertext, exact original ACLs, reviewed owner bindings and all existing restore tests in both optional Security modes. Native reference preparation rejects a populated source and genuine autocommit; journal ownership, schema and column grants are fail-closed. Verify the actual full composite PostgreSQL acceptance including all retained versions, concurrent migration, rollback/replay and restored history, then review C4 under the unchanged rubric. No score change or production migration is claimed.

### Exact f51a75e Developer requester and Business Documents regression evidence

[Developer standalone 164713080139](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164713080139) passed on [f51a75e](https://github.com/ithute-stak/ithute/commit/f51a75ed9f4b7f8746a0868fa9111e905a9a02f0). The actual synthetic checkout db01de3b442ad21251dde63e60713ab96f7acdce has that exact draft as second parent and identical tree d62220b450ec911e6060b6774d679c4a4df1428b. The narrow shared reviewed-request envelope validation repaired the HTTP-200 exact historical receipt following the committed synthetic 503; the subsequent explicit Dart branches corrected the analysis error without broadening the transport contract. Actual restricted restored PostgreSQL passed with Security off and on. The real compiled Chromium exercise also passed (Security off), including exact reviewed request, historical receipt, independent approval and fresh sign-in. Four bundled Roboto fonts loaded on loopback; no external fallback host. Developer passed 17 backend cases, 26 native and 26 Chrome widgets, analysis and compiled build, 17/17 installed candidate cases in each offline installation, plus existing restored workload tests. No real client activation, key issue, provider action or communications. C6 and C8 remain 8: the requester workflow is substantial and complements the earlier independent review and disabled registration, but the broader complete standalone developer application/lifecycle (including independently accepted provider/credential workflows) is not yet established.

[Frontend-regression 164712421748](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164712421748) passed every step (zero skipped), including the real delivery note browser rendered DOM/AX exact `2 × Parcel` (not `1 × Parcel`), deliberate save, synthetic committed POST 503 followed by GET 200, read-only receipt and existing restored/isolation/sign-out assertions. [Business Documents standalone 164713080011](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164713080011) passed 15 backend, 37 native/37 Chrome widgets, compiled build and both 15-case offline installation suites with zero skips; unrelated matrix steps remain explicitly conditional. Shared backend 76, shared native 59 and shared Chrome 8 passed; host backend 1,168 passed with three warnings. Retain Node action/punycode, Starlette TestClient and Pydantic alias warnings in their exact logs. No weakened test, artificial score, production action or new point claims.


Terminal exact f51a75e baseline: all 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53189838493) succeeded, including [iMail persistence 164713079815](https://github.com/ithute-stak/ithute/actions/runs/53189838493/job/164713079815), the corrected Developer job and both Business Documents checks. No failing or pending job; conditional unrelated matrix steps and existing warnings remain in logs. The verified baseline clears publication of the five-product C4 candidate. The candidate scores remain unchanged until its own exact hosted acceptance, including all retained checks and restored native migration histories. Total remains 1800/2240, 426 individual points to 159; original 152 milestone and completion gate unchanged.


### Native migration acceptance correction on 166e697

Exact [166e697](https://github.com/ithute-stak/ithute/commit/166e6973817475f3f3ccc795dc6b518b81c08ea3), [architecture 53193537335](https://github.com/ithute-stak/ithute/actions/runs/53193537335): Customer Operations 164725054148, Hardware 164725054149, Developer 164725054191 and Operations 164725054203 failed in the pure contract because the Office source is not in their intended sparse checkouts; their new PostgreSQL migration exercise had not executed. Move the unchanged Office-only pinned plan test into its own module and run it in the Office matrix job before the composite. Local sparse common (4 tests) and sparse Office (5 tests) passed. Office 164725054201 reached the full archive/replay ACL assertion at line 375, then failed because the existing participant permissions list shadowed the migration ACL helper. Use an explicit helper alias; preserve the exact ACL equality, ciphertext, migration history and all original recovery checks. Actual complete PostgreSQL checks in both Security modes and all 16/20 hosted gates remain required on the correction. No score, criterion, test bypass or production action.


### C4 continuation: Hosting, Domains, Mail Operations

The existing versioned native schema acceptance is extended to three further dedicated stores without startup migration or mandatory integration. Each pins the actual V1 source and adds only explicit non-unique native indexes tied to the scoped product query shapes. The shared disposable migration/replay/rollback/restore exercise retains all of its original assertions, local login in both optional Security modes, restricted grants and exact history. Additional fixtures check real tenant-scoped Hosting project status review and project/database FK, Domains local order review and exact historical order validator, and Mail Operations mailbox/node/alias/group/pending-sync links and exact queue audit reconciliation. Foreign and duplicate native constraints are checked in savepoints. Neither external provider nor live credential operation can execute; no API compatibility change. See [native schema rehearsal](NATIVE_SCHEMA_MIGRATION_REHEARSAL.md). Hosted exact PostgreSQL proof and complete regression required before C4 review. No new scores for these three products and no production action.


### Exact 0675298 accepted native migration histories (C4)

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53194820928) passed on exact [0675298](https://github.com/ithute-stak/ithute/commit/067529801e97ebfa21a3c7571c1d331d4a221805). Hosted checkout 11ca57b57b1c642671c295c9c45ed8df7e9d3fca has the exact draft as second parent and identical tree 178572967b32b51e3a95b38ffc58d4b342b55eb8. Each of the following standalone jobs passed the real disposable PostgreSQL versioned V1→V2 migration, source/reference rejection, concurrent one-winner application, exact repeat, transactional rollback and reapplication, independent archive restore, scoped runtime grants, and local authenticated reads with and without optional Security. The original Office encrypted composite keeps exact ciphertext, ownership, ACL and restricted restored reads; no new native startup behavior. Four journal events record adopt/apply/revert/apply.

- office: [standalone job 164728867381](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867381), six encrypted documents, thirty retained revisions, two indexes; C4 8→9, total 132→133/160.
- developer: [standalone job 164728867402](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867402), 1,026 unchanged rows across six tables, two indexes; C4 8→9, total 127→128/160.
- customer_operations: [standalone job 164728867319](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867319), 2,050 unchanged rows across ten tables, two indexes; C4 8→9, total 127→128/160.
- hardware: [standalone job 164728867408](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867408), 1,030 unchanged rows across five tables, two indexes; C4 8→9, total 127→128/160.
- operations: [standalone job 164728867557](https://github.com/ithute-stak/ithute/actions/runs/53194820928/job/164728867557), 1,030 unchanged rows across six tables, three indexes; C4 8→9, total 127→128/160.

This meets the existing criterion 4 level 9 (versioned native migrations with history checks), not level 10 or historical source approval. Exactly five cells changed; the other 219 and rubric, weights, 152 milestone and 159 completion target remain intact. Aggregate accepted evidence 1800→1805/2240; 426→421 total points short of the individual targets. The prior exact 166e697 sparse-checkout and Office ACL-shadow failures were corrected without removing assertions; all named tests and the full corrected gate now pass. No failing/pending architecture job; unrelated conditional matrix steps remain skipped by design (see exact job logs). Existing framework/action warnings are not acceptance waivers; this was synthetic isolated data only, no production migration or independently approved historical mapping. The three further Hosting, Domains and Mail Operations native migrations in this batch remain unscored pending their exact hosted acceptance.


### Remaining four native history acceptance packages (C4; evidence pending)

Build on the existing native V1/V2 plan and independent fresh reference; never invoke a migration from application startup. Billing, Business Documents, Identity and Security have separate, explicitly chosen profiles. Same 16 criteria, weights and 152/159 gates unchanged. No C4 point is earned by this candidate's publication.

- **Billing:** pin the exact database/model sources and include all opt-in native table sets (drafts, proposals/decisions and trial history). The populated fixture includes 512 reviewed catalog proposals/decisions per tenant, two synthetic draft invoices and unverified/unprocessed synthetic event metadata, plus actual local plan draft save and exact owner-visible status. Scoped catalog and payment metadata reads are tested with separate same-subject local sign-ins, with and without optional Security, plus cross-tenant/product, missing entitlement and unprivileged denial. No real payment, invoice finalization, provider communication, catalog application or subscription change outside the isolated fixture.
- **Business Documents:** pin the current encrypted archive/accounting/storage schema sources. Ordinary indexes bind owner/category/time, owner activity and reviewer/status. Reuse the original complete recovered archive/first-save-loss/rollback/role/receipt drill with the added versioned owner-only history cycle; compare **all** existing business tables and original receipts before migration, during V2/reverted V1/reapplied V2, and on restore. No change to numbering, existing archive ciphertext, keys, ownership or runtime API. The common migration cycle is narrowly extracted from the previously accepted Office drill without losing its checks.
- **Identity and Security:** pin the eight exact schema definition sources, bind product deployment marker, optional Security mode and explicitly selected notices, logout receipts and Identity-only reviewed withdrawal schema to a unique plan. Core sets and full optional sets are exercised separately for both security modes (eight actual disposable profile cases total across the two products); other supported optional subsets are enumerated as distinct plan identities in pure tests, not falsely counted as database proof. Preserve organisation registry states, grants, role decisions, factor references, pending-ticket digest, local inbox preferences and exact notice IDs/content/read status, locally signed synthetic logout receipt and Identity reviewed withdrawal receipt. Retire abandoned callbacks and local/federated sessions before capture. Verify local scoped reads after restoring under restricted grants, and security append-only routine definition, sequence dependency/definition/owner/ACL/current value before and after migration/restore. Explicitly reject a substituted deployment marker or altered reference, routine or sequence shape in rolled-back synthetic tests. No external issuer, real account, credential or raw token export.
- Common acceptance: complete synthetic table comparisons and exact approved indexes; reject occupied reference, wrong V1/V2 shape, incomplete or inconsistent journal/structure and excessive journal grants; one concurrent owner transition, replay, failed nested and outer transaction rollback, explicit V2→V1→V2 history, independent archive restore and exact history replay. The restored owner journal is inaccessible to runtime. Preserve existing full applicable checks.

Reproduce from installed product/shared test dependencies and a local disposable PostgreSQL binary:

```sh
export PATH="$(pg_config --bindir):$PATH"
python -m unittest scripts.independence.test_native_schema_contract scripts.independence.test_billing_native_schema_contract scripts.independence.test_documents_native_schema_contract scripts.independence.test_office_native_schema_contract scripts.independence.test_authority_native_schema_contract
python -m scripts.independence.native_schema_rehearsal billing
python -m scripts.independence.documents_composite_restore
python -m scripts.independence.authority_composite_restore identity
python -m scripts.independence.authority_composite_restore security
python -m scripts.independence.office_composite_restore
```

Run each unchanged full standalone/native/Chrome and integrated workflow on exact draft HEAD. Local source/plan contracts and discovery are not PostgreSQL or compiled UI proof; the published candidates remain unscored until the full exact hosted gate and evidence review. Separately approved historic owner/source mapping, real schema drift and operational grants, real operator/issuer/provider acceptance and production-volume reconciliation remain unavailable and may not be simulated into a level-10 award.


### Exact 44395ee accepted native migration histories (C4)

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53205357557) passed on exact [44395ee](https://github.com/ithute-stak/ithute/commit/44395ee4e7a8a220fa528ef0a9accc9dcbe3cdc5). Hosted checkout e0296416ac8280741aecdc0f46fc1213a0f8140a has this exact draft as second parent and identical tree 5f6950c580541292539604440a62482e98226e8e. Actual separately provisioned PostgreSQL fixtures proved independent reference, native V1→V2, concurrent one-winner application, replay, exact rollback/reapply history, restricted runtime ACLs, both optional Security modes and exact archive restore. Four journal events: adopt/apply/revert/apply.

- domains: [standalone job 164762305758](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305758), 1,034 unchanged rows across 8 tables, 2 native indexes; C4 8→9; total 127→128/160.
- hosting: [standalone job 164762305786](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305786), 1,030 unchanged rows across 5 tables, 3 native indexes; C4 8→9; total 127→128/160.
- mail_operations: [standalone job 164762305798](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305798), 2,314 unchanged rows across 9 tables, 3 native indexes; C4 8→9; total 127→128/160.

This meets the unchanged C4 level-nine versioned native history requirement. Exactly three of 224 cells changed. Earned aggregate 1805→1808/2240; sum of individual deficits 421→418. Approved historical source mappings, real privileges, real provider execution and operational acceptance are still unverified. No production data or connection, live action or deployment. All 14 installed-wheel product regressions: 458 distinct cases, 354 passed and 104 explicit service-dependent skips (71 Accounting, 33 iMail). The separate Accounting native 126-case run passed and backend regression reported 1,168 passed with three warnings. Business Documents standalone and compiled frontend passed, including actual DOM and accessibility tree with exactly two Parcel units and not one. All previous scoped checks remain required. No points assigned to the four subsequently prepared candidates.


### Exact de9a08d native gate corrections (2 January; no new score)

Exact [de9a08d](https://github.com/ithute-stak/ithute/commit/de9a08dd1e16baf0c49a9241cca59f9f7d0a7c0f), [Product architecture 53208417360](https://github.com/ithute-stak/ithute/actions/runs/53208417360), rejected Billing's restored native schema fingerprint ([job 164772106847](https://github.com/ithute-stak/ithute/actions/runs/53208417360/job/164772106847)) after the initial concurrent upgrade/rollback/reapply checks. The next isolated rehearsal emits bounded definition-only catalog differences from the two disposable databases on that failure; it keeps exact fingerprint, journal, row, ACL and API assertions intact. Do not approve Billing C4 on diagnostic output or normalize an unexplained difference.

Identity [job 164772106949](https://github.com/ithute-stak/ithute/actions/runs/53208417360/job/164772106949) and Security [job 164772106930](https://github.com/ithute-stak/ithute/actions/runs/53208417360/job/164772106930) each passed their unsecured core/full and secured core native exercises, then rejected the full-profile inbox write with HTTP 401. The real role approval invalidates the target session, including local devices by design. The corrected fixture asserts that revocation over the actual API, completes a fresh MFA sign-in with the newly approved exact grant, and replays the later authenticator step after restore. No application permission or lifecycle checks changed. The Business Documents standalone job passed, but the whole exact gate is not green. All four C4 points remain unawarded and the preceding 1808/2240 reviewed values remain unchanged. Run the complete exact gate, resolve Billing's measured catalog difference and verify all optional profiles before reviewing these cells. No production access or migration.


### Exact 30b2228 Billing restore diagnostic and constraint-equivalence correction (2 January; no score)

[Product architecture 53209539852, Billing job 164775917633](https://github.com/ithute-stak/ithute/actions/runs/53209539852/job/164775917633) on exact [30b2228](https://github.com/ithute-stak/ithute/commit/30b22282e0d78fe09d4a23e782aa29286137fa30) recorded 142 constraints before and after restore. The only catalog differences emitted were the validated Billing CHECKs named `catalog_proposal_outcome` and `local_trial_operation`: PostgreSQL deparsed the original cast of a varchar literal array to text[] as casts of each identical varchar literal to text on restored DDL. The two allowed sets and exact column, relation, constraint name, type and validation flag remain unchanged. Both earlier Identity and Security failures passed their exact composite authority recovery step on this head, as did Business Documents standalone; these are partial gate observations, not point awards.

The correction binds only these two explicitly reviewed, exact alternative catalog rows to the original fingerprint spelling in the Billing plan. No general SQL normalization, ignored constraint, altered source DDL, discarded metadata or changed journal identity. Other products retain the original catalog behavior; other constraint definitions, literal values, names, operators, types, validation, columns, or unexpected objects still fail the exact reference. New pure tests reproduce the exact recorded definitions and negative near misses. The real disposable Billing source and restored rehearsal additionally requires both constraints to be present and validated, rejects a widened allowed-value set at migration replay, and rejects invalid row values with the exact PostgreSQL CHECK violation; all test modifications roll back and the complete rows/history are reconciled. The original V1/V2, concurrent replay, rollback, ACL, licensing, tenant/operator and archive recovery tests remain mandatory.

Local 12 focused pure contracts and 181 independence discovery tests passed; the actual installed PostgreSQL/compiled browser proof still requires the next exact hosted gate. Keep all four pending C4 cells unchanged at the previously reviewed 1808/2240 until the complete 16-workflow/20-job gate and actual acceptance metrics are verified. No production connection, schema or data change.


### Exact 9192ce7 architecture boundary correction (2 January; no score)

[Product architecture 53210669783, boundaries job 164778547811](https://github.com/ithute-stak/ithute/actions/runs/53210669783/job/164778547811) on exact [9192ce7](https://github.com/ithute-stak/ithute/commit/9192ce7b64e9a42078af73dbc4cb8d53a6490277) rejected the newly introduced explicit shared migration descriptor import `ithute_shared.schema_migrations.VarcharAnyCheck` in Billing migrations.py. The dependent persistence, shared and standalone jobs were skipped by the gate; there is no Billing PostgreSQL result on this revision. The boundary contract now permits precisely that symbol only in Billing's opt-in migrations.py with a declared shared dependency. The new architecture test checks all 14 product packages and denies the symbol to every other product, every runtime main/service module, and every undeclared dependency. Private catalog/shape routines remain forbidden even in the Billing migration module. No wildcard authorization, runtime import, workflow condition, or existing boundary rule is removed. Run the full next exact gate, retaining all native CHECK and restoration assertions. No changes to the matrix or production state.


### Exact 23e2136 approved remaining native migration histories (C4)

All 16 [workflows and 20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53211019013) succeeded on exact [23e2136](https://github.com/ithute-stak/ithute/commit/23e213693957a86df5574a3e1579eab46d877356). Hosted checkout c15e98a3c1b56265b4b1caf5daf9fd3df1cb5d8c has matching tree 2acc2a1714a29d32e2198177d8c4cede5cb3c48c. Reviewed the actual four migration acceptance packages with independent reference, native V1→V2, concurrent one-winner replay, rollback/reapply, restricted ACLs, exact restore and four journal events.

- billing: [standalone job 164780737254](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737254), 2,064 unchanged synthetic rows across 9 tables, three native indexes; both reviewed CHECKs still reject widened definitions and invalid values on source and restore. C4 8→9, total 128→129/160.
- business_documents: [standalone job 164780737260](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737260), both Security profiles; seven service tables, three native indexes, two exact recovered deliveries per profile, complete auth recovery. C4 8→9, total 127→128/160.
- identity: [standalone job 164780737364](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737364), four independent native profiles (core/full optional registry, with/without Security), 3–7 indexes, six/eleven authority inventory and four full extension tables. C4 8→9, total 128→129/160.
- security: [standalone job 164780737278](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737278), four independent native profiles (core/full optional registry, with/without Security), 2–6 indexes, five/ten authority inventory and three full extension tables. C4 8→9, total 128→129/160.

Exactly four of 224 reviewed cells earned one point each; aggregate 1808→1812/2240, individual deficits 418→414. Original 152 and 159 targets remain unchanged. Installed tests 354/458 passed, 104 explicit skipped cases: accounting: 71 (installed suite lacks disposable PostgreSQL service; separate native PostgreSQL run passed all 126); imail: 33 (installed suite lacks PostgreSQL/Redis/Dovecot service fixtures; separate backend and persistence jobs passed). Accounting native and backend suite passed; actual compiled Business Documents quantity, committed unavailable response, read-only recovery and scoped assertions passed. No real historical mapping, external operator, provider or production-scale evidence assumed. No production action.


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

### Installed operator and iMail restart gate corrections (2 January 2027)

Draft exact head `f6982bf44dab486c559337a831ca095bf85da0c6`
(Product architecture run 53225667711) has two diagnosed regressions. The
Customer Operations installed runtime job 164827138257 reached its deliberate
synthetic transaction failure, returned the required HTTP 500 and verified
the unchanged database, but its immediate independent receipt GET hit a
connection reset after Uvicorn closed the preceding failed request's socket.
The fixture now makes each actual HTTP request on a fresh connection, with
no automatic retry of any read or write. The exact status, rollback, denied
receipt, concurrent/replay and restoration assertions remain. A real local
six-request HTTP regression fails against the former pooling policy (4
distinct connections instead of 6), passes with the repair, and records
exactly three writes and three reads, retaining HTTP 500 and 404 responses. The
boundary runner now explicitly installs the same pinned HTTPX 0.28.1
dependency already used by the offline runtime; no workflow trigger or
job definition changes.

The iMail persistence job 164827138099 did preserve all three restored IDs
but the new restart assertion used the hosted/default stream for a job owned
by a connected account. The established scope contract correctly returned
no row. The restart test now requires a positive exact connected-account
ID, mailbox ID and attachment metadata, and denies the hosted stream,
same-tenant peer, other tenant and foreign connected-account binding.
The production scope rules, migration and schema are unchanged.

Seven newly integrated installed operator packages completed their own
actual hosted offline closure jobs (Business Documents, Operations, Domains,
Security, Mail Operations, Hardware and Identity). Their checkout
`8fe12b421cbf0ccaa1012d13defc8191c81bb4df` has the exact draft tree
`bd8fee93fe2c4d79f05cecd5b0712ce7bcab4845`; all copied fixture blob IDs
and child/parent manifests match. Preserve this as partial evidence, not
full acceptance: neither those seven prospective C1 points nor iMail C7
may be counted until the required entire successor gate passes and the
rubric is reviewed. The matrix remains 1817/2240, and 409 points remain
to the individual 159/160 thresholds. Local lightweight tests: 188
independence, 17 architecture, 224 gap entries verified, with the actual
PostgreSQL and compiled tests to be rerun on the successor revision.
No workflow changes, live services, production action or score inflation.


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

### Explicit configuration gate correction (2 January 2027)

Exact draft `61eb82c28b4d41f967e5940f976b596ec057fa71`, architecture
run `53232065778`, boundaries job `164847213672`, passed its 17
architecture unit tests and Dart analysis but failed the existing Python
ownership policy: Office configuration imported SQLAlchemy outside
`ithute_office/cloud`. Move the identical Office-only schema validation
and connection lifecycle to a new cloud persistence adapter; the public
settings entry point delegates to it only on explicit open. Preserve
the pinned V1 database and store sources, existing V1/V2 schema checks,
encryption requirements, failure closure and no-startup-mutation contract.
Do not relax the architecture policy. Local exact `python_errors` checks
pass on both changed source modules and Python syntax passes. The pinned
database source SHA-256 remains
`bc3cc79ab978e9b8d2413513aae8be901721671560ec1d373f90d13ff8409dea`.
Rerun the full exact-SHA hosted matrix, including configured rejection,
restored database and installed capsule evidence, before considering C7.
No new scores awarded; all 224 cells remain as previously reviewed.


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


### Customer conversation Dart parser gate correction (2 January 2027)

Exact [c2d5ff0](https://github.com/ithute-stak/ithute/commit/c2d5ff0420b018e41b431c5aaa43d6b1ef9455ae)
[architecture run 53238473825 / boundaries job 164867934259](https://github.com/ithute-stak/ithute/actions/runs/53238473825/job/164867934259)
passed 17 Python architecture tests and analyzed the Dart checker, then
the actual Dart analyzer reported EXPECTED_TOKEN and MISSING_IDENTIFIER
at 125:56 of the newly added conversation widget: the ternary condition
contained a nullable index expression as its true branch. Express the
same prior-map guard explicitly (older and prior non-null), then index
the promoted map; preserve the exact offset, page validation, review,
receipt and all test assertions. No architecture check changes or skips.
Full standalone/compiled acceptance remains pending; all 224 scores
stay at the reviewed 1838/2240 (388 points to individual 159 targets).


### Customer Operations exact receipt accessibility correction (2 January)

The exact `9118692b4f39b7bfc46f91732041b51ed97caf84` Product architecture
[standalone Customer Operations job 164870609363](https://github.com/ithute-stak/ithute/actions/runs/53239116000/job/164870609363)
passed Flutter analysis, native and Chrome conversation widgets and the
restricted restored PostgreSQL lifecycle in both Security profiles (52-message
paging, reply/resolve/reopen, rollback, replay, concurrency and full reconciliation).
The actual compiled narrow Chromium entered and reviewed the exact action,
submitted the exact payload once, received the committed synthetic 503 and
read back the exact receipt by GET 200. The visible/accessibility-tree checks
passed all six other receipt labels, but the plain selectable audit reference
was unlabeled in the rendered semantics. The audit ID is present in the real
receipt, not absent from the data. Apply the already proven selectable action
reference's explicit semantic boundary also to the audit reference; retain
selectable text, exact data, all browser checks and both fresh and in-session
read-only receipt assertions. Native and Chrome widgets now independently
require the full audit label and selectable text. Exact hosted retest pending;
no readiness points for the new lifecycle until its full gate passes. No
production data, provider dispatch, merge, release or deployment.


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

### Offline prior-version rollback and priced quotation acceptance candidate

Following the exact `81c574f881db79e4254da64345183ad728f0c3bf` draft checkpoint,
prepare two coherent acceptance packages. The fourteen-product offline
package builds a second exact previously verified checkout at `d5c7b5f`,
validates version-specific first-party source bytes, complete offline wheel
closure, independent installations, exact local runtime/compiled assets and
four checked version selections. A local two-real-wheel fixture tests switching
without reinstall, rejected changed archives or extracted files, immutable
reviewed identity, stale CAS, concurrency and failed selected artifact recovery.
All rollback proof is disposable and unpublished; independent release and live
cutover acceptance remain external. No C11 increase is assigned preemptively.

Business Documents gains a complete priced quotation workflow rather than a
read-only editor. It preserves the original independent totals worker check
on save, confines uncertain first-revision receipt recovery to read-only
local calculation, protects exact ownership, reference, quantity, price, tax
and totals, and preserves existing routes. The restored native acceptance
extends the existing both-Security-profile delivery fixture with quote-specific
worker outage, atomic series/audit rollback, two same-request concurrent saves,
committed 503, receipt during worker outage, replay, licence and tenant denial,
and complete encrypted-table reconciliation. The compiled browser deliberately
reviews exact line/total labels, writes once, reads an exact receipt after 503,
and checks restored restricted records and sign-out. Native and Chrome widget
tests check actual exact user-visible quote review and lost-reply recovery;
all original delivery, migration and provider checks remain mandatory.

Local Python syntax, pure quote amounts and reconciliation tests and isolated
real synthetic-wheel tests pass; actual Business Documents native PostgreSQL,
Flutter/Chrome, compiled Chromium and all 14 actual prior-version artifact
rehearsals require the exact hosted gate. Review the existing 224-cell rubric
only after the full 16-workflow/20-job gate; do not award points for preparation,
mocked provider results, or a green build alone. The comparison remains
1839/2240, 387 points short of individual target scores; the preceding
Customer Operations criterion review is separate from these unscored candidates. No production data, real payment, real email,
release, deployment or migration.

### Quotation analyzer correction — exact 627b383 acceptance gate

Architecture run 53244733688 standalone Business Documents job 164888446874
passed 21 backend tests, then Flutter 3.32.8 analysis rejected two non-const
Semantics constructors in create_quotation.dart (250:40, 285:52); native,
Chrome, compiled receipt and prior-version installation steps remain unverified
on this head. Move const to the immutable Text children, preserving both
heading, focus, live-region and exact-review assertions. Re-run the entire
draft regression gate; no score is changed. Flutter/Chromium are unavailable
in the preparation environment. Prior verified 81c574f evidence remains
unchanged; no production or external action.

### Applicant onboarding and company profile acceptance package (pending)

The exact 627b383 frontend-regression job 164887966754 subsequently failed
during compilation at the same two non-const quotation Semantics constructors
already corrected on f70f5f8; it did not reach the original delivery browser
assertions. Both repaired exact-head gates and the offline previous/current
rollback acceptance must pass before scoring that package.

Complete the next Customer Operations local operator workflow: an independently
signed-in applicant reviews a company/plan request, explicitly accepts the
required prior-reviewed terms, deliberately submits one local application,
recovers the exact original submission after an unavailable reply, then
observes a separate reviewer's recorded trial request or rejection. Legacy
applications remain readable without asserting exact new-review evidence.
A licensed profile editor reviews only explicit changes, preserves existing
IDs and omitted values, handles nullable clearing, rejects stale changes
(including legacy change/revert), and recovers an exact unchanged current
receipt by reference after an unavailable response. Both paths keep the
existing application/profile and review APIs and storage shape; an actor-bound
response is also checked against the signed-in subject.

The new native restore and compiled Chromium exercises cover full local
workflow, optional Security on/off, synthetic plan outage, permissions,
licensing, product/tenant/actor denial, incomplete audit, atomic rollback,
two first-submission writers, competing profile writers, stale terms,
committed 503, read-only receipt, fresh session and sign-out; preserve complete
restored table reconciliation and the original legacy source. All prior
workflow commands, triggers and jobs remain intact. The local 209 independence
and 17 architecture tests, four new connection-free identity cases (included
in the 209), 224-cell register/checker and three quotation amount tests passed.
An initial local register test rejected an appended note in its generated
output; restored the exact generated register and reran all checks successfully.
The
actual PostgreSQL, installed and compiled browser/native/Chrome tests need
hosted CI; no points are assigned before exact evidence and full regression
review. C6/C8/C10 remain unchanged, with real human terms, provider activation,
external operator/accessibility and historical mapping evidence still open.
No production data, communications, payments, migration or deployment.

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

Exact workflow run inventory (all completed successfully): Hosting Operations CI 53245242004, Commercial Catalog CI 53245242012, Platform Mail CI 53245242117, Project Readiness CI 53245242137, Webmail Authentication CI 53245242051, Backup Assurance CI 53245242053, Security CI 53245242026, Adversarial Security CI 53245242083, Infrastructure Telemetry CI 53245242029, Production Safety CI 53245242056, Auth Browser E2E 53245242002, Ithute Standalone CI 53245242021, Multi-Engine CI 53245242085, Production Readiness CI 53245242070, iMail Flutter validation 53245242014, Product architecture 53245242005.

Exact architecture job inventory (all completed successfully): imail-desktop 164889641204, boundaries 164889641403, backend-regression 164889641533, frontend-regression 164889641586, imail-persistence 164891153024, shared 164891153028, standalone (customer_operations) 164891153204, standalone (accounting) 164891153210, standalone (billing) 164891153229, standalone (developer) 164891153240, standalone (hardware) 164891153251, standalone (hosting) 164891153255, standalone (domains) 164891153266, standalone (identity) 164891153274, standalone (mail_operations) 164891153291, standalone (business_documents) 164891153295, standalone (imail) 164891153321, standalone (office) 164891153364, standalone (operations) 164891153486, standalone (security) 164891153537.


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

### Combined native installation and Developer workflow acceptance (pending gate)

The three-native installed-only package and independent Developer reviewed disabled webhook candidate share only the architecture workflow file; integration preserves every old job/trigger/step and the three targeted new isolated steps. The Developer README documents full recovery, no dispatch and no raw secrets. Preserve the existing matrix, all earlier evidence and the Customer regression dependency. Score review pending actual exact full checks.

### Customer Operations analyzer repair checkpoint

On exact draft `e8d4aaca424d725bd8a6dd1bf7c7a30190955634`,
[architecture run 53248792761](https://github.com/ithute-stak/ithute/actions/runs/53248792761)
ended 15/16 workflows and 19/20 jobs successful, including frontend-regression,
Business Documents standalone and iMail persistence. [Customer standalone job
164901605774](https://github.com/ithute-stak/ithute/actions/runs/53248792761/job/164901605774)
passed 28 native backend cases, then failed eight `equal_keys_in_const_map`
analyzer diagnostics in the two synthetic application/profile fixture maps.
Required widget/build, native application/profile acceptance, compiled Chromium
and offline closure after the failure did not run. The exact two-path fast-forward
repair `9eaced86f99b847009904f364244b8a1780dda6e` changes only the map construction
to explicit copies and overlays; no expected values, checks, workflows or
scoring criteria are removed. Full hosted exact-head checks are required before
this integrated candidate can be published. Local integrated 215 independence
and 17 architecture cases passed, all 224 next-step entries checked; strict
159 gate remains correctly unmet. No new readiness points or production action.

The wire contract names the underlying client product `requested_product`, not the standalone issuer discriminator; an additive shared session contract test verifies the exact preview/save/receipt routes, unchanged tenant and issuer rejection, and scope expiry. Existing shared implementation is untouched.


### Customer Operations exact compiled review repair (90017f0)

Exact `9eaced86f99b847009904f364244b8a1780dda6e`
[Product architecture 53251815329](https://github.com/ithute-stak/ithute/actions/runs/53251815329)
completed 15/16 workflows successful and 19/20 architecture jobs successful.
The original Business Documents standalone job 164911257983 and
frontend-regression job 164910599546 both passed; iMail persistence and
Identity standalone also passed. The sole failed job was Customer
Operations 164911257947: analyzer, native widget tests, web build, Chrome
operator widgets, the previous support/conversation scenarios and both
native onboarding Security modes succeeded. The new compiled applicant
review exposed the exact company, plan and accepted terms but failed to
expose the exact review heading before the application POST. This failure
is not evidence of a completed browser workflow. The later profile
browser and installed closure steps were not executed.

Exact fast-forward correction `90017f07a623f32b20d124f2ed32fe0d821d844b`
provides explicit accessible text and independent header containers for the
real application/profile review and receipt headings, and four exact native
semantic assertions. It preserves every existing reviewed field, keyboard
and persisted-receipt assertion; no browser timeout, workflow trigger or
permission changed. All 35 workflow blobs and 2683 other leaves were
verified unchanged on publication and exact draft/ref readback. The
required architecture run is 53256672829. Until all 16 workflows and
20 architecture jobs are verified on that exact SHA, do not award Customer
points or publish the following combined package. Continue to distinguish
simulated local trial request/decision, actual trial activation, and
independent commercial/operator evidence.

Developer's wheel-only acceptance now additionally requires the exact
disabled webhook restore/receipt fixture in both optional Security
profiles. Preserve the prior applicant and client-stage cases, exact
fixture seal, runtime-only probe, previous-revision rollback and existing
compiled browser gate. The isolation check must reject the new fixture
from every other product capsule. Actual hosted verification pending;
no readiness point from dispatch metadata tests or simulation alone.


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

### Exact b94cdff recovery acceptance correction (2 January 2027; verification pending)

The [exact b94cdff architecture run](https://github.com/ithute-stak/ithute/actions/runs/53281147492)
identified three installed-closure failures. Business Documents
([job 165004692714](https://github.com/ithute-stak/ithute/actions/runs/53281147492/job/165004692714))
and Mail Operations
([job 165004692747](https://github.com/ithute-stak/ithute/actions/runs/53281147492/job/165004692747))
reached the independent replay workers but sign-in returned 429:
the unchanged native route admits two simultaneous password validations.
Serialize fixture sign-in in both Security profiles, then rendezvous
three/four distinct authenticated sessions before concurrent replays.
Keep every exact response, conflict, MFA, authorization, logout and
reconciliation assertion. The unit transport regression models bounded
admission and proves four overlapping independent sessions. No product
rate limit or authentication policy is changed.

Hardware ([job 165004692743](https://github.com/ithute-stak/ithute/actions/runs/53281147492/job/165004692743))
reached the deliberate audit check-constraint violation, HTTP 500 and
snapshot rollback; the same HTTP client's next request encountered a
connection reset. Explicitly close only the intentionally failed
request's transport, then assert the original reviewed state over a new
connection with the same authenticated session before deliberate
resubmission. The HTTP 500, exact rollback, subsequent success,
stale/conflicting review, independent acknowledgement and retirement
assertions remain; no automatic retry or production API change.
No score is changed by these corrections. Require exact new 16-workflow/
20-job results and real compiled/installed evidence before evaluating
any of the three candidate criterion points.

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

### Exact 624dbd0 architecture-boundary correction

[Boundary job 165023412898](https://github.com/ithute-stak/ithute/actions/runs/53287252504/job/165023412898)
on [624dbd0661b3f5abbb695940a1244151879ea3d9](https://github.com/ithute-stak/ithute/commit/624dbd0661b3f5abbb695940a1244151879ea3d9)
rejected the new Hardware receipt runtime's imports of private shared
migration helpers. The architecture rule is correct. Standalone/shared
jobs depending on that gate did not run; no new Hardware acceptance
point. The correction keeps only runtime append/read in
maintenance_receipts.py, puts owner-operated staging in the existing
product migrations.py module, and adds explicit public MigrationPlan
verification and product-prefixed extension fingerprint methods. Both
guard the private PostgreSQL transaction; verification locks and checks
exact unjournaled V1 or valid journaled V1/V2 without adopting/mutating it.
The fresh reference is staged under the original native migration lock.
No architecture allowlist, workflow trigger, base schema or grant
standard is changed. Local contract tests verify drift, wrong-plan,
journal validation, invalid extension schema and transaction rejection,
plus actual-path import checks. Full exact hosted checks remain required.

The same 624dbd0 run also completed with frontend-regression
[job 165023412889](https://github.com/ithute-stak/ithute/actions/runs/53287252504/job/165023412889)
red in the added compiled Hardware receipt flow, before a new receipt POST.
The prior Hardware compiled maintenance workflow still passed, and the
new flow received the exact reviewed GET 200. The bounded actual
accessibility diagnostic found all three exact synthetic review labels
inside one merged role=group (not three independently accessible labels).
Expose each review/receipt value as a separate, visible Semantics
container with the original rendered text and live announcement for
confirmation/status. Keep the compiled exact label assertions, original
payload/503/recovery checks, and local fixture state unchanged. The narrow
widget adds the same exact review and receipt semantic labels and disposes
the semantics handle in-body. No browser DOM injection or relaxed selector.
The corrected revision needs actual compiled proof. The exact failed run
finished 15/16 workflows: backend-regression and iMail desktop passed,
boundaries and frontend-regression failed, dependent standalone matrix,
shared and iMail persistence were skipped.

### Exact 9a32bec criterion closure review — 2 January 2027

The open draft [9a32bec681a9fa6ead8f9bed7d84f024c057d797](https://github.com/ithute-stak/ithute/commit/9a32bec681a9fa6ead8f9bed7d84f024c057d797)
passed all 16 pull-request workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53288722945).
The actual CI merge checkout `594ded50d8a371df1882e982b778e7fcfe1b86ab`
has an identical tree (zero changed files compared with the draft head).
Both prior Hardware architecture and compiled exact-semantic failures
are resolved; [boundaries 165028010339](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028010339)
and [frontend 165028010363](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028010363)
passed, retaining both Business Documents delivery and quotation regression paths.

Review of concrete acceptance under the unchanged rubric, not of build status:

- Hardware C5 (Backend) 8→9, total 131→132. The [installed Hardware job 165028600457](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600457)
  verifies the substantial standalone native equipment registration, retirement,
  maintenance, incident acknowledgement and now separately staged immutable
  reviewed maintenance receipt API. Explicit staging and unprepared-schema
  refusal, exact previous/new deadlines and revision/actor/audit, atomic rollback,
  competing confirmations, restored restricted store, historical read-only
  receipt after a committed unavailable reply and later changes, fresh-session
  recovery, Security off/on, and preserved source/peer records all passed.
  Compiled Chromium independently exposed exact reviewed values, submitted
  the intended operation, recovered the original receipt without a new write,
  and checked stored state. All 48 native and 48 Chrome widgets passed.
  This closes substantial local native backend behavior, not physical equipment,
  remote operation or broader UI/business acceptance; C6/C8 remain 8.
- Domains C15 (Automated testing) 8→9, total 130→131.
  [Standalone 165028600434](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600434)
  verifies native 25 and Chrome 25 widgets, compiled exact certificate review
  and receipt/no issue, installed-only native manual order receipt and
  certificate workflow in both Security profiles, actual restricted restoration,
  optional/local behavior, and source-preserving representative mixed load.
  23 current and 11 prior installed cases passed with zero skips in that job.
  External registrar, DNS operation and actual certificate/provider acceptance
  remain open; the newly added A replacement below is a separate unscored gate.
- Identity C15 8→9, total 131→132.
  [Standalone 165028600500](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600500)
  verifies 13 native and 13 Chrome widgets, installed native restricted restored
  invitation and recovery, rollback and racing operators, exact tenant-scoped
  binding withdrawal receipt and isolation in both Security profiles. Compiled
  real local lifecycle and selective sign-out, invitation/recovery and withdrawal
  evidence is retained. Seven current and four prior installed cases passed,
  zero skips in this job. Actual issuer/operator acceptance and historical
  consent/identity authority remain open.
- Security C15 8→9, total 131→132.
  [Standalone 165028600466](https://github.com/ithute-stak/ithute/actions/runs/53288722945/job/165028600466)
  verifies 14 native and 14 Chrome widgets, installed actual restored restricted
  decision race, deliberate transaction failure and rollback, exact separate
  actor/receipt scope and full-store reconciliation in both optional Security
  profiles. Compiled independent decision, read-only historical confirmation
  after the unavailable committed reply, fresh session and withdrawal passed.
  Six current and six prior installed cases passed, zero skips in that job.
  Historical authority, independent security/operator review and external
  issuer integration remain open.

The three C15 changes satisfy native/service regressions plus product
integration coverage; no higher testing level is claimed. C5 is limited
to substantial native API capability. All 16 criteria/weights, historical
evidence and both targets (152 milestone and 159 individual completion)
remain unchanged. Four points earned: aggregate 1852→1856/2240; 370 points
remain to the fourteen individual 159-point targets, all below 152.
Exact 9a32bec installed counts: current 374/479 passed, 105 explicit service
exclusions (iMail 34, Accounting 71); pinned prior 244/347 passed, 103
explicit exclusions (iMail 32, Accounting 71). Twelve other products had
zero installed skips. The separate service suites and historical warnings,
skips and failures remain visible; these job-level counts do not imply
zero exclusions across the whole project. No live acceptance, deployment,
merge, migration, release, provider action or production inputs.


### Domains reviewed replacement of existing unpublished IPv4 draft (acceptance pending)

Domains now has a separate local workflow to review and replace an existing
verified managed A set, retain its TTL and owner and preserve all other
records. Confirming a complete scoped prior snapshot and new distinct IPv4
set is atomic with the recorded historical receipt (existing append-only
audit action `dns.draft.address.replace.reviewed.v1`), under the same
account lock as the legacy draft PUT/insert/TTL paths. No DDL or startup
seed; no public DNS, provider action or new integrations. The standalone
Flutter operator sees the original and new values, exact revision/reference,
and can recover an uncertain committed result by read only, including
after a later legitimate draft edit and a fresh sign-in. If no receipt is
returned, a fresh review is explicitly selected, never automatic replay.

Acceptance requires the new exact installed/standalone and compiled
loopback fixture with real isolated PostgreSQL: both Security profiles,
current permission/licensing/owner and cross-tenant checks, conflicting
concurrent reviews, stale/duplicate/invalid data, synthetic package outage
and forced transaction rollback, exact reviewed browser labels and POST,
committed 503, historical read-only receipt and sign-out, later legacy TTL
edit, all table reconciliation and second restricted restore. The sealed
offline kit must run both HTTP profiles. Preserve all existing checks.
Local syntax, pure contracts, discovery, closure and exact replay are
supplementary; this is not production migration, public registrar or DNS
acceptance, nor a new scored point. Review the prioritized C8 workflow, C5 backend / C6 frontend and C15 installed
test evidence against the existing rubric; also consider C3, C9 and C12 if
the complete existing next-level definitions are satisfied. Do so only after
exact full CI; external provider/operator evidence remains unavailable.

### Exact 3632042 Domains native reviewed replacement gate — 2 January 2027

[36320424733803c3bea58cf675cc2c0561656634](https://github.com/ithute-stak/ithute/commit/36320424733803c3bea58cf675cc2c0561656634)
passed all 16 pull-request workflows and all [20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53292075696).
The hosted merge checkout `ace53cbcad697cc4324a35b625c7626807080118`
has an identical tree (zero changed paths vs the exact draft).
The [compiled frontend regression 165038583525](https://github.com/ithute-stak/ithute/actions/runs/53292075696/job/165038583525)
and [Business Documents standalone job 165039444671](https://github.com/ithute-stak/ithute/actions/runs/53292075696/job/165039444671) both passed.

The [Domains standalone job 165039444706](https://github.com/ithute-stak/ithute/actions/runs/53292075696/job/165039444706)
passed 29 native and 29 Chrome widgets, four address replacement contracts,
and actual compiled narrow review / confirmation / historical read-only
receipt. The real reviewed synthetic original 192.0.2.19 and distinct
replacements 192.0.2.24 and .25, retained 600-second lifetime, revision 3
and saved revision 4 were separately exposed and matched. The new native
API accepts reviewed existing unpublished managed A sets only, enforces
licence/role/tenant/owner, protects against stale and conflicting reviews,
locks the same native account, and atomically records an immutable versioned
receipt. Both local Security profiles, deliberate rollback, conflicting
concurrent review, one committed synthetic unavailable response recovered
by GET without a second save, later legitimate TTL edit, fresh sign-in
and second restricted restore, source/table reconciliation and no public
DNS activity passed. The sealed installed wheel acceptance repeated native
HTTP in both profiles alongside the existing order and certificate workflows.
23 current and 11 prior installed cases passed, no skips in that job.

Criterion 5 Backend 8→9 (Domains 131→132): existing order, certificate
and now substantial standalone reviewed draft-edit API collectively meet
the local functional API, ownership, validation, recoverability and exact
persisted state requirement. C6 and C8 remain 8: the new compiled path is
a narrowly scoped existing A set edit, not complete wider zone/claim,
renewal, transfer or full disconnected order lifecycle UI/business
functionality. C3/C9 remain open for distinct authority and optional
composition across the broader selected workflows; C12 is already 9
and needs independent recovery evidence to reach 10. No further points
awarded based on the green gate alone.

Aggregate 1856→1857/2240; 369 individual target points remain, all below
152 and 159. Exact 3632042 current installed cases 374/479 passed with
105 explicit service exclusions (iMail 34; Accounting 71); pinned prior
244/347 passed with 103 exclusions (iMail 32; Accounting 71). Other 12
products zero installed skips; backend 1168 passed with 3 warnings.
These are scoped counts, not a removal of the separately recorded service
exclusions, conditional non-applicable steps or historical limitations.
The current actual native and compiled tests are reproducible in the
existing Product architecture jobs. No live registrar, production data,
deploy, merge, release or communication; original evidence and all scoring
criteria remain intact.

### Native installed Office encrypted mixed workload (C13 candidate)

Extend the existing complete composite restore, without replacing the
original six-document acceptance or the separate legacy source workload.
Populate 120 generated Word/spreadsheet/presentation documents, each with
five retained revisions, over the real native standalone tenant API before
freezing the complete source manifest and backup. Restore the complete
authority and document stores and use the original separate read-only
owner-directory, restricted local login and document roles in both Security
profiles. Same subject/address and document IDs, different actual ownership
and content. Execute both forward and reverse disjoint 48-edit sets with
two writers, two readers, 384 timed exact native read/history pairs per
order; stable read coordinates never overlap changed documents. Prove one
new encrypted version after each simulated committed 503, exact read-only
receipt before explicit identical replay, rejected conflicting edit, exact
retained/new ciphertext and native list/head reconciliation, no cross-tenant
access or changed source. Retain prior forced rollback, provider/license
denial, distinct authority and logout checks. Seal the extra module and
its dependencies by Git blob; run the native exercise outside the checkout
on verified product wheels with optional shared authority separated from
the base runtime. The existing bounds (2 seconds per sample, 512 MiB Python
runner peak RSS, 0 unexpected errors), stage/step timeouts and other suites
remain unchanged. Candidate requires all four actual mode/order timing
reports, source/restore reconciliation, exact hosted full regression and
independent criterion review. No production capacity, physical-device,
operator or key custody acceptance; no score in advance.

### Installed Mail Operations native queue workload (C13 candidate)

Repeat the existing full synthetic restricted queue decision workload on
source-free product wheels, adding the actual HTTP login/session/logout
sequence for all seven locally provisioned actors per mode. Retain the
original direct-service source acceptance and both installed mailbox and
queue review/decision fixtures. Reuse the existing measured source code
and exact fixture standards, 1,024 original reviews, distinct tenant
snapshots, 48 new reviewed decisions and 384 exact concurrent reads per
order, both forward/reverse and Security profiles. Six native actor
clients plus a limited reader use genuine product session resolution;
separate scoped roles and denied foreign-product/tenant/license requests,
exact source, exact synthetic audit state, incomplete archive
quarantine and restricted runtime, replay/conflict and offline historical
receipts remain tested. Synthetic transport is never dispatched. Native
HTTP logout and denial must succeed for every actor before fixture
cleanup. Four exact installed timing reports and all full regressions
required before review of C13 (existing 2s sample / 512 MiB Python
process bound / 0 unexpected errors); no live-provider, commercial,
operator or production capacity acceptance.

### Exact 790069a installed Mail Operations native fixture correction

[Product architecture run 53299567913](https://github.com/ithute-stak/ithute/actions/runs/53299567913),
[standalone Mail Operations job 165062905158](https://github.com/ithute-stak/ithute/actions/runs/53299567913/job/165062905158),
failed the new complete unpublished wheel closure at the start of the
native queue workload. The actual installed ProductLogin rejected the
newly created auth database because `product_login.deployment` had not
yet been explicitly initialized before the ReviewedHttpSessions
constructor. Existing source FixtureLogin initializes its own synthetic
store; the native HTTP helper deliberately expects its caller to have
initialized one. Explicitly initialize only the fresh numeric-loopback
`queue_recovery_auth` fixture from the disposable cluster before the new
native branch. No automatic application startup initialization or
production connection. Existing Security modes, native HTTP login/logout,
exact receipts, 1,024 records, both orders, all latency/memory/count
bounds, source and installed assertions are unchanged.

Local Python compilation, three existing real-loopback synthetic
fixture-transport tests, 233 independence and 17 architecture cases
passed; actual PostgreSQL package/runtime acceptance remains hosted-only.
The failed step is not an awarded criterion. Keep the existing 1857/2240
matrix and 369 points to individual targets unchanged until exact
corrected CI and complete workload evidence pass. Do not integrate the
prepared six-product installed workload acceptance while this red gate
remains open. No deployment, real actions or production migration.

### Exact 5cf2cfb installed Office and Mail Operations workload review (C13 7→8 each)

[5cf2cfbe27923060d858dc57ca9ee0c0d2b83afb](https://github.com/ithute-stak/ithute/commit/5cf2cfbe27923060d858dc57ca9ee0c0d2b83afb)
passed all 16 workflows and all 20 Product architecture jobs in
[53301461384](https://github.com/ithute-stak/ithute/actions/runs/53301461384);
hosted checkout e20c4845b177bfc937f7b0d12e473121c07307a5 compared to the draft
has zero changed files. Both Business Documents standalone and compiled
frontend regression passed. The prior Mail Operations failed installed
fixture initialization is corrected on this exact revision; actual
native loopback sessions and four installed workload runs all succeeded.
Office and Mail Operations each performed 192 reviewed writes and
1,536 exact concurrent reads across both Security profiles and
forward/reverse orders. Two writers, two readers, 24 rounds per mode;
predeclared 2,000 ms per sample, 512 MiB Python process RSS and zero
unexpected errors. Reports below are milliseconds (median/p95/max)
and MiB, not production capacity.

- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security False, forward: write 152.60/167.94/199.15 ms, read 88.12/97.63/144.69 ms, peak RSS 261.79 MiB.
- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security False, reverse: write 152.68/162.64/200.75 ms, read 88.05/97.19/146.14 ms, peak RSS 261.79 MiB.
- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security True, forward: write 154.10/169.28/213.83 ms, read 89.09/98.11/113.68 ms, peak RSS 291.86 MiB.
- [office 165068735819](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735819), Security True, reverse: write 153.77/166.21/209.27 ms, read 88.13/98.29/151.50 ms, peak RSS 291.86 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security False, forward: write 166.68/174.70/223.36 ms, read 52.90/69.75/139.95 ms, peak RSS 252.38 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security False, reverse: write 164.88/173.51/190.05 ms, read 51.88/71.58/113.97 ms, peak RSS 256.44 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security True, forward: write 173.50/185.05/197.16 ms, read 53.97/72.73/78.12 ms, peak RSS 256.44 MiB.
- [mail_operations 165068735841](https://github.com/ithute-stak/ithute/actions/runs/53301461384/job/165068735841), Security True, reverse: write 173.77/201.03/254.07 ms, read 54.05/74.44/124.71 ms, peak RSS 256.44 MiB.

All eight actual installed reports satisfied declared bounds and zero
unexpected errors. Office: per mode 120 synthetic documents, 630 prior
ciphertext rows, 48 exact new revisions and 48 historical lost-reply
readbacks/replay conflicts, independent restored restricted roles and
unchanged source. Mail Operations: per mode 1,024 historical queue
reviews, 48 exact decisions/recovered receipts, incomplete-archive
rejection, exact restored owner/tenant isolation and seven native local
actor sessions (seven enrolled with Security enabled), simulated outage
and no dispatch. Both source and complete installed regressions passed.
This substantiates the next representative non-production performance
point, not actual capacity acceptance. Office 134→135, Mail Operations
131→132; aggregate 1857→1859/2240; 367 points remain to all individual
159 thresholds. Every product remains below 152 and 159; no other
criterion changed.

Baseline full hosted backend 1,168 passed, 3 warnings. Current native
candidate regressions 374/479 passed, 105 explicit service-dependent
skips (34 iMail; 71 Accounting); prior-version installed 244/347 passed,
103 explicit service-dependent skips (32 iMail; 71 Accounting). Other
12 product installed tests had zero skips. Conditional unrelated steps
remain visible in exact job logs. No live provider/human accessibility,
production data, historical authority or capacity proof claimed.

### Installed Billing, Hardware, Hosting, Domains, Customer Operations and Developer representative workloads (C13 candidate)

The existing exact source-tree mixed workloads retain every prior assertion and
the unchanged 2-second sample / 512 MiB Python-process limits. Run the six
selected workloads again inside their own sealed, fresh, unpublished
wheel-only runtime; no sibling product package or source checkout is
available. The original offline operator and version rollback gates are
preserved. A separate 420-second bounded subprocess uses the same sealed
fixture hashes, exact installed distribution inventory, and numeric IPv4
loopback-only network guard; the workflow’s existing 15-minute step remains
unchanged. Previous exact closure steps measured 71–132 seconds, before this
additional independently bounded test, based on the 3632042 hosted job logs.

For each product, both optional Security profiles and both workload orders
must succeed. Each run restores complete service and separate login stores,
rejects deliberately incomplete archives, holds restricted runtime roles,
and reconciles the exact synthetic inventory and prior auxiliary histories.
Then retire the freshly recovered direct tokens through actual native HTTP
logout, require 401 on their session read, and issue new native login sessions
for every scoped synthetic actor. Check actual MFA missing-factor and
same-step replay denials when enabled; exact tenant/product/subject/rights,
expiry, no-store and native session response; no authority or credential
leak. Login establishment remains serial to respect the actual two-slot
admission gate; workload operations remain concurrent. Native logout must
revoke the same tokens and yield 401, with exact append-only Security events,
factor counters, source and both restored store inventories reconciled.

Each of the twenty-four new installed modes requires 1,024 historical service
records (512 per tenant), 48 reviewed writer operations, 384 concurrent
historical reader checks, and exact receipt, isolation, denial, replay,
source immutability and recovery assertions from the previously reviewed
workload. Billing and Hardware preserve committed synthetic unavailable-reply
receipt reconciliation. Hosting and Domains preserve exact local configured
and pending synthetic states without dispatch. Customer Operations and Developer
retain exact claimed support tickets and disabled client metadata, prior owner
receipts and provider-outage denials without issuance or dispatch. No external provider calls, production
capacity claims, or real licensing/commercial acceptance. Source tests remain
in place; synthetic protocol negatives only verify fixture assertions, not
installed product/runtime acceptance.

Run the full exact hosted 16 workflows / 20 architecture jobs, inspect all
twenty-four measured installed reports (including p50/p95/max, errors, RSS,
native actor count and exact state reconciliation), and review C13 7→8
individually only if the existing rubric and evidence support it. No score
award in this candidate.

The four focused fixture-protocol tests (including real loopback socket
transport with a synthetic authority) additionally run within the existing
boundaries offline-closure step. Its original commands, triggers, jobs and
limits are preserved. This fixture test is not product or live evidence.


### Exact a2bebdc Office acceptance timeout and scheduling correction

Draft a2bebdc460ff11e811e47ffb6b2e2754215b020d, Product architecture
53306975642, standalone Office job 165086024707 failed its existing
420-second sealed operator subprocess. The hosted PR checkout
a381822752598e5dc2375682cbeb7bddec7628fb has zero changed files relative
to that draft. Three actual installed, restored mixed modes completed
with 48 checked edits and 384 exact concurrent reads each, zero
unexpected errors and within the existing latency/RSS ceilings:
Security disabled forward (max edit/read 185.26/174.03 ms, RSS 261.52 MiB);
disabled reverse (233.88/112.01 ms, 261.52 MiB); enabled forward
(200.10/133.09 ms, 290.71 MiB). The fourth enabled reverse report did
not complete before the process deadline. This is a failed acceptance
gate, not a capacity or score claim; the earlier independently verified
C13 evidence remains unchanged.

Run the full existing Office composite fixture and both workload orders
for each Security profile in separate sealed 420-second processes.
Require both to succeed, with the exact same assertions, isolated
installed distributions, archive checks, real native HTTP, latency/RSS
ceilings and 15-minute parent CI step. No timer is extended, no test or
mode skipped, no retry or relaxed result assertion. Tests prove both
profile dispatches, one-profile capsule invocation and fail-closed
timeout behavior. Other product operator/representative gates remain
unchanged. Verify the new exact draft in all 16 workflows / 20 jobs;
do not award six-product C13 candidate points until the actual full
gate and individual installed workload evidence are reviewed. This
corrects an observed orchestration timeout only; no production action.


### Exact d6ead52 installed representative workload review (six C13 7→8 points)

Exact draft [d6ead52a333fdf21c3dbc5c1c1c080e4201e22cb](https://github.com/ithute-stak/ithute/commit/d6ead52a333fdf21c3dbc5c1c1c080e4201e22cb) passed all 16 workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53309142544). Hosted checkout d237a05547eb5a21507c8959a28b8f4374a62135 compares ahead one merge checkout, behind zero, zero changed files. Both previously failing Business Documents checks passed; standalone job 165092849644 passed native/Chrome narrow keyboard and receipt widgets and build; compiled frontend job 165092116420 logged actual DOM and AX exact '2 × Parcel', no stale '1 × Parcel', deliberate POST 503, subsequent GET 200, matched reviewed note after restore, sign-out and existing denials. Office job 165092849693 completed both isolated Security profile capsules and all four exact mixed orders, with no timeout, no extension or skipped workload.

Each of the six independently installed product wheels and declared shared wheel ran both Security profiles and both orders, 1,024 historical rows across two tenants per mode, 48 reviewed writes / 384 checked concurrent reads (192 / 1,536 per product). Both incomplete store and auth archives rejected/quarantined, exact restored authority and service histories reconciled, prior source sessions retired, native HTTP actors signed in with enrolled Security where enabled, exact tenant/role/license and MFA replay assertions, zero unexpected errors, zero real provider actions, and the predeclared 2,000 ms/sample and 512 MiB Python-process RSS bounds met. Source and installed tests passed. Milliseconds median/p95/max and peak process MiB per mode (not production capacity):

- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security False, forward: write 164.64/184.19/227.64 ms, read 46.04/54.89/58.96 ms, RSS 231.11 MiB, native actors 5.
- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security False, reverse: write 164.57/178.31/202.18 ms, read 46.00/55.19/61.83 ms, RSS 241.67 MiB, native actors 5.
- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security True, forward: write 167.88/212.58/223.25 ms, read 46.91/54.86/109.73 ms, RSS 244.62 MiB, native actors 9.
- [billing 165092849673](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849673), Security True, reverse: write 167.73/172.43/203.20 ms, read 46.98/55.87/60.60 ms, RSS 247.04 MiB, native actors 9.
  C13 7→8, 132→133/160.

- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security False, forward: write 120.27/129.13/188.00 ms, read 47.99/59.04/90.09 ms, RSS 228.33 MiB, native actors 5.
- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security False, reverse: write 120.83/129.92/230.47 ms, read 47.95/58.98/100.74 ms, RSS 237.54 MiB, native actors 5.
- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security True, forward: write 124.23/128.44/219.65 ms, read 49.02/60.81/98.98 ms, RSS 239.89 MiB, native actors 9.
- [hardware 165092849674](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849674), Security True, reverse: write 123.87/131.76/195.92 ms, read 48.06/60.27/74.26 ms, RSS 241.05 MiB, native actors 9.
  C13 7→8, 132→133/160.

- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security False, forward: write 129.72/146.11/197.52 ms, read 50.74/62.03/69.27 ms, RSS 239.15 MiB, native actors 5.
- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security False, reverse: write 128.82/140.55/159.46 ms, read 50.09/63.48/99.96 ms, RSS 256.57 MiB, native actors 5.
- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security True, forward: write 132.17/172.65/182.01 ms, read 50.17/65.09/106.96 ms, RSS 260.29 MiB, native actors 9.
- [hosting 165092849666](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849666), Security True, reverse: write 132.18/197.28/208.78 ms, read 50.74/66.10/79.69 ms, RSS 262.16 MiB, native actors 9.
  C13 7→8, 131→132/160.

- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security False, forward: write 121.67/125.61/187.81 ms, read 48.00/59.61/80.16 ms, RSS 230.38 MiB, native actors 5.
- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security False, reverse: write 122.55/172.12/179.35 ms, read 48.86/59.11/103.70 ms, RSS 240.29 MiB, native actors 5.
- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security True, forward: write 126.76/173.98/184.46 ms, read 49.92/62.46/67.21 ms, RSS 242.86 MiB, native actors 9.
- [domains 165092849697](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849697), Security True, reverse: write 127.42/131.87/244.08 ms, read 49.99/63.08/110.86 ms, RSS 244.71 MiB, native actors 9.
  C13 7→8, 132→133/160.

- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security False, forward: write 114.16/141.01/145.39 ms, read 46.17/55.30/85.49 ms, RSS 237.38 MiB, native actors 6.
- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security False, reverse: write 116.01/120.66/135.90 ms, read 47.04/58.69/62.52 ms, RSS 249.54 MiB, native actors 6.
- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security True, forward: write 116.70/141.71/166.39 ms, read 46.09/57.94/71.02 ms, RSS 251.45 MiB, native actors 10.
- [customer_operations 165092849623](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849623), Security True, reverse: write 118.47/127.59/142.43 ms, read 48.99/59.16/66.76 ms, RSS 252.92 MiB, native actors 10.
  C13 7→8, 134→135/160.

- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security False, forward: write 125.15/154.75/162.84 ms, read 50.94/62.77/66.81 ms, RSS 235.25 MiB, native actors 6.
- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security False, reverse: write 124.89/127.43/188.25 ms, read 50.00/63.21/95.20 ms, RSS 242.98 MiB, native actors 6.
- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security True, forward: write 129.11/130.81/158.94 ms, read 51.90/64.86/70.33 ms, RSS 246.55 MiB, native actors 10.
- [developer 165092849678](https://github.com/ithute-stak/ithute/actions/runs/53309142544/job/165092849678), Security True, reverse: write 129.25/159.33/174.06 ms, read 51.70/64.87/67.20 ms, RSS 248.05 MiB, native actors 10.
  C13 7→8, 132→133/160.

Office repair confirmation (no additional point): four actual installed modes, 192/1,536 checked writes/reads total, worst per-mode write max 220.51 ms, read max 146.86 ms, peak RSS 261.68 MiB. Both explicit profile capsule completion records observed; all retained ciphertext and newly written revisions reconciled.

Exactly six of 224 cells earn one point each under the existing C13 local next-level definition; aggregate 1859→1865/2240, 367→361 points remain to the individual 159 targets. All 14 remain below 152 and 159, no other rubric change. Baseline d5c7b5f: 1716/2240, growth 149 points after this review. Independent human/operator, physical accessibility, production capacity, historical provenance and real provider evidence remain external.

Exact backend job 165092116559: 1,168 passed, 3 warnings. Current installed regression 374/479 passed, 105 explicit service-dependent skips (iMail 34, Accounting 71); prior-version installed 244/347 passed, 103 explicit service-dependent skips (iMail 32, Accounting 71). Other 12 zero installed-test skips. Conditional non-applicable steps visible in job logs; Node 20 action deprecation warnings remain. No production actions.


### Installed Identity, Security, Operations and Business Documents representative workloads (C13 candidate)

Repeat the original source-tree Identity and Security restored workload tests
inside each product's own sealed wheel-only runtime. Retain the existing
standalone operator, runtime and rollback gates and unchanged time/latency/RSS
limits. Identity checks registration/recovery, source and restored lifecycle
inventory, native fresh recovered account sign-in/revocation, two Security
profiles and both record orders. Security checks real loopback source proposals,
licensed and unlicensed review, unavailable/rollback cases, native approved
target sign-in, exact historical decision receipts, and explicit disabled
Security role-decision refusal in each of its two ordered enabled workloads.
These do not assert commercial or real privileged-operator acceptance.

Operations adds a 1,024-server (512 per tenant) threshold workload to the full
existing synthetic incident, observation, inventory and pending local review
history. Restore service and separate authority stores, reject/quarantine
incomplete archives, enforce restricted database roles, use fresh native
HTTP sessions for all scoped actors and actual enrolled MFA when enabled.
Check exact role/tenant/product/license denials, late database audit failure
and rollback, 48 committed unavailable replies reconciled with independent
read-only receipts, stale replay refusal, 384 concurrent historical reads,
full exact threshold and audit deltas and source immutability in each of the
four modes. No remote agent, observation, command execution or live workflow.

Business Documents adds a complete independently restored encrypted archive
with 512 prior delivery notes across two tenants and four owners, preserving
existing synthetic customer/supplier entries, delivery, invoice, quotation,
assignment and payable state. The previously verified document engine remains
the declared product-owned wheel. Restore the seven service tables and
independent restricted authority; reject incomplete archives and stale
sessions. All scoped actors receive two distinctly authenticated native
sessions (enrolled MFA and consumed-factor replay denial when enabled).
The original 48 deliberate committed lost replies, exact receipt, conflict
and idempotent replay, 384 concurrent reads including genuine same-owner
session and independent-owner contention, and selective then complete
sign-out assertions remain; exact prior ciphertext, activity, unrelated
series and source unchanged. Verify denied cross-product/tenant/owner and
expired license, inactive owner, simulated totals unavailability and late
activity rollback before the measured workload. Four ordered profiles in
the bounded installed subprocess; the source workload is unchanged.

These are candidates for review of the next non-production performance point;
no score increments until exact hosted actual results and complete regressions
are reviewed. No deployed capacity, historical provenance, physical device,
human operator or real commercial/provider evidence. Report actual p50/p95/max,
RSS, checked counts, error/skip/warning and remaining gaps from the hosted gate.

An additional pure Operations delta acceptance command tests exact tenant,
prior limit and audit reconciliation including malformed/repeated/foreign
reviews and unrelated state changes. The existing fixture protocol tests gain
independent secondary-session logout coverage. Synthetic protocol assertions
are not installed-product evidence.

The actual d6ead52 Identity source workload step ran from 14:21:07 to
14:27:46 UTC (including its setup), near the single 420-second installed
capsule deadline. As with Office, require two independent installed
Identity Security profile processes, each performing both original orders,
with unchanged 420-second per-process bound and unchanged 15-minute parent
CI step. No mode dropped, no timer extended, no retry. Focused tests
verify dispatch and fail-closed timeout for Identity and unchanged dispatch
for all other products. Review both profile completion records.

### 2 January 2027 — Operations installed workload receipt authorization repair

Exact draft `ebcde12c46a58eb33ce638bc292924d1cfb24417`, Product
architecture run 53314487780, standalone (operations) job 165109583507:
the existing complete operator restore passed, but the additional installed
representative workload stopped on its first unsecured forward-mode
historical inventory receipt request (HTTP 404). The product's
`recover_inventory` lookup deliberately binds the registration audit to
the original actor even for a same-tenant peer with identical management
permissions. The fixture had incorrectly asked that peer for the owner's
receipt. Retain the production-independent API and authorization contract;
use the original actor for exact committed receipt comparison, positively
require the equal-permission observer's 404 and the foreign tenant's 403,
and retain independent observer reads of samples, review and incident
history before/after restore and after workload. Existing complete-table,
rollback, replay, performance and native session assertions stay intact.
Focused pure tests pass (14); compiled installed/PostgreSQL evidence still
requires the next exact architecture run. No readiness points awarded.
The last fully verified gate remains d6ead52 (16/16 workflows, 20/20 jobs);
the other newly added workloads are candidates until the full exact gate
and criterion review. No production actions or workflow trigger changes.


### Next complete Accounting and iMail acceptance package

Run the exact hosted installed Accounting two-profile/two-order workload and
the existing Business/Office composition with the new verified disposable
Office connection outage. See the candidate acceptance requirements in
[READINESS.md](READINESS.md#native-accounting-mixed-load-and-imail-optional-office-fault-containment--candidate).
Review C13 Accounting and C9 iMail only after the exact full gate; no point
awarded for local syntax or adapter tests. Keep all previous recovery and
provider simulations unchanged. Next, use the 224-cell register for the
remaining product-specific business, integration and role-controlled
standalone workflows; capture independently reviewed external gaps without
attempting real infrastructure, migrations or deployments.


### Exact 441175a accepted C13 evidence

16/16 workflow and 20/20 Product architecture job successes; exact installed
four-product review in [READINESS.md](READINESS.md#exact-441175a-four-installed-native-workload-reviews).
Business Documents 132→133, Identity 132→133, Security 132→133,
Operations 131→132, each C13 7→8 only. Aggregate 1869/2240, 357 still needed
to individual completion; none reaches 152 or 159. Corrected Operations
receipt ownership and both earlier Business Documents red checks verified.
Advance the complete Accounting and iMail acceptance candidate; no points
until its own exact gate and evidence review. No production actions.


### Exact ef8c410 accepted two criterion points

Exact draft ef8c4101f2b2a061d831c34a5dffa92a8a97d47d: 16/16 workflows,
20/20 architecture jobs, zero-diff hosted checkout ac4767ee71edda48c793568d4b7c40997d3a9c87.
See [exact evidence](READINESS.md#exact-ef8c410-accounting-and-imail-acceptance).
Accounting C13 7→8, 136→137; iMail C9 8→9, 136→137. Aggregate 1871/2240,
355 points still needed individually; no product meets 152 or 159.
Retain all remaining criteria including external evidence and the two
independent earlier Business Documents successes. No production actions.

### Next complete criterion acceptance: disconnected provider workflows

Integrate the explicit no-provider configurations in Billing, Mail
Operations and Hosting, including complete restricted restored local
cancel/suspend/receipt workflows and deliberate recovery with scoped
simulated composition. See [candidate acceptance](READINESS.md#explicit-disconnected-billing-mail-operations-and-hosting-core-workflows--candidate).
Require exact green hosted gate and review the three C9 cells only against
actual new evidence. Preserve the full prior tests, performance budgets,
permission and license gates, exact table/source comparisons and explicit
unavailable-provider behavior. Never award candidate points on syntax or
build only. Next choose still-actionable product-specific C8/C9 and
commercial standalone onboarding workflows from the 224-cell register.
No automatic dispatch, real payments, infrastructure or migration.
