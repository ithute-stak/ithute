# Explicit native migration history: eight dedicated stores

This is a synthetic, opt-in criterion 4 acceptance candidate. It is not a
migration of historical Ithute data, an operational approval or deployment.
The existing native `storage.initialize` remains unchanged and is never
called from startup by this package. There are no configuration-based
connections or data exports.

## V1 and V2

Each of the seven named-schema products' `migrations.py` pins the exact V1 `storage.py` source
digest and an ordered V2 plan. The shared implementation is available only
to those explicitly approved opt-in native modules, not to API/startup code.
Office's dependency-free `cloud/schema_versions.py` pins its existing dedicated
version store (database and storage source); the operator rehearsal composes
the same explicit migration plan outside Office's runtime package.

| Product | V2 scoped native access paths |
| --- | --- |
| Developer | Tenant/status ordered pending request queue; tenant/resource/action historical audit receipt |
| Customer Operations | Tenant/date ordered ticket feed; tenant/resource/action immutable audit receipt |
| Hardware | Equipment/date ordered incident history; equipment/reference/action/actor acknowledged incident receipt |
| Operations | Server/status/date ordered incident review; server/date ordered history; server/reference/action audit receipt |
| Hosting | Tenant/creation project listing, tenant/resource/project/audit history and compound project/database relationship |
| Domains | Tenant/domain/creation ordered local order review, tenant/order/action audit evidence |
| Mail Operations | Tenant/address mailbox listing, tenant/queue/instant historical request matching and tenant/resource/instant/action audit evidence |
| Office | Owner/kind/document/revision library head; owner/kind/created listing in the existing dedicated encrypted version store |

Existing product routes and data are unchanged. V2 creates ordinary,
non-unique B-tree indexes; rollback removes only these exact indexes after
checking the full approved V2 shape and migration chain. Existing single-column
indexes, keys, foreign keys, enums, table/column grants and data stay intact.

## Repeatable non-production acceptance

From repository root, with the normal installed product and shared test
dependencies and a disposable PostgreSQL binary available:

```sh
export PATH="$(pg_config --bindir):$PATH"
python -m unittest scripts.independence.test_native_schema_contract
python -m scripts.independence.native_schema_rehearsal developer
python -m scripts.independence.native_schema_rehearsal customer_operations
python -m scripts.independence.native_schema_rehearsal hardware
python -m scripts.independence.native_schema_rehearsal operations
python -m scripts.independence.native_schema_rehearsal hosting
python -m scripts.independence.native_schema_rehearsal domains
python -m scripts.independence.native_schema_rehearsal mail_operations
python -m unittest scripts.independence.test_office_native_schema_contract
python -m scripts.independence.office_composite_restore
```

The seven named-schema product harness has no database URL, hostname, credential or provider argument.
It creates its own loopback PostgreSQL, with temporary synthetic source,
separate trusted reference, local authentication in both Security modes, foreign-product
authentication, and restore databases. Dumps live only in the automatically
removed disposable directory. Two tenants have 256 scoped historical records
each, plus associated dependency/audit/message rows. Actual local password/token and MFA verification through the auth route
(including missing, expired and replayed factor denial) and restricted runtime APIs are used, not mocked reads. Cross
tenant paths and foreign resource IDs, wrong-product, unauthenticated,
unprivileged and expired-license requests are denied. No provider callback
is allowed. Read-only role grants are preserved; this is application-level
tenant scoping, not a claim of production database RLS coverage.

The independently initialized reference produces deterministic structural
fingerprints from catalog relation, column, constraint, index, enum, policy
and trigger definitions, under a fixed catalog search path. Its baseline V1
source must match the pinned digest; never construct the reference using the
target's alleged current shape. The two reference fingerprints and journal
shape must be separately established and approved, on the same PostgreSQL
major version. Neither source data nor credentials are included in them.

