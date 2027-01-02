# Identity and product sessions

Identity owns the existing tenant permission matrix, local session-version checks,
central-only account policy and provider selection. The legacy API keeps the
public sign-in routes, password and JWT verification, central account mapping,
membership queries, reseller delegation, suspension checks and record storage.
Its RBAC module only re-exports the public policy. No account record is copied,
created or linked by the new standalone session endpoint.

## Authentication boundaries

- iMail continues to resolve hosted and connected mailbox sessions itself.
- Accounting continues to resolve its own member credentials and company roles.
- Office cloud requires an authenticated owner resolver supplied at composition.
  Local document editing requires no account.
- Identity, Billing, Business Documents, Customer Operations, Developer, Domains,
  Hardware, Hosting, Mail Operations, Operations and Security each bind a fixed
  product key in their own backend and Flutter entry points. These services still
  have their original business workflows in the host or other providers.

## Running a standalone session endpoint

Install the shared package with the chosen backend from the repository root.
For example, use `python -m pip install ./shared/backend ./products/identity/backend`
and `uvicorn ithute_identity:create_app --factory --host 127.0.0.1`. The Flutter
client expects the corresponding API on the same HTTPS origin or loopback.
Reverse proxy `/api/v1/identity/session` to that product's service.

Each new endpoint accepts a single Bearer header at
`GET /api/v1/<product>/session`. It returns a read-only view of the current
subject, product, tenant, exact permissions and expiry. The client discards
the input after submission. Clearing the view does not revoke a credential
at its issuer. An unconfigured service denies access.

Bind a trusted async verifier via `create_app(verify=...)`. It must verify the
credential and intended audience, check current membership and revocation,
and return an immutable `ithute_shared.ProductSession` or None. The boundary
checks the product and expiry again. A failed provider never falls through
to another provider. Do not trust client-supplied roles or product names.
Use `Depends(app.state.access.require("billing.read"))` on a Billing resource
with a tenant_id path parameter. Scope the resource query to that verified tenant.

For isolated deployments without a provider, a service may read an externally
managed session file specified by `ITHUTE_<PRODUCT>_SESSIONS_FILE`, for example
`ITHUTE_MAIL_OPERATIONS_SESSIONS_FILE`. Keep the file outside source control,
readable only by the service. It holds a JSON array with one record per
credential. The fields are product, subject, tenant, permissions (list of
exact strings), active (boolean), expires_at (Unix seconds) and token_sha256
(lowercase hex digest of the full opaque token). Tokens must start with the
product key and a dot followed by high-entropy URL-safe random material.
Never use passwords or existing host credentials in this file. Refresh the
file atomically. Deleting a row revokes access on the next request. Duplicate
matches fail closed. No shared token issuer or database is required.

## Verification

Run `python -m scripts.regression.product_sessions` from the repository root
with the shared test dependencies installed. This covers all standalone
session endpoints against all fourteen synthetic credential audiences.
Native mailbox, company and Office owner checks run in their product suites.

## Phase 47 · Local sign-in with optional Ithute Identity

Each standalone product can use its own PostgreSQL database and login directory.
There is no dependency on a running central service for local sign-in. The feature is
opt-in at composition. The existing host authentication routes, account records,
credential files and permissions remain in place. No startup provisioning runs.

### Deployment wiring

Install shared/backend and the PostgreSQL driver in the standalone application.
Use the optional shared/backend[sso] extra for federation. Build the engine from
that product's database secret, with SQL parameter logging disabled. Use a
dedicated migration role to run the following once on an empty test database
after provisioning the product tables. The login installer refuses to reuse an
existing product_login schema. Restrict the runtime role to its own database.

```python
from ithute_shared.login import initialize, ProductLogin
initialize(engine, "billing")
```

Use a separate trusted operator process for administration. No public registration,
account linking, password reset or role assignment endpoint is installed.

