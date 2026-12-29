# Hardware

The independent backend owns the equipment register, readings, incident history, maintenance flags and audit trail. Both applications use the same telemetry validation, health, drift prediction, remediation and model evaluation modules.

## Composition

Install shared/backend and products/hardware/backend. In a new, dedicated PostgreSQL database call `ithute_hardware.storage.initialize(engine)` explicitly once. It refuses an existing hardware schema. Provision an Account for each authorised tenant using its UUID. No startup migration or host data import runs.

Pass `service=Hardware(sessions, lookup, observe)` from `ithute_hardware.service` and a trusted product verifier to `ithute_hardware.create_app`. Without a service the default factory only exposes the session route. The Flutter entry point remains the session shell. The existing dashboard continues to use the host API.

- Supply a SQLAlchemy session factory bound only to Hardware.
- Both read-only adapters take tenant and server UUIDs. Resolve ownership from an authoritative server directory on each lookup. Return a Binding or None.
- Return VerifiedReading only after authenticating the agent and verifying the signed envelope against its registered server. Never construct it from client input. Use bounded timeouts and local snapshots because collection serializes writes for that tenant.
- The API accepts one newer reading per server per second, with a five-minute clock tolerance. It retains the payload internally and exposes only derived reports. Plan retention and storage capacity before any live use.

## Access and behaviour

Under `/api/v1/hardware/tenants/{tenant_id}/equipment` the verified session needs matching product and tenant, platform.owner and the relevant grant.

| Grant | Operations |
| --- | --- |
| hardware.read | List equipment and inspect up to 96 recent reports and incidents per asset |
| hardware.manage | Register a server by asset tag, set or clear maintenance, acknowledge an incident and retire equipment without deleting history |
| hardware.collect | Request the latest authenticated reading from the injected source |

Critical health or high predicted risk opens an incident. A later reading without either condition resolves it. Maintenance marks suppression on new evidence. The product issues no commands or notifications. Existing host records, agent credentials, signed ingestion, native probes, task orchestration and notification delivery remain under their existing owners. No dual writes or automatic cutover.

## Regression

Run `python -m unittest discover -s products/hardware/backend/tests` after installation. The PostgreSQL concurrency check in scripts/regression/hardware.py requires a fresh disposable hardware_tmp database on loopback and PGPORT. It uses synthetic readings only.