Explicit caller-owned transaction, bounded lock/statement timeout and
per-schema transaction advisory lock serialize two migration attempts.
V1 adoption is recorded only for exact baseline shape. The dedicated journal
records an ordered V1 adopt, V2 apply, V1 revert and V2 reapply sequence with
plan, version, shape, prior receipt and deterministic receipt. An identical
version replay adds no event. The journal is validated against the independent
shape, owner-only direct grants and transition chain. A changed/missing
index, altered column, wrong baseline reference, altered receipt, missing
journal, unexpected journal grant and owner-controlled late failure must
fail closed/roll back. Reference initialization rejects any pre-existing user schemas or public catalog
objects; a populated source cannot be accepted as its own reference. Genuine
DBAPI autocommit is rejected, even if SQLAlchemy reports a transaction. The
journal owner and column-level privileges are also checked.
The chain detects inconsistent history; it is not a
signature against an owner who can rewrite the entire store.

The drill checks full synthetic business rows, IDs, dependencies, existing
grants and actual API results in both Security modes before/after, after explicit revert/reapply and
after full archive restore, including exact retained history and replay.
Catalog index definitions and diagnostic EXPLAIN for scoped query shapes
are checked; no chosen-index or latency improvement is claimed.

## Production boundaries and remaining evidence

Nothing auto-applies or connects to an existing store. For a future authorized
migration, an independent reviewer must approve actual historical
owner/source mappings, schema and PostgreSQL version, compatibility, grants
including inherited roles and default privileges, external ownership,
dependency ordering and production-scale rehearsal and recovery objectives.
A reviewer must also protect the historical pinned V1 schema reference
when introducing a newer native version. No production schema inspection,
migration, release or live action is in this package.

C4 remains at its current earned scores until exact hosted acceptance and
original rubric review. No claim of C4=10 or other criterion uplift.

## Office's separate history namespace

The Office recovery contract requires the only public table to be the original
`imail_office_versions` relation. Do not add a public journal or relax that
check. The optional native plan stores its owner-only journal in the separate
`office_version_history` schema and includes that schema in its independent
fingerprint. Office's host and runtime packages do not acquire a mandatory
shared-library dependency or automatic migration behavior. Existing
`cloud/database.py`, `cloud/store.py`, encrypted recovery and owner-directory
implementation are unchanged.

The existing complete Office composite recovery drill now explicitly tests
versioned native migration against its two-tenant/six-document/thirty-revision
encrypted fixture in both local authentication modes. No original recovery
assertion or incomplete-archive test is removed. A separately initialized
reference is compared before the upgrade. A read-only source role opens every
retained version and the actual library listing through the real scoped API
before, after, during V1 revert and after reapply; other-owner and other-tenant
lookups remain denied. The migration history rejects malformed receipts, drift,
missing indexes, missing history, direct table/column grants and unexpected
schema access. Late failure, concurrent application, exact replay, rollback
and reapply retain all ciphertext and original ACLs. The full archive restores
both schemas; the old public-table recovery guard is still exercised. The
restricted restored document role cannot access the journal, while existing
lost-reply, decrypt, conflict, race, owner-directory outage and sign-out
acceptance remains intact.

No claim of independently approved historical keys, ownership or production
readiness. Office C4=8 until actual exact hosted acceptance and separate rubric
review. Existing migration fixtures must run without production connections.


The portfolio's sparse checkout contract is explicit: the seven named-schema
jobs run the common pure migration-plan tests; the Office job runs the
Office-only pinned-journal contract, then the existing full composite.
No sibling product checkout or omission of any assertion is required.


## Hosting, Domains and Mail Operations continuation

Each new plan pins the existing product-local V1 definition byte-for-byte.
The same explicit disposable PostgreSQL transaction, concurrency, replay,
shape/history drift, downgrade, restricted-role ACL and full archive checks
apply to all three. No API, startup, storage initializer or provider is changed.
Fixtures contain 256 scoped rows per tenant. Hosting includes project creation
audits and a genuine compound project/database foreign key; the database
credential field contains only an inert synthetic marker, not a usable
credential. The real review route checks the creation audit; the independently
generated review nonce is checked as UUID4 before excluding only that fresh
nonce from repeated read comparisons. Domains includes verified synthetic
claims, related verification events and draft record, and local pending manual
order history. The actual order-review route returns the last eight exact
ordered IDs, while the same no-write local receipt validator checks audit
evidence and denies the other tenant. Mail Operations includes mailbox/node,
pending-sync, alias/group/member foreign keys and exact queue requests and
local decisions; the scoped mailbox API reads ordered IDs and rejects foreign
IDs. Its real product-owned queue history reconciler reads the exact tenant,
snapshot, queue ID, time, requester and decision evidence without contacting a
queue provider. The direct history validators do not claim additional
compiled browser or queue-provider acceptance; existing full queue and
control-plane recovery tests remain required.

