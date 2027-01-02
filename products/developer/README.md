# Developer Platform

The host composes the product through developer_product. The Developer package owns API key lifecycle rules, registry workflows, secret reference persistence and the access request gateway. Existing Identity accounts, OAuth clients, provider credentials, host records and integrations stay in place. The host still enforces tenant membership, Billing, session revocation, same-origin checks, platform ownership and elevated review. Central Auth retains its access request records and decisions.

## Standalone service

Install shared/backend and products/developer/backend. Initialize a fresh PostgreSQL database explicitly with storage.initialize(engine). That operation rejects an existing developer schema. Provision an Account row for each authorized tenant. No automatic schema creation, identity duplication or key import occurs.

Pass service.Developer with a session factory, a live policy adapter and a secret reference lookup to create_app(verify=..., service=...). The verifier must check revocation and supply current product-specific grants. Only assert developer.step_up after verifying fresh elevation for that session. The policy adapter must derive the verified identity, active membership, service eligibility, allowed product scopes and tenant-wide key limit from trusted sources. An unknown user or product must return no entitlement. The reference adapter must match tenant, subject, product and opaque ID. Never pass raw signing secrets.

Under /api/v1/developer/tenants/{tenant_id} the standalone API uses these grants.

- developer.read lists the current subject's requests, key metadata, clients and webhook registrations.
- developer.request requires verified email and allows up to five submissions per tenant identity per rolling day. A different reviewer with developer.review, platform.owner and developer.step_up may decide a pending request. Approval alone provisions nothing.
- developer.keys permits separately issuing and revoking owned keys. Issuance requires approval and permitted scopes. Only the creation response contains the raw key. Store it securely on receipt. Developer.authenticate checks expiration, revocation, tenant, product, required scope and current eligibility on every call.
- developer.clients and developer.webhooks also require elevated platform ownership. Client registration targets an approved subject. Webhooks require an authorized event scope and a matching signing reference. They remain disabled and there is no dispatcher. Standalone client records do not issue central OAuth tokens.

The standalone Flutter screen includes independent access review and client registration. The default backend requires injected verification and service adapters to enable these tasks. The existing web developer portal remains in the host. No automatic production cutover is included.

Run python -m unittest discover -s products/developer/backend/tests and use scripts/regression/developer.py only against a fresh loopback developer_tmp database with PGPORT set. Tests use synthetic credentials only.

## Register from an approved request

Copy the request ID after approval. Check the approval in the registration panel, confirm the organisation, applicant and product, and select only the required scopes. Use a stable local client ID. Review the name and permissions before confirming. Elevated owner access and developer.clients are required, and the applicant cannot register their own client through this flow.

Under the tenant prefix, GET /clients/approval?request_id=UUID checks the request and decision audit pair and returns the current policy scopes. POST /clients/registration checks the same evidence and the explicit tenant, owner, requested product and selected scopes again under the tenant lock. It creates a local active client record with a request-bound audit, without creating a key, OAuth token or webhook. The existing POST /clients route is unchanged.

If the response is lost, verify the client record. The same operator can repeat the exact approved submission to recover the receipt. A changed request, different operator, changed client fields, disabled client or inconsistent history cannot reuse that ID. Resolve conflicts before creating another client. Do not paste credentials into client fields.

## Stage a disabled client and recover its receipt

Use **Stage a disabled developer client** when the local registration must
remain inactive. This is separate from the legacy active-registration workflow.
The operator requires the elevated owner session, `developer.clients`,
`developer.read`, and current product entitlement/feature access for staging.
The persisted approval must identify another applicant and a separate reviewer.

1. Enter the original approved request ID and intended client ID. Check the
   approval, choose a name and only the granted product scopes.
2. Review the exact applicant, organisation, product, client ID, name and
   scopes. Edit before confirmation if needed. Confirm the disabled staging
   once. Keep the original request and client IDs.
3. If the response is unavailable, use **Check staged client receipt**; it
   performs a read-only lookup, not another submission. On a later sign-in,
   enter the original two IDs and choose **Find staged client receipt**.
   A different operator, conflicting state or unknown record must be
   reconciled rather than treated as a confirmed stage.

Under the tenant prefix, `POST /clients/staged-registrations` accepts the same
reviewed registration fields as the existing active-registration route, but
adds a disabled client and one audit binding the exact reviewed content.
`GET /clients/staged-registrations/receipt?request_id=UUID&client_id=ID` resolves
only the original actor's matching history and current product access. It
does not require the entitlement adapter to be available and never changes
the staged record. Historical active or disabled legacy clients are not
staging receipts. No credentials, webhook subscriptions, activation or provider
calls are performed. Do not use this workflow as proof of externally approved
integration or historical ownership.

