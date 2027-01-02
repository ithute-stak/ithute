# Office

Office owns document previews, editing, export, formula calculation and private
document versions. The standalone web app can create and download Word, Excel
and PowerPoint files locally. Mailbox actions require a host.

## Backend

Import the public API from `ithute_office.cloud`. Register the existing version
table with `register_versions(metadata)` before loading the host schema. Supply
a `VersionStore` with the host's encryption functions, then mount the router
from `endpoints(prefix, resolve, get_db=..., store=...)` for each mailbox type.
The resolver must authenticate the request and return the mailbox identity.
The standalone app exposes no mailbox data. No database migration is required.

From an environment with the backend dependencies installed, run these commands
in `products/office/backend`.

```sh
python -m pip install -e .
python -m unittest discover -s tests
```

## Flutter and GenOffice

Use `package:ithute_office/ithute_office.dart` for OfficeApp and
`package:ithute_office/editor.dart` for embedding the web editor. The host
supplies the attachment loader, Compose handoff and authenticated OfficeCloud
callback. Serve `web/office/preview.js` and its NOTICE under the app's base URL.

From `products/office/frontend`, rebuild the worker and test the web app with

```sh
(cd office && npm ci --ignore-scripts --no-audit --no-fund && npm run build && npm test)
flutter pub get
flutter analyze
flutter test
flutter test --platform chrome test/editor_web_test.dart
flutter build web --release
```

See [local setup and boundaries](../README.md).

## Dedicated storage for iMail composition

Set `OFFICE_DATABASE_URL` to a separate PostgreSQL database on the same
server and `OFFICE_STORAGE_KEY` to its own persistent Fernet key. Use a
database role scoped to Office. The composition root supplies encryption
and loads the Office adapter only when configured.

To initialize a **new, empty disposable Office database** after installing
both packages and the PostgreSQL extra, use the following command.

```sh
python -c 'import os; from ithute_office.cloud.database import initialize; initialize(os.environ["OFFICE_DATABASE_URL"])'
```

Initialization refuses a populated database. Service startup only checks
the version table and rejects platform or mailbox schemas. Existing documents
remain in their original store. Copying or switching production data
requires a separate migration and reconciliation plan.

## Offline recovery audit

Run `python -I scripts/independence/rehearse.py --native office` at the repository root with the shared backend, PostgreSQL tools and synthetic test dependencies. The original and restored databases must be frozen, dedicated to Office and separately named. This exercise creates its own databases.

The optional `ithute_office.cloud.recovery.verify_restore(source, restored, approved)` check accepts two SQLAlchemy engines and a `LibraryV1` manifest. Each entry in the immutable heads tuple specifies an owner scope, document ID, kind and latest revision. Prepare that list separately from the database being checked. Keep it private and outside version control. Include every retained document, including documents whose IDs also appear under another owner. Mixed document kinds for the same owner and ID, empty manifests and libraries above the current limit require independent review.

The check compares the original and restored encrypted titles and pages, timestamps and the retained revision sequence for every approved document. It returns counts only. Stop on any discrepancy. Never repair a manifest by generating it from a failed restore. A match cannot prove who owns a scope, confirm key custody or detect identical incorrect contents in both snapshots. Reopen with separate recovery key material and compare known content before considering any change of service.

See [the Phase 71 instructions](../../docs/product-independence/PHASE_71_SEEDS.md) for the separate manual rehearsal using an unchanged scope and an approved Office-only extract. The rehearsal is outside the application startup path.

### Optional private standalone workspace

The default local file editor still works offline. To compose a separate authenticated private workspace, an operator must explicitly configure the existing product-local login, trusted tenant/subject owner directory, encrypted version store and optional product licence, then enable `standalone_documents=True` when creating the Office API. This does not enable cloud storage in any current deployment. The UI offers “Sign in to private Office” alongside local editing. Successful product-local sign-in reveals the appropriate owner-bound library, Word, Excel and PowerPoint editors, and version history. Saving to cloud is opt-in; after the first save the existing bounded version-retention and autosave behaviour applies. If a write reply is unavailable, explicitly check the stored version; the UI never repeats that uncertain write and will not confirm a nonmatching revision. Later edits remain a separate draft. Download a local copy or finish saving before signing out. A fresh session discards decrypted workspace state. Permanent cloud deletion remains a separate existing hosted operation, not part of the standalone surface.

