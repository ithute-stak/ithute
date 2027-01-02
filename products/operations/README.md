# Operations

The host imports server schemas, registration rules, command validation, network target selection, threshold alerts, readiness scoring, backup assessment, drill history and reporting from the Operations contract. Existing host routes retain authentication, agent communication, Prometheus access, backup files, execution engines, persistence and live integrations. There is no change to host agent tokens, schedules or production tables.

## Independent service

Install shared/backend and products/operations/backend. Initialize a new dedicated PostgreSQL database explicitly with storage.initialize(engine). This refuses an existing operations schema. Provision one Account per authorized tenant. Startup never imports data or connects to agents.

Construct service.Operations with a session factory, a trusted read-only observe(tenant_id, server_id) adapter and a Policy defining backup age limits, offsite requirements and the availability target. The adapter returns a typed Observation with matching identifiers, UTC-aware timestamps, resource measurements, backup evidence and per-product status. No credentials or backup contents belong in observations. Configure create_app(verify=..., service=...). Without a service the backend and the standalone Flutter app expose sessions only.

### Tenant API

Use /api/v1/operations/tenants/{tenant_id} with matching product grants.

- operations.read lists registered servers and reads reports, sample history, incidents and pending reviews.
- operations.manage registers or modifies inventory and acknowledges incidents. Acknowledgement does not clear an incident.
- operations.collect explicitly refreshes the trusted observation for a server. Replaying the same sample does not duplicate history. Conflicting or older samples are rejected. Only fresh evidence can resolve an incident. Missing application or availability data keeps previous incidents open.
- operations.review records a request with a caller-supplied UUID. Reusing that UUID for a different action fails. There is no dispatcher, live probe, command execution, backup creation or restore endpoint.

Reads recompute time-sensitive alerts. Incident transitions happen on refresh. No scheduler starts automatically. Configure a collection interval and history retention before any future operational cutover.

Run python -m unittest discover -s products/operations/backend/tests. The regression script scripts/regression/operations.py requires a disposable loopback operations_tmp database and PGPORT. It uses synthetic records only.

## Acknowledging an open incident

In the standalone Operations client, verify a tenant session with operations.read and operations.manage. In Open incidents enter the registered hostname. Load incidents, review the code, severity, message and incident ID, then confirm the selected alert. Cancel or edit the hostname to discard a review. Save the returned audit reference. If the confirmation is lost or conflicts, choose **Check incident status** before attempting another review. This reads the same incident even if a later alert has the same code. Acknowledged means the alert still needs attention. Resolved means collection recorded recovery. For an open alert, load incidents again before making a new decision. Preserve the audit reference separately. Changing the hostname, reloading or signing out clears the local lookup.

The read-only endpoint `GET servers/{server_id}/incidents/{incident_id}/status` requires operations.read within the same tenant. It returns the server, tenant, hostname, incident, code, current state and transition count, including resolution. It checks transition counts and the resolution timestamp in the same query. A 409 requires an audit review. A successful lookup describes stored state and cannot identify who acted, prove the outcome of a particular request or establish current agent health.

GET incident-review under the tenant prefix accepts a hostname and returns open alerts. POST incident-review accepts exactly one returned object, including the tenant, server, incident, canonical hostname and transition count. The existing account lock serializes management and collection. The server compares current evidence, saves the actor from the session and commits the transition with the audit event. An outdated or repeated acknowledgement returns 409. Missing management permission returns 403. The original per-incident endpoint retains its existing replay behavior.

Acknowledgement records that someone has reviewed the alert. Only a subsequent trusted observation can resolve it. A new escalation may require another review. No agent command or notification is sent. A receipt identifies a local audit entry and cannot prove that the underlying fault was repaired.

### Reviewed disabled inventory registration

The standalone product's **Disabled inventory registration** editor lets an
operator enter a display name, ASCII DNS hostname (not an IP or URL), region
identifier and one supported inventory role, check the exact canonical fields
and choose **Confirm disabled registration**. The server starts disabled. This
is inventory metadata only; it neither contacts a provider nor provisions or
connects to a server. The existing server, thresholds, incident and collection
APIs are unchanged.

The additive API `POST /api/v1/operations/tenants/{tenant_id}/inventory-registration`
requires `operations.manage`, a current tenant account and (where configured)
the corresponding licence. JSON fields are `request_id` (operator-generated
UUID v4), `name`, `hostname`, `region`, and `role`. Already canonical inputs
are required; other fields including status, network address, provider, notes
and tenant ID are not accepted. The new server ID equals the request reference.
The server and the single actor-bound registration audit commit atomically;
duplicates and hostname conflicts return 409 without another write.

Retain the generated reference before confirmation. After an unavailable
reply, **Check stored registration** performs only GET on the same path with
`request_id` as a query parameter; after a fresh sign-in use **Find stored
registration**. A successful receipt contains the exact reference, canonical
fields, verified tenant, server ID, disabled status and audit reference. It
attests only the original registration, not current provider health or future
ownership. It is actor-bound and available only when the original metadata is
still unchanged and has one unambiguous reviewed registration audit. Legacy
or unknown records and other actors cannot be mistaken for the original
review. Any later audited metadata/threshold change (including a reversal)
invalidates this narrow attestation. Closing an unconfirmed review does not
prove whether a save occurred; keep the reference and do not blindly recreate it.

See [disposable acceptance procedure](../../docs/product-independence/ISOLATED_OPERATIONS.md#operations-disabled-inventory-registration-and-exact-receipt).

## Explicit native schema history (non-production rehearsal)

The opt-in native V1/V2 plan has a pinned V1 source and additive scoped
indexes, with independently constructed schema reference, transactional
history, exact replay, rollback and disposable archive revalidation. It is
not called by startup. See the [native schema migration rehearsal](../../docs/product-independence/NATIVE_SCHEMA_MIGRATION_REHEARSAL.md)
for the isolated command, evidence and future reviewed mapping requirements.
