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
