# Explicit native migration history: five dedicated stores

This is a synthetic, opt-in criterion 4 acceptance candidate. It is not a
migration of historical Ithute data, an operational approval or deployment.
The existing native `storage.initialize` remains unchanged and is never
called from startup by this package. There are no configuration-based
connections or data exports.

## V1 and V2

Each of the four named-schema products' `migrations.py` pins the exact V1 `storage.py` source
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
python -m unittest scripts.independence.test_office_native_schema_contract
python -m scripts.independence.office_composite_restore
```

The four named-schema product harness has no database URL, hostname, credential or provider argument.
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


The portfolio's sparse checkout contract is explicit: the four named-schema
jobs run the common pure migration-plan tests; the Office job runs the
Office-only pinned-journal contract, then the existing full composite.
No sibling product checkout or omission of any assertion is required.
