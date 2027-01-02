# Security

The backend owns the security policies used by the Ithute API. It runs without
importing the host, its ORM, its settings or another product. Install it from
the repository root with `python -m pip install ./shared/backend ./products/security/backend`.
Run `uvicorn ithute_security:create_app --factory --host 127.0.0.1` and use
[product-scoped sessions](../identity/README.md). The Flutter entry point
`SecurityApp` verifies the session. Existing operational screens stay in
the host.

## Responsibilities

- **Permissions** defines delegated reseller limits, commercial restrictions
  and finance role requirements. Identity continues to own tenant roles and
  session checks. The host looks up the current membership, account status,
  delegation and subscription before enforcing the policy.
- **Approvals** constructs requests, validates decisions and checks consumption
  against the exact operation, target, expiry and required payload fields.
  The requester cannot approve their own request. The host enforces owner
  access and locks each existing approval row before changing it. Consumption
  is flushed inside the caller's transaction. If the protected operation rolls
  back, the approval remains available. Never commit consumption separately.
- **Audit** owns redacted mailbox event fields and version-one ledger encoding.
  The application supplies the signing function and serializes inserts. Keys
  stay with the application. Older events are read in place.
- **Monitoring** classifies audit actions, verifies ordered audit windows and
  summarises recent events. The host adapter keeps the existing global owner
  report, event resolution and audit history. The compatibility module
  `app.services.security_policy` is restricted to named re-exports.

## Standalone monitoring

Pass `monitor=` to `ithute_security.create_app` to enable
`GET /api/v1/security/tenants/{tenant_id}/summary`. Without a provider this
route is absent. Require the Security audience, the matching tenant and the
explicit `security.read` permission. The synchronous provider receives the
verified tenant and UTC window start. It returns an `ithute_security.overview.Snapshot`
with the tenant, verified audit health and tenant-labelled signals.
Reject mismatched tenants instead of filtering a combined feed. The response
contains aggregate counts and posture only. Do not treat a partial tenant
slice of an application-wide signature chain as a complete ledger.

The standalone service does not import existing records or grant write access
to operational databases. No production migration, automatic role assignment,
new signing key or background task is required.

## Independent controls for each product

These controls apply to the Phase 47 ProductLogin integration in all 14 products.
The previous host accounts, native sign-in methods, direct grants, approvals and
audit trails continue to use their original stores. Existing history is neither
copied nor combined. This feature does not retrofit MFA onto unrelated host or
native credential routes. Inventory those routes before enforcing a deployment-wide policy.

### Composition

Install shared/backend[security] with the product and PostgreSQL driver. Include
the sso extra when using Identity. Use the product's own restricted database
engine. The login schema must already have been explicitly initialized.
For a disposable test deployment, stop old workers and run
`ithute_shared.security.initialize(engine, product)` once as the schema owner.
It adds separate tables and refuses a repeated installation. No automatic
migration runs. Start every worker against the same role catalog and secret
provider. A new ProductLogin instance refuses to omit configured controls.

```python
from ithute_shared.login import ProductLogin
from ithute_shared.security import ProductSecurity

security = ProductSecurity(
    "hardware", engine, roles={"observer": ["hardware.read"]},
    secret=read_factor_seed, oversight_tenants=[tenant_id],
)
login = ProductLogin("hardware", engine, security=security)
app = create_app(verify=login, service=hardware)
```

For native products, inject login through their Phase 47 composition hooks.
Only the trusted operator may call security.enroll(tenant, subject, reference).
Verify ownership first and bind a distinct authenticator seed in the product
vault. The callback takes tenant, subject and the opaque reference and returns
a Base32 seed. Never use the seed as the reference. Enrolment invalidates prior
product sessions and pending role requests. A second enrolment fails. Plan
operator-assisted vault recovery separately. Keep clocks synchronized.

Enrolled accounts require a current six-digit authenticator code on local login
(JSON code field) or SSO completion (X-Product-OTP header). The latter returns
401 with mfa_required when challenged. Redact this header at ingress. Codes
are single-use across workers. Five wrong codes trigger a five-minute hold.
Legacy ProductAccess tokens cannot substitute for MFA after enrolment.
The shared Flutter sign-in screen handles both challenges.

### Local administration

Under /api/v1/{product}/tenants/{tenant_id}/security, all endpoints require
a current product-issued bearer token. GET sessions and DELETE sessions/{id}
operate on the current subject only. The device family is a client-reported
hint. Revocation removes the server session. Sessions issued before setup
remain valid until expiry or revocation but have no device history.

Assign the following direct permissions through trusted administration.
All three require an MFA-verified session. Product roles cannot grant them.

- guard.audit allows GET audit (100 newest records, optional before cursor)
  and GET roles.
- guard.request allows POST requests with subject and role. The empty role
  removes the managed assignment. One managed role supplements direct grants.
- guard.review allows GET requests and POST requests/{id}/decision with
  a boolean approve field. The requester, reviewer and target must be distinct.

Requests expire after 15 minutes. Approval requires unchanged role contents
and assignment version. Changes revoke the target's sessions. Direct grants
are preserved. Catalog drift disables an affected managed grant until reconciled.
The append-only event trigger blocks update, delete and truncate. Separate the
schema owner from runtime roles. Grant only INSERT and SELECT on security_events
and sequence usage. Protect backups independently against database-owner changes.
Events include local account changes, known account failures, lockouts, successful
sign-ins, role decisions and revocations. The failed count excludes unknown users.