For isolated regression and restore checks, use the
[disabled staging rehearsal](../../docs/product-independence/ISOLATED_OPERATIONS.md#disabled-developer-client-staging-and-exact-receipt).
No production record, provider or real credential is required.

## Review and disable a local client

Use the Developer client status panel with an elevated, independent platform owner who has `developer.clients` and `developer.step_up`. Enter the public client ID to check registration after a lost reply. Keep keys, tokens and webhook addresses out of the entry field. The review shows the organisation, owner, product, permissions and number of active webhooks.

Under the tenant prefix, `GET /clients/status?client_id=ID` returns an operator-specific review. To disable the registration, review its impact and confirm once. The panel sends `POST /clients/disable` with the six reviewed fields `tenant_id`, `owner_user_id`, `requested_product`, `id`, `client_id` and `review`. The review detects changes in the client or webhook set. The server checks current elevated access and rejects self-review independently.

The transaction deactivates the client and each active local webhook and records an audit entry for each change. Separate API keys, product approval, external integrations and provider state remain unchanged. The operation can restrict local access while the client entitlement provider is offline. It never calls a webhook. The existing DELETE route remains compatible.

On a conflict or missing receipt, check the client again before taking any further action. A disabled registration should show zero active hooks. If the UI cannot verify that state, reconcile the application audit with the administrator. Do not recreate the client or infer that a separately issued key was revoked.

## Rehearse recovery of disabled client registrations

Use a disposable Linux test environment with Python 3.12, both backend packages and local PostgreSQL tools. Run as an unprivileged user from the repository root. The rehearsal starts its own loopback database cluster and accepts no source connection arguments.

```sh
export PATH="$(pg_config --bindir):$PATH"
python -m unittest discover -s products/developer/backend/tests
python -m scripts.independence.test_developer_client_seed
```

The [version 2 rehearsal](../../docs/product-independence/PHASE_71_SEEDS.md#developer-inventory-across-owners-v2) reconstructs three disabled registrations for two inactive owners. Check the following results before treating a restored test candidate as consistent.

| Check | Expected outcome |
| --- | --- |
| Source and memberships | Every supplied client is present once. Each owner has the original tenant, role and timestamps. |
| Concurrent apply | One transaction inserts three registrations. The second inserts zero. |
| Final receipt fails | The whole batch rolls back, including the first owner's changes. |
| Restored preview and retry | Three matches with the original client UUIDs and operator, zero inserts and no active clients. |
| Additional owner, altered audit or permission drift | Stop. Do not use the single-client importer to repair a partial restore. |

Keep the candidate offline on any mismatch. Compare the independently reviewed capture with the source, then check inactive accounts and the restored audit receipts. Repeat with a fresh disposable candidate. The procedure never imports key material or issues a permission. It cannot establish that external integrations were disabled, that the original capture included all records, or that the historical operator was authorized.

### Bounded restored independent workflow acceptance

From the repository root in an empty **disposable** PostgreSQL-capable test environment, install the relevant backend and shared security test dependencies, ensure the PostgreSQL local tools are on PATH, then run:

```sh
python -m pip install './shared/backend[security]' './products/developer/backend'
python -m unittest scripts.independence.test_reviewed_business_delta scripts.independence.test_workload_archive
python -m scripts.independence.reviewed_business_restore_workload developer
```

Disabled registration against distinct approved local owner/product pairs, independent original requests and reviewer decisions, historical staged receipts, and an unchanged uncreated client when the synthetic entitlement adapter is unavailable. No client activation, key issuance, webhook or delivery. Each of four separately provisioned runs uses two tenants × 512 synthetic records, forward and reverse order with independent local sign-in and with enrolled synthetic MFA, two concurrent writers and two receipt readers (48 exact reviewed writes and 384 timed reads per run). Compare the complete restricted-role restore and unchanged source, deliberately reject a separate incomplete audit archive and revoke runtime access to it, check application permissions, product/tenant and actor scope, licensing, replay and the simulated outage path. Report actual median/p95/max, two-second threshold, errors and 512 MiB Python process peak RSS ceiling. Do not use personal or production data, connect a provider or use a production database. This is an executable acceptance exercise, not a production migration, release artifact or operating SLA.

### Applicant-side reviewed local access request (v1)

Use the standalone Developer login, select the intended licensed tenant and
open **Request developer access**. A requester with both local read and
request permissions enters the product identifier and justification, reviews
the exact values and saves only after explicit confirmation. Keep the displayed
UUIDv4 reference. If the reply becomes unavailable, check the original
reference; the historical receipt is read-only and records pending status at
creation, not the current decision. Only an exact missing receipt permits the
unchanged in-memory submission to be retried. A conflicting receipt or history
requires reconciliation, not a new submission. Sign in again to recover an
already saved receipt with its reference. Existing independent approval,
registration and revocation are separate; the request does not issue a key,
activate a client or register a webhook.

See [isolated acceptance](../../docs/product-independence/ISOLATED_OPERATIONS.md#developer-applicant-request-receipt-rehearsal).

## Explicit native schema history (non-production rehearsal)

The opt-in native V1/V2 plan has a pinned V1 source and additive scoped
indexes, with independently constructed schema reference, transactional
history, exact replay, rollback and disposable archive revalidation. It is
not called by startup. See the [native schema migration rehearsal](../../docs/product-independence/NATIVE_SCHEMA_MIGRATION_REHEARSAL.md)
for the isolated command, evidence and future reviewed mapping requirements.

## Review disabled webhook metadata and recover the exact receipt

This standalone operator workflow adds **disabled** local webhook metadata
only. Use an elevated owner session with both `developer.webhooks` and
`developer.read` and current product feature access. An independent,
approved active client owner must have the specific event permission.

1. In **Stage a disabled webhook**, enter the active local client record
   UUID, not its public name. Check authorized webhook events; select the
   intended event and enter an exact canonical HTTPS endpoint with an
   explicit path and without a username, password, query or fragment.
2. Supply only an opaque signing reference UUID resolved by the existing
   trusted metadata adapter. Never paste a signing secret, credential or
   access token. Review the exact organisation, owner, client, product,
   event, endpoint, reference and generated UUIDv4 review reference.
3. Confirm once. Keep the review reference. If the result becomes unavailable
   choose **Check stored webhook receipt**, which does not submit again.
   After a fresh sign-in use **Find stored webhook receipt** and the original
   reference. A missing or inconsistent receipt is unresolved; reconcile before
   taking another write action.

The selected client product is returned as `requested_product`, distinct
from the standalone response issuer. No shared product discriminator or
existing API contract is changed. The additive tenant-scoped endpoints are `GET /webhooks/review-client?client_id=UUID`,
`POST /webhooks/staged-registrations`, and
`GET /webhooks/staged-registrations/receipt?request_id=UUID`. The first write
checks the independent approval and its exact decision audit pair, current
owner grant, event and opaque signing-reference binding and atomically inserts one disabled row plus one exact-content audit
under the existing tenant lock. Identical replay by the original operator
returns the stored receipt; different content, actor, natural key, legacy
registration or inconsistent audit cannot adopt or overwrite the row. The
read-only receipt relies on local history, not a new provider check. It is not
evidence of delivery, current grant, endpoint ownership or live key availability.
Existing APIs, client deactivation, active integrations and permission model
remain unchanged. No dispatcher is introduced.

For acceptance in a disposable Linux runner, install the product and shared
test/security dependencies, put PostgreSQL tools on PATH, and run:

```sh
python -m unittest discover -s products/developer/backend/tests
python -m unittest scripts.independence.test_developer_webhook_contract
python -m scripts.independence.developer_webhook_restore
# After native/Chrome Flutter tests and a release web build with local fonts:
python -m scripts.independence.developer_webhook_restore --browser
```

The rehearsal uses independent locally authenticated actors with and without
optional Security, a simulated policy and opaque reference adapter, an
insert-only restored runtime, a separate incomplete audit restore, conflicts,
concurrent exact replay, rollback on an audit constraint and a deliberately
unavailable reply after exactly one committed save. The actual compiled
browser must review each exact accessible value, submit the exact metadata
and recover the same receipt after sign-out. The source and all unrelated
tables must remain unchanged. It never sends a webhook or generates credentials.
Hosted PostgreSQL and compiled-browser results are required before assessing
readiness; these commands do not constitute operator, provider or live acceptance.

The unpublished Developer wheel-only operator capsule also runs the full
non-browser disabled webhook fixture in both optional Security profiles.
It seals this fixture from the exact revision, independently restores its
disposable database and uses only the installed Developer and declared
shared authority packages over numeric loopback HTTP. The existing
applicant and client-stage capsule workflows and runtime-only probe remain
mandatory. No other product copies this fixture. This is additional
offline installation acceptance, not external operator or provider proof.
