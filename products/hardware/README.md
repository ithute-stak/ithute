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

## Check an interrupted incident review

After confirming, choose **Check incident status**. The read-only route `GET equipment/{equipment_id}/incidents/{incident_id}/status` under the Hardware tenant prefix requires the owner role and hardware.read. It shows the exact stored incident even when the directory is offline or the equipment has since been retired. It does not collect a reading, contact the directory, identify an operator or issue a second acknowledgement. Changing the tag, starting another review or signing out clears the lookup.

A severity change can reopen review on the same incident. If the status is open, load a fresh review. If acknowledged, continue monitoring. A later healthy reading can resolve the incident. Reconcile the audit separately when a response is lost or the history is inconsistent. The stored state alone cannot establish the result of a specific request or the equipment's current condition.

Reviewed incident and retirement confirmations recheck hardware.read against the current licence as well as the session. A saved preview cannot replace that entitlement.

## Review an equipment retirement

In the independent client, enter the tag and select **Review retirement**. Check the equipment and server IDs, then cancel or confirm. The server keeps running. Retirement stops new readings and changes to this asset. It preserves existing readings and incident history. If the response is lost, choose **Check retirement status** before considering another review.

The sibling resource `/api/v1/hardware/tenants/{tenant_id}/retirement` accepts GET with a canonical uppercase tag and POST with the unchanged preview. Use platform.owner with hardware.read for preview and both hardware.read and hardware.manage for confirmation. Both steps verify the current directory binding. Active maintenance and unresolved incidents block this workflow. A new audit event invalidates review even after maintenance is cleared. The existing equipment retire endpoint remains compatible and does not enforce the new preview protocol.

### Check an interrupted retirement

The check reads the exact reviewed equipment ID even if the directory is offline. A retired result includes the stored audit reference. Compare that reference with any receipt you received. This shows the recorded state only. Another manager may have completed the retirement. A negative result can precede a delayed commit. Check again and obtain a fresh review before deciding whether to act. If the history is inconsistent, stop and reconcile the audit. Changing the tag, signing out or starting another review clears the lookup.

The equipment-relative GET route `{equipment_id}/retirement/status` requires the current tenant's Hardware account, platform.owner, hardware.read and any configured read licence. It requires one local registration event and, for a retired asset, exactly one consistent retirement event with no remaining open incidents. Imported inventory without that local history requires separate reconciliation. The check returns no actor identity or telemetry and never writes. See the [restore exercise](../../docs/product-independence/ISOLATED_OPERATIONS.md#hardware-retirement-after-a-lost-reply).

## Directory changes during collection

The standalone product compares the registered tenant, server ID and name with the directory before accepting a change. Collection repeats that check after observation to catch reassignment while waiting for the adapter. A changed name requires reconciliation, even when it may be a legitimate rename. No reading or incident change is saved in that case.

