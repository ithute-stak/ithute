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
