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

## Inactive member mappings v1

Run `python -m scripts.independence.test_member_seed` separately from test discovery. This explicit offline rehearsal follows the organisation rehearsal. It tests temporary synthetic PostgreSQL stores only. The input contract follows the host's tenants, users and tenant_memberships in apps/backend/app/models/entities.py.

1. Independently review one complete tenant roster for one catalog product. Keep the private `member_seed.RosterV1` outside Git and logs, along with source provenance and operator authorisation. Include the tenant ID, exact name, approval time, capture time and a separate operator UUID. For each member include their membership and user UUIDs, exact role and original user creation and join times. Sort by membership UUID. Accept only active, approved and unrejected tenants, active memberships and active users without platform ownership. Escalate incomplete history, changed authority or a member who joined before approval. Current membership cannot establish past consent.
2. Use one fresh dedicated product login store with lifecycle, organisations and Security installed. Stage just the reviewed inactive organisation with its seed receipt. The roster requires an otherwise empty login and access history or a complete exact replay. Use an independently frozen, trusted source copy and disable SQL parameter logging. Call `member_seed.stage(db, source, review)` inside a caller-owned read-committed target transaction. Compare counts and ownership privately. The reader checks keys, parent links and the entire selected roster in a read-only repeatable-read transaction on each call.
3. Only for an approved disposable exercise, pass `apply=True` and the reviewed operator UUID. The membership UUID in compact hex becomes the local account ID. The unchanged host user UUID becomes the tenant-scoped subject. A synthetic alias replaces the login name. Each row stays inactive with no password, identity binding, grants or permissions. Roles enter the approval comparison only. A receipt for each subject binds the whole roster to its product, operator and capture time. The digest detects changes and cannot prove who approved the file.
4. Reconcile before committing. Roll back on any discrepancy. Restore a committed disposable copy to a fresh database and recheck for zero inserts **before** testing denied logins. Even failed attempts add audit history and should block further replay. Do not clear any history to force a retry. The regression covers 28 placeholder rows in 14 product stores, concurrent retry, rollback, rejection of a partial inventory, access drift and password and simulated SSO refusal.

For Domains, run `python -m scripts.independence.test_domain_order_seed` as well. Stage the roster and separately provision the local tenant account. Use `domain_order_seed.stage_rostered_history(db, source, approved, roster)` with the reviewed v2 multi-creator inventory. Both reviews must share the tenant, operator, approval and capture times. Both reads use one source snapshot. Rehearse explicit apply only after preview. The stricter path refuses to create missing owners, accepts only exact membership and role matches and checks receipts before inserting any orders. Repeat after restore. Keep the independent original approval evidence. Do not substitute a less restrictive path after rejection.

The mapping establishes inactive ownership references only. Credentials, SSO consent, active memberships, delegated access, licensing, cutover and later changes remain unverified. No production migration or activation is authorised.

## Customer Operations snapshot prerequisites

All three v1 readers acquire access-share locks in their read-only snapshot transaction and check ordinary public tables, primary IDs, required unique indexes and validated parent references. Filtered, inherited or partitioned relations require separate review. Do not disable row security or change the source to make a rehearsal pass. These checks establish structural preconditions only. Independently confirm completeness and provenance.

Run the three commands below separately. Each disposable fixture rejects row security and a missing uniqueness guarantee. Support also rejects an unvalidated parent relationship. Pending applications require an active original user and membership created at the same transaction timestamp as the tenant in the host signup flow. Additional administrators still block import even when inactive. Historical records with different timestamps need independent evidence. User status and creation time are checked in place without copying credentials, identifiers from other identity systems or account data to the target.

## Customer Operations destination evidence

Run each of the three explicit Customer Operations tests below. On the initial target and on the restored copy, require one matching seed event per staged resource and none for resources still absent. Check the recorded tenant, action, resource type, resource ID and nonzero operator. An orphan event, duplicate or matching row with no import evidence requires manual review. Do not create a replacement event or modify existing data to pass a retry.

For pending and rejected applications and both support thread versions, all participating subjects must be inactive with empty permissions. Check the applicant or authors and any required reviewer in the destination tenant during preview, apply and replay. Require no local credentials, linked identity, retained session, device, factor, role or request by or for a participant. When lifecycle tickets are installed, reject a recovery record linked by account ID even after a username change. Also reject a registration or recovery record for that tenant and subject or username. Another tenant's matching name alone does not count. Do not erase expired records to make a check pass.

Rehearse on a frozen, isolated destination with no concurrent schema changes. Refuse partial security tables and filtered participant dependencies. Keep any affected history on hold for independent review. These checks do not reconstruct deleted grants or attest to the original decision. Reject a participating actor as the import operator. These checks establish local consistency only. An operator UUID cannot prove authority. Keep independent operator approval and original staff and applicant mappings outside the repository.

## Customer Operations profiles v1

Run `python -m scripts.independence.test_customer_profile_seed` from the repository root with the shared and Customer Operations backends installed and PostgreSQL tools on PATH. Run this separately from unittest discovery. It creates a disposable cluster and never takes a source URL. Local checks used two selected synthetic profiles out of three. The test exercises dry-run, missing dependencies, scope and owner mismatch, conflicts, identical replay, concurrent insert, explicit rollback and restoration of a committed database into a separate target. It rechecks every profile column, inactive status and two audit records after restore.

The source contract is `CustomerProfile` in `apps/backend/app/models/business.py`. The target is `customer_operations.customer_profiles` in the standalone storage module. Both have one profile per tenant. The source references tenants while the target requires a separate local account.

1. Freeze an approved offline source. Use an independently approved list of pairs of tenant UUID and profile UUID. Never infer membership or ownership from an email address, company name or matching tax number. Reject missing, duplicate and mismatched pairs.
2. The operator module `scripts.independence.customer_profile_seed` exposes `snapshot(source, approved)`. It reads the selected profiles joined to existing host tenants in one read-only, repeatable-read transaction. Keep the approved scope, snapshot and comparison data private. Disable SQL parameter logging. A profile contains private fields even when its representation hides them.
3. Use the same frozen source for the organisation rehearsal. Establish each pre-approved product account separately. The profile module neither creates nor activates accounts. Confirm that the correct product is selected and each organisation is inactive. The caller is responsible for operator authentication, source approval and entitlement review.
4. Call `stage(connection, batch, approved)` in a caller-owned target transaction. Reconcile counts, IDs, ownership, billing address, contacts, registration and tax strings including leading zeros, null values and both original timestamps. Only exact matches are retained. A conflict blocks the batch.
5. In a disposable rehearsal, repeat with `apply=True` and an explicit operator UUID. The module locks the target deployment, organisations, accounts and matching profiles. It inserts missing profiles and local audit entries within a savepoint. Reconcile all fields before accepting the transaction. Roll back if counts or permissions differ. Restore to a separate clean target to verify recovery after commit. Never remove source records.

## Customer Operations support threads v1

Run `python -m scripts.independence.test_support_thread_seed` explicitly with the profile test prerequisites. This rehearsal uses one approved ticket from two synthetic tenants. It tests a two-message thread with a customer message and an internal note. Customer and staff views are exercised through the product service, including after a separate PostgreSQL restore. The test does not sign users in or assign permissions.

The host support tables in `apps/backend/app/models/business.py` map to `SupportTicket` and `SupportTicketMessage` in the Customer Operations store. Use `scripts.independence.support_thread_seed` only with a trusted frozen source and separately approved `ScopeV1`. Record the exact tenant and ticket UUIDs, all actor IDs, all message IDs and the internal subset. The source snapshot reads no credentials or user table. A mismatch in ownership, visibility, participants or message set blocks the batch. Existing inactive local subject IDs must match the approved UUIDs in the same inactive organisation, with a pre-existing product account. Escalate unresolved legacy staff mappings for review. Never invent a replacement author or silently expose an internal note.

Use `snapshot(source, scope)` and review `stage(connection, batch, scope)` in a target transaction. Compare status, priority, ticket number, assignment, timestamps, text and message counts privately. Require explicit operator authorisation before the apply option. Exact replay inserts nothing. A partial target, mismatched child, changed field or collision stops the import. The parent, children and one audit record share a savepoint. An injected child constraint failure left all three tables empty. Preserve the original source and target backup. This test does not cover real attachments, production data, changing source snapshots or staff identity mapping.

### Assigned support threads with separate actor approval v2

Run the same support-thread test. The original participant set alone could not distinguish the creator from the assigned staff member. For one customer and one or more staff use `AssignedScopeV2` with the original approved scope, exact creator, assignee, membership UUID and an immutable tuple of (message UUID, staff UUID) pairs. Include each staff reply exactly once and every internal note in that subset. The assignee and any additional author must each be active platform owners in the reviewed source. Each remaining message must belong to the creator. The snapshot checks each author's role and ID, the active customer membership in the same tenant and a separate active platform owner. It checks validated source keys and rejects filtered sources. Source evidence comes from the public tenants, users and tenant_memberships definitions in apps/backend/app/models/entities.py and the ticket relations in business.py. It does not read credentials or recreate grants.

