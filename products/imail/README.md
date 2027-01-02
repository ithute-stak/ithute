# iMail

## Run standalone hosted mail locally

Use Python 3.12, Flutter 3.32.8, a dedicated Redis database, an IMAPS server
and an SMTP submission server with STARTTLS. Both mail services must accept
the mailbox address and password. Use a test provider for development.
The integrated Ithute application continues to supply connected accounts,
organisation policy, send scheduling, document services and other add-ons.

From the repository root, run the following in an activated virtual environment.

```sh
python -m pip install ./products/business_documents/engine ./products/imail/backend
(cd products/imail/frontend && flutter pub get && flutter build web --release --base-href /webmail/mobile/ --no-web-resources-cdn)
export IMAIL_WEB_ROOT="$PWD/products/imail/frontend/build/web"
export IMAIL_IMAP_HOST=imap.example.com
export IMAIL_SMTP_HOST=smtp.example.com
export IMAIL_REDIS_URL=redis://127.0.0.1:6379/9
export IMAIL_SESSION_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
python -m uvicorn ithute_imail.main:standalone --factory --host 127.0.0.1 --port 8443 --ssl-keyfile "$TLS_KEY" --ssl-certfile "$TLS_CERT"
```

Replace the example hosts and Redis URL. Set `TLS_KEY` and `TLS_CERT` to
paths for a trusted local HTTPS certificate before launching. Open
`https://localhost:8443/`. The web client uses the same origin for
`/api/v1/webmail/` and requires secure cookies. The optional port overrides
are `IMAIL_IMAP_PORT` (993) and `IMAIL_SMTP_PORT` (587). Omit
`IMAIL_WEB_ROOT` to run the API alone. Keep the Fernet key private and
stable across restarts. Generating a new one invalidates existing sessions.

The explicit Uvicorn factory requires complete configuration. The compatibility
factory `ithute_imail:create_app` retains its empty application when no IMAP
host is configured. Flutter starts at `lib/main.dart` and also exports
`ImailApp`. Standalone mail uses one hosted identity per session and rejects
account-selection headers. It never sends to a simulated SMTP server unless
the test harness supplies one.

Run `python -I -m unittest discover -s products/imail/backend/tests` after
installation. The mailbox round trip requires `IMAIL_TEST_REDIS_URL` pointing
to disposable Redis and `DOVECOT_IMAP_BIN` pointing to a Dovecot stdio IMAP
executable supporting `-O -o mail_location=maildir:...` and UIDPLUS. It creates
a temporary Maildir and intercepts SMTP. Run the Flutter default tests and
the Chrome tests listed in the product architecture workflow.

## Workflow composition

The public Python module [ithute_imail.workflows](backend/src/ithute_imail/workflows.py)
exports the factories used by the integrated application. The host supplies database
sessions and model classes, mail transports, configuration, security services and
optional product adapters. Each factory returns its bound handlers and, for HTTP
workflows, a router. The compatibility modules under `apps/backend/app/api/v1`
provide examples of the required arguments. They also preserve imports for existing
callers.

| Product folder | Responsibility |
|---|---|
| `accounts` | Connected accounts, OAuth, unified inbox and snoozing |
| `hosted` | Hosted sessions, mailbox actions, sender reputation and intelligence |
| `external` | Provider setup, external sessions, messages, preferences, sending and events |
| `productivity` | Rules, scheduled delivery, retry, follow-ups and receipt evidence |
| `migration` | Source ownership, migration state, initial and incremental transfers |
| `business` | Document routes, accounting handoff and optional checkout |
| `notifications` | Session-checked streams and mailbox events |

Call `workflows.install` once with the bound routers. The installer preserves the
precedence of external login, exact counts and rich submission. Office routes come
from the separate Office package. The integrated app creates one scheduled mail
binding per process. Reuse it for every caller, including reminders. The existing
database claim lock coordinates jobs across processes. No worker starts on import.

The single-provider factory remains usable without the shared database. It also
exposes mailbox-scoped follow-ups. Connected accounts, cross-provider migration,
scheduled jobs and enterprise features require the corresponding providers.
Installing the package alone does not provision providers or enable payments.

Flutter callers use `launchMail` for both launch modes. The integrated entry point
passes `hostedOnly: false` and supplies its editor, add-on and navigation builders.
The shared account navigator keeps the selected account's state for the lifetime
of its workspace. Document handoff rechecks the session before opening Compose.