```python
from getpass import getpass
login = ProductLogin("billing", engine)
login.provision(tenant_id, subject_id, username, ["billing.read"], password=getpass())
```

Use the verified tenant and subject IDs of the intended product membership.
An explicit external_id can be provided on provisioning with Identity configured.
This is the stable Identity subject, never an inferred email match. Supply a password,
an external ID or both. Duplicate identifiers fail. The change method takes tenant
and subject plus optional password, permissions and active arguments. It invalidates
every outstanding login for that account, even with no other changes. Do not provision
standing step-up permissions. No existing account is enrolled automatically.

### Optional SSO

Register a distinct public client at the existing Ithute Identity provider for
each product. Use a dedicated HTTPS origin per product. Configure the exact
redirect URI `<origin>/api/v1/<product>/auth/sso/callback`. Provide the pinned
RS256 verification key from trusted configuration. Rotate it together with the
issuer. Replace the runtime construction above with

```python
from ithute_shared.login.oidc import Identity
identity = Identity(issuer, product_client_id, public_key_pem, product_origin)
login = ProductLogin(product, engine, identity=identity)
```

The browser starts at GET /api/v1/<product>/auth/sso/start?tenant=<tenant>.
The backend checks state, browser binding, PKCE, issuer, audience, token type,
expiry and nonce. A one-use secure cookie returns to /?ithute_login=<product>.
POST /api/v1/<product>/auth/sso/finish from the registered origin within 60
seconds to exchange it for a bearer token. The central email, roles and admin
flag grant no product rights. The product never persists central access or
refresh tokens. SSO sessions end at the earlier of ID-token and local expiry.
Central logout alone does not revoke an already issued local session immediately.
Use local revocation for immediate removal. Keep callback query strings out of logs.

### Composition and clients

- For the eleven ProductAccess applications pass `verify=login` alongside existing
  business adapters. Use `legacy=existing_verifier` on ProductLogin to keep an
  injected verifier. Existing product session files remain available if no legacy
  verifier is supplied. Reserve the local. token prefix for this provider.
- Accounting accepts `create_app(settings, login=login)`. Require accounting.read and
  match the subject and company UUID to the existing company directory. Database
  membership and role checks still apply. The original token path remains available.
- Office accepts `create_app(login=login, cloud=cloud, owner=owner)`. A trusted
  lookup of tenant and subject must supply the address and immutable document
  owner key. Require office.documents. Local editing is unchanged.
- For database-backed iMail, pass login_provider and delegated_mailbox to
  ithute_imail.identity.create_app. POST /api/v1/webmail/product-session with the
  bearer token. The broker must resolve a tenant UUID and mailbox UUID to a
  verified address and IMAP credential. Require imail.mailbox. Mailbox status,
  password epoch and local session validity still apply. Never accept the address
  or delegated secret from the caller. Keep native mailbox login available.
- The shared Flutter screen supports password login and web SSO. Accounting, Office
  and iMail keep their native interfaces and expose these integrations at API level.
  Custom clients must implement the callback completion described above.
- POST JSON containing tenant, username and password to /api/v1/<product>/auth/login.
  Use the returned token in Authorization Bearer, inspect /api/v1/<product>/session
  and POST /api/v1/<product>/auth/logout to revoke. Use HTTPS, bounded request sizes,
  timeouts and ingress rate limits. Budget 128 MiB per concurrent scrypt operation.
  No browser local storage or cross-product bearer reuse is required.


## Explicit local invitation and recovery

Configure a dedicated Identity login store with the shared explicit versioned
login and account lifecycle setup. If local account redemption is wanted,
compose `create_app(verify=login, lifecycle=Lifecycle(login))` using the
very same Identity verifier, after configuring its approved tenant and
security controls. Without this explicit argument the existing factory
exposes no new redemption route; a lifecycle belonging to another verifier
is rejected. The product session UI discovers the enabled capability.