Keep the frozen source and independent approval together through staging and reconciliation. A v1 batch cannot satisfy a v2 approval. Both use the existing v1 destination layout and audit action. The receipt alone cannot establish membership or authority. After restore compare against the approved snapshot again. The fixture verifies insert, rollback and replay on the same logical thread without a second audit event. Both paths reject anonymous or non-platform internal notes. Never fall back to v1 when v2 review fails. A three-person fixture preserved a separate note author, rejected a concurrent grant and rolled back. Escalate missing authors, conflicting historical roles, inactive memberships and attachments for separate review. A current role cannot prove authority at the time of writing.

## Customer Operations pending applications v1

Run `python -m scripts.independence.test_application_seed` with the same isolated PostgreSQL and package prerequisites as the profile rehearsal. The fixture uses the synthetic company and plan from scripts/regression/customer_operations.py. No real application, membership or credential is included.

The host records the application on public.tenants. See apps/backend/app/models/entities.py and the host flow in products/customer_operations/backend/src/ithute_customer_operations/applications.py. For a future reviewed migration, use a frozen offline copy consistent with the profile import. Obtain explicit approval of the tenant, the one applicant and their membership ID, profile ID, company name, plan code and original creation time. Independently confirm terms evidence and local plan mapping before admitting a row. No assent or licence can be inferred from membership. Never place that review file or the snapshot in Git.

1. Pass the approved PendingV1 to `application_seed.snapshot(source, approved)`. The read-only query selects one active tenant requiring approval, with no previous decision or rejection metadata, one active tenant administrator and one matching profile. Multiple administrators block staging even when one is inactive. The projection excludes user credentials and profile contact fields.
2. Compare the frozen snapshot with the approved record. Call `stage(connection, batch, approved)` in a transaction for a dry run. The standalone organisation and local applicant must be inactive. The product account and profile must already exist. There must be no trial. Tenant and applicant UUIDs remain intact. The membership ID verifies source ownership and is never imported as a grant.
3. Only a separately authorised operator may request `apply=True` with an operator UUID. The operator owns commit or rollback. A savepoint pairs the pending application and one audit row. A replay accepts an exact match without a new event. A conflicting decision, plan, profile or applicant blocks the import. No plan is assigned and no notification is generated.
4. Compare every mapped column, applicant visibility, trial and notification counts, audit actor, permissions and inactive state. Abort on drift. Restore the target into an isolated copy and repeat the checks. Keep the pre-import backup. Never delete existing rows to reverse a rehearsal.

The synthetic run included a failed audit insert, full transaction rollback, overlapping imports, exact replay, owner and tenant denial, a different product database and a separate restore. Keep all decided applications outside the pending path. The separate rejected application rehearsal below covers a single decision.

## Customer Operations rejected application v1

Run `python -m scripts.independence.test_rejected_application_seed` with the same disposable setup as the pending application test. This is an explicit offline rehearsal. Never invoke the customer approval or rejection service to import history.

The host rejection path clears the approval actor on the tenant. See [the original application flow](../../products/customer_operations/backend/src/ithute_customer_operations/applications.py) and [the owner-only route](../../apps/backend/app/api/v1/customer_applications.py). Reconstructing the reviewer requires the original rejection event and independent evidence of authority at the time. A current owner flag alone cannot establish that history.

1. On an isolated, frozen copy, obtain private review of the application identity, membership and profile IDs, company and plan, creation time, creation and rejection event IDs, reviewer, event time, rejection time, exact reason and capture cutoff. Require proof of historical authority, terms, plan mapping and source completeness separately. Keep all private inputs out of the repository and logs.
2. Rehearse the inactive organisation and profile first. Check its product account and profile import record. Use only previously mapped inactive applicant and reviewer placeholders without credentials, external links, direct permissions or sessions. Existing devices, factors, roles, role requests or an incomplete optional security schema need separate review. Do not grant access or create a membership to satisfy these checks.
3. Construct `rejected_application_seed.RejectionV1` with the original request fields in `PendingV1`. Pass it to `stage(db, source, evidence)` on separate private PostgreSQL stores with parameter hiding. Keep the caller's target transaction at read committed. The source must have exactly one original administrator and a separate active platform owner outside the applicant organisation. Match exactly one creation and one rejection, including canonical reason metadata. Block subscriptions, approval history, multiple decisions, inconsistent timestamps or filtered tables.
4. Expect three source records. Only in the disposable rehearsal, pass `apply=True` and an independent operator UUID. The savepoint covers one rejected application, both historical events with original IDs, actors and times, and one new import audit. Store the exact reason on the application. The local audit table has no metadata payload column. Retain the authoritative source separately. No trial, notification, plan assignment or login is created.
5. Compare all mapped fields, audit IDs, event counts, owners and inactive permissions. Abort the outer transaction on drift. After a committed rehearsal, recover the prior backup into a separate disposable store if necessary. Restore the completed copy as well and check for three exact matches and zero new rows. Refuse any partial destination. Keep the pending path separate.

Repeated rejections and reviewers with changed relationships require additional evidence.

## Approved application review v1

Run `python -m scripts.independence.test_approved_application_seed` with the Customer Operations and Billing backends in the disposable PostgreSQL setup. This check reviews the **source only**. No target is supplied. The rehearsal uses a synthetic visible plan with limits from the Billing reference catalog. It does not reclassify a hidden plan.

The [host decision](../../products/customer_operations/backend/src/ithute_customer_operations/applications.py) records approval on the tenant. [Billing](../../products/billing/backend/src/ithute_billing/service.py) commits the subscription before the application service records the approval event. A crash can leave an approved tenant and trial with no event. Stop for separate review in that case. Never retry approval, invent a reviewer or start a new trial to fill the gap.

1. Require independent private evidence of terms, authority and a complete frozen source. Build `approved_application_seed.ApprovalV1` from the original application fields in `PendingV1`, both audit IDs, reviewer, subscription ID and creation timestamp, approval time, period start and end, reviewed duration in whole days, decision event time, cutoff and the full plan tuple in `billing_plan_seed.FIELDS` order. Keep the review independent of the snapshot being checked. Never store it in Git.
2. Pass the private PostgreSQL snapshot engine with parameter hiding and this review to `approved_application_seed.reconcile(source, evidence)`. Each invocation checks a read-only repeatable-read transaction. Require one original tenant administrator and an independent platform owner outside the tenant. The two original host events must match their IDs, tenant, actors, resource and timestamps. The subscription creation timestamp reflects the first transaction start and can precede the application approval time.
3. Expect one application, two events, one visible sellable plan with all 52 fields unchanged since submission, and one unmodified manual trial still in its original period at the cutoff. Check the exact interval against the supplied duration. Stop on a second normalized plan code, provider link, pending change, charge, usage, filtered table, contradictory actor or missing event. Reconcile again after restore and after any new capture. Never silently refresh the review.
4. No request, audit, grant, subscription or notification is written. A mismatch requires a separate investigation. The check cannot prove earlier ownership or terms acceptance. Native `TrialRequest` represents a local decision and cannot preserve the original subscription ID and both period boundaries. A separate inactive historical mapping and independent authority review are required before any target import. Leave pending and rejected paths unchanged.

## Billing hidden legacy plan catalog v1

Run `python -m scripts.independence.test_billing_plan_seed` with the shared and Billing backends and loopback PostgreSQL tools. The source fixture uses the host BillingPlan schema in apps/backend/app/models/billing.py and DEFAULT_PLANS from the Billing package. The standalone model in products/billing/backend/src/ithute_billing/models.py owns the destination. A plan is global reference data. This batch creates no tenant ownership, subscription, entitlement, invoice or payment. Keep the product offline and do not run default plan creation before import.

1. Approve a nonempty set of unique original UUID and code pairs on a trusted frozen source. Only known legacy codes in the legacy state, hidden from customers with no retirement date, are supported. Retain the exact active flag. Never convert current commercial plans into legacy rows to pass a check.
2. Use `billing_plan_seed.snapshot(source, pairs)` on the offline copy. It reads the 52 allowlisted fields in a read-only repeatable-read transaction. A missing ID, normalized code collision, invalid amount, unknown state or schema drift stops the batch. Original IDs, lifecycle, prices in minor units, optional annual prices, metering flags, quotas, descriptions, support terms, visibility and timestamps must match.
3. Have a separate reviewer reconcile the complete snapshot and approve its `approval()` digest privately. This binds the ordered typed fields and version to the review. It cannot authenticate the source or reviewer. Keep the original approval separate from the candidate. Read the frozen source again and abort if the digest changed. No automatic refresh of approvals.
4. Inside a caller-owned transaction on the dedicated Billing deployment, run `stage(db, batch, approved_digest)` to review matched and missing counts. Repeat with `apply=True` only in the isolated rehearsal. A table write lock serializes imports with other writers. The module inserts missing records in a savepoint and reconciles every field. Mismatched terms, ID or code stop the batch. Roll back the outer transaction on discrepancies. After commit, recover into a clean database and reconcile the same approved digest. Do not remove conflicting records.
5. The disposable test selected two plans, restored all 104 values and verified the public query stayed empty. Concurrent identical requests inserted two rows once. Negative cases included wrong product, edited prices, duplicate scope, rejected fields, changed column types and nullability, failed constraints, rollback and replay. The independent host fixture originally omitted the required timestamps' non-null constraints. The schema check rejected it. The corrected fixture includes both constraints and a dedicated mismatch test.

### Billing schema and conflict checks