## Integrated search

The iMail backend owns [search](backend/src/ithute_imail/search). Its public Python interface is `ithute_imail.search`. The API supplies authenticated account selection and connections. The inbox package handles mailbox reads, MIME parsing, pagination and unified inbox assembly. The configured standalone factory binds these product services to a hosted mail provider.

| Public function | Purpose |
| --- | --- |
| `parse_mail_search` | Build a connected-account `MailSearchPlan` with IMAP criteria and attachment flags |
| `search_args` | Return the connected-account criteria as a tuple |
| `filter_attachment_rows` | Preserve message order while applying attachment conditions |
| `literal_search_args` | Keep hosted and external queries literal, with the original escaping and 255-character bound |
| `message_timestamp` | Convert message dates for unified ordering, with the original fallback |

From the repository root, install the package alongside the existing backend dependencies for local API or worker use.

```sh
python -m pip install -r apps/backend/requirements.txt -e ./products/business_documents/engine -e ./products/imail/backend -e ./products/office/backend
python -I -m unittest discover -s products/imail/backend/tests
```

The backend image copies the same package source. The old `app.services.mail_search` path only re-exports the public functions and type. Keep this bridge until all legacy callers migrate. Revert the whole phase together if rolling back. There is no database migration.

- Backend entry point — `ithute_imail:create_app`
- Flutter entry point — `package:ithute_imail/ithute_imail.dart` (`ImailApp`)

See [local setup and boundaries](../README.md).

## Contacts

The [backend package](backend/src/ithute_imail/contacts) owns the contact store, request models, business workspace and 13 HTTP operations. Import from `ithute_imail.contacts`.

- Build `ContactStore` with the host's decoded Redis client factory and error type. No connection opens at import time. Existing mailbox keys, domain sharing, presence expiry and relationship revisions are unchanged.
- Pass the store and the folder and message readers to `ContactHandlers`. Mount `register_hosted_contacts` and `register_external_contacts` on the existing routers. Supply the authenticated mailbox resolvers, cookie names and error translators. The standalone factory exposes no unauthenticated contacts.
- The host keeps mailbox selection, sign-in, IMAP credentials and the separate SQL mail relationship report. Legacy service names and route aliases delegate to the installed package.

The [Flutter library](frontend/lib/contacts.dart) exposes the contact list, relationship workspace, recipient suggestions, validation and state management. Provide a mailbox-scoped `ContactsApi` and `ContactViews` builders for the reader, composer and attachments. The app owns session state, Office integration and navigation destinations. The product never imports the host.

Run `flutter pub get`, `flutter analyze --no-pub` and `flutter test --no-pub` from `products/imail/frontend`. The mobile app uses a local path dependency, so keep both directories together. Build its container from the repository root with `docker build -f apps/imail_mobile/Dockerfile -t imail-mobile-ci .`.

Roll back the package, its adapters and build configuration together. No database migration or Redis conversion is needed.

## Drafts and autosave

The public backend module `ithute_imail.drafts` owns draft requests, MIME recovery, IMAP version checks, replacement locking and cleanup after successful sends. The host supplies authenticated mailbox connections, Redis, HTML sanitization and notifications. Connected account authorization stays with the host. Existing API paths and service imports remain available through adapters.

Flutter callers use `package:ithute_imail/drafts.dart`. The composer supplies snapshots and a mailbox-scoped `DraftApi`. Hosted edits debounce for two seconds. A manual save or send first waits for an active write. If a replacement cannot be confirmed, recovery is required before further writes. External saves remain manual because each save appends another message.

Run `flutter test` in `products/imail/frontend` for the standalone checks. Run the repository regression scripts for integration coverage. Roll back the adapters, product code and dependency changes together. No stored draft conversion is needed.

## Compose and Send

The backend package exposes `ithute_imail.compose`. Its modules separate hosted delivery, provider delivery, external rich mail, HTML and MIME processing, and hosted route registration. The application supplies the active mailbox, authentication, SMTP and IMAP configuration, database session, first-contact rules and invoice callbacks. Existing send aliases and the scheduled delivery worker keep their original imports.

