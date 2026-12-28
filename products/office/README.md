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
