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

## Internal catalog proposals (optional standalone workflow)

Two licensed Billing managers can independently prepare and decide a private
proposal for amended terms of an existing public plan. The workflow records the
proposed name, currency (from the source), monthly amount in integer minor
units, mailbox/domain allowances and minimum term. It does not let a tenant
edit the global catalog, publish a commercial offer, activate a subscription,
issue/charge an invoice, dispatch a payment, or change entitlements. Hidden,
legacy, retired and effective-only plans are not eligible sources. The review
binds the source identifier and all persisted source terms, applicant, tenant
and proposed values; a changed source requires a new review before approval.
A stale proposal can be independently rejected without editing history.

This workflow is disabled by default. Only in an explicitly initialized
disposable Billing database, call
`ithute_billing.catalog_proposals.provision(engine)` once. It creates
`billing.catalog_proposals_v1` and `billing.catalog_proposal_decisions_v1` in
one transaction; a repeated provision does not overwrite existing tables. Add
`catalog_proposals=True` to the standalone factory. Grant the dedicated runtime
SELECT on Billing tables and INSERT only on these two proposal tables, not
UPDATE, DELETE or TRUNCATE. Existing applications, schemas and routes retain
their behavior when the option is off. Both `billing.read` and `billing.manage`
and their license features are required. A different manager must decide
the request. A proposal identifier is deterministic for the exact versioned
review; replay is read-only rather than a second submission. Source references
are historical snapshots rather than foreign keys that could change the
existing catalog's deletion/retirement behavior.

Choose **Load catalog proposals**, select a source, enter all five fields, and
review the exact terms. Edit or cancel before **Submit internal proposal**.
The independent reviewer signs in separately, reloads, checks the saved proposal
and confirms approval or rejection. If a reply is unavailable, check the
exact proposal receipt before trying another action. Keep the reference for
read-only lookup in a fresh session. The list shows the latest 50 tenant
proposals; an older receipt is available by reference. No meter is required for
these read or proposal operations. The checked API paths under the tenant
prefix are `catalog-proposals`, `catalog-proposals/preview` and
`catalog-proposals/receipt`. See
[isolated acceptance](../../docs/product-independence/ISOLATED_OPERATIONS.md#billing-private-catalog-proposal-rehearsal).

#### Restored representative catalog workflow (synthetic, unpublished acceptance)

Run `python -m scripts.independence.billing_hardware_restore_workload billing` with the disposable PostgreSQL runner and installed standalone Billing and shared security dependencies. The four security/order combinations use two synthetic tenants, 512 prior reviewed internal catalog proposals and decisions per tenant, and earlier draft invoice, usage and unprocessed synthetic payment-event rows. Two concurrent requester/reviewer lanes complete 48 reviewed local proposals and independent decisions per mode, including two simulated committed unavailable replies resolved with exact read-only receipts; two historical readers verify 384 exact receipts per mode. The separately incomplete decision-history archive is rejected and quarantined; the restored restricted role may append proposals/decisions only. Compare every preexisting table and exact new terms, decision, actor and identity; no payment, subscription change, catalog publication or metering call. Verify wrong tenant/product/role/license and conflicting replay, and measure actual bounded operations against the shared 2-second / 512 MiB Python-process review limits. This is evidence only for the disposable workload, not a production release or commercial/provider acceptance.

## Local evaluation trial enrollment (explicit standalone policy)

For a dedicated, disposable Billing demonstration only, initialize the existing
standalone schema, provision `ithute_billing.trial_enrollment.provision(engine)`
explicitly, and supply `trial_offers=TrialOffers({tenant_uuid: {plan_uuid: 14}})`
to `create_app` from trusted local configuration. Both IDs must be UUIDs. A
duration must be 1–90 whole days; there is no default offering, startup seed or
automatic renewal. An empty policy leaves prior receipts and cancellation
available but allows no new enrollment. Only an existing approved sellable
zero-price, zero-setup, zero-minimum-term, hard-capped plan with no metered rates
can be selected. Do not provision this feature against host, production or
customer databases. Existing subscriptions (including previous trials) are
not replaced, reset, transferred or converted.

A licensed manager with both Billing read and manage permissions loads the local
trial, selects an offered plan, reviews exact duration, current usage and all
limits, returns to other options if necessary, then deliberately confirms.
Start is insert-only and atomically links one new subscription with its
versioned receipt; the tenant uniqueness constraint protects concurrent starts.
The existing entitlement decision checks the actual period, limits and exact
reviewed plan terms. A later changed plan or missing/mismatched history fails
closed. No actual resource is provisioned. The local evaluation is not a
product-access license grant and cannot be invoiced, receive payment events, renewed, marked past due or
automatically changed into a paid subscription. A meter outage or changed scoped
reading prevents a new start; it does not block the read-only receipt or
cancellation of the exact evaluation-owned subscription. Cancel preserves IDs,
periods, prior history and all resource/invoice/payment tables. It immediately
denies new capacity; existing data is not deleted.

A committed unavailable response requires **Check exact trial receipt**, not
another submission. Both original snapshots remain independently readable by
the initiating manager after re-authentication; cancellation is linked to the
exact historical start receipt. No provider is invoked. The optional routes
under the tenant scope are `trial-enrollment`, `trial-enrollment/preview` and
`trial-enrollment/receipt`. Unknown scope, wrong product, expired entitlement,
conflicting source or replay, and missing/stale receipts fail closed.
See [isolated procedure](../../docs/product-independence/ISOLATED_OPERATIONS.md#review-a-local-evaluation-trial)
for the actual restricted restore and compiled browser acceptance. This
demonstrates isolated local evaluation only, not a live subscribed customer,
commercial acceptance, authoritative historical plan mapping or provider contract.

### Explicit disconnected operator mode

For an isolated licensed Billing assembly, pass `sessions` and
`local_only=True` to `create_app`, leaving `meter=None`. This is deliberate
composition, not automatic fallback. The default still requires storage and
the usage provider together. Never substitute a zero meter: summary, plan
comparison, new trial eligibility review and metered entitlement decisions
return private no-store 503 until a real configured usage reading is available.
Local period/history, invoices, payments and enabled trial receipts remain
readable within their original scope. An already enrolled local trial may be
reviewed and canceled without a meter, with the same actor-bound receipt and
exact replay. Repair the optional provider and recompose explicitly to resume
meter-dependent decisions. No charges, renewals, automatic retries, schema
changes or real payment actions are introduced.

Rehearse with `python -m scripts.independence.billing_trial_enrollment` on
its disposable fixture in both local Security modes; the existing browser
mode and source-free installed operator capsule must also pass. The synthetic
review/cancellation does not prove a real payment-provider contract.