### Rehearse a change to an existing role

Use disposable stores and synthetic accounts. For the Security app, use a
requester with `guard.request`, a different reviewer with `guard.review`, a
target and a tenant auditor with `guard.audit`. Keep the requester and reviewer
distinct from the target. Use MFA for administrative sessions. Give a second
tenant the same target subject to expose any confusion between the two accounts.

1. In the first tenant open **Request a role change**, enter the target subject
   and choose **Check assignment**. Confirm the displayed tenant, requester,
   current role and each proposed permission before **Submit for review**.
   After a lost response, use **Check my pending request** in the same
   signed-in session. This checks only your matching submission and never
   submits another request. **Dismiss check** clears the local comparison
   without cancelling anything. If the check is unavailable or cannot confirm
   a match, have the independent reviewer check **Review role requests** and
   the auditor check **Audit history** before any retry. A requester alone
   cannot see the reviewer queue. See the [pending check procedure](../../docs/product-independence/ISOLATED_OPERATIONS.md#check-a-pending-role-proposal).
2. For a withdrawal choose **Remove assigned role**. The reviewer checks the
   account, requester, expiry and permission list before **Approve** and
   **Confirm approval**. Verify a fresh session retains the direct grants and
   loses the managed permissions. The old target session must fail. The
   account in the second tenant must retain its original session and grants.
3. Record the reviewed event boundaries and complete role definitions for
   each revision separately. If you change the meaning of an existing role,
   do not infer approval of the replacement from the old name. In the
   disposable exercise withdraw the old assignment first, then run the
   request and independent decision again under the new definition.
4. Run `python -m scripts.independence.test_role_recovery --catalog` from the
   repository root with all product adapters installed. Follow the
   [multi-period verification procedure](../../docs/product-independence/ISOLATED_OPERATIONS.md#verify-roles-across-policy-changes)
   before interpreting any match. The exercise checks local history only.
   It cannot authorize import of host bindings.

| Observation | Safe next check |
| --- | --- |
| The preview reports a conflict | Check the pending queue and audit with separately authorized accounts. Reopen the assignment only after resolving the conflict. |
| A decision expires or its role changes | Discard the stale form. Require a fresh review with current permissions and a new independent decision. |
| A restored copy still grants the old role | Isolate the copy. Preserve the source and decision records. Repeat from a clean disposable restore. |
| The event history or reviewer roster is incomplete | Stop the comparison. Obtain independently reviewed history. Do not recreate decisions or remove the event guard. |

### Optional central oversight

No central service is required. Both ends must explicitly allow the tenant and
product. Bind a trusted read-only report provider at Security composition using
`create_app(verify=verify, oversight={(tenant_id, "hardware"): report})`.
The provider receives a tenant ID and returns the product's security.summary
result. Across deployments use an authenticated transport with a bounded timeout.
Keep product database credentials in the product. No push worker runs.

GET /api/v1/security/tenants/{tenant_id}/oversight/{product} requires a
Security session with security.oversight. Only the binding, timestamp, 24-hour
failed, blocked and revocation counts and pending review count are returned.
Reports older than five minutes, unexpected fields and mismatched scopes fail
closed. Central access cannot change roles or read device or account details.

### Review an uncertain role decision without repeating it

In the standalone product, review the exact requester, account, role, permissions and request ID. Deliberately confirm approval or rejection. If the result is uncertain, choose **Check stored decision receipt** instead of repeating the decision. You may also look up the ID after signing in again as the original independent MFA-verified reviewer. The receipt is private historical evidence, not a statement of the current assignment. Missing, unfinished, contradictory or differently reviewed requests do not return a receipt. The feature does not contact a provider or create a new grant. See the [disposable acceptance recipe](../../docs/product-independence/ISOLATED_OPERATIONS.md#security-historical-decision-receipt-after-an-unavailable-reply).

### Bounded restored local role decisions and exact historical receipts

Run `python -m scripts.independence.security_restore_workload` in the
disposable PostgreSQL test environment with the Security and shared security
packages installed. In forward and reverse order, two distinct tenants each
carry 512 synthetic requests (488 historical rejections, 24 actual reviewed
local proposals). Two independent reviewers decide 48 requests per mode
(12 grants, 12 withdrawals, 24 rejections), in parallel with 384 exact
historical receipt reads by the corresponding enrolled reviewers. Each measured
write includes its read-only receipt; two committed unavailable replies are
checked without resubmitting. The suite proves exact product-local role and
session transitions, independent maker/reviewer, scoped denials, old-session
invalidation, fresh permissions, rollback of a late audit error, incomplete
audit archive rejection, replay and complete table reconciliation. The separate
Security-disabled control can sign in but role-review routes remain unavailable;
we do not pretend that an unsecured role-decision workload ran. Predeclared
limits are 2 seconds per measured write/read sample and 512 MiB peak Python
process RSS, not production/container capacity. Synthetic historical receipts
do not establish independently approved historical source mappings or real
operator acceptance. No live target or provider action.