The v1 reader pins each ordinary PostgreSQL table inside the transaction. It requires an immediate primary key on ID and a valid, immediate, full unique index on code. A partial index covering only visible plans leaves hidden codes unprotected. The reader also rejects inheritance, partitions, row-level security, rewrite rules and user triggers pending a separate review. Do not disable existing protections to pass this rehearsal. Use a reviewed offline fixture that satisfies the contract. Exact codes must match. The lookup checks for collisions ignoring case and surrounding ASCII whitespace.

The disposable test removes the source primary key and substitutes a partial target index in separate negative cases. It also exercises a padded uppercase code, row filtering, an insert rule and a trigger. The target remains unchanged on rejection. These checks supplement the 52-field comparison. They do not certify a source or approve tenant relationships.

## Keeping the product fixed through commit

An existing deployment row can be locked while another transaction adds a second product. Before looking up any owners, the organisation, hidden plan, delivery and three Customer Operations importers now validate the deployment table and require the single expected product. Apply takes SHARE ROW EXCLUSIVE until the caller finishes. Preview checks the schema but does not reserve it for a later write. Keep the target offline and finish each transaction promptly.

The customer importers also check keys, audit visibility, declared dependencies and incoming references under lock. A ticket with an existing product context cannot be matched by the unlinked thread format. Reconcile those links separately. Run the six modules with `python -m scripts.independence.test_NAME_seed` replacing NAME with organisation, billing_plan, delivery, customer_profile, application and support_thread. The producer never runs on startup.

## Transaction requirements for every v1 import

Use a separate, frozen source for each rehearsal, including the directory and Office owner projections. The source connection must enter a read-only REPEATABLE READ transaction and verify both settings before reading evidence. Disable driver autocommit on both sides. Use a caller-managed READ COMMITTED transaction on the disposable target. A transaction holding an earlier snapshot could report that an organisation remains inactive even after a second writer activated it. The rehearsals reject that configuration during preview and apply. The target rule applies to previews too. Recheck activation, account roles and approved identifiers in the transaction that performs the insert. Discard the preview if another writer changes ownership or a normalized code. Pause application writers throughout. These guards do not prove that separate databases share a coordinated snapshot.

## Billing unbilled usage history v1

Run `python -m scripts.independence.test_usage_history_seed` explicitly with the shared and Billing backends, SQLAlchemy, psycopg and local PostgreSQL tools. Only synthetic, disposable data participates. This is an independent case for a suspended organisation with no subscriptions or financial history. Never combine it with the closed subscription example.

1. Use a separately trusted frozen projection of the host's tenants, usage_snapshots and complete dependency keys in billing_invoices, billing_payment_events and tenant_subscriptions. Compare the host declaration in apps/backend/app/models/billing.py with the standalone UsageSnapshot. Keep all metrics local and private. Never project credential fields or provider payloads.
2. Supply a separately reviewed `HistoryV1` with original UUID, exact tenant name, aware cutoff and ordered immutable PeriodV1 records. Each holds the original snapshot UUID, product Usage, start, end and capture time. Require contiguous closed periods, increasing captures and an approved unrejected tenant suspended at capture. Preserve nine metrics exactly. Follow Billing._snapshot by mapping allocated_storage_bytes to storage_bytes without changing units. This rehearsal cannot establish past entitlement, meter accuracy or continuous suspension.
3. Rehearse the inactive organisation separately. Call `scripts.independence.usage_history_seed.stage(db, source, batch)` inside a caller-owned READ COMMITTED target transaction with parameters hidden on both engines. Even preview acquires relation locks. An earlier target snapshot could miss an activation committed before locking, so the rehearsal rejects it. Stop writers. Compare source and matched counts and investigate unknown dependencies, ownership drift, missing rows, identity collisions, financial links or a partial target. Only after review set `apply=True` on a disposable empty tenant history. Roll back the outer transaction to undo staging before commit. Never erase pre-existing rows.
4. The fixture checks exact replay, rollback after a late mismatch, a competing pair of writers, reader filtering, unexpected foreign keys, cross-tenant invoice references and restore into another disposable database. Confirm zero subscriptions, payment events and invoices and unchanged inactive status. The aggregate check sums fixture byte values to detect truncation. It is not a billable usage calculation.

## Billing closed manual subscription v1

Run `python -m scripts.independence.test_canceled_subscription_seed` with the shared and Billing backends and local PostgreSQL tools. This optional operator step never runs at startup. It uses one synthetic subscription, the first reference plan from DEFAULT_PLANS and a synthetic suspended tenant. Source relationships follow the host billing model in apps/backend/app/models/billing.py. The fixture projects only the relevant dependency keys of usage, invoices and payment events. The host requires tenant IDs for usage and invoices. Deliberately malformed projections exercise rejection if that guarantee is lost.

1. Use an independently trusted, frozen, non-production extract with complete dependency coverage. Keep all identities and approval material private. Supply a `ClosedV1` with the original subscription, tenant and plan UUIDs, exact tenant name, plan code, separately approved single-plan CatalogV1 digest, period start and end, creation, update and capture timestamps. Use aware times and private engines with parameters hidden. Never infer ownership from names.
2. First rehearse the Billing directory and hidden plan steps. The original organisation must have been approved by subscription creation and remain unrejected in the source and identical but inactive in the target. Both snapshots must match the 52-field plan approval. Only an ended, cancelled manual subscription with no pending or base plan, provider IDs, grace dates, arrears or scheduled cancellation qualifies. Tenant usage, invoice links, payments, unassigned usage, invoices or payment events, or unknown subscription foreign keys block the operation. No provider identifiers are returned.
3. Use `scripts.independence.canceled_subscription_seed.stage(db, source, approved)` inside the caller's target transaction. Review source, matched and inserted counts. Only explicit `apply=True` can insert. Both paths take locks on the offline target until transaction end. Roll back previews promptly. Conflict or failed reconciliation aborts the savepoint. Roll back the outer transaction or discard the disposable database and restore its verified backup after commit.
4. Verify the same IDs, all 17 fields, inactive organisation, denial of new resources and exact replay after restore. This narrow case does not establish source authority or history completeness. Do not use it for active subscriptions, commercial plan changes, billing operations or customer activation.

## Billing closed subscription and usage v2

Run `python -m scripts.independence.test_canceled_subscription_seed` for both the subscription-only v1 and paired v2 rehearsals. Run `python -m scripts.independence.test_usage_history_seed` to check standalone usage v1. The modules use synthetic records in disposable PostgreSQL databases. No service startup imports data.

The original usage table has no subscription reference. Require an independent reviewer to explicitly associate both original IDs and approve the meter readings. Matching dates alone cannot establish authority. Keep that evidence outside source control.

1. Use the directory and hidden plan rehearsals first. Require one suspended source organisation with unchanged approval, its matching inactive Billing target and the approved plan digest. Keep the source offline and frozen. Take and test a separate target backup before the rehearsal.
2. Construct `closed_usage_seed.ClosedUsageV2` from the reviewed `ClosedV1` and `HistoryV1` records. Require equal organisation IDs, names and cutoffs. The only reading must span the entire final period of the cancelled manual subscription. Its cancellation record must have been updated at or after period end.
3. Call `closed_usage_seed.stage(db, source, approval)` in a caller-owned read-committed transaction. Check for two source rows, zero or two matches and zero inserts. Both v1 operations still reject mixed histories. Stop for partial copies, extra readings, local plan draft history, invoices linked by either ID even under another tenant, payment events or provider references.
4. Only in an isolated rehearsal, repeat with `apply=True`. The operation checks the frozen source again and locks the target dependencies. Expect two new rows or two matches on identical replay. Compare all values including IDs, times and counters. Confirm the directory remains inactive and mailbox access stays denied. Roll back the outer transaction on any mismatch.
5. A failed second insert or failed reconciliation rolls back both inserts to the savepoint. For post-commit recovery, restore the prior backup to another isolated database and reconcile it before retrying. Restore the completed rehearsal separately and require two matches and zero writes on replay. Never delete or overwrite existing rows to make an import pass.

Multi-period subscription pairings, partial periods, invoices, live meter provenance and all active entitlements still require separate mappings and review.

## Offline source checks for customer, order and project rehearsals

Check the database catalog in the same read-only, repeatable-read transaction as the source rows. The three Customer Operations fixtures and the Domains and Hosting rehearsals use `source_contract.require_keys` after taking access-share locks on their declared tables. Each requires a valid immediate primary key on id and its declared unique indexes and ownership links. Inheritance, partitions, rewrite rules, row security, missing keys and ambiguous parent relationships require separate review. A catalog check cannot establish that an export includes all historical records.

For Domains and Hosting, require the membership pair (tenant_id, user_id) to be unique and backed by validated links to the original user and tenant. Verify the same parents for the order or project creator, plus the Hosting terms acceptor. Require an inactive target subject with an empty permissions list. Reject an unexpected grant without modifying the account. The hosting project slug must be unique per tenant. Every one of the eleven known dependent tables needs exactly one validated project_id reference to hosting_projects.id. Reject other incoming project references, including a second copy of an otherwise valid link. Review independent source provenance and any undeclared external dependencies before considering a future migration.

## Domains closed registration history v1

Run `python -m scripts.independence.test_domain_order_seed` from the repository root with the shared and Domains backends, psycopg and local PostgreSQL utilities. It creates throwaway loopback databases. The fixture uses the manual provider and disposable.invalid from scripts/regression/domains.py. The host fields come from apps/backend/app/models/commercial_platform.py and entities.py. The destination is the standalone Domains storage model.

