# Product independence on draft PR #609

Only advance on verified checks at the current head. Keep all changes on the draft branch. No deployment, production migration, live delivery or payment operations.

| Phase | Evidence | Remaining work |
| --- | --- | --- |
| 47 Authentication | 91e8f23 and 94f3232. All 16 workflows passed at 94f3232, including 20 architecture jobs, 14 product login flows and 196 audience checks per mode. | SSO uses synthetic responses. No live provider enrollment. |
| 48 Security | 1046b6d verified at 94f3232 with MFA, revocation, approvals and audit regressions. | Optional security requires provisioning. Existing native login paths keep their own policies. |
| 49 Account lifecycle | acf19e1 added product-local invitations, reset and one-use ticket redemption. The shared Flutter form now checks the product capability. At 3675a3f, the 14-product PostgreSQL checks passed in both modes, including registration, reset, replay, revocation, authentication and 196 audience checks. All 16 workflows and 20 architecture jobs passed, including 1,168 host tests, 18 native, 117 Chrome and 10 shared Flutter tests. All 19 local backend tests passed. A disposable SQLite check confirmed one winner for two registration attempts, audit records, and MFA after recovery. | Shared Flutter supports 11 interfaces. iMail, Accounting and Office retain native UIs, with account redemption via the opt-in API. Operators still verify recipients and deliver codes privately. |
| 50 Organisations | Optional product-local registry. The 23 shared backend tests pass locally, including two tenants with the same subject and username. A separate PostgreSQL 16 test exercised the shared login registry in 14 isolated product databases. One concurrent reset succeeded out of two attempts. | Check the new all-product PostgreSQL regressions and complete workflow set on this head. |
| 51 Database ownership | Additive upgrade planning for account tickets and organisations. Synthetic account and audit rows were unchanged across rollback, apply and retry in 14 disposable PostgreSQL databases. | Validate the GitHub regressions, then review the business data stores separately. No production schema was changed. |

## Phase 51 database controls

The operator-only `ithute_shared.login.upgrades.plan` inspects a single product login connection. Pass the expected product and an explicit subset of `("account_tickets", "organisations")`. The matching `apply` function requires PostgreSQL, takes a transaction lock on the local deployment record, and creates missing requested tables in the caller's transaction. A different owner, an incomplete login baseline or mismatched extension columns, primary key or ticket uniqueness blocks the operation. Neither function runs at startup. Existing tables are never dropped, rewritten or adopted from another product.

Rehearse against an isolated copy with synthetic accounts. Check the planned additions, run the upgrade inside a transaction, roll back and compare the plan and data. Repeat with commit, then verify a second run proposes no changes. To roll back after commit, restore the compatible application build while keeping the additional tables and registrations. Do not disable tenant checks on a running system. If data restoration is necessary, validate a backup in a separate database and reconcile intervening writes before any authorised switchover.

Business-store review remains separate. Accounting owns its checksummed SQL revisions, iMail its migration chain, Office its version store. Billing, Business Documents, Customer Operations, Developer, Domains, Hardware, Hosting, Mail Operations and Operations have individual schema initialisers. Initialisation alone is not an upgrade strategy. Check the storage contracts for Identity and Security separately and keep each product's login and security records local.

## Phase 50 tenant isolation

The organisation directory is optional and local to one product database. In an isolated setup call `ithute_shared.login.organisations.initialize(engine, product)` once after login provisioning. Construct `directory = Organisations(engine, product)` and use the trusted `directory.create(tenant, display_name)` API for each authorised tenant before passing `organisations=directory` to ProductLogin. Configure every worker consistently. Existing account rows continue to define membership. There is no cross-product tenant lookup.

An authenticated member can GET `/api/v1/{product}/tenants/{tenant_id}/organisation` only for the exact tenant in the session. Unknown or paused organisations are denied. Operator-only `directory.set_active(tenant, False)` invalidates product login sessions and unredeemed account tickets for that tenant. Resuming the tenant does not restore those credentials. Existing SSO grants at an upstream provider, delegated native cookies, independent native access and previously issued external credentials remain governed by their respective issuers. This registry does not replace native role, mailbox or company checks.

## Phase 49 operator boundary

The optional module is `ithute_shared.login.lifecycle`. For a fresh isolated product database with login already configured, call `initialize(engine, product)` from this module once, construct `Lifecycle(login)`, and call its `install(app)` before starting the application. The only new HTTP route is POST `/api/v1/{product}/auth/account/redeem`. Existing deployments do not create tables or expose the route automatically.

An operator must verify the recipient and tenant before calling `invite(tenant, name)` or `recover(tenant, subject)`. Deliver the one-use secret through a verified private channel. Never include it in logs or query strings. No outbound delivery is configured. Clients submit JSON with tenant, purpose (register or recover), token and password. A 204 response requires fresh sign-in. Invitations grant no permissions. Recovery cannot enable password access for SSO-only accounts. Local recovery retains existing grants, MFA enrollment and identity links while invalidating sessions. The default lifetime is 900 seconds.

## Verification and continuation

Run the installed shared package tests with `python -I -m unittest discover -s shared/backend/tests`. Use the disposable PostgreSQL setup in the Product architecture workflow for `python -I scripts/regression/product_login.py --security`. Check all PR jobs against the exact SHA. Record any failures before proceeding to Phase 51 database ownership, migration and rollback checks. The final audit must distinguish tested isolation from deployment readiness.
