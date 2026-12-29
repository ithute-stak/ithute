# Product independence on draft PR #609

Only advance on verified checks at the current head. Keep all changes on the draft branch. No deployment, production migration, live delivery or payment operations.

| Phase | Evidence | Remaining work |
| --- | --- | --- |
| 47 Authentication | 91e8f23 and 94f3232. All 16 workflows passed at 94f3232, including 20 architecture jobs, 14 product login flows and 196 audience checks per mode. | SSO uses synthetic responses. No live provider enrollment. |
| 48 Security | 1046b6d verified at 94f3232 with MFA, revocation, approvals and audit regressions. | Optional security requires provisioning. Existing native login paths keep their own policies. |
| 49 Account lifecycle | acf19e1 added product-local invitations, reset and one-use ticket redemption. The shared Flutter form now checks the product capability. All 19 local backend tests passed. A disposable SQLite check confirmed one winner for two registration attempts, audit records, and MFA after recovery. | Check this commit's CI, including both modes of product_login.py. Verify the new MFA checks, both shared Flutter flows and all product-specific adapters. Record any native UI gaps before continuing. |

## Phase 49 operator boundary

The optional module is `ithute_shared.login.lifecycle`. For a fresh isolated product database with login already configured, call `initialize(engine, product)` from this module once, construct `Lifecycle(login)`, and call its `install(app)` before starting the application. The only new HTTP route is POST `/api/v1/{product}/auth/account/redeem`. Existing deployments do not create tables or expose the route automatically.

An operator must verify the recipient and tenant before calling `invite(tenant, name)` or `recover(tenant, subject)`. Deliver the one-use secret through a verified private channel. Never include it in logs or query strings. No outbound delivery is configured. Clients submit JSON with tenant, purpose (register or recover), token and password. A 204 response requires fresh sign-in. Invitations grant no permissions. Recovery cannot enable password access for SSO-only accounts. Local recovery retains existing grants, MFA enrollment and identity links while invalidating sessions. The default lifetime is 900 seconds.

## Verification and continuation

Run the installed shared package tests with `python -I -m unittest discover -s shared/backend/tests`. Use the disposable PostgreSQL setup in the Product architecture workflow for `python -I scripts/regression/product_login.py --security`. Check all PR jobs against the exact SHA. Record any failures before proceeding to Phase 50 tenant and organisation isolation. The final audit must distinguish tested isolation from deployment readiness.
