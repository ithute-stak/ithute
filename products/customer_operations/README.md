# Customer Operations

The package owns customer applications, approval decisions, profiles, support conversations, notifications, service incidents and product context persistence. Host endpoints retain authorization, signup controls, authentication, existing ORM bindings, Billing and email adapters. Existing host service incidents remain public. PATCH now preserves profile fields omitted from a request. Explicit null still clears nullable fields.

## Independent mode

Install shared/backend and products/customer_operations/backend. Explicitly initialize a fresh PostgreSQL database using storage.initialize(engine). Initialization refuses an existing customer_operations schema. Provision Account records separately for allowed tenants. No startup migrations, host imports or changes to existing users occur.

Construct service.Customers with a session factory and trusted adapters for tenant plan eligibility, product references and staff assignments. Pass it with an Identity verifier to create_app(verify=..., service=...). Without a configured service the backend offers sessions only. The standalone Flutter app includes a company profile, application review and support ticket assignment.

The API uses /api/v1/customer_operations/tenants/{tenant_id}. All grants must match both product and tenant. Assign customer.read to members, customer.apply to applicants and billing.manage to profile editors. Reserve platform.owner for authorized platform staff. It controls ticket assignment, internal notes, context links, service incidents and application decisions. Staff need customer.read to view the ordinary member endpoints. Product reference lookups must verify the tenant, product and reference together.

Standalone applicants already have an identity. A different authorized reviewer must approve the application. Approval records one pending trial request after checking eligibility and the reviewed duration again. Plans that omit the duration use the 14-day compatibility default. No subscription or payment is dispatched. The host retains its existing trial activation workflow. Notifications are database records only in standalone mode. Standalone service incidents are scoped to the tenant and are never published automatically.

## Reviewing an application

Grant the independent reviewer both `customer.read` and `platform.owner` in the same product and tenant. Both grants must be licensed for the review, confirmation and receipt. Open **Load application**, check the applicant, plan and days, then confirm or cancel. Approval requires current terms from the plan adapter. Rejection needs a reason. The existing `PUT application/decision` API retains its permission and response contract.