1. Review one original order ID, tenant ID and name, creator and membership UUIDs, canonical ASCII domain, years, terminal status and zoned creation time. Keep the manifest and frozen source separate from the repository. Review complete ownership history independently. Current membership alone cannot prove historical authority.
2. In scripts.independence.domain_order_seed, `snapshot(source, approved)` reads only the allowlisted columns in a read-only repeatable-read transaction. The company must have been approved by the order date. The active creator and membership must predate or match it. Only an unambiguous failed or canceled manual registration without reseller, external reference or response is eligible. Recheck the frozen source and review any change. No provider payloads, credentials or DNS challenge data are selected.
3. Provision a separate offline Domains deployment, inactive organisation, matching Domains tenant account and inactive local subject without permissions under independently reviewed mappings. This importer creates none of those. Use `stage(db, batch, approved)` inside a caller-owned transaction to compare counts. Before applying in a disposable rehearsal, require an independent operator UUID, explicit `apply=True` and the same reviewed manifest. The operator identity comes from the trusted caller.
4. The original ID, owner, date, status and registration terms must reconcile. One audit record ties the import to the membership. Exact replay inserts nothing. A missing or conflicting audit, competing registration or mismatched target stops the operation. A savepoint pairs both inserts. Roll back on discrepancy. Restore the disposable backup to a clean target and repeat reconciliation. A new registrar receipt must fail to reopen the closed row.

No claim, approval, membership, licence, registrar action or zone record is created. The recheck covers a single order and its provenance. It does not resolve changes after a snapshot, prove external ownership or authorise a migration.

### Complete closed registration history v1

Run `python -m scripts.independence.test_domain_order_seed` for the single order and grouped exercises. The group covers a dedicated tenant whose entire captured order history consists of closed manual registrations by one creator under one membership. Supply a separately reviewed `RegistrationHistoryV1` containing an ordered tuple of unique `ClosedOrderV1` records. Retain that manifest independently. No provider receives an order.

1. Use `snapshot_history(source, approved)` on a frozen disposable copy. The full tenant order count and every approved ID must reconcile in the same read-only snapshot. Any extra, missing, open, externally referenced or unapproved row blocks capture. Each canonical domain may appear only once.
2. Preview with `stage_history(db, batch, approved)` inside a caller-owned transaction. Use only an empty order history or an exact replay on an isolated destination. Every order requires the same original inactive owner mapping and its own seed audit. A different action on the same resource, a nil actor, split operator identities or a stray seed audit requires investigation. Preserve existing rows and stop on any discrepancy.
3. In a separate rehearsal transaction pass `apply=True` and an independent `operator` UUID. The same offline locks and eligibility checks apply. A group savepoint protects the first insert if a later order or audit fails. Roll back the outer transaction on error. Reconcile all IDs, values and audit counts again after restore. The module never commits.

The fixture covers one canceled and one failed registration. Partial target histories cannot be topped up with this operation. Membership chronology, operator provenance, completeness of the original extract and changes after capture still require independent review. Multiple creators, repeat registrations of one name, renewals, transfers, reseller and external histories remain outside this path.

### Complete closed registration history v2

Use the same command as v1 with the Identity backend installed for its local permission policy. This separate manifest covers at least two creators in one complete tenant inventory. It excludes all registrations except canceled or failed, unfulfilled manual orders on distinct synthetic names. It never grants a role, activates an account or contacts a registrar.

1. Retain an independently approved `RegistrationHistoryV2` with the ordered `ClosedOrderV1` tuple, exactly one `RegistrationCreatorV2` per creator, tenant approval time, capture time and an operator UUID distinct from every creator. Record the source user and membership IDs, role, user creation and join times. Require unique memberships and timezone-aware times. Membership must follow or coincide with user creation and tenant approval, and precede or coincide with each associated order. Capture cannot precede any order.
2. Run `snapshot_history(source, approved)` on the frozen synthetic copy. The membership must match the tenant and creator, be active and carry the approved role with `dns.manage`. A role change blocks capture even if both roles have that permission. Compare the entire inventory to the approved tuple. A current role alone cannot establish the role held when an order was created.
3. Preview `stage_history(db, batch, approved)` in a caller-owned transaction. Verify one inactive local mapping without permissions for each creator. To rehearse insertion explicitly supply `apply=True` and the approved operator. Each `seed.domain.closed.v2` audit binds its creator, membership, role and chronology. Reconcile the full group after restore. Reject partial inventories, changed audits, a different operator or a v1 replay. Roll back the caller transaction on discrepancy.

The three-order fixture exercises repeated use of one creator, a second creator, conflicting role evidence, two simultaneous imports, caller rollback and failure of the second audit. Separate historical role changes, repeat registrations of one name, independently authenticated source inventories and ownership transfers still require review.

### Customer cancellations v3

Run `python -m scripts.independence.test_domain_order_seed` with the shared, Identity and Domains packages and disposable PostgreSQL. The additional rehearsal covers an entire tenant inventory of self-canceled manual registrations. It keeps the duplicate checks for v1 and v2 unchanged.