The Flutter entry point is `package:ithute_imail/compose.dart`. A mailbox-scoped `ComposeApi` connects submissions to the host. `Composer` owns the screen, reply and forward handling, recipient entry, drafts and delivery controls. The host subclass supplies Office, Document Studio, invoice reminders and the existing safe signature preview. The editor script lives in the package web directory. The mobile web directory links to that file to keep the existing script URL and asset versioning.

A queued message must have a queue ID. A direct send must be confirmed before draft cleanup. Bcc recipients are included in the SMTP envelope and excluded from outbound message headers. The tests use fake SMTP and isolated mailbox services.

Run the backend and Flutter package tests above, followed by the architecture and application regression scripts. Keep the host adapters, public exports and linked web asset together when reverting. No database migration is required.

## Inbox and Message Reader

The [backend inbox package](backend/src/ithute_imail/inbox) exposes hosted mailbox operations, provider reads, unified inbox assembly, message rendering, attachment access, conversation threading and live updates. The host supplies authenticated connections, account storage, scanning services and error translation. Register hosted reads and actions once on the existing webmail router. Keep one shared watcher registry per process so subscribers for the same mailbox and credentials can share a connection.

Continuous updates fetch a bounded page of UIDs and reconcile unread counts against the same snapshot. A delivery during a fetch can appear on the next update. The package tests check command counts and snapshot consistency for bursts of up to 500 messages. Only complete literals shorter than 64 KiB can be reused.

Flutter exposes two public libraries.

- Use `package:ithute_imail/reader.dart` for platform-independent conversation and safe body widgets.
- Use `package:ithute_imail/inbox.dart` for the browser inbox, mailbox API, live updates, offline cache, attachment previews and full reader. The mobile host supplies account switching, compose, Office and other navigation destinations.

Run `flutter test --platform chrome test/inbox_web_test.dart` in the Flutter package alongside the default tests. The mobile suite exercises the host adapters. Roll back the adapters and package changes together. No database or mailbox conversion is required.

## Authentication, accounts and sessions

The [backend auth package](backend/src/ithute_imail/auth) owns hosted sign-in and sign-out, external account discovery and registration, session lifetimes, login limits, browser account selection, connected account management and single-use OAuth state. Import through `ithute_imail.auth`. The existing FastAPI routers keep the HTTP signatures, validation, cookie aliases and database dependencies. The application supplies settings, Redis connections, secret handling, mail transports, provider exchanges, audit logging and database models.

- Hosted sessions and external sessions use separate Redis namespaces. Remembered hosted logins keep the existing minimum 30-day lifetime. A new primary login clears the browser's previous registry cookie.
- An explicit account request requires the existing guard header and a valid selection. Invalid selections fail before the primary mailbox can be used. The registry retains its five-account limit and eight-hour lifetime. It checks ownership on resolution and revocation.
- External login distinguishes setup problems from rejected credentials. The known-account endpoint uses a saved profile without discovery. Registration verifies the supplied servers and removes the temporary session.
- Connected provider accounts remain scoped to the active hosted mailbox. The application still performs provider HTTP requests and supplies persistence to the product.

Use `package:ithute_imail/auth.dart` in Flutter web for `LoginScreen`, `AccountsCubit`, `AccountManager` and `AccountWorkspace`. Supply the unified inbox builder when presenting a primary address. The workspace creates and disposes a scoped API and mailbox state for each selection. The app keeps the existing import paths and supplies navigation to the inbox and reader.

Run the standalone backend tests, then run `flutter test --platform chrome test/inbox_web_test.dart test/auth_web_test.dart` in the Flutter package alongside the default tests. Run the repository regression scripts for the Redis, Dovecot and application checks. Revert the host and product changes together. No database, cookie or stored session conversion is required.

## Business Workspace

The [business package](backend/src/ithute_imail/business) owns the document models, in-memory PDF rendering, mailbox archive, receivables, review workflow, payroll, reminders and reports. It also owns the existing mailbox accounting implementation. Use the public `ithute_imail.business` import. Importing it does not open a database or start a worker.

| Responsibility | Integration |
| --- | --- |
| Document Studio | The host supplies its configured Java worker URL for independent totals verification. Rendering uses Cairo and the same logo and stationery rules. |
| Database | Register the archive and accounting tables once on the application's existing SQLAlchemy metadata. Pass the caller's session, mailbox models and secret services to the package. |
| Accounting | The `Accounting` protocol covers entry posting, period reports and purchase orders for the active mailbox. Invoice cash, credits and reversals keep their separate treatment. |
| Mail and checkout | The host supplies scoped credentials, first-contact rules, mail delivery and the separate `Checkout` adapter. Checkout activation and provider settings stay with the host. |
| Reminders | The existing worker entry point supplies the session factory and transactional mail transport. The activation date, local time window and duplicate prevention remain in the product. |

