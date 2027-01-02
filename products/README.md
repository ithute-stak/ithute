# Product packages

Each product has backend and Flutter entry points. iMail, Office and Accounting
use their native authentication boundaries. The other eleven packages now
provide a read-only product session view. See [Identity](identity/README.md)
for provider configuration and access rules.

## Ownership

The keys in [catalog.toml](catalog.toml) determine the directory names and CI matrix. Each folder has its own Python distribution, Dart package, entry points and tests. Add both halves and the catalog entry together.

| Folder | Future responsibility |
| --- | --- |
| imail | Mailboxes, search, compose, sync, contacts and reader UI |
| mail_operations | Mailbox lifecycle, routing, queue controls, node readiness, DKIM and reputation |
| office | Editing, previews, conversion and document versions |
| [business_documents](business_documents/README.md) | Mailbox invoices, receipts, statements, payslips and reminders |
| accounting | Corporate posting, ledger and reporting |
| [billing](billing/README.md) | Plans, subscriptions, usage, commercial invoices and payment events |
| [hosting](hosting/README.md) | Project management, resource metering and provisioning contracts |
| domains | Ownership, registration requests, DNS drafts, mail defaults and certificate review |
| [hardware](hardware/README.md) | Equipment inventory, telemetry, diagnostics and incidents |
| customer_operations | Applications, profiles, support, product links, notifications and service incidents |
| developer | Access reviews, API keys, clients, secret references and webhook registrations |
| identity | Tenant membership and sign-in integration |
| security | Permissions, approvals and audit |
| operations | Server inventory, monitoring, network readiness, backups, incidents and reporting |

## Run one product

Use Python 3.12 and Flutter 3.32.8. From the repository root, run the following in separate terminals. Substitute the product key for imail in both the folder and package names. Keep virtual environments outside the checkout.

```sh
cd products/imail/backend
python3.12 -m venv /tmp/ithute-imail
source /tmp/ithute-imail/bin/activate
python -m pip install ../../../shared/backend ../../business_documents/engine .
python -I -m unittest discover -s tests
python -m uvicorn ithute_imail:create_app --factory --host 127.0.0.1
```

```sh
cd products/imail/frontend
flutter pub get
flutter analyze --no-pub
flutter test --no-pub
flutter build web --no-pub --release
flutter run -d chrome
```

## Dependency rules

- A product may import its own code and approved dependencies. Phase 2 allows Python's standard library, FastAPI and Uvicorn, plus the Dart SDK, Flutter and flutter_test in tests. Review policy changes alongside any new dependencies.
- Keep every product independent of its siblings and the legacy apps. Do not import another product's models or access its tables. Future integration goes through explicit contracts. Phase 3 provides opt-in [backend](../shared/backend/README.md) and [Flutter](../shared/frontend/README.md) infrastructure and a [v1 contract](../shared/contracts/README.md). Declare the shared package before importing its public interface.
- Only `apps/backend/app/main.py` and `apps/imail_mobile/lib/main.dart` may assemble products in their respective runtime. Import the Python package root for `create_app` or the public Dart library `package:ithute_<key>/ithute_<key>.dart`. Keep internal implementation imports within each package. The Identity policy and iMail compatibility adapters may only re-export their approved public interfaces.
- Static checks cover product manifests, Python imports, literal dynamic imports, Dart directives including conditional URIs, and product references from shared code and the two application source trees. They cannot guarantee database ownership or detect arbitrary runtime lookups. Review these when moving code. Existing dependencies within the legacy applications remain outside the migration gate.

## Check boundaries

Run from the root in a Python 3.12 environment with Dart from Flutter 3.32.8 on PATH.

```sh
python -m pip install -r scripts/architecture/requirements.txt
(cd scripts/architecture && dart pub get --enforce-lockfile)
scripts/architecture/check.sh
```

The [workflow](../.github/workflows/product-architecture.yml) runs the policy tests and checks before testing each product in a separate sparse checkout. It has read-only repository permissions and no deployment steps. The existing regression suites remain separate.

When migrating a feature, extend the session and boundary assertions for that product with behaviour tests, preserve the existing entry points and run both regression suites. Roll back migrated features and their host adapters together before removing any package.
