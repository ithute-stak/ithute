# Hosting

Hosting owns the project and database request services, resource metering,
domain validation, image and commit validation, operation priority and
provisioning reconciliation. The host supplies adapters for existing accounts,
Billing, verified domain lookup, infrastructure allocation, encryption and audit.
Existing host tables, agent endpoints, DNS records and deployed workloads stay in
place. The standalone database has no replication or connection to those tables.

## Independent control plane

Use Python 3.12. From the repository root run

```sh
python -m pip install ./shared/backend ./products/hosting/backend
python -I -m unittest discover -s products/hosting/backend/tests
```

1. Supply a dedicated PostgreSQL database, its own role and a SQLAlchemy
   engine. For a new empty installation call
   `ithute_hosting.storage.initialize(engine)` once. It creates the hosting
   schema in one transaction and refuses an existing schema. Startup runs
   no DDL. Provision an Account row per authorised tenant UUID.
2. Build `ithute_hosting.service.Hosting` with a session factory and trusted
   callbacks. Billing provides a tenant-bound Package with the current hosting
   eligibility including subscription and grace rules. Domain lookup must
   return a VerifiedDomain for the selected tenant and domain. Placement
   returns an eligible Placement for the requested resources and must respect
   project colocation. Supply real credential encryption backed by a dedicated
   key before enabling database requests. Never use the test fixture callbacks.
3. Pass the service and product-specific verifier into
   `ithute_hosting.create_app(service=service, verify=verify)`. The verifier
   must check membership and revocation and issue UUID subjects and tenants.
   The default app exposes only the session endpoint. The standalone Flutter
   client can inspect projects, review local status changes, and create or
   cancel eligible reservations in a verified session. Existing dashboards remain in the host.

Routes use the prefix `/api/v1/hosting/tenants/{tenant_id}`.

| Permission | Endpoints |
| --- | --- |
| hosting.read | GET projects, databases and usage |
| hosting.manage | POST projects, databases and databases/cancel, PATCH projects/{key}, POST projects/{key}/deployment-preview |

Standalone writes lock the account before checking quotas. Source usage counts
active ZIP reservations from the product's local source records. An authorised
caller receives the generated database credential once. Only encrypted values
are persisted. A queued database request does not create a running database.
The preview validates the image, commit and domain without dispatching work.
There is no standalone infrastructure agent, DNS writer or payment client.

## Suspended records

The standalone service locks the project before considering a change. A suspended
project without an assigned node remains frozen. A manager cannot edit or resume
it, attach a new database or preview an image. Do not assign a node to bypass
this check. Keep the reviewed import offline until placement has independent
approval. The product does not perform that approval or allocate infrastructure.

For a placed project, returning to configured status and obtaining a preview
require current tenant package limits and any associated verified domain.
The project already counts towards usage. Resumption does not reserve its
storage twice. A manager can still suspend a placed project if billing is down.
New project-linked database requests require a configured, placed project.
For either a receipt or a cancellation, compare the reservation with its
creation audit and the current project placement. Cancellation also requires
the original requester, an active package and a queued, unclaimed request.

## Review a cancellation after restore

Use only an isolated synthetic copy. Compare the tenant, creator, project,
node, database name, engine and integer storage amount with the original
creation event. Stop if an event is missing or duplicated, an audit value is
ambiguous or the project has moved. A conflict must keep the request queued
and its quota in use. Preserve the conflicting records for reconciliation.