The product FastAPI routes retain their parameter validation, dependencies and public OpenAPI component names. The service modules remain compatibility adapters for existing callers, including Office, scheduled mail and finance PDF rendering. This phase adds no database migration or new general ledger posting rules.

Use `package:ithute_imail/business.dart` for Flutter web. Supply the mailbox-scoped API and a `BusinessComposer` builder. The host's existing Document Studio import supplies that builder and keeps Office integration in the composer. The package owns the business dashboard, document editing, branding, registers, approvals, payroll and exports.

Run the package backend tests, the default Flutter suite and `flutter test --platform chrome test/business_web_test.dart` in the Flutter package. Run the repository regression scripts for Java reconciliation, integrated Accounting, delivery, browser and schema tests. Revert the host bindings, product modules and dependency changes together.

## Office integration

The mobile host connects the active mailbox, attachment access and Compose to
the [Office package](../office/README.md). The backend keeps the hosted
`/api/v1/webmail/office` and external `/api/v1/webmail/external/office`
routes and supplies account resolution and encryption. The mobile worker and
notice link to Office's web assets. Rebuild the worker in the Office package.

## Notifications and background sync

The public Python entry point is `ithute_imail.notifications`. Bind
`push.PushService` once per application with the mailbox IMAP, session key,
encryption, hashing and Redis callbacks. Mount its lifespan once. Subscriptions
expire with the primary mailbox session. Delivery uses an empty push payload.
The Redis lease, 90-second subscription interval and five-second queue loop
are unchanged. The separate event stream uses the configured Redis URL and an
injected mailbox count probe. The existing inbox watcher still handles live
updates.

Flutter web consumers can import `package:ithute_imail/notifications.dart`.
The inbox export remains compatible. Serve the package's alert settings and
offline reader at `/webmail/mobile/alerts/` and `/webmail/mobile/offline/`.
Each has its own worker scope. The mobile host links these files individually
so the release contains both directories. The Next.js shell keeps its own
worker and excludes mobile requests.

Run these local checks from the repository root after installing dependencies.

```sh
python -m unittest discover -s products/imail/backend/tests -p test_notifications.py
(cd products/imail/frontend && flutter test --platform chrome test/notifications_web_test.dart)
(cd apps/imail_mobile && node test/push_worker.cjs)
```

## Settings and personalisation

The backend entry point is `ithute_imail.settings`. The host mounts the
following registrations on its existing routers and provides authenticated
mailbox lookup, Redis connections and error translation.

| Registration | Responsibilities |
| --- | --- |
| `routes.register_hosted` | Selected mailbox theme, sidebar, display name and signature |
| `routes.register_external` | External theme, sidebar, signature and display name updates |
| `routes.register_external_identity` | External identity lookup using the existing provider configuration |
| `personalisation.register` | Hosted saved templates and named signatures, including the default choice |

Theme and sidebar keys remain scoped by source and normalized mailbox.
Display names and primary signatures retain their existing address keys.
Named signatures and templates keep their existing hashed mailbox collections.
No data conversion is required. External display name changes preserve the
session lifetime and update the remembered profile.

Flutter web consumers can use `package:ithute_imail/settings.dart` for the
settings screen, theme controller, palettes, sidebar preferences and signature
editor. Existing inbox, reader and compose exports remain available. The
inbox waits for queued sidebar writes before logout. A delayed response from a
previous mailbox cannot replace the current mailbox theme.

From the repository root with the package dependencies installed, run

```sh
python -m unittest discover -s products/imail/backend/tests -p test_settings.py
(cd products/imail/frontend && flutter test --platform chrome test/settings_web_test.dart)
```

## Run the desktop client separately

The Next.js client has its own lockfile, startup script, service worker,
branding and release entry point. From the repository root, run

```sh
cd products/imail/desktop
npm ci --no-audit --no-fund --ignore-scripts
npm test
NEXT_PUBLIC_API_URL=/api/v1 npm run build
HOSTNAME=127.0.0.1 PORT=3000 npm start
```