Use the restricted disposable [restore and compiled-browser gate](../../docs/product-independence/ISOLATED_OPERATIONS.md#private-office-standalone-ownership-and-exact-version-recovery). Historical owner authority, independent key custody and real operator review remain separate evidence; do not point this rehearsal at existing stores.

### Opt-in local Office owner binding and complete disposable recovery

The standalone deployment may provision a versioned, product-owned directory in
its **dedicated Office product-login PostgreSQL database**, separate from encrypted
document versions. Explicitly call `initialize_owner_directory(engine)` once on
an independently reviewed empty ownership schema, and use
`stage_reviewed_bindings(connection, records, apply=False)` inside an explicit
transaction for a preview. Only after independently verifying original account
IDs, tenant/subject identity, address and encrypted owner scope may the
provisioner request `apply=True` in its own transaction. Conflicts fail the
entire batch; exact replay does not overwrite. Neither application startup nor
login creates a binding. No password or token is accepted by the import. Do not
derive owner scopes from email or grant access from a matching address.

Supply `OwnerDirectory(read_only_engine).resolve` as the optional `owner`
resolver to `create_app`; run `ready()` before handing the runtime an approved
restored directory. Restrict that role to schema usage and SELECT, and keep
local login and encrypted version storage separately scoped. A directory outage
returns a sanitized unavailable response; missing or unauthorized bindings deny
access. The existing injected owner resolver and routes remain compatible.

The acceptance exercise `python -m scripts.independence.office_composite_restore`
creates its own disposable PostgreSQL cluster and loopback API. It covers
security off/on, explicit synthetic owner mappings, separate database restores,
encrypted history, incomplete archives, read-only directory permissions, exact
receipts, tenant/owner/license rejection, rollback and one-winner contention.
It is not production migration, key-custody approval, historic mapping authority
or user acceptance. No live service, production data or real credential is
required. Keep external access and production recovery disabled until approved
evidence is available.


## Explicit native V1/V2 revision-store rehearsal

The versioned plan is defined in `cloud/schema_versions.py`. It is opt-in
operator tooling only; Office's embedded and independent runtime remain
unchanged. The dedicated encrypted version store's public table retains
its existing schema and all ciphertext. The migration journal uses a separate
owner-only schema, not a replacement or relaxation of the Office recovery
contract. No production data or encryption key is included.

Run `python -m scripts.independence.office_composite_restore` from a disposable
repository environment with PostgreSQL tools, the installed Office and shared
test packages, psycopg and cryptography. Both Security modes run the original
complete recovery drill and the explicit migration/reference, replay,
rollback/reapply, index, restricted-read, restored history and unchanged
encrypted ownership assertions. See [native migration rehearsal](../../docs/product-independence/NATIVE_SCHEMA_MIGRATION_REHEARSAL.md).
Do not run this as startup provisioning or against a production database.


### Explicit standalone storage configuration

For a newly provisioned product-only workspace, use the opt-in
`ithute_office.configuration.OfficeStorageSettings.from_mapping(values)` with
an explicit `OFFICE_DATABASE_URL` and, when present, the explicitly known
login, iMail, Accounting and host database URLs for collision checks.
Pass the existing approved encryption/decryption functions to
`settings.open(encrypt=..., decrypt=...)`; the returned adapter is the
`cloud` argument of the existing standalone app factory. Close the adapter
on shutdown. This path refuses empty stores, unknown application schemas,
unexpected public relations and incorrect migration-history namespaces.
It recognizes the reviewed V1 and V2 storage shape, including the restricted
runtime's read-only visibility of migration catalogue metadata. It does not
create tables, change privileges, seed owners, export keys, or enable a
provider. It does not replace the legacy host embedding.

The composite disposable Office restore exercises this configuration for
native source, restricted migration reads and restored runtime. Wrong
product/empty/mixed schemas must be rejected without database changes. Actual
operator approval, reviewed historical owner mappings and key custody are
still separate requirements.

### Native mixed encrypted restore acceptance (disposable only)

The optional `python -m scripts.independence.office_composite_restore --native-workload`
rehearsal exercises the actual standalone tenant GET/POST document API,
not the legacy host adapter. It takes no database URL, documents, owners,
key or credentials from the operator. The fixture creates its own PostgreSQL
cluster, two synthetic owner bindings with a shared local subject, restores
the complete authority and encrypted version stores, and uses the existing
separate restricted login, read-only owner directory and document roles.

The existing six-document composite drill stays intact. The additional
120 synthetic documents (60 per owner, all three formats) have 600 retained
encrypted revisions, separately checked before backup and after restore.
In each Security profile run forward and reverse orders against two disjoint
sets of 48 reviewed edits, two writer and two reader lanes, and 384 measured
read/history pairs per order; stable readers never read an edited document.
Every new version loses a simulated committed reply, is recovered by exact
native read, and an explicit identical replay and conflicting edit are checked.
The full ciphertext delta, unchanged source, retained revision content,
library heads, tenant isolation and selective sign-out are reconciled.
The inherited composite also checks denied permissions/entitlement, wrong
product, directory outage, forced rollback and native migration history.

The inherited 2-second per sample and 512 MiB Python process peak-RSS
bounds are unchanged; report counts, median/p95/max and errors separately.
The sealed installed-wheel Office fixture additionally runs the extended
exercise outside the checkout, retaining the original native compiled,
base-runtime package, prior rollback and legacy source workload checks.
No new provider, document export, startup seed, live action or production
capacity claim. Review C13 only after exact hosted evidence; the Python
RSS limit does not measure PostgreSQL or total deployment memory.
