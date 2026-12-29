# Phase 71 · Organisation seed rehearsal

The first migration boundary is an organisation directory in one product. It does
not copy or activate accounts, assign memberships, import transactions or
provision mailboxes. Existing database migration and startup paths are unchanged.

## Rehearsal

Run `python -m scripts.independence.test_organisation_seed` with the shared
backend, psycopg and local PostgreSQL tools. The test creates a temporary
cluster. Ithute Digital Solutions' configured company ID and name are used as
fixture values. This does not establish a live tenant-to-company mapping.
Other tenant identities are synthetic. The test selects four out of five rows
for each of the fourteen isolated targets, rolls back, retries concurrently,
checks audit counts, rejects conflicting names and verifies all rows are inactive.

## Future migration contract

1. Obtain approval for an isolated source snapshot and explicit tenant UUID
   allowlist per product. Resolve actual product ownership separately. Never
   infer tenant or company links from a matching name. Keep snapshot contents,
   allowlists and credentials outside Git and logs.
2. Use the operator module scripts.independence.organisation_seed. Its
   snapshot(source, product, selected) reads only the selected public.tenants
   IDs, names and status derived from approval, rejection and suspension fields
   in a read-only repeatable-read transaction. Missing IDs and duplicates stop
   the batch. Keep the original snapshot for reconciliation.
3. On a separately provisioned target with the correct login deployment and
   organisations extension, call stage(connection, batch) inside a transaction
   to review counts. Reconcile source state totals with the approved snapshot.
   There is no automatic commit. A future authorised runner must explicitly
   pass apply=True in an operator-owned transaction. Require the same frozen
   snapshot and recheck the plan, ownership and counts before committing.
4. Exact inactive matches are retained. Any mismatch, including an active target,
   stops import. No existing row is updated or removed. New records are inactive
   for every source state. Target audit events are added when Security is installed.
   A source approval cannot grant target access. Keep pending, rejected and
   suspended tenants blocked. Review activation separately after full membership,
   licence, permission and data reconciliation.
5. Roll back on any discrepancy. Each product has a separate transaction.
   Retain verified backups and reconcile changes since the snapshot before any
   separately approved cutover. Rehearse recovery of a committed target from
   backup before live use. Never delete original source records.

## Customer Operations profiles v1

Run `python -m scripts.independence.test_customer_profile_seed` from the repository root with the shared and Customer Operations backends installed and PostgreSQL tools on PATH. Run this separately from unittest discovery. It creates a disposable cluster and never takes a source URL. Local checks used two selected synthetic profiles out of three. The test exercises dry-run, missing dependencies, scope and owner mismatch, conflicts, identical replay, concurrent insert, explicit rollback and restoration of a committed database into a separate target. It rechecks every profile column, inactive status and two audit records after restore.

The source contract is `CustomerProfile` in `apps/backend/app/models/business.py`. The target is `customer_operations.customer_profiles` in the standalone storage module. Both have one profile per tenant. The source references tenants while the target requires a separate local account.

1. Freeze an approved offline source. Use an independently approved list of pairs of tenant UUID and profile UUID. Never infer membership or ownership from an email address, company name or matching tax number. Reject missing, duplicate and mismatched pairs.
2. The operator module `scripts.independence.customer_profile_seed` exposes `snapshot(source, approved)`. It reads the selected profiles joined to existing host tenants in one read-only, repeatable-read transaction. Keep the approved scope, snapshot and comparison data private. Disable SQL parameter logging. A profile contains private fields even when its representation hides them.
3. Use the same frozen source for the organisation rehearsal. Establish each pre-approved product account separately. The profile module neither creates nor activates accounts. Confirm that the correct product is selected and each organisation is inactive. The caller is responsible for operator authentication, source approval and entitlement review.
4. Call `stage(connection, batch, approved)` in a caller-owned target transaction. Reconcile counts, IDs, ownership, billing address, contacts, registration and tax strings including leading zeros, null values and both original timestamps. Only exact matches are retained. A conflict blocks the batch.
5. In a disposable rehearsal, repeat with `apply=True` and an explicit operator UUID. The module locks the target deployment, organisations, accounts and matching profiles. It inserts missing profiles and local audit entries within a savepoint. Reconcile all fields before accepting the transaction. Roll back if counts or permissions differ. Restore to a separate clean target to verify recovery after commit. Never remove source records.

## Remaining mappings

The directory rehearsal applies to 14 products. The profile mapping covers one entity in one product. No mapping for credentials, entitlements, memberships, historical audits, incremental changes or attachments is approved. The next business mappings still need explicit parent and ownership checks.

| Product | Outstanding source relationships |
| --- | --- |
| Customer Operations | Applications, support ticket actors and message threads |
| Accounting | Companies, posting periods, accounts, journals and reconciled balances |
| Billing | Plan versions, subscriptions, invoice lines and usage history |
| Business Documents | Issuers, document numbering, revisions and encrypted assets |
| iMail | Mailbox owners, messages, folders, attachment references and queue decisions |
| Office | Owners, encrypted revisions, key references and access history |
| Hosting | Tenant projects, placements, databases and pending operations |
| Domains | Verified claims, order history and zone drafts |
| Mail Operations | Domain bindings, mailbox ownership, routing and queue review history |
| Hardware | Devices, site ownership and ordered telemetry |
| Operations | Infrastructure inventory, incidents and linked review history |
| Developer | Application owners, reviewed scopes and revocation history |
| Security | Local role bindings, reviewer history and policy versions |
| Identity | Account references, linkage consent and revocation history |

No production export or production migration is authorised.
