# Product independence on draft PR #609

Only advance on verified checks at the current head. Keep all changes on the draft branch. No deployment, production migration, live delivery or payment operations.

| Phase | Evidence | Remaining work |
| --- | --- | --- |
| 47 Authentication | 91e8f23 and 94f3232. All 16 workflows passed at 94f3232, including 20 architecture jobs, 14 product login flows and 196 audience checks per mode. | SSO uses synthetic responses. No live provider enrollment. |
| 48 Security | 1046b6d verified at 94f3232 with MFA, revocation, approvals and audit regressions. | Optional security requires provisioning. Existing native login paths keep their own policies. |
| 49 Account lifecycle | acf19e1 added product-local invitations, reset and one-use ticket redemption. The shared Flutter form now checks the product capability. At 3675a3f, the 14-product PostgreSQL checks passed in both modes, including registration, reset, replay, revocation, authentication and 196 audience checks. All 16 workflows and 20 architecture jobs passed, including 1,168 host tests, 18 native, 117 Chrome and 10 shared Flutter tests. All 19 local backend tests passed. A disposable SQLite check confirmed one winner for two registration attempts, audit records, and MFA after recovery. | Shared Flutter supports 11 interfaces. iMail, Accounting and Office retain native UIs, with account redemption via the opt-in API. Operators still verify recipients and deliver codes privately. |
| 50 Organisations | Optional product-local registry. The direct ProductAccess path missed the organisation endpoint in f0364a5. A new test reproduced the 404 and passed after moving registration to the common installer. The 24 shared backend tests pass locally, including two tenants with the same subject and username. A separate PostgreSQL 16 test exercised the shared login registry in 14 isolated product databases. One concurrent reset succeeded out of two attempts. | At ab79372 all 20 architecture jobs passed. The PostgreSQL suite passed the 14 registry checks in each mode. |
| 51 Database ownership | Additive upgrade planning for account tickets and organisations. Synthetic account and audit rows were unchanged across rollback, apply and retry in 14 disposable PostgreSQL databases. | The separate business-store test passed across 62 tables in ten PostgreSQL databases, plus three local ownership tests. At ab79372 schema rollback and retry passed for all products with and without security. No production schema was changed. |
| 52 Independent APIs | All 28 local shared tests passed. The account endpoint was verified with synthetic accounts in 14 PostgreSQL databases. Ten scoped business API tests passed. | Confirm account responses for all native adapters and SSO on CI. No live providers tested. |
| 53 Standalone clients | All 14 product entry points inspected. Eleven shared clients have an on-demand read-only overview. Native Accounting, iMail and Office retain their own interfaces. | Confirm Flutter tests and standalone builds before Phase 54. No claim of full host feature parity or live provider readiness. |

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

## Verification and continuation

Run the installed shared package tests with `python -I -m unittest discover -s shared/backend/tests`. Use the disposable PostgreSQL setup in the Product architecture workflow for `python -I scripts/regression/product_login.py --security`. Check all PR jobs against the exact SHA. Record any failures before proceeding to Phase 54 independent configuration checks. The final audit must distinguish tested isolation from deployment readiness.
