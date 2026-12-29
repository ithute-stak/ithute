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
   entry point remains a session view. Existing dashboards remain in the host.

Routes use the prefix `/api/v1/hosting/tenants/{tenant_id}`.

| Permission | Endpoints |
| --- | --- |
| hosting.read | GET projects, databases and usage |
| hosting.manage | POST projects and databases, PATCH projects/{key}, POST projects/{key}/deployment-preview |

Standalone writes lock the account before checking quotas. Source usage counts
active ZIP reservations from the product's local source records. An authorised
caller receives the generated database credential once. Only encrypted values
are persisted. A queued database request does not create a running database.
The preview validates the image, commit and domain without dispatching work.
There is no standalone infrastructure agent, DNS writer or payment client.

## Regression checks

Use a clean local PostgreSQL instance with a disposable database named
hosting_tmp, test role postgres and explicit PGPORT. Run
`python -I scripts/regression/hosting.py`. This exercises competing requests,
tenant isolation, audit records and repeat provisioning. The host regression
suite separately verifies existing Billing, placement and agent integrations.