The root redirects to `/webmail`. Use a same-origin proxy for the API at
`/api/v1` (including WebSocket upgrades) and Flutter at `/webmail/mobile/`.
The desktop server only serves the client. Full workspace features require
the integrated API and its configured services. The hosted-mail backend
described above supplies a subset of those routes.

The integrated Next.js app links to these sources. Keep symlinks intact
during checkout and dereference public assets when packaging standalone
output. Build the integrated images from the repository root with
`-f apps/frontend/Dockerfile` or `-f apps/imail_mobile/Dockerfile`.

## Service ownership

The application lifespan owns the scheduled mail and reminder workers.
Closing it stops polling and lets active deliveries finish. Checkout polling
uses the existing enable flag. Mailbox mutation events resolve the selected
account before publishing. An invalid selection receives no fallback event.

The business router can omit Accounting and iPay independently. The integrated
API supplies both bindings to preserve existing routes. Flutter hosts supply
editor actions and document previews to the add-on rail through the inbox
interface. The product package has no dependency on an Office implementation.

## Backend assembly and configuration

Choose the entry point that matches the services available.

| Entry point | Scope |
|---|---|
| `ithute_imail.main:standalone` | Hosted mail with IMAP, SMTP and Redis. No SQL database required. |
| `ithute_imail.create_service(providers, configure_security=...)` | Dedicated API using a caller-supplied provider factory and security policy. |
| `MailBackend.install(router)` | Embedded routes. The composing application also connects the lifespan, response hook and schema adapter. |
| `ithute_imail.create_app()` | Legacy discovery entry point. Returns an empty application without an IMAP host. |

The standalone factory reads `HostedConfig` at launch. It keeps the IMAP, SMTP,
Redis, session key and optional Flutter root settings documented above. Additional
positive integer overrides are available.

| Variable | Default |
|---|---:|
| IMAIL_TRANSPORT_TIMEOUT_SECONDS | 20 |
| IMAIL_SESSION_TTL_SECONDS | 86400 |
| IMAIL_LOGIN_WINDOW_SECONDS | 900 |
| IMAIL_LOGIN_MAX_ATTEMPTS | 5 |
| IMAIL_LOGIN_LOCK_SECONDS | 900 |

### Provider-backed application

The public composition types live in `ithute_imail.composition`. The provider
factory receives `ServiceConfig` and returns a `MailBackend`. Supply the bound
mail routers, mailbox event resolver and publisher, a services lifespan and a
scheduler starter returning its stop callback. Office can be omitted. The
product owns the route order, public schema names, response notification and
lifespan order. Each application instance needs its own provider state.

`configure_security(app)` must install the deployment's request and WebSocket
security policies, including trusted proxy handling, origin checks and response
headers. The factory does not inherit the Ithute middleware. Registering the
routes alone does not supply storage, credentials or authorisation.

### Optional Office availability in the dedicated mail composition

The `apps.imail_backend.main:create_app` factory opts in to Office only
with its separate database URL and independent storage key. Leave both
Office settings unset for mail-only operation. The mail database and Redis
must still be available at startup. A temporary Office connection failure
does not prevent native mail sign-in, local queue operations or connected
account management. The optional composition defaults the Office connection
timeout to five seconds unless explicitly supplied in its URL.

An authenticated Office request resolves the existing hosted or external
mailbox owner before attempting optional readiness. During the degraded
startup state it returns HTTP 503 with a private, no-store response until
readiness succeeds. Only another explicit
request can recheck readiness; simultaneous recovery probes are refused.
Document operations are never automatically retried. After a lost reply,
follow the existing version/receipt contract rather than repeating a write
to establish success. Wrong or shared storage configuration is not accepted;
a configuration validation failure after an outage keeps Office unavailable
until the corrected application is restarted. No schema or key changes occur
at startup or recovery.

The disposable `scripts.regression.imail_business` exercise for the
Product architecture workflow uses only the verified loopback
`business_tmp` and `office_tmp` stores and simulated mail providers.
It temporarily refuses new connections to the disposable Office database,
then restores that permission in a finally block. It checks authenticated
and unauthenticated Office access, retained encrypted connected account,
exact queued attachment and body, cancellation, separate tenant denial,
explicit Office save and replay after recovery, and native sign-out.
No production outage, provider acceptance or deployment is implied.