1. Review a `CanceledHistoryV3` in `scripts.independence.domain_cancellation_seed`. Pair the complete inactive [member directory](#inactive-member-mappings-v1) with the ordered `CancellationV3` records. Each holds the original order, creation and cancellation audit IDs, cancellation transaction time and the UTC cancellation time. The creator must have joined before or at creation and have the reviewed `dns.manage` role at capture. The same person must have canceled. The creation audit uses the order transaction time. The cancellation transaction must be later and its recorded response time must precede any next attempt for that name. Equal or overlapping times stop the rehearsal.
2. Preview `stage_cancellations(db, source, approved)` in a caller-owned read-committed transaction. The frozen source checks the exact creation metadata, empty cancel metadata and customer cancellation response from the [host routes](../../apps/backend/app/api/v1/domain_orders.py). Provider references, unexpected audit dependencies, unresolved states, unrelated actors and extra events on an order block import. Do not infer closure from a status or a later order. No raw response is copied.
3. Use a separate disposable target with the reviewed directory already staged, a single inactive organisation, one matching Domains account and no claims. Supply `apply=True` with the independent reviewed `operator` only in the explicit rehearsal. Require empty order and audit stores or a complete matching replay. Preserve order and receipt IDs, times and actors under separate `seed.domain.create.v3` and `seed.domain.cancel.v3` actions. Each receipt records the operator and binds the entire batch and directory. The savepoint protects the group. Roll back on any discrepancy and compare every record after restore. This operation never commits, activates an account, publishes a record or submits an order.

The synthetic case expects three cancellations and six audit records, with two creators using one name in sequence. Transaction timestamps alone cannot prove commit ordering. Independent chronology, historical membership, issuer trust and source completeness still need review. Exclude mixed outcomes, cancellations by another member, open orders, provider activity, renewal and transfer history.

## Order and project target checks

Run `python -m scripts.independence.test_domain_order_seed` and `python -m scripts.independence.test_hosting_project_seed` separately. Use disposable PostgreSQL with the corresponding product and shared packages. Do not point these tests at a running installation.

Check the product identity first, then the organisation, login and local account mappings. Both rehearsals verify their declared primary and unique keys and require unfiltered ownership tables. Apply takes PostgreSQL SHARE ROW EXCLUSIVE locks on those four tables until the caller finishes. This blocks another product insert even when no existing row changes. Use a disposable offline destination only. A preview takes weaker locks and cannot authorise a later apply.

Both rehearsals require a complete view of the product history and audit tables. Hosting also checks the database table. Before matching rows, compare primary keys, required uniqueness and all incoming and outgoing foreign keys with the product schema. Reject row security, inheritance, rewrite rules and custom triggers on these tables. In particular, Hosting requires the validated tenant and project pair in order. A new inbound reference to a source domain order requires separate mapping before any extract. These checks cannot discover undeclared references or prove the original operator's authority.

Preview takes access share locks. Apply excludes competing writers on these tables until the caller ends the transaction. The explicit table lock wait is capped at five seconds or the caller's shorter timeout. On conflict, roll back the outer transaction and review the dependency inventory and approved manifest before retrying. Keep the target isolated. Do not remove existing constraints, filters or triggers to make the check pass.

## Hosting suspended project v1

Run `python -m scripts.independence.test_hosting_project_seed` in a disposable Python environment with the shared, Identity and Hosting backends, psycopg and PostgreSQL tools. The fixture uses the standalone project columns, current hosting rules version and the static app defaults from scripts/regression/hosting.py. It models a suspended project after placement has been removed. This synthetic case establishes no real inventory count.

1. Independently verify the frozen host schema, original project UUID, tenant UUID and name, original creator and membership, terms acceptance, timestamps and approved resource limits. The creator must also be the recorded terms acceptor. Active membership alone cannot prove authority at the time. Keep the reviewed manifest outside the repository.
2. Use `scripts.independence.hosting_project_seed.snapshot` on the trusted offline source. It checks public.hosting_projects against tenants, users and tenant_memberships in a read-only repeatable-read transaction. It rejects non-suspended projects, unexpected rules, attached nodes, domains, hostnames, repositories, custom branches, commands, images, non-default health paths and automatic failover. It checks the foreign key inventory against the host hosting, hosting_operations, hosting_builds, shared_hosting and hosting_webhooks models. A missing, extra or row-filtered dependency relation requires review.
3. A reference from any reservation, environment variable, deployment, project operation, provisioning workflow, failover attempt, database, credential, source, build or source webhook excludes the project. Only existence is checked. No payload or credential is exported. Independently review relationships outside these declared foreign keys, including historical and external links.
4. Use `stage(db, batch, approved)` for a dry run with an explicit transaction, a dedicated Hosting target, matching inactive organisation, Hosting account and inactive creator mapping without permissions. Application requires `apply=True` and a separate operator UUID. It locks the staging dependencies and inserts the original project plus one provenance event in a savepoint. The caller owns commit or rollback. Conflict or incomplete evidence requires investigation. Never allow writes to a live target.
5. The rehearsal checks rollback after an audit error, concurrent replay, conflicting IDs and fields, inactive mappings, wrong product rejection and complete table comparison after a dump and restore. The project remains suspended. Its storage is still metered, so keep billing and provisioning offline and review quota effects separately. Rehearse rollback by discarding the isolated target or returning to its verified pre-import snapshot. Do not remove individual records from an existing installation.

## Hosting suspended inventory v2

Run `python -m scripts.independence.test_hosting_project_seed` with the Hosting, Identity and shared backends and the disposable PostgreSQL setup. This test also runs v1. The Identity package supplies the legacy permission policy locally. No running Identity, Billing or host service is required.

1. Keep a separately reviewed `hosting_capacity_seed.SuspendedInventoryV2` outside source control. Include the complete tuple of v1 projects for one tenant and creator, a capture time, a separate operator UUID and a `CapacityV2` projection. Retain the subscription and plan IDs, plan code, period, update times, five resource limits, creator, membership, role and join time. Review the original inventory and the operator's authority independently.
2. Call `snapshot_inventory(source, approved)` on a frozen synthetic copy. The snapshot joins public.tenant_subscriptions to public.billing_plans using the fields in apps/backend/app/models/billing.py. Require an active manual subscription, an active plan without metered overages, no pending or base plan, cancellation, overdue state or provider references. Check the original membership for hosting.manage and the same terms acceptor on every row. Creation must follow or coincide with membership, period start and both update times. All projects must have been updated by capture, strictly before the period ends.
3. Reconcile the complete project count before eligibility filters. Reject duplicate IDs or slugs, any v1 dependency, excess aggregate storage or count, and excess per-project memory, CPU or process limits. The 1,024 MB and 512 MB fixtures fit the 1,536 MB allowance together. Either alone could fit the rejected 1,535 MB limit.
4. In a separate read-committed target transaction preview `stage_inventory(db, batch, approved)`. Require the inactive v1 ownership mappings, no database or source records for this tenant, and either an empty project inventory or a complete exact replay. Check the source again before applying. For a disposable write supply `apply=True` and the approved `operator`. Expect one `seed.hosting.suspended.v2` audit per project with the capacity evidence. Reject changed roles, limits, actors, partial restores or v1 receipts. The group savepoint protects earlier inserts. The caller owns rollback and commit.
5. Reconcile the original IDs, total storage, suspended state, inactive permissions and audit history after restore. Replay must insert zero rows. No subscription, entitlement, payment, node or provider request is created. The fixture cannot prove independent capture, past permission changes or current authority to place a project. Keep the target disconnected.

## Hosting suspended inventory v3

Run `python -m scripts.independence.test_hosting_project_seed`. The v1 and v2 checks still run. This version covers a single tenant with at least two creators, one unchanged manual plan, and only suspended, unplaced projects.

1. Independently review the [inactive roster](#inactive-member-mappings-v1), the existing v2 capacity for one creator, and every v1 project. Keep the original tenant, membership, user and project IDs. Stage the inactive organisation and complete inactive roster in a disposable Hosting store. The tenant account must already exist. No login is activated.
2. Build `hosting_capacity_seed.SuspendedInventoryV3(capacity, projects, roster)`. Review one cutoff and an operator independent of every member. Each creator must have the original active membership, hosting management permission and matching terms acceptance. Check count and storage across the whole tenant and all per-project limits. Keep v1 dependency exclusions in force.
3. Preview with `stage_rostered_inventory(db, source, approved)` in a caller-owned target transaction. The source reads the full roster, plan and projects in one frozen snapshot. Verify the inactive placeholders, permissions and staging receipts even on replay. Do not substitute the single-creator importer after a rejection.
4. In disposable fixtures only, repeat with `apply=True` and the reviewed `operator`. Verify a complete insert or an exact replay. Each `seed.hosting.suspended.v3` audit binds the creator to the reviewed inventory and roster. The digest checks consistency and cannot authenticate the approval. Roll back the entire group on any discrepancy.
5. Restore and check both project owners, inactive accounts, original IDs, storage, audit actors and zero replay inserts. Confirm that the suspended project still refuses edits or attachment. The fixture uses two creators and 1,536 MB in total. No project placement, activation, billing or provider request is authorised.

## Office retained versions v1

Run `python -m scripts.independence.test_office_seed` with Office, the shared backend, cryptography, psycopg and local PostgreSQL tools. The fixture creates dedicated disposable databases and generates its own encryption material. No account, key, credentials or file contents are exported. There is no startup import.

1. The source contract comes from `apps/backend/alembic/versions/0107_office_cloud.py`. Use only a separately trusted, frozen, Office-only extract of public.imail_office_versions. Never pass a combined platform database. Hosted Office resolves an opaque scope from a mailbox identifier. See the host office_cloud API and iMail's identity/office.py and persistence/repositories.py. The version table does not contain a tenant or a foreign key establishing ownership. Identical address text is insufficient evidence.
2. Independently attest the tenant, mailbox, unchanged source and destination owner scopes, document IDs, kinds and latest revision numbers. Provide the ordered inputs outside Git as a LibraryV1 manifest and an immutable tuple of (source scope, destination scope, address) approvals. The rehearsal rejects missing, repeated or remapped scopes. It cannot authenticate these approvals. External mailbox identity changes, key rotation and scope translation have no approved mapping.
3. Use `scripts.independence.office_seed.stage(db, source, approved, bindings, decrypt)` in a caller-owned transaction. Both engines must hide parameters. Supply a target decryptor separately. No key is derived from the source. The read-only source stream must have the exact retained history, up to five versions per document, and every title and canonical page payload must reopen and validate. No conversion or re-encryption occurs. A malformed document stops the batch.
4. Rehearse only on a fresh dedicated target or an exact existing copy. Apply requires explicit `apply=True` and takes a table lock for the transaction. Reconcile source, matched and inserted counts. An existing partial or conflicting library stops the operation without replacing rows. On failure roll back the whole caller transaction. After a disposable commit, compare the frozen stores and reopen every expected version using the independent Office check. For reversal discard the staging database or restore its verified pre-import backup.
5. The fixture creates seven Word revisions and one spreadsheet revision with a reused document ID under a second owner. Only six revisions are retained. It checks a late mismatch, rollback, a two-writer replay, content conflict, ownership and schema refusals, backup restore and exact second replay. No authority to migrate follows from a successful rehearsal.

### Office key change rehearsal

Run `python -m scripts.independence.test_office_seed` with disposable PostgreSQL and synthetic keys. The original unchanged-key rehearsal still runs. The added case covers two owners, a shared document ID in different scopes and seven retained DOCX, XLSX and PPTX revisions.

1. Use an isolated, reviewed Office-only extract and a second empty Office database. Require a separately retained `SealedLibraryV1` and exact owner bindings. Only use ephemeral Fernet objects in this exercise. No application startup or service endpoint runs this operation.
2. In a caller-owned read-committed transaction, call `office_rotation.rehearse(db, source, approved, bindings, old, new)`. The default dry run validates the frozen history, performs per-field checks with both codecs and writes nothing. Reject the same key, a wrong reader, an owner remap, a stale seal or partial target.
3. With `apply=True`, the rehearsal locks the destination and inserts new ciphertext only into an empty store. It compares the restored title and page bytes with the source and verifies owner, ID, revision, document type and creation time. The old codec must reject the new fields and the new codec must reject the original fields. A failure rolls all inserts back to the savepoint. The caller must roll back the transaction if any check is in doubt.
4. Keep the returned candidate seal private. It identifies the proposed ciphertext and cannot prove the origin of the source or the identity of a reviewer. Review the result separately before retaining that seal for replay. A populated target requires an exact `replay` seal and matching content. A second concurrent writer without that seal must stop.
5. Restore the new copy into another disposable database and use `verify_restore` with the retained seal. Reopen every retained revision with the new codec and repeat the sealed comparison. Preserve the original backup and its separate key. A rollback uses the unchanged original in isolation. No real key has been replaced or retired.

Keep external custody, delegated access, historic key versions and independent restore approval open. Never store keys, addresses, plaintext or a private manifest in the repository.

### Hosted Office key change with authority review

Run `python -m scripts.independence.test_office_hosted_seed` for the disposable two-tenant exercise. The two owners share a presentation ID but have different document contents. One approval uses a single tenant administrator. The other uses different DNS and mailbox administrators.

1. Use five separately named disposable databases for the sealed versions, authority projection, source directory, destination directory and empty Office target. Use the unchanged owner scopes and the exact review cutoff. Keep all evidence and both ephemeral keys outside source control.
2. Call `office_authority_seed.rotate_authorized(db, source, seal, records, before, after, old, new, authority=authority, captured=captured)` inside a caller-owned transaction. The default preview checks version chronology, creator roles, verified domains and active internal mailbox identities before decoding. It writes nothing. An ineligible relationship stops the entire rehearsal.
3. Repeat with `apply=True` only on the empty test target. Compare the source and inserted counts. Roll back on any discrepancy. A competing writer without a separately retained approval must stop. The returned `HostedRotationV1` candidate binds both seals, the reviewed records and the cutoff. Keep the candidate private and review independently before trusting it.
4. Restore the encrypted target into another disposable store. Check the replacement seal with `verify_restore` and repeat with `replay=retained`. Revalidate both directories and the authority projection. Require all revisions matched and no insertions. A bare replacement seal or changed review is insufficient.
5. In the restored copy only, reopen both presentations. Save an edit and retry it after a simulated lost reply. Check that a stale write and a write using the other mailbox fail, and that replay of the old rotation refuses the now changed copy. Verify both original pages and the new revision. Never replay over newer operator work.

This covers synthetic unchanged-scope snapshots. The approvals cannot establish historical delegation, independent key custody, capture provenance or continuity after capture. Keep those reviews open.

### Office history evidence for staging

For strict staging, pass `SealedLibraryV1(library, digest)` in place of the heads-only approval. Obtain the digest at the trusted backup boundary using `history_digest(library, rows)`. Record it outside the extract, Git and routine logs. The original LibraryV1 interface remains available for compatibility. It cannot detect identical ciphertext substitutions in both stores.

The versioned SHA-256 input begins with the ASCII line `ithute.office.history.v1` terminated by LF. Append one LF-terminated compact ASCII-escaped JSON array per retained revision in ascending C order of owner and document, then numeric revision. Fields are owner, document, revision, kind, creation time in UTC with six fractional digits and +00:00, encrypted title and encrypted payload. Exact retention, row order and aware timestamps are required. Staging verifies the entire stream before decryption or a target insert, then rereads the same snapshot. No decoder runs if the digest is wrong. Test the documented format using the fixed vector in test_recovery.py.

### Hosted Office mailbox evidence v1

Run `python -m scripts.independence.test_office_hosted_seed` with the local iMail and Office packages and the dependencies above. This optional offline check adds no runtime dependency. It does not import mailboxes or grant access.

1. Require independent approval of the hosted mailbox UUID, tenant, domain, creator UUID and canonical lower-case ASCII address. Supply one private `HostedOwnerV1` per distinct owner. Use an independently retained `SealedLibraryV1` for the Office history. The operator must verify both sources of approval and their common capture boundary.
2. Provide two separately named frozen identity projections for the approved source and destination mailboxes. Each database has only public.mailboxes in the public table list. Preserve the eight non-null iMail fields `id`, `tenant_id`, `domain_id`, `created_by_user_id`, `local_part`, `address`, `status` and `storage_type`. Preserve the id primary key and unique address and (domain_id, local_part) keys. Exclude all other fields, credentials and messages. Only active internal hosted identities with unchanged IDs qualify. Use private engines with SQL parameter logging disabled.
3. In a caller-owned staging transaction use `scripts.independence.office_hosted_seed.stage_hosted(db, source, seal, approved, before, after, decrypt)`. Here source is the dedicated Office extract, approved is the immutable tuple of owners, and before and after are the mailbox projections. The scope must agree with the hosted mailbox UUID using iMail's existing derivation. Confirm both read-only inventories and all sealed history before decoding. Review preview counts, then supply `apply=True` explicitly. Use the same rollback and backup procedure as Office v1. Replay repeats all checks.
4. The fixture tests the scope against the iMail repository, reuses one presentation ID across two tenants and reopens distinct content after restore. It checks rollback, concurrent import, replay, missing and extra rows, mismatched relationships, inactive or external mailboxes, row filtering, unexpected fields and missing uniqueness. This only compares supplied snapshots. It cannot establish their authority, detect later changes or support remapped scopes.

### Hosted Office authority projection v1

Run `python -m scripts.independence.test_office_hosted_seed`. This additional optional rehearsal tests an unchanged hosted mailbox whose domain and mailbox were created by the same active tenant administrator. It requires a third, independently supplied relationship snapshot alongside the two directory projections. Use only dedicated, frozen synthetic projections. No identity, credential, mail or access record is imported.

1. Project the exact fields listed in `scripts/independence/office_authority_seed.py` from the model contracts in apps/backend/app/models/entities.py, domains.py and mail.py. Preserve tenant, user, membership, domain and mailbox UUIDs, unique keys and parent links. Provide no extra tables, columns or unapproved rows. Maintain an independently reviewed AuthorityV1 per hosted mailbox. The tenant must remain active and unrejected, the user active and the domain verified and mail-enabled.
2. In the caller's private staging transaction use `stage_authorized(db, source, seal, records, before, after, decrypt, authority=projection, captured=cutoff)`. Supply an immutable tuple of approvals and an aware capture timestamp. Tenant approval and user creation must precede or coincide with membership. Domain creation, ownership verification and mailbox creation must follow in order. Every retained revision must fall between mailbox creation and capture.
3. Review counts, then explicitly request `apply=True` on the disposable target. The complete sealed history and both directory checks still run before decoding. Repeat after rollback, competing import and restore. Hold on any mismatch. Never infer a missing membership or substitute a new owner. Same-tenant role history, later changes and independent source provenance still need external review.

### Office separate domain and mailbox creators v2

Run `python -m scripts.independence.test_office_hosted_seed` with the Identity policy package available on the offline rehearsal path. The host domain route checks `dns.manage` and the mailbox route checks `mail.manage`. Their legacy permissions resolve through `apps/backend/app/core/rbac.py` to `products/identity/backend/src/ithute_identity/policy.py`. This check adds no Identity dependency to the running Office product.

Use `SplitAuthorityV2` only with different creators and separate `CreatorV2` records for both. Retain each original user, membership ID, exact role, creation time and joining time. The mailbox creator must match the approved mailbox owner projection. Both active memberships must belong to the approved tenant. Each user must have joined by the corresponding action, after user creation and tenant approval. A domain must be verified before the mailbox is created. Any role substitution requires new review, even one with equivalent permission. Never copy a legacy role into product grants.

The fixture combines a DNS administrator and a mail administrator on one tenant with the original single administrator on another. It exercises invalid subjects, insufficient roles, grant drift before decryption, rollback, two competing imports and comparison against the restored ciphertext. It does not prove historical permission changes, delegated reseller rights, past entitlements or custody of the encryption key.

## Business Documents delivery notes v1

Run `python -m scripts.independence.test_delivery_seed` with the shared and Business Documents packages, document engine, cryptography, httpx, psycopg and PostgreSQL tools. The fixture generates its own keys and data. No provider, startup hook, export utility or external database configuration is involved.

1. Only a frozen, separately approved delivery-only extract matching the dedicated `business_documents` schema in the product's storage module is eligible. Never point the rehearsal at a running database or the combined host. Use separate database names with parameter logging disabled. Verify the issuer independently before constructing a manifest. A matching company name or email cannot establish ownership.
2. Supply a private `DeliveryV1` approval outside Git. Pin the tenant UUID, company, subject, mailbox UUID and address, issue year, original DLV series counter and one to 100 distinct triples of document UUID, saved-event UUID and reference sequence. Obtain the SHA-256 fingerprint from the separately reviewed snapshot. The `fingerprint` helper encodes arrays of series, archive and activity rows in that order, each sorted by primary key, as compact key-sorted JSON with UUID strings and UTC timestamps. It binds ciphertext and original timestamps. The digest does not authenticate the reviewer or prove that an extract is complete.
3. The original owner must be active in the frozen extract. Pre-provision one identical but inactive target owner, an inactive matching organisation and an inactive subject with no grants in the correct product. The operator supplies the trusted destination decoder. Only canonical, unlinked revision-one delivery notes with matching company, issue year, encrypted caption, payload and owner-authored save event qualify. Preserve unused reservations up to the approved counter. No inference from the largest surviving note, renumbering, key transfer, activation or access changes.
4. In a caller-owned transaction, `stage(db, source, approved, decrypt)` checks a read-only source and compares an empty or exactly matching destination. Only `apply=True` inserts. A savepoint covers the series, ciphertext and activity and verifies every stored value. Counts refer to notes. Reject partial targets and mismatches instead of merging. Roll back the outer transaction before commit or discard the disposable destination and restore the last verified copy afterwards. Never delete or rewrite history to force a match.
5. The fixture stages notes 1 and 3 with counter 4, races two writers, injects a late activity failure and checks replay against a separate restore. A simulated writer still cannot open the inactive owner. A rolled-back engine allocation verifies number 5. This does not establish live source provenance, production key custody, a general issuer mapping or support for mixed archives.

## iMail hosted Maildir v1

Run `python -m scripts.independence.test_maildir_seed` from the repository root with the independent iMail backend and its dependencies, SQLAlchemy, psycopg and disposable PostgreSQL tools. No Office installation is required. Run the iMail backend tests separately. This rehearsal uses a private temporary home and synthetic fixtures only. Never point a mail daemon or delivery worker at the home.

1. Require a separately approved capture UUID and the same tenant, domain, creator, mailbox UUIDs and canonical address. Check the eight-column mailbox projection described above on two distinct, frozen stores before each pass. This mapping covers one active, internal mailbox per projection. It reads no login secrets and creates no accounts. No forwarding, external accounts, shared mailboxes or owner changes.
2. Use an independently retained `MaildirV1` inventory of original relative names, byte lengths, nanosecond modification times and SHA-256 digests, including a UID list for every message folder. Preserve the inbox, reviewed Maildir++ folders, flags and metadata. This inventory must come from a quiescent source. Do not derive approval from the copy under review. Use a separately protected archive key and bind each entry to `manifest.identity(item)`. A legacy path-only archive does not establish ownership.
3. Enter `scripts.independence.maildir_seed.rehearsal(manifest, approval, before, after)`. Supply only sealed entries to the yielded stage function. Preview first and compare the counts. Pass a fresh iterator with `apply=True` for a disposable replay. The trial checks the entire temporary copy before making it visible. A competing caller in the same trial observes an exact replay. Partial, aliased, foreign or conflicting content is rejected without repair. No operator-supplied target path is accepted. Leaving the context discards the temporary home. Re-validate before any separate read-only reopen because even a read can change provider indexes.
4. The synthetic exercise cannot prove that the source was complete, that the approvals are independently trusted, that the encryption key will be recoverable or that another mail server will interpret the same metadata. External attachment storage, queue outcomes and linked accounts remain separate.

### One tenant with multiple approved Maildirs

The separate `maildir_group_seed.ReviewV1` path covers an exact set of active internal mailboxes in a single tenant. Use `python -m scripts.independence.test_maildir_group_seed` for a disposable rehearsal. The single-mailbox API is unchanged.

1. Retain independent approvals for each mailbox, original capture UUID and file inventory. Approve a timezone-aware cutoff for the group. A file timestamp even one nanosecond later must stop the check. Older timestamps alone cannot establish ownership.
2. Use two separate frozen mailbox directories with the eight permitted fields, plus the independent five-table [authority projection](#hosted-office-authority-projection-v1) used for Office. Supply the complete tenant, membership, user, domain and mailbox relationships. Check that capture time follows approval, membership, domain verification and mailbox creation. The basic path has no Office or Identity runtime dependency. Split creators require the reviewed legacy role policy for validation.
3. Enter `maildir_group_seed.rehearsal(review, before, after, authority)`. Call the yielded function with a tuple of `ArchiveV1` values keyed by mailbox UUID, each with its archive codec and a fresh iterable of sealed entries. Preview first. Compare the complete inventory and aggregate counts. An explicit `apply=True` exposes private temporary homes only after every mailbox and both sets of relationship checks pass. Conflicts during a first attempt discard the entire trial. A replay must match and cannot repair a changed home. Exit the context on any discrepancy. Exiting discards every temporary home.
4. The lock serialises callers within one rehearsal. Keep all input snapshots frozen and stop every outside writer. A change reverted between the two observations may escape detection. A previously returned path cannot be revoked by a later check. Never attach a service, mail transport or background worker. This does not establish historical authority, shared mailbox delegation, external attachment ownership or delivery.

## Accounting corporate chart v1

The host model in `apps/backend/app/models/general_ledger.py` uses a global chart keyed by code. No company column or source account UUID exists. A matching name or currency cannot establish ownership. Require an independently approved assignment of the complete source to one existing company, a stable UUID for each unchanged code, a review reference and a separately retained chart digest. Keep these materials private. Never generate new IDs on retry.

1. Rehearse with `python -m scripts.independence.test_accounting_chart_seed` from the repository root. Use the Accounting package, SQLAlchemy, psycopg and disposable PostgreSQL. This checks the frozen source and a restored projection of the account and audit tables. The configured company is a fixture reference only.
2. The offline adapter `scripts.independence.accounting_chart_seed.snapshot` checks an approved, ID-ordered `ChartSeedV1` against the full source. It preserves codes, names and kinds and refuses inactive, unmapped, mixed-currency, non-flat or incompatible catalogs. Any journal, posting, source link or posting policy stops this version. It never copies ledger entries or policy contents.
3. The independent Accounting module `persistence.chart_seed.stage` accepts a caller-owned maintenance transaction, the checked batch, the independent `ChartReviewV1` and a stable review UUID. Preview is the default. Apply is explicit and locks the offline store until the transaction ends. Use a fresh company without memberships or business rows. The company must match the reviewed metadata and the isolated database must have the packaged migration history. Only the complete original chart and its matching audit evidence may replay.
4. Check the ID, code and audit mapping, then roll back the rehearsal. An error inside staging rolls back its savepoint. Discard a committed test database on rejection. Never delete accounts to undo a conflict. The separate Accounting PostgreSQL test exercises two writers, failed audit capture, rollback, cross-company references and restored replay. No permission grants or payments are part of this mapping.

Approval custody, source authenticity, changes after capture, legacy account codes above the local length limit and historical posting reconciliation remain outstanding. The mapping does not authorise a live import.

## Retired inventory v1

Run `python -m scripts.independence.test_asset_seed` with the Operations, Hardware and shared packages plus local PostgreSQL. Use the offline adapter only on trusted, frozen copies. Nothing contacts infrastructure.

The source infrastructure_servers row has no tenant column. A tenant_infrastructure_allocations row records cost allocation. Require a separate, independently reviewed RetirementV1 for each product with verified ownership, original server ID, allocation ID, timestamps, configuration and review reference. For Hardware also require an externally verified retired equipment ID and tag. These synthetic records do not authenticate reviewers or prove ownership.

Only one disabled, unlinked server with one inactive manual allocation is eligible. Any second allocation, node link, address, provider, notes, active state, unsupported role or dependent history stops the rehearsal. The source checks 19 incoming server relationships including both directions of network grants and observations. No billing amounts, agent payloads, secrets, readings or commands are selected.

Use `stage(db, source, approved)` to preview on an inactive organisation with a matching local account. Explicit apply requires a separate operator and caller-owned transaction. Operations retains a disabled inventory entry and Hardware retains retired equipment only. Reconcile the audit review reference and deterministic event ID, which detects drift but does not authenticate a review. Roll back the caller transaction or discard the disposable copy. An asset that has gained history requires separate reconciliation.

## Private product inbox v1

Use `python -m scripts.independence.test_notice_seed` with Python 3.12, the installed shared backend and its test dependencies, psycopg and local PostgreSQL tools. The rehearsal accepts no connection parameters. It creates synthetic accounts independently on each store and archives only synthetic notices and preferences. No startup hook, delivery service or credential transfer is involved.

The trusted input for this narrow mapping is an offline product-local inbox with its original account bindings. A hosted email, marketing subscription or external push receipt is not an equivalent source. Keep the two copies offline throughout review and comparison. Prepare the destination separately with the same product, original owner IDs, tenant, subject, username, active state and optional identity bindings. Review credentials, grants, organisation state and licensing independently. The mapping never provisions these.

1. Call `notice_seed.review(source, product)` on a complete frozen copy. Retain the private `InboxReviewV1` receipt separately for independent approval. It binds ordered owners, explicit preferences, event IDs and keys, visibility, content and read times. It cannot attest to original provenance or freshness. No private records or receipts belong in source control.
2. Use a parameter-hiding target engine with SQL logging disabled. In a caller-owned read-committed transaction, `notice_seed.stage(source, connection, approved)` checks the receipt again and locks the destination. It accepts an empty inbox or an exact replay. A partial copy, different owner, ambiguous ID or unredacted muted event blocks the operation. The return value counts newly inserted rows across both tables. Roll back the outer transaction on doubt. A database error rolls the batch group back to the savepoint.
3. Before opening a candidate, verify `notice_seed.reconcile(source, restored, approved)` on distinct, differently named databases. This read-only comparison returns the matched event count. Stop on any discrepancy, even with matching unread counts. An absent opt-out otherwise defaults to enabled. Retain the original offline copy and isolate the candidate on failure. Never overwrite, send or replay a notification to repair missing history.

The exercise uses memory proportional to the reviewed inventory. It does not cover concurrent source edits, changed identity bindings, historical owner decisions, external transport or large-store capacity. Independent approval and a fresh end-of-window comparison are necessary even after a clean rehearsal.

## Disabled Developer client v1

Run `python -m scripts.independence.test_developer_client_seed` with Python 3.12, local PostgreSQL tools, psycopg and the installed Developer and shared backends. It accepts no connection arguments and builds synthetic fixtures only.

The hosted `ithute_developer_clients` model has no tenant key. Use a separately approved `DisabledClientV1` for one disabled client with its original UUID, identifier, name, creation time, one catalog product and the exact ordered, distinct product-prefixed scopes. Independently review the tenant, owner UUID, membership and historical authority. A textual reference alone cannot establish the tenant. The exercise accepts only the narrow case of a canonical user UUID in `owner_ref`, one membership, an active original tenant and an active source user predating the record. Linked webhook subscriptions, ambiguous aliases, unknown references, nonempty metadata and multi-product clients are excluded.

1. Call `developer_client_seed.snapshot(source, approved)` against the frozen source. Keep approval independent and outside source control. No credentials, secret references or webhook payloads are selected.
2. Use a separate isolated target with a Developer account, an inactive matching organisation and an inactive owner with no direct permissions. Call `stage(connection, batch, approved)` for a preview in a caller-owned read-committed transaction. Existing key or request history in the same owner and product scope requires separate review.
3. Recheck the source before any rehearsal write. Pass `apply=True` and a separate operator UUID. The importer inserts a disabled client and a membership-bound audit record together. It creates no request, entitlement, key or webhook. Roll back the outer transaction on divergence. An exact retry by that operator must report one match and zero inserts.
4. Compare the restored inventory with the original candidate. Recheck the source, reviewer evidence and exact replay before accepting the result. Isolate mismatches. Do not activate the record or infer consent, entitlement or revocation history from this fixture.

### Complete disabled client inventory for one owner v1

The same disposable test also covers two independently reviewed single-product clients for one owner. The source contract is the hosted `IthuteDeveloperClient` and its webhook dependency in `apps/backend/app/models/ithute_operating.py`. The target is the Developer product's own clients and audit tables.

1. Supply a tuple of at least two reviewed `DisabledClientV1` records in ascending original UUID order. Require the same tenant, organisation name, user and membership throughout. Obtain separate evidence of the complete inventory at the snapshot date. Keep it outside the repository.
2. Call `snapshot_owner(source, approved)` on a complete isolated extract. The repeatable read first checks that every owner reference resolves to a canonical user UUID. It compares all client IDs for the reviewed owner before applying any eligibility filters. Even a single omitted or active sibling stops the entire rehearsal. Every item must independently pass the single-client checks.
3. In a separate target transaction preview `stage_owner(connection, batch, approved)`. Accept only an empty owner inventory or a complete exact match. Other clients, requests, keys or webhooks for this owner require separate review, including those tied to other products. Do not fill partial restores by replaying individual rows.
4. Repeat the frozen source check and confirm the independent approval before applying with `apply=True, operator=reviewer_id`. The operator must be distinct from the owner. Reconcile the source, matched and inserted counts, disabled flags, original IDs and per-client audit receipts. The entire set must have one consistent operator. Roll back the outer transaction on a discrepancy. A late audit failure rolls back the set together within a savepoint.
5. Restore to a fresh disposable database, compare inventories and require zero inserts on replay by the same operator. The rehearsal cannot certify that an external capture was complete or that the operator had historical authority. It issues no credentials or grants.

## Operator checks on retry

Use `python -m scripts.independence.test_asset_seed` for retired Hardware and disabled Operations inventory. Also repeat `test_hosting_project_seed`, `test_domain_order_seed`, `test_customer_profile_seed`, `test_application_seed`, `test_rejected_application_seed` and `test_support_thread_seed` under the same module prefix. Each command creates a temporary cluster. Never supply a live endpoint or export real operator identities.

For these mappings, compare the approved operator UUID against the original import event on every explicit apply, including a retry after restore. A preview can still inspect complete records without claiming operator authority. If the operator changed, stop and independently reconcile the request. Never edit a receipt, impersonate a previous operator or discard audit history to make a retry pass. The check applies to the specific import event. A prerequisite profile, application decision and application import can legitimately have different actors. The caller must authenticate the operator independently.

The disposable cases reject a different operator on the original and restored stores and retain the zero-insert result for the original operator. The inventory exercise also races both operators against the same completed record. The two-profile exercise changes one audit actor in a rolled-back savepoint. Matching row counts alone cannot satisfy either case.

## Repeatable offline evidence in the architecture job

Run each module from the repository root with the product backends installed and PostgreSQL tools on PATH. Each creates temporary synthetic stores and exits on failure. The persistence job now includes the following fourteen checks after the independent adapters are installed.

- `python -m scripts.independence.test_accounting_chart_seed`
- `python -m scripts.independence.test_office_seed`
- `python -m scripts.independence.test_office_hosted_seed`
- `python -m scripts.independence.test_maildir_group_seed`
- `python -m scripts.independence.test_queue_recovery`
- `python -m scripts.independence.test_domain_order_seed`
- `python -m scripts.independence.test_domain_review`
- `python -m scripts.independence.test_hosting_project_seed`
- `python -m scripts.independence.test_canceled_subscription_seed`
- `python -m scripts.independence.test_usage_history_seed`
- `python -m scripts.independence.test_customer_profile_seed`
- `python -m scripts.independence.test_application_seed`
- `python -m scripts.independence.test_rejected_application_seed`
- `python -m scripts.independence.test_support_thread_seed`

At 89a0dad the local repeats covered the unused chart projection, encrypted two-owner histories, split authority across two tenants, four multipart messages in two Maildirs, and offline queue decisions. The projection is separate from the restricted Accounting runtime restore in the standalone job. No rehearsal authorizes a real account, proves independent source provenance, sends mail or applies a production migration.

The additional local run at 89a0dad passed all twelve modules below. These use disposable fixtures and include private inbox replay and restore under all fourteen product identities. Keep the skipped production relationships listed below outside the rehearsal.

```sh
python -m scripts.independence.test_application_seed
python -m scripts.independence.test_asset_seed
python -m scripts.independence.test_billing_plan_seed
python -m scripts.independence.test_canceled_subscription_seed
python -m scripts.independence.test_customer_profile_seed
python -m scripts.independence.test_delivery_seed
python -m scripts.independence.test_domain_order_seed
python -m scripts.independence.test_hosting_project_seed
python -m scripts.independence.test_maildir_seed
python -m scripts.independence.test_notice_seed
python -m scripts.independence.test_support_thread_seed
python -m scripts.independence.test_usage_history_seed
```

## Remaining mappings

The directory rehearsal applies to 14 products. Hosting covers a single suspended project and complete suspended inventories for one or multiple creators under one unchanged manual plan. Billing covers a hidden legacy catalog, a closed manual subscription, separate unbilled period history and an explicitly paired subscription with one final unbilled reading. Domains rehearses a single closed manual registration or a complete eligible tenant inventory with one creator (v1) or multiple creators (v2). A separate [v3 rehearsal](#customer-cancellations-v3) covers complete inventories of self-canceled attempts with two audit events per order, including repeat names. Profiles, pending applications, single reviewed rejections and complete support threads have explicit rehearsals in Customer Operations. [Approved trial review](#approved-application-review-v1) is source-only. The [inactive roster](#inactive-member-mappings-v1) now covers a single reviewed tenant per dedicated product login store and the multi-creator Domains and Hosting cases. No mapping for credentials, entitlements, active grants, historical audits, incremental changes or attachments is approved. Office adds an unchanged-scope, encrypted version rehearsal for a dedicated extract. Business Documents covers only an approved delivery-only archive and its issuer counter. The next business mappings still need explicit parent and ownership checks.

| Product | Outstanding source relationships |
| --- | --- |
| Customer Operations | Inactive approved history on the destination, modified or expired trials, repeated or ambiguous decisions, terms history, historical identity and role changes, attachments and changes after the snapshot |
| Accounting | Corporate ownership approval, already used charts, inactive or non-flat accounts, posting periods and policies, journal and source IDs, reversals and reconciled balances |
| Billing | Current, customized and retired plan versions, active or provider-linked subscriptions, invoiced history, invoice lines, billed or partial usage, multi-period subscription pairings, open periods and historical meter authority |
| Business Documents | Host issuer and membership proof, mixed owners and series, reserved and deleted history, non-delivery formats, later revisions, customers, approvals, accounting links, encrypted assets and key rotation |
| iMail | Independent mailbox and capture provenance, cross-tenant moves, shared mailboxes, non-hosted or changed owners, provider-specific folders and metadata, externally referenced attachments and queue decisions |
| Office | Independent provenance, historical and delegated creator permissions, former memberships, mailbox changes after capture, cross-scope remapping, external accounts, independent key custody and rotation approval, deleted or expired versions and access history |
| Hosting | Placed, configured or linked projects, historical permissions, changing plans, independently verified quota approval, databases, sources and pending operations |
| Domains | Role changes over time, repeats without unambiguous self-cancellation receipts, mixed results, verified claims, zone drafts, open, fulfilled, reseller, externally referenced or ambiguous orders, renewals, transfers and provider history |
| Mail Operations | Domain bindings, mailbox ownership, routing and queue review history |
| Hardware | Non-retired devices, independent site and retirement evidence, ordered telemetry and incident history. The hosted hardware_telemetry_snapshots link is to infrastructure_servers via server_id. Require a separately reviewed tenant and equipment mapping before any import |
| Operations | Shared or enabled servers, active allocations, linked nodes, historical reviews and provider records. The host infrastructure_servers model lacks a tenant identifier. Require independently verified ownership before any inventory, incident or linked review mapping. A creator or linked node alone is insufficient. |
| Developer | Active or multi-product clients, non-UUID owners, multiple memberships, historical grants, revocations, key custody, linked webhooks and tenant or operator provenance remain outside the single-client and complete-owner rehearsals. Mixed or partially captured inventories remain blocked. |
| Security | Independent source mapping for local role bindings, historical requester and reviewer authority, and changes with surviving grants or unresolved cancellations. The [multi-period comparison](ISOLATED_OPERATIONS.md#verify-roles-across-policy-changes) checks reviewed event boundaries on frozen copies. It does not import bindings or establish historical authority. |
| Identity | The [offline comparison](ISOLATED_OPERATIONS.md#identity-links-after-restore) checks reviewed link state and terminal withdrawals. Authoritative account mappings, original consent, former external subjects, authenticated issuer events, old stores without security history, relinking and changes since capture still need independent evidence. |

No production export or production migration is authorised.
