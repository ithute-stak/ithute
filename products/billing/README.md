# Billing and subscriptions

The Python package owns plan defaults and selection, subscriptions, grace periods,
usage snapshots, entitlement checks, overage pricing, invoices and verified
payment events. Amounts use integer minor units. Commercial invoices are
separate from mailbox business documents and Accounting ledger entries.

## Running independently

Follow the [product setup](../README.md) with the key `billing`. Running
`ithute_billing:create_app` without adapters exposes the session endpoint only.
The Flutter `BillingApp` verifies the product session. Existing management
screens, checkout, provider verification and commercial approvals stay in the host.

For an isolated installation, supply a dedicated database on PostgreSQL with
its own role. The URL must specify a host and database. Provision the empty
database once with `ithute_billing.database.initialize(connect(url))`, importing
both functions from that module. It creates a new `billing` schema in one
transaction and fails if it already exists. No server startup creates tables,
seeds plans, copies data or contacts a payment provider.

Compose `create_app(verify=verify, sessions=sessions(url), meter=meter)` with
the product token verifier, the session factory from `ithute_billing.database`
and a callable returning `ithute_billing.usage.Usage` for the supplied tenant UUID.
A token needs the Billing audience, matching tenant and `billing.read`.
Under `/api/v1/billing/tenants/{tenant_id}`, GET supports `summary`,
`entitlements/{resource}`, `invoices` and `payments`. History is limited
to the most recent 100 rows per tenant. Payment responses exclude payloads.

## Save a plan for internal review

A manager with both `billing.read` and `billing.manage` can review and replace the organisation's draft in the standalone app. This choice never activates a subscription, changes catalog terms or creates charges. The meter must be available for new choices. Withdrawal and review of a prior choice still work during an outage.

The feature is off by default. In a disposable standalone database only, provision the optional table once using `ithute_billing.plan_drafts.provision(engine)` after the original schema has been initialized. Set `plan_drafts=True` in the factory above to enable GET and POST at `plan-draft` under the tenant prefix. If the save or withdrawal response is lost, use **Check last decision** in the same session. GET `plan-draft/status` reads only the signed-in manager’s most recent decision when it is still the latest tenant revision. A missing or conflicting record requires a fresh review. An unavailable meter does not block this check. Never copy the receipt or review value into logs. Follow the [operator checks](../../docs/product-independence/ISOLATED_OPERATIONS.md#review-a-billing-plan-draft) for grants, revision handling and recovery. Run `python -m scripts.independence.test_plan_draft` with the shared security dependencies and local PostgreSQL tools.

## Integration boundary

Trusted application code constructs `Billing(usage)` from
`ithute_billing.service` with a callback taking a session and tenant UUID
and returning usage metrics. Use a fresh session per operation. Authorize
writes before calling the service. Only pass payment events from a trusted
verifier using the original body and the payload decoded from that body.
The service records events and does not initiate transfers.

The compatibility adapter in `apps/backend/app/services/billing.py` injects
the existing model mappings and tenant meters. It keeps the existing database
as the sole source for the host. There is no dual write or production cutover.

## Regression checks

Run the package tests using the product setup. For the PostgreSQL regression,
install the shared test extra and Billing, then use an empty disposable local
database named `billing_tmp`. Set `PGPORT` and `PGUSER` (regression or postgres)
and run `python -I scripts/regression/billing.py` from the repository root.
The script uses loopback, creates a new schema, exercises competing requests
and checks tenant access with synthetic data. Use a fresh database per run.

## Trial eligibility

Billing checks the stored subscription period before allowing any new resource for a trial, including a metered overage. The start instant is included and the end instant is excluded. Missing or reversed bounds deny eligibility. PostgreSQL provides timezone-aware timestamps. The SQLite fixture reads the UTC values written by Billing without timezone metadata. A payment grace period applies only to past-due subscriptions. Expiry checks do not change subscription status, remove existing resources, generate invoices or start a renewal.

Use the entitlement endpoint for a decision. The usage comparison and the stored subscription status alone cannot establish eligibility. The host adapter also uses this policy. Before any future rollout, reconcile trial dates and timezones with independently approved terms. Never extend a trial by rewriting its dates to pass a check.

### Review trial dates

Sign in with a licensed Billing account with `billing.read`. In **Trial period**, choose **Check trial dates**. The workspace shows the last check in UTC and, for trials, the inclusive start and exclusive end. It clears the previous answer on refresh. The dates can be checked even when the usage meter is down. An open trial alone does not guarantee capacity. Use **Check capacity** for the resource you intend to add.

The read-only `GET /api/v1/billing/tenants/{tenant_id}/trial-review` returns the tenant ID, checked time, state and nullable start and end. A missing subscription and a non-trial have distinct states without dates. A conflict needs reconciliation by a billing administrator. This endpoint never changes a plan, extends a trial or contacts a payment provider.