### PostgreSQL ownership

Each product will use its own database on the same PostgreSQL server.
The dedicated service reads `IMAIL_DATABASE_URL` in addition to the hosted
settings. Use a PostgreSQL URL with an explicit host and database name.
Supported schemes are `postgresql` and `postgresql+psycopg`. Allowed query
options are `sslmode`, `sslrootcert`, `connect_timeout` and `application_name`.
If `DATABASE_URL` is also supplied, the environment loader checks for a
matching database name. It never uses the platform URL as a fallback.

The provider is responsible for using the supplied database URL and installing
its driver. Use a dedicated database role with permissions scoped to iMail.
The URL check cannot enforce PostgreSQL permissions. The embedded application
continues using its existing database and migration history. No data is copied
or migrated by these factories. The dedicated database adapters are opt-in. Production cutover remains separate work.

## Dedicated PostgreSQL storage

Install the product with its PostgreSQL extra using
`python -m pip install ./products/business_documents/engine './products/imail/backend[postgres]'` from the repository
root. Versioned DDL lives in `ithute_imail.persistence.migrations`. The independent
database has its own Alembic version table, `imail_schema_version`, and a dedicated
connection pool. Nothing migrates on application startup.

For a new disposable database, set `IMAIL_DATABASE_URL` to its PostgreSQL URL
and run `python -m ithute_imail.persistence.migrations upgrade`. The migration
rejects an existing platform schema. The `rollback-empty` command takes exclusive
locks and refuses to drop tables containing rows. For a populated database
keep the original source intact, take a verified backup and plan recovery
before switching writers. Schema rollback cannot recover changes made after
a switch.

### Ownership

The 15 tables include hosted mailbox records, connected accounts, mailbox
rules, scheduled messages, snoozes, relationships, read receipt evidence,
migration jobs, document archive, numbering, receivables, activity, reviews,
Accounting entries and checkout jobs. UUIDs referring to platform tenants,
users, domains and mail nodes remain external identifiers. The provider must
validate those references and reconcile platform lifecycle changes. Mailbox
provisioning, message bodies in IMAP, Redis state, platform ledger, Office
versions and domain management stay with their current owners.

Construct `MailDatabase(config)` from the dedicated service configuration
inside the provider factory. Dispose it with `close()` on shutdown. Its
`sessions` factory and `get_db` dependency are for trusted service adapters.
Use `with db.mailbox(tenant_id, mailbox_id, account_id=...)` for scoped
operations. Supply identity values from an authenticated session. A missing
connected account must fail before invoking a hosted-only operation. The
repository verifies active ownership, holds a read lock for the transaction
and commits on success. Access control depends on the provider and repository.
Raw database sessions have no per-user row filters.

The hosted Office owner still uses the original mailbox UUID and hash provider.
Keep the existing hashing and encryption secrets. The external Office identity
continues to include provider and user details. Bind document and Accounting
services through `persistence.business.bind` with the existing cryptography,
reporting, rendering and totals adapters. Invoice and parent entry links are
mailbox-scoped. Reviews can cross mailbox boundaries within a tenant. Deleting
a connected account referenced by scheduled mail is blocked so that pending
delivery cannot silently become hosted delivery.

### Offline rehearsal

`persistence.transfer.copy_snapshot(source_url, destination_url)` requires a
separate empty, upgraded destination and a source with all expected columns.
It uses a repeatable-read, read-only source snapshot, streams the explicit
table list in primary key order and compares the counts and SHA-256 digests of
the PostgreSQL COPY output. One target transaction covers every table and all
deferred constraints. Failed verification rolls back the import. Existing
rows are never merged or overwritten. A rejected legacy reference must be
investigated before retrying. Keep both databases on compatible encoding and
collation settings.

An import is a point-in-time copy. It provides no ongoing replication or
automatic reconciliation of concurrent writes. Keep destination workers
disabled during rehearsal to prevent duplicate deliveries, reminders or
settlements. No production routing, worker ownership or platform database
configuration changes are included here.

The persistence tests require two empty loopback databases ending in
`_tmp`. Provide `IMAIL_TEST_SOURCE_URL` and `IMAIL_TEST_DATABASE_URL` and
run `python -I -m unittest discover -s products/imail/backend/tests -p test_persistence.py`
after installing the package. The architecture workflow provisions these
databases in an isolated PostgreSQL service.