If a cancellation response is lost, read the reservation and usage again.
A confirmed cancellation leaves the name reserved and releases its quota
once. Check the actor and both events before attributing the change.
See the [restore drill](../../docs/product-independence/ISOLATED_OPERATIONS.md#hosting-cancellation-after-restore)
for the clean and conflicting cases.

Run `python -m scripts.independence.test_hosting_project_seed` from the repository
root with local PostgreSQL tools to verify the suspended case after restore.

## Standalone local project status

Find an existing project by exact name, slug or ID in the local lookup, then
review suspension or resumption by its full ID or exact unique slug. The review includes the current
state, requested state, placement identity, quota and a unique receipt reference.
Confirmation changes only local metadata and records one atomic audit. There is
no dispatch, provision, deployment, external DNS change, workload start or stop.

Both `hosting.read` and `hosting.manage` permissions and applicable licence are
required for the status-review, status-change and status-receipt routes. An
unplaced or ambiguous historic project is excluded. The creation audit must
match the local owner/placement and allocation; this is not independent approval
of imported historical records. A placed project can be suspended during a
billing/domain outage; resumption rechecks the current package and verified
domain, without reserving quota or consulting placement again.

If the response is unavailable, retain the reference, and read the stored
receipt—never repeat the submission blindly. Fresh authorized sign-in can find
the same actor-bound receipt. A concurrent state or audit-history change makes
a stale review/receipt conflict instead of attesting the wrong state. Use
`python -m scripts.independence.hosting_project_status_browser` with the compiled
local Flutter build and disposable PostgreSQL tools for the restricted restore
rehearsal. No data from a live project is required.

## Regression checks

Use a clean local PostgreSQL instance with a disposable database named
hosting_tmp, test role postgres and explicit PGPORT. Run
`python -I scripts/regression/hosting.py`. This exercises competing requests,
tenant isolation, audit records and repeat provisioning. The host regression
suite separately verifies existing Billing, placement and agent integrations.

## Restored representative control-plane workload (disposable acceptance)

On an isolated runner, install this product, the shared security extra and
the repository's pinned PostgreSQL dependencies. From the repository root run:

```sh
python -m unittest scripts.independence.test_reviewed_control_plane_delta scripts.independence.test_workload_archive
python -m scripts.independence.control_plane_restore_workload hosting
```

The executable creates a new loopback database cluster for each mode. It
does not take an external database URL. Two tenants each have 512 synthetic
subjects. The deliberately incomplete archive has missing audit data, must
be detected and quarantined from runtime; the complete archive must match
the untouched source. After the valid restore, actual local reviewed project metadata suspension/resumption
uses restricted grants, two simultaneous writers and two concurrent
reader lanes. Check 48 exact reviewed transactions and 384 scoped reads per
mode, both security modes (enrolled synthetic factors when enabled) and
both execution orders, exact actor-bound receipts, same-reference replay
and whole-table reconciliation. No credential is printed or persisted by the
fixture outside its disposable auth store/in-memory factor provider. No
infrastructure, DNS, TLS, provider, purchase, payment or deployment occurs.

The predeclared bounds and actual hosted evidence are tracked in
[Performance](../../docs/product-independence/PERFORMANCE.md). A failed,
incomplete or mismatched restore is not a passing workload; do not replay
changes or use a real server to get a passing result.

### Disconnected local control plane

`Hosting` accepts explicit `None` for optional billing, domain and placement
callbacks. The native service keeps product-owned account, licensing and
scoped permissions. Existing lists, local usage, exact current-state
receipts and review/suspension of placed projects remain usable. A provider
that is omitted or raises a transport error produces a private no-store 503
when current provider evidence is required. No new reservation, allocation
or resume is authorized by missing provider evidence. The local credential
protection callback is still mandatory. Recompose with trusted scoped
adapters and deliberately review current state to resume; do not act on
incomplete historical or unassigned placement evidence. This is metadata
only: no live hosting, database provisioning, infrastructure or release.

The disposable `python -m scripts.independence.control_plane_restore_workload hosting`
and installed native HTTP version preserve the existing two Security
profiles and both orderings. Outside the timed workload they additionally
compare restored local lists and exact actor-bound receipts, suspend a placed
project without any provider callback, refuse resume and reservation, recover
with a simulated package, and reconcile all source/restored tables at each
step. A superseded current-state receipt continues to require review.