This extension is an acceptance candidate, not a score adjustment. C4
changes only after the exact hosted regression and evidence review under the
unchanged rubric. Independently approved historical ownership/source mappings,
production-compatible privileges and real provider acceptance remain outside
the authorization of this rehearsal.


### Remaining four native history acceptance packages (C4; evidence pending)

Build on the existing native V1/V2 plan and independent fresh reference; never invoke a migration from application startup. Billing, Business Documents, Identity and Security have separate, explicitly chosen profiles. Same 16 criteria, weights and 152/159 gates unchanged. No C4 point is earned by this candidate's publication.

- **Billing:** pin the exact database/model sources and include all opt-in native table sets (drafts, proposals/decisions and trial history). The populated fixture includes 512 reviewed catalog proposals/decisions per tenant, two synthetic draft invoices and unverified/unprocessed synthetic event metadata, plus actual local plan draft save and exact owner-visible status. Scoped catalog and payment metadata reads are tested with separate same-subject local sign-ins, with and without optional Security, plus cross-tenant/product, missing entitlement and unprivileged denial. No real payment, invoice finalization, provider communication, catalog application or subscription change outside the isolated fixture.
- **Business Documents:** pin the current encrypted archive/accounting/storage schema sources. Ordinary indexes bind owner/category/time, owner activity and reviewer/status. Reuse the original complete recovered archive/first-save-loss/rollback/role/receipt drill with the added versioned owner-only history cycle; compare **all** existing business tables and original receipts before migration, during V2/reverted V1/reapplied V2, and on restore. No change to numbering, existing archive ciphertext, keys, ownership or runtime API. The common migration cycle is narrowly extracted from the previously accepted Office drill without losing its checks.
- **Identity and Security:** pin the eight exact schema definition sources, bind product deployment marker, optional Security mode and explicitly selected notices, logout receipts and Identity-only reviewed withdrawal schema to a unique plan. Core sets and full optional sets are exercised separately for both security modes (eight actual disposable profile cases total across the two products); other supported optional subsets are enumerated as distinct plan identities in pure tests, not falsely counted as database proof. Preserve organisation registry states, grants, role decisions, factor references, pending-ticket digest, local inbox preferences and exact notice IDs/content/read status, locally signed synthetic logout receipt and Identity reviewed withdrawal receipt. Retire abandoned callbacks and local/federated sessions before capture. Verify local scoped reads after restoring under restricted grants, and security append-only routine definition, sequence dependency/definition/owner/ACL/current value before and after migration/restore. Explicitly reject a substituted deployment marker or altered reference, routine or sequence shape in rolled-back synthetic tests. No external issuer, real account, credential or raw token export.
- Common acceptance: complete synthetic table comparisons and exact approved indexes; reject occupied reference, wrong V1/V2 shape, incomplete or inconsistent journal/structure and excessive journal grants; one concurrent owner transition, replay, failed nested and outer transaction rollback, explicit V2→V1→V2 history, independent archive restore and exact history replay. The restored owner journal is inaccessible to runtime. Preserve existing full applicable checks.

Reproduce from installed product/shared test dependencies and a local disposable PostgreSQL binary:

```sh
export PATH="$(pg_config --bindir):$PATH"
python -m unittest scripts.independence.test_native_schema_contract scripts.independence.test_billing_native_schema_contract scripts.independence.test_documents_native_schema_contract scripts.independence.test_office_native_schema_contract scripts.independence.test_authority_native_schema_contract
python -m scripts.independence.native_schema_rehearsal billing
python -m scripts.independence.documents_composite_restore
python -m scripts.independence.authority_composite_restore identity
python -m scripts.independence.authority_composite_restore security
python -m scripts.independence.office_composite_restore
```

Run each unchanged full standalone/native/Chrome and integrated workflow on exact draft HEAD. Local source/plan contracts and discovery are not PostgreSQL or compiled UI proof; the published candidates remain unscored until the full exact hosted gate and evidence review. Separately approved historic owner/source mapping, real schema drift and operational grants, real operator/issuer/provider acceptance and production-volume reconciliation remain unavailable and may not be simulated into a level-10 award.


