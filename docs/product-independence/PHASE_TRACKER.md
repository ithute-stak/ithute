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

## Verification and continuation

Run the installed shared package tests with `python -I -m unittest discover -s shared/backend/tests`. Use the disposable PostgreSQL setup in the Product architecture workflow for `python -I scripts/regression/product_login.py --security`. Check all PR jobs against the exact SHA. Record any failures before continuing Phase 70 gap remediation. The final audit must distinguish tested isolation from deployment readiness.
