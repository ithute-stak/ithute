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

Still pending are versioned mappings for each product's business data, account
and membership references, encrypted content, audit history, balances and
incremental changes. No production export or production migration is authorised.