`Lifecycle.invite` and `Lifecycle.recover` are trusted operator calls,
not public routes. Verify the individual and tenant using an independently
approved process before issuing a one-use code. Never log or commit codes
or passwords. In the disposable rehearsal the code is passed only to a
synthetic local browser or test client; no email or payment is sent. A new
registration has no roles. Recovery keeps existing grants, revokes the
account's active sessions, and does not revoke another tenant's sessions.
A recovered account must sign in again. Existing MFA policies continue to
apply.

Run `python -m unittest discover -s products/identity/backend/tests`
for explicit factory and lifecycle regressions. The separate disposable
PostgreSQL/compiled-browser cycle is
`python -m scripts.independence.identity_session_browser`. It first
reconciles an uncertain selective sign-out on a restored store, then checks
local invitation and recovery, cross-tenant denial, replay, session
revocation and audited account continuity. Trusted production enrollment,
a real issuer and historical consent/authority review are outside this
non-production exercise.

### Bounded local account lifecycle after a complete restore

Run `python -m scripts.independence.identity_restore_workload` in the
disposable PostgreSQL test environment with the Identity and shared security
packages installed. Four modes (Security disabled or enabled, forward or reverse)
restore 512 synthetic accounts per tenant (including 492 inactive historical
records, 12 active recovery subjects and eight active profile readers). Each
mode runs 48 actual reviewed code redemptions (24 registrations and 24 recoveries)
concurrently with 384 scoped account profile reads. A synthetic late failure
rolls back, two deliberate committed unavailable replies are resolved through
fresh local sign-in (not resubmission), all 48 replacement passwords and
intended permissions are verified, old sessions are denied and every later
replay fails without another write. Complete stored tables are reconciled and
partial ticket archives quarantined; original source stays unchanged. Reports
separate measured redemption/profile latency (not full onboarding or
authentication end-to-end latency) and Python process peak RSS. The existing
2-second sample and 512 MiB process limits apply; the actual hosted report is
required before reviewing any criterion. No raw tokens/passwords in output or
real issuer/communication, no production migration or human acceptance.

### Reviewed withdrawal of an optional Identity binding (explicit opt-in)

This is not a new account-linking or issuer administration API. An operator
can explicitly enable reviewed self-withdrawal for a selected local account
after independently reviewing account ownership and the existing local
password sign-in. Initialize the version-1 receipt store explicitly on an
authorized disposable Identity database with
`Lifecycle.initialize_reviewed_withdrawal(engine)`, then configure the
existing Identity factory with `Lifecycle(login, reviewed_withdrawals=[(tenant, subject)])`.
Do not configure this on a production database during this implementation.
The default factory and ordinary invitation/recovery configuration remain
unchanged; a missing receipt table fails closed. Only the configured account
with a current non-SSO password session, direct `identity.manage`, active
tenant (when registry configured) and matching license (when installed) may
access the route. Optional Security requires a verified current password
device. Existing trusted provision/link and issuer-event APIs are unchanged.

The standalone client checks its binding, displays an exact reviewed
count of pending and active optional sessions, and asks for deliberate
confirmation. A bounded versioned review binds the exact account, issuer,
external subject and set of affected session fingerprints, but returns
none of the latter credential-related inputs. Confirming changed state
fails closed. A matching review is committed with the existing local
unlink operation and immutable v1 receipt in one transaction; the local
session, account ID, roles, other product accounts and other tenant
bindings remain unchanged. If confirmation is unavailable, only an exact
read-only receipt check is offered before another action. Fresh local
sign-in can read the historical receipt. A subsequent trusted re-link
is not authorized by this receipt and requires separate operator handling.

Rehearse with `python -m scripts.independence.identity_withdrawal` using
the Identity package, shared `[security,test,sso]` extras and PostgreSQL
tools; after the standalone web build, run the same module with
`--browser` with Playwright Chromium. Tests run against freshly created
synthetic stores and restricted restore roles only, not an existing server.
An actual issuer exchange, real identity/consent mapping, operator and
physical accessibility acceptance remain external.
