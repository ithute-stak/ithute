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