## Database-backed sign-in and connected providers

The optional Phase 21 service starts with
`uvicorn ithute_imail.identity:create_app --factory` after installing the
`[postgres]` extra. The embedded application and single-mailbox factory
remain available. Startup checks the dedicated Phase 20 schema and Redis.
It never creates tables, copies accounts or modifies platform routing.

Use the hosted environment variables above, including a dedicated Redis
instance and `IMAIL_DATABASE_URL`. Set `IMAIL_PUBLIC_ORIGIN` to the public
HTTPS origin without a trailing slash. Use separate Fernet keys for
`IMAIL_SESSION_KEY` (Redis) and `IMAIL_CREDENTIAL_KEY` (persistent provider
credentials). Supply secrets through the runtime secret store. Existing
encrypted records require the matching credential key. Keep it stable
across restarts. Serve the API and client on the same HTTPS origin.

An active internal mailbox must exist in the iMail database and on the
configured TLS IMAP service. Remote storage nodes require a trusted node
resolver and are refused by this entry point. Session checks revalidate
tenant, mailbox, password-change timestamp and storage type. A selected
browser account requires its original primary session and registry.
The external sign-in flow supports TLS IMAP and SMTP, provider discovery
and custom usernames. Saving an external session as a connected account
requires a hosted login. Changing primary users clears the external login.

For OAuth, configure the matching client ID, secret and exact registered
redirect URI for each enabled provider. Prefix the suffixes `CLIENT_ID`,
`CLIENT_SECRET` and `REDIRECT_URI` with `IMAIL_GOOGLE_` or `IMAIL_MICROSOFT_`.
Append the corresponding callback path to the public origin.

- Google uses `/api/v1/webmail/connected-accounts/oauth/google/callback`.
- Microsoft uses `/api/v1/webmail/connected-accounts/oauth/microsoft/callback`.
  Set `IMAIL_MICROSOFT_TENANT` to a tenant UUID, `organizations`, `consumers`
  or the default `common`.

Start and complete OAuth with the primary hosted account in the same
browser. State expires after ten minutes and can be used only once.
The service verifies signed identity claims and the authorization nonce.
Migration jobs remain outside this entry point. Browser push uses the separate worker described below.

Run `python -I -m unittest discover -s products/imail/backend/tests -p test_identity.py`
against the installed package with an empty disposable PostgreSQL database
named `identity_tmp` in `IMAIL_TEST_IDENTITY_URL` and a disposable Redis URL
in `IMAIL_TEST_REDIS_URL`. Both hosts must be 127.0.0.1. Tests use synthetic
mailboxes, local signing keys and simulated external transports.

## Independent events and background processing

The database-backed factory serves the following routes under
`/api/v1/webmail`. Keep proxy buffering off for SSE, forward WebSocket
upgrades and use the same HTTPS origin and secure session cookies as sign-in.

| Route | Behaviour |
| --- | --- |
| GET /events/stream | Hosted SSE with Last-Event-ID resumption. Request pages=true for inbox pages or sent=true for Sent. |
| WS /events/ws | Primary hosted mailbox invalidations and counts. |
| WS /external/events/ws | External session folder counts. |
| POST /browser-push | Status, enable or disable for the primary hosted session. |
| /scheduled | List, queue, inspect, cancel or retry a scheduled message. |
| /rules and /read-receipts | Mailbox rules and existing receipt evidence. |

An open hosted view shares an IMAP monitor with compatible viewers.
Private page snapshots stay in memory. Slow subscribers retain only the
latest page. Redis stores bounded event history scoped by tenant, mailbox
and credential generation. For a secondary account, use the authenticated
SSE request with both account headers. WebSockets reject selectors.
The API checks sessions during streaming and closes invalid subscriptions.

### Worker ownership

Starting the API alone launches no delivery, provider polling or push loops.
Use the same installed package, dedicated database, Redis and secrets as
the API. Run only the required processes for the environment.

| Command | Side effects |
| --- | --- |
| `python -m ithute_imail.workers sync` | Checks enabled active connected mailboxes, updates last_sync_at and signals changes to the owner. |
| `python -m ithute_imail.workers push` | Polls subscribed inboxes and sends empty Web Push wakeups for new unseen messages. |
| `python -m ithute_imail.workers delivery` | Claims due jobs from PostgreSQL and sends mail over SMTP. |