### Exact 44395ee accepted native migration histories (C4)

All 16 pull-request workflows and all 20 [Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53205357557) passed on exact [44395ee](https://github.com/ithute-stak/ithute/commit/44395ee4e7a8a220fa528ef0a9accc9dcbe3cdc5). Hosted checkout e0296416ac8280741aecdc0f46fc1213a0f8140a has this exact draft as second parent and identical tree 5f6950c580541292539604440a62482e98226e8e. Actual separately provisioned PostgreSQL fixtures proved independent reference, native V1→V2, concurrent one-winner application, replay, exact rollback/reapply history, restricted runtime ACLs, both optional Security modes and exact archive restore. Four journal events: adopt/apply/revert/apply.

- domains: [standalone job 164762305758](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305758), 1,034 unchanged rows across 8 tables, 2 native indexes; C4 8→9; total 127→128/160.
- hosting: [standalone job 164762305786](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305786), 1,030 unchanged rows across 5 tables, 3 native indexes; C4 8→9; total 127→128/160.
- mail_operations: [standalone job 164762305798](https://github.com/ithute-stak/ithute/actions/runs/53205357557/job/164762305798), 2,314 unchanged rows across 9 tables, 3 native indexes; C4 8→9; total 127→128/160.

This meets the unchanged C4 level-nine versioned native history requirement. Exactly three of 224 cells changed. Earned aggregate 1805→1808/2240; sum of individual deficits 421→418. Approved historical source mappings, real privileges, real provider execution and operational acceptance are still unverified. No production data or connection, live action or deployment. All 14 installed-wheel product regressions: 458 distinct cases, 354 passed and 104 explicit service-dependent skips (71 Accounting, 33 iMail). The separate Accounting native 126-case run passed and backend regression reported 1,168 passed with three warnings. Business Documents standalone and compiled frontend passed, including actual DOM and accessibility tree with exactly two Parcel units and not one. All previous scoped checks remain required. No points assigned to the four subsequently prepared candidates.


### Exact 23e2136 approved remaining native migration histories (C4)

All 16 [workflows and 20 Product architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/53211019013) succeeded on exact [23e2136](https://github.com/ithute-stak/ithute/commit/23e213693957a86df5574a3e1579eab46d877356). Hosted checkout c15e98a3c1b56265b4b1caf5daf9fd3df1cb5d8c has matching tree 2acc2a1714a29d32e2198177d8c4cede5cb3c48c. Reviewed the actual four migration acceptance packages with independent reference, native V1→V2, concurrent one-winner replay, rollback/reapply, restricted ACLs, exact restore and four journal events.

- billing: [standalone job 164780737254](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737254), 2,064 unchanged synthetic rows across 9 tables, three native indexes; both reviewed CHECKs still reject widened definitions and invalid values on source and restore. C4 8→9, total 128→129/160.
- business_documents: [standalone job 164780737260](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737260), both Security profiles; seven service tables, three native indexes, two exact recovered deliveries per profile, complete auth recovery. C4 8→9, total 127→128/160.
- identity: [standalone job 164780737364](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737364), four independent native profiles (core/full optional registry, with/without Security), 3–7 indexes, six/eleven authority inventory and four full extension tables. C4 8→9, total 128→129/160.
- security: [standalone job 164780737278](https://github.com/ithute-stak/ithute/actions/runs/53211019013/job/164780737278), four independent native profiles (core/full optional registry, with/without Security), 2–6 indexes, five/ten authority inventory and three full extension tables. C4 8→9, total 128→129/160.

Exactly four of 224 reviewed cells earned one point each; aggregate 1808→1812/2240, individual deficits 418→414. Original 152 and 159 targets remain unchanged. Installed tests 354/458 passed, 104 explicit skipped cases: accounting: 71 (installed suite lacks disposable PostgreSQL service; separate native PostgreSQL run passed all 126); imail: 33 (installed suite lacks PostgreSQL/Redis/Dovecot service fixtures; separate backend and persistence jobs passed). Accounting native and backend suite passed; actual compiled Business Documents quantity, committed unavailable response, read-only recovery and scoped assertions passed. No real historical mapping, external operator, provider or production-scale evidence assumed. No production action.