If the directory is unavailable, inspect stored history and incident status with read access. Leave the existing maintenance window and incident unchanged. Reconcile the equipment with an independently approved inventory before retrying the operation. Do not edit the saved name or substitute another server to clear a conflict. The check cannot establish physical site ownership or distinguish a replacement with identical identifiers and name. See the [isolated checks](../../docs/product-independence/ISOLATED_OPERATIONS.md#hardware-directory-changes).

## Review a maintenance change

In the standalone Hardware app, enter the asset tag and press Enter or choose **Check equipment**. Compare the server, asset revision and current UTC deadline. Set a future UTC minute or choose **Clear window**. Review how the change affects alerts, then confirm once. Collection continues. Cancel leaves the equipment unchanged.

The editor reads `GET /api/v1/hardware/tenants/{tenant_id}/maintenance-review?tag=TAG` and submits the returned tenant, equipment, server, name, tag, revision and previous deadline with the proposed `until` to the same resource by POST. Both operations require platform ownership and current read permission. Confirmation also requires management permission and the configured licences. The service checks the directory under the tenant write lock and returns the reviewed fields with the maintenance audit ID.

If another operator starts and then clears a window, the displayed deadline can look unchanged. Reload the asset after a revision conflict or missing receipt. Compare the current window and audit history before deciding whether another change is needed. The client never repeats an uncertain write automatically. A new reading or incident decision also invalidates the earlier review. Legacy maintenance endpoints remain available for older callers. They cannot prove that a previously observed value remained unchanged between requests.

## Register equipment and recover its receipt

In the standalone client, enter the source server UUID and local asset tag in **Register equipment**. Review the exact directory name, canonical tag, source UUID and prospective equipment UUID. Cancel or confirm once. Only the product inventory and one local registration audit are inserted; no observation or server command is issued.

The new `GET /api/v1/hardware/tenants/{tenant_id}/registration-review?server_id=...&tag=...` checks the current read entitlement, owner role, product account, existing natural-key conflicts and trusted tenant directory. Submit its unchanged preview to the same endpoint using POST, which also requires current management entitlement and rechecks the source under the tenant write lock. A stable versioned identifier binds the actor and exact reviewed values; it is not an authentication token. A concurrent exact confirmation can return the original audit receipt; conflicting or legacy registrations are not overwritten. An insert or audit failure rolls back both rows. The old registration API remains compatible.

If the response is lost, choose **Check registration receipt**, or sign in again and enter the original server UUID and tag before using that read-only action. The receipt endpoint adds `/receipt` to the review path and uses the same query parameters. The server does not contact the directory to recover a committed receipt. A stored result must match the initiating operator, tenant, exact source/tag and a unique consistent local registration audit. A missing receipt does not prove a delayed write will never commit. Check again and obtain a new review before considering another attempt. This is historical registration evidence, not a claim that the equipment is currently active; older registrations without this reviewed identifier are not backfilled.

The isolated acceptance gate uses disposable PostgreSQL source/restore/auth databases, a restricted runtime account, synthetic directory/provider outage, real late audit failure, concurrent exact replay, full-table comparison, and the compiled standalone UI with offline local fonts. It does not verify physical ownership, production history, real hardware or actual provider acceptance.

#### Restored representative local inventory workflow (synthetic, unpublished acceptance)

Run `python -m scripts.independence.billing_hardware_restore_workload hardware` with disposable PostgreSQL and the standalone Hardware and shared security packages installed. Four security/order combinations each restore two synthetic inventories of 512 previously reviewed registrations with original registration audits and actual service-generated synthetic prior readings/incidents. In each mode both writer lanes complete 48 new reviewed local registrations and recover two simulated committed unavailable replies by GET-only exact receipt; the two historical owner lanes verify 384 concurrent exact existing receipts. The incomplete audit-only archive is rejected and quarantined, no source rows change, and the restricted restored runtime only inserts equipment/registration audits and uses the existing account lock. Check same-tenant peer, foreign tenant/product, role/license, altered review and unavailable simulated directory; exact replay needs no lookup or second registration. Enforce full-table reconciliation including each equipment ID, tenant, actor, audit and source binding. Measure the real loopback operations using the shared 2-second / 512 MiB Python-process bounds. No physical device, execution, real agent or infrastructure contact or live evidence is involved.

## Explicit native schema history (non-production rehearsal)

The opt-in native V1/V2 plan has a pinned V1 source and additive scoped
indexes, with independently constructed schema reference, transactional
history, exact replay, rollback and disposable archive revalidation. It is
not called by startup. See the [native schema migration rehearsal](../../docs/product-independence/NATIVE_SCHEMA_MIGRATION_REHEARSAL.md)
for the isolated command, evidence and future reviewed mapping requirements.

## Optional immutable reviewed maintenance receipts (v1)

The default Hardware configuration and legacy maintenance endpoints remain
compatible. The prior audit does not contain the original old/new deadline and
must never be converted to a made-up historical receipt.

For a **disposable** product store, independently create a fresh reference
using `ithute_hardware.migrations.prepare_receipt_reference(reference_engine)`.
Use the existing dedicated native V1 or reviewed V2 schema (the original
storage and index plan remain unchanged). In an explicit owner-operated
transaction call `stage_receipts(connection, approved_reference)`. Roll back on
unexpected shape or ownership; an exact replay returns false without altering
data. This creates a separate, versioned `hardware_receipts_v1` schema only;
it does not infer or import history, change existing grants, or run at startup.
The existing owner-controlled native migration history remains intact. Do not
drop or rewrite this schema after committed receipts. Rehearse a full archive
of both schemas before any later independently authorized release.

Configure the local service with `create_app(service=..., verify=...,
maintenance_receipts=True)` only after approved preparation. Grant its
restricted runtime SELECT and INSERT on
`hardware_receipts_v1.maintenance`, USAGE on that schema, and the existing
reviewed Hardware permissions; no UPDATE, DELETE, TRUNCATE or CREATE.
The runtime must not own the database or tables. Keep authorization and
licensing in their existing product-owned stores.

Reviewed maintenance POST keeps its existing exact response format. The
change, audit and original old/new deadline are committed atomically. Legacy
PUT and old receipts remain unchanged. If the confirmation is unavailable,
the standalone client retains the submitted review and offers **Check
maintenance receipt**. The read-only GET sibling
`maintenance-review/receipt?equipment_id=<UUID>&revision=<review revision>`
is scoped to the original operator, tenant, owner and current read licence;
it never contacts the directory or reissues a write. The returned original
review and audit reference must match every submitted value before the client
confirms recovery. An absent or conflicting receipt stays unconfirmed; a
legacy record is not evidence of that request. Changing tag, selecting a new
review or signing out discards the pending lookup. Historical readback is
not the current maintenance or device state.

Run `python -m scripts.independence.hardware_browser` against the disposable
compiled frontend and the existing standalone installed-wheel checks. The
receipt-specific fixture rehearses migration rollback/replay and conflict,
concurrent confirmation, a deliberately rejected receipt insertion,
exact read-only recovery after an unavailable reply, later legacy state,
tenant/operator/licence isolation and a separate restricted restore with the
source unchanged. It uses no live hardware, real provider or communications.