Multiple names can be supplied to one process. Each loop runs separately.
SIGINT and SIGTERM stop new polling and allow in-flight batches to finish.
Connected polling uses a 30-second minimum interval per successful sample,
a bounded pool and Redis leases. Browser push retains the existing 90-second
subscription check interval. Interactive updates use the live monitor.

Never enable these processes against a rehearsal copy containing real
credentials. Delivery requires an encrypted authorization issued by this
runtime for the job, mailbox, account and password generation. Earlier
platform jobs are excluded. If a worker stops during SMTP, check delivery
records before reconciling a job left in sending. The independent worker
does not automatically resend an uncertain delivery. Invoice tickets require Business to be configured on both the API and delivery worker.

The identity regression suite also exercises concurrent claims, cancellation,
expired authorization, connected updates, socket revocation, push ownership
and worker shutdown against disposable stores. Its network transports are
simulated. No live provider credentials are required.

## Independent Business Workspace and Office

Install `./products/imail/backend[postgres]` with the Phase 21 settings.
Business is optional. Configure both variables on the API and the workers
that handle business documents.

| Variable | Use |
| --- | --- |
| `IMAIL_BUSINESS_KEY` | Persistent Fernet key for the archive, receivables, mailbox accounting, payroll and invoice tickets. Keep this separate from the two login keys. |
| `IMAIL_TOTALS_URL` | Base URL of the trusted Java totals worker. The Python and Java calculations must agree before an invoice can be saved. |

The standalone factory `ithute_imail.identity:create_app` serves business
routes under `/api/v1/webmail/business-documents`. The existing mailbox
accounting adapter implements `business.contracts.Accounting`. A replacement
can be supplied as `ledger=` at composition time. Calls receive the current
iMail transaction and server-resolved mailbox ID. Avoid remote writes in
this transaction. The adapter preserves the mailbox's existing reports,
supplier records and corrections. There is no additional general ledger
posting or automatic export to an independent Accounting database.

Rich and scheduled delivery check the invoice ticket against the issuing
address, PDF, revision and approval. Tracking commits after SMTP acceptance.
Reconcile uncertain sends before retry. Existing iPay controls remain in
effect. No checkout polling starts with the API.

### Reminder ownership

Only run `python -m ithute_imail.workers reminders` when the dedicated
worker owns reminder delivery. Set `IMAIL_REMINDERS_START` to an ISO date
and provide `IMAIL_REMINDER_SMTP_USER` and `IMAIL_REMINDER_SMTP_PASSWORD`
for a relay restricted to authorized senders. The worker uses the configured
iMail SMTP host and port with STARTTLS. It checks the local delivery window,
remaining balance, customer, sender and reminder state. An uncertain delivery
requires review. Keep this worker stopped on copied data and during rehearsals.

### Office composition

For Office, also install `./products/office/backend`. Run
`uvicorn apps.imail_backend.main:create_app --factory` from the repository
root. This main module connects both packages. The Office adapter receives
an authenticated address and opaque owner key. Neither product imports the
other. Office transactions use a separate pool, database and encryption key.
See [Office storage](../office/README.md) for provisioning.

The workflow runs `python -m scripts.regression.imail_business` on empty
loopback databases named `business_tmp` and `office_tmp`, disposable Redis
and a local Java worker. SMTP, IMAP and provider discovery are simulated.

### Complete modeled SQL inventory in the disposable queue recovery exercise

`python -m scripts.independence.imail_batch_restore` includes a full synthetic
modeled SQL inventory with four mailboxes: connected and hosted snoozes,
disabled rules, unverified read-receipt evidence, local relationship/migration
history, encrypted business documents, review assignments, reference counters,
receivables, account corrections and a dormant local checkout record without
settlement. It compares every populated table and explicit owner-bound reads
before and after existing approved queue reconciliation in both orders. A
separately restricted inventory reader cannot alter queues, archives or ledgers;
the intentionally incomplete copy is unavailable to runtime roles. Preserve
the existing content, attachment and exact queue outcome checks.

No transport, payment or provider adapter is constructed. This is not evidence
of external mailbox history, provider delivery or real commercial acceptance;
independent source authority, key custody and external acceptance remain
separate prerequisites.