If the reply is lost, use **Check recorded decision**. The GET status route does not contact the plan adapter. Another reviewer may have acted first, even with exactly the same terms. A matching request from another reviewer returns 409. Stop on inconsistent history and compare the local submission, trial and audit records using the [recovery procedure](../../docs/product-independence/ISOLATED_OPERATIONS.md#verify-a-customer-operations-decision-after-an-interrupted-reply).

Run python -m unittest discover -s products/customer_operations/backend/tests. Run scripts/regression/customer_operations.py only against a fresh loopback customer_operations_tmp database with PGPORT set. No production data is required.

## Recovering a new support-ticket assignment

Use **Check ticket** with an open, unassigned ticket number. Review its priority, revision and message count, then explicitly choose **Assign to me**. Both platform ownership and customer read access must be present and licensed. The staff adapter must approve the actor at review and commit. The new claim uses an audit identifier bound to the exact reviewed tenant, ticket, staff, priority, history revision and message count; no schema changes or legacy audit rewriting are required.

If the reply is unavailable, select **Check recorded assignment**; the signed-in operator may also enter the ticket number in a fresh session. This GET-only route verifies the same actor, tenant, current open assignment, exact unchanged review snapshot and the stored claim audit. It does not consult the staff directory or claim that current directory authority has been verified. Older random-ID claims, a reassignment, later message or changed audit history cannot return an exact claim receipt. No automatic retry is made. If no matching receipt exists, review current ticket state through the ordinary product workflow before taking any action.

The new receipt adds no ticket content to the response and does not send communications. See the [disposable restricted restore and compiled browser rehearsal](../../docs/product-independence/ISOLATED_OPERATIONS.md#verify-a-new-support-ticket-claim-after-an-unavailable-reply).

### Bounded restored independent workflow acceptance

From the repository root in an empty **disposable** PostgreSQL-capable test environment, install the relevant backend and shared security test dependencies, ensure the PostgreSQL local tools are on PATH, then run:

```sh
python -m pip install './shared/backend[security]' './products/customer_operations/backend'
python -m unittest scripts.independence.test_reviewed_business_delta scripts.independence.test_workload_archive
python -m scripts.independence.reviewed_business_restore_workload customer_operations
```

Support claims with original customer ownership, public and private messages, prior note/audit history, an exact read-only historical staff receipt, and an unchanged pending request when the synthetic staff directory is unavailable. Each of four separately provisioned runs uses two tenants × 512 synthetic records, forward and reverse order with independent local sign-in and with enrolled synthetic MFA, two concurrent writers and two receipt readers (48 exact reviewed writes and 384 timed reads per run). Compare the complete restricted-role restore and unchanged source, deliberately reject a separate incomplete audit archive and revoke runtime access to it, check application permissions, product/tenant and actor scope, licensing, replay and the simulated outage path. Report actual median/p95/max, two-second threshold, errors and 512 MiB Python process peak RSS ceiling. Do not use personal or production data, connect a provider or use a production database. This is an executable acceptance exercise, not a production migration, release artifact or operating SLA.

### Open a local support request independently

A signed-in customer with the existing `customer.read` permission and active
license can review subject, category, description and priority in the standalone
client, save the generated request reference, deliberately confirm, and recover
the exact creation receipt from the same account after an unavailable reply.
The additive `ticket-request` POST and `ticket-request/receipt` GET use the
existing tenant account transaction and scoped local store. Repeating an
identical reference and review is idempotent; changed details conflict. The
receipt is historical creation evidence, not current ticket status. Staff can
still claim, revise, resolve and add internal notes via existing routes; private
notes never enter the requester receipt. There is no external dispatch or new
startup schema. Do not substitute simulated support for actual operator
acceptance.

## Explicit native schema history (non-production rehearsal)

The opt-in native V1/V2 plan has a pinned V1 source and additive scoped
indexes, with independently constructed schema reference, transactional
history, exact replay, rollback and disposable archive revalidation. It is
not called by startup. See the [native schema migration rehearsal](../../docs/product-independence/NATIVE_SCHEMA_MIGRATION_REHEARSAL.md)
for the isolated command, evidence and future reviewed mapping requirements.

### Reviewed local support conversation

Open a support request and retain its ticket number. The original requester
or the currently assigned staff member with both customer-read and licensed
platform-owner access can load the **Support conversation** panel. Unassigned
staff, same-tenant peers and unrelated tenants cannot access this reviewed
route. Existing legacy ticket APIs and their historical contracts remain
unchanged. Public discussion excludes internal notes even for assigned staff;
the separate legacy staff note workflow is not altered.

The latest 50 public messages are shown newest first. Use **Load older support
messages** for previous pages. A changed review invalidates pagination and
requires a fresh read. An active ticket accepts a requester reply (open), an
assigned staff reply (pending customer), or an assigned staff resolution
(resolved); the original requester can reopen a resolved ticket with further
information. Closed tickets are terminal in this reviewed flow. Every action
requires nonempty message text, explicit review, and deliberate confirmation.
No email, SMS, payment, or remote provider dispatch occurs.

The additive standalone API under
`/api/v1/customer_operations/tenants/{tenant_id}/ticket-conversation`:

- GET with `number` and optional `offset` returns exact ticket scope, role,
  current status, public messages/count and next offset, permitted actions and
  a versioned review token. The token binds the current ticket and discussion
  revision; it is not a credential.
- POST with `ticket_number`, `request_id` (UUIDv4), `review_token`, one of
  `reply`, `resolve`, `reopen`, and `body` records one local message, one
  versioned audit event, and the matching ticket transition in a single
  transaction. Stale reviews and changed details for an already-recorded
  reference are rejected. Same actor/ticket/reference/action/body replay
  returns the immutable original receipt, without another write, even after a
  later valid state transition.
- GET `/receipt?number=...&request_id=...` recovers the original recorded
  action only for its currently authorised scoped actor. It never resubmits.
  A missing message is 404; missing or conflicting audit history is 409 and
  requires authorised investigation. Keep the action reference; after an
  unavailable response verify the receipt before considering a retry.
  If no exact receipt exists, reload and explicitly review the **same**
  reference and message/action; never create a replacement blindly.

No new schema, startup seed, migration, change to legacy records or new
provider is required. Use the existing product-owned tables and tenant
account serialization. The intended non-production evidence is reproducible
in a disposable PostgreSQL cluster with restricted runtime grants, synthetic
actors and no external network:

```sh
python -m unittest scripts.independence.test_ticket_conversation_identity
python -m scripts.independence.customer_conversation_restore
# After compiling the Customer Operations frontend with offline assets and
# installing Chromium dependencies in disposable CI:
python -m scripts.independence.customer_conversation_restore --browser
```

The native rehearsal covers secured and non-secured local sessions, same- and
cross-tenant/actor/product denial, licence denial, historical public discussion
paging, hidden notes, audit rollback, concurrent/replayed requests, stale
reviews, reply/resolve/reopen, lost response and read-only receipt recovery,
whole-store reconciliation, and sign-out. The compiled rehearsal requires
exact accessible review values, deliberate POST, synthetic committed 503,
read-only receipt, a fresh session and sign-out. These acceptance commands
are not deployment or production-migration instructions.

### Applicant onboarding and reviewed company profile (isolated acceptance)

An existing independent identity with licensed `customer.read` and
`customer.apply` selects **Check my application** in the product. If no
application or conflicting history exists, enter company and plan and
deliberately accept the previously reviewed Terms of Service and Acceptable
Use Policy. Review the exact normalized company and plan, then confirm.
The plan adapter is consulted only on the first submission. This creates one
local pending application and one audit event, never a trial, subscription,
email, payment, or credential. No new account signup is performed here.
Legal terms and actual operator acceptance must be verified separately; the
automated fixture's checked box is not evidence of human acceptance.

The additive `GET/POST application/request` routes are restricted to the
original applicant, product and tenant, and the POST holds the existing
tenant account lock. The exact submitted values are bound to the original
audit identity. An identical request can be replayed without another write;
changed fields or inconsistent history conflict. If a reply is unavailable,
**Check my application** makes a GET-only lookup. Only a confirmed absent
record permits an explicit same-request retry. In a fresh session the same
applicant can recover the original submission and current decision without
contacting the plan adapter. Legacy submissions show their reconciled
status but are not represented as an exact reviewed submission. An independent
licensed reviewer uses the existing review route. An approved record shows
the recorded local trial request length, not an activated trial; rejection
shows the original scoped reason. Neither route dispatches real provider actions.

A separately authorised `billing.manage` and `customer.read` holder can
select **Load company details**, edit the eight existing profile fields
(including explicit clearing of nullable fields), review **only** changed
values and the generated reference, then confirm. Existing profile IDs and
omitted fields are preserved; country cannot be cleared. The additive
`GET/POST profile/review` uses a comparison token bound to the actual
profile, actor, tenant and the legacy/reviewed audit revision. Competing
writes or a legacy change/revert invalidate the review. The write and one
versioned actor-bound audit commit together. The audit stores the request
reference and a canonical digest, not another copy of profile values.
`GET profile/review/receipt?request_id=...` is read-only, works from a fresh
session, and attests the exact unchanged **current** result for the original
actor. Any later write invalidates that receipt; never reconstruct historical
private values or blindly apply the original change again. The existing
GET/PATCH profile contract, existing audit records, and permissions are
unchanged. A confirmed missing request permits deliberate exact replay;
a conflicted receipt requires reloading the current profile.

Run the full isolated acceptance below in an empty disposable test environment
with installed product/shared dependencies, PostgreSQL local tooling, and
offline-compiled Flutter/Chromium assets. No production source, credentials,
real identities or provider is contacted:

```sh
python -m unittest scripts.independence.test_application_identity scripts.independence.test_profile_review_identity
python -m scripts.independence.customer_onboarding_restore
python -m scripts.independence.customer_onboarding_restore --browser
```

The native rehearsal covers both optional Security profiles, actual restricted
restored PostgreSQL, original source and every table reconciled, prior legacy
application/profile, incomplete audit rejection, permission/licence/product/
tenant/actor denial, provider outage, injected atomic rollback, a two-writer
submission and competing profile update, exact replay, independent stale-term
decision rejection and pending trial request. The compiled browser must review
exact visible fields, submit deliberately, recover both committed synthetic
503 replies with GET-only checks, independently approve, re-sign in as the
applicant to see the requested (not activated) trial, recover profile
reference in a fresh session, preserve omitted values and sign out.
These commands describe intended acceptance; only exact passing hosted
results can close readiness criteria.
