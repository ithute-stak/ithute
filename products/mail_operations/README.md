# Mail Operations

The product owns address validation, mailbox lifecycle workflows, transport maps, queue commands, node readiness, sender reputation scoring and DKIM record planning. The host binds the existing tenant permissions, storage models, password hashing, Billing, external node sync, audit, DNS client and queue transport. Its platform-owner endpoints retain their existing authority. iMail continues to read its current mailbox store.

## Independent service

Install shared/backend and products/mail_operations/backend. Explicitly initialize a new, empty PostgreSQL database with storage.initialize(engine). Initialization rejects an existing mail_operations schema. Populate authorized Account rows and trusted node snapshots separately. No startup migrations or imports are performed.

Pass service.Operations to create_app(verify=..., service=...). Configure a session factory, a tenant and domain ID lookup using canonical Domains names, a tenant Billing package lookup, a compatible password hashing adapter, a gateway and a mail hostname. Supply tenant-filtered queue snapshots with a new UUID per observation and public DKIM snapshots if available. Never supply server-wide queue data. Without service adapters the app supports sessions only. The standalone Flutter app also provides mailbox listings and separate queue request and decision panels when the tenant API is available.

The tenant API at /api/v1/mail_operations/tenants/{tenant_id} requires mail.read or mail.manage. Archive keeps the row and reserves its address. The service records desired mailbox state and pending sync revisions in one transaction. There is no dispatcher or live provisioning. For an already authorized iMail binding, active_identity resolves only that tenant and active mailbox with a verified mail-enabled domain. It returns no credential or fallback. Do not switch iMail to a new database before reconciling all bindings and actual provisioning.

Routing and DNS previews do not write maps or publish DNS. Node health uses local heartbeat snapshots. Queue IDs require mail.queue.read. A separate mail.queue.review permission allows pending review only. Retry and delete requests cannot execute, and the standalone API has no flush or SMTP transport. Key generation, live DKIM installation and delivery remain host responsibilities.

Run python -m unittest discover -s products/mail_operations/backend/tests. Run scripts/regression/mail_operations.py only on a fresh loopback mail_operations_tmp database with PGPORT set. Tests use synthetic identities and no live mail services.

## Checking a lost request reply

If submission was interrupted, choose **Check saved request** in the same signed-in panel. The check uses the snapshot, queue ID and retry or deletion review you just confirmed. The original requester needs both `mail.queue.read` and `mail.queue.review`. A pending receipt can be checked again. **Dismiss check** clears only the panel's local reference. It does not cancel a request. Do not submit a second request to discover the first one's status.

The tenant route `GET /queue/reviews/{snapshot_id}/{queue_id}/{action}/receipt` reads the local request and audit history even when the queue is unavailable. A different operator, wrong action or absent record yields the same 404. A 404 can also mean that a write has yet to commit. An approval is a local review outcome only. Verify the independent transport outcome separately before considering any external action.

## Checking a lost decision reply

Use **Check saved decision** after an uncertain approval or rejection. The separate reviewer needs both `mail.queue.read` and `mail.queue.approve` for this lookup. The tenant route `GET /queue/reviews/{snapshot_id}/{queue_id}/{action}/status` accepts the original snapshot UUID, canonical queue ID and requested action. It returns the locally recorded state without operator identities. A pending result is an observation at read time. Check again or reload the pending reviews before considering a new decision. A conflict requires reconciliation. The saved decision does not prove delivery, deletion or retry.

## Conflicting queue evidence

A request audit identifies the tenant, queue ID and request time. It does not identify a snapshot. The pending list, exact status, decision and replay routes require one request and one matching audit for that instant. The creator and action must agree. Different snapshots can reuse a queue ID at different times.

On HTTP 409, leave the queue disconnected. Check the affected request and the saved audit against the independently captured snapshot. Do not change an actor, remove a duplicate or resubmit a decision to make the review pass. A conflicting pending list returns no partial list. Use the exact status lookup for unaffected requests with known IDs. See the [isolated checks](../../docs/product-independence/ISOLATED_OPERATIONS.md#queue-request-evidence).

### Restored queue decision workload (disposable acceptance)

Run `python -m unittest scripts.independence.test_mail_queue_workload_delta scripts.independence.test_workload_archive` and
`python -m scripts.independence.mail_queue_restore_workload` from the repository
root on an isolated runner with PostgreSQL executables, the installed
Mail Operations product and shared security dependencies. This starts its own
loopback-only PostgreSQL and HTTP services. It does not accept a server or
database URL and never calls a transport or actual queue. The source is a
synthetic two-tenant review journal with matching queue IDs and separately
identified operators/reviewers. Restore into a separate database, then use a
restricted append-only role. Reject and quarantine a separate audit-data-incomplete
archive without touching the source. Both security modes (enrolled synthetic
factors when enabled) and forward/reverse orders
must pass exact reviewing, decision, receipt and concurrent historical-read
checks; each pending approval or rejection is a local decision only, never a
delivery, retry or deletion. Compare all restored tables including prior
terminal history, unrelated rows, foreign tenant and mailbox/node state;
terminal replay and outage recovery must not append another event. The
predeclared timing/memory ceilings and actual hosted evidence are tracked in
[Performance](../../docs/product-independence/PERFORMANCE.md). No readiness
points or operator/transport acceptance are inferred before exact results.

### Composite local mailbox and fresh login restore (disposable acceptance)

Run `python -m unittest scripts.independence.test_mailbox_state_delta` and
`python -m scripts.independence.mailbox_state_restore` on the isolated runner
with PostgreSQL executables and Mail Operations/shared Security dependencies.
The rehearsal uses two synthetic tenants and actual local mailbox state
changes, inactive aliases/groups, separate queue review history, simulated
verified domains and packages, and no external provider. The fixture logs
out every source session before capturing both schemas; no password, factor
seed or bearer token is exported. All temporary archives are confined to the
fresh private disposable cluster and deleted by its context manager. A partial
archive missing the pending-sync rows is rejected and made inaccessible.
Restore with separate restricted service and login runtime roles, verify fresh
sign-in and optional enrolled factor behavior, then exercise denied access,
quota and unavailable-domain checks, a rolled-back audit failure, and an
unavailable reply **after** one committed local metadata change. Read exact
saved state without resubmitting and resume the mailbox's desired state with
one new pending revision and one audit. Two concurrent quota increases on separate existing mailboxes within each tenant must have exactly one durable winner and one rejected request at the shared quota ceiling. Compare all prior state classes and
both tenants; verify source unchanged and revoke fresh sessions at completion.
A recovered desired state or routing preview is not proof of real mailbox
provisioning, credential migration, routing, delivery or historical ownership.

### Reviewed local mailbox state (no transport)

An operator with scoped `mail.manage` and the existing product entitlement
can look up one exact mailbox address in the standalone app, review its
current state and revision, then explicitly confirm only the local
active/suspended desired-state change. The review is not a dispatch command.
No message, DNS change, synchronization, or credential action is sent. Old
mailbox lifecycle endpoints remain compatible.

The preview returns a new UUID4 review reference. Confirmation accepts the
exact mailbox ID, review reference, expected revision and target state; one
transaction changes mailbox metadata, increments pending sync and records
an immutable versioned audit receipt. Missing/mismatched history, archived
mailboxes, stale revisions and conflicting requests fail closed. Restoration
requires the existing verified, mail-enabled domain contract. After a lost
or malformed reply, use the read-only receipt check (or retain mailbox ID
and review reference for a fresh session); a historical receipt reflects
the original committed revision even if the mailbox subsequently changes.
Never use a second local change to discover whether the first succeeded.
These endpoints do not establish historical production authority or prove
delivery, actual provider sync or live mailbox availability.

### Installed representative queue review recovery (disposable only)

The existing `python -m scripts.independence.mail_queue_restore_workload`
retains its restricted restored PostgreSQL source test. Add
`--native-http-login` to repeat the exact four Security/order workload
profiles against the real native login, session and logout endpoints.
All actors, factor seeds, provider snapshots, queues and approvals are
generated inside a disposable cluster. Neither mode accepts an external
database, a real queue, credentials, a provider URL or dispatch callback.

The installed-wheel operator capsule runs the extended profile after the
existing mailbox and queue workflow acceptance. It verifies 512 reviewed
queue entries per tenant (two tenants), 32 terminal reviews per tenant,
48 separate reviewed decisions and 384 concurrent reads per order,
independent requester/reviewer/read actors, scoped permissions,
subscription expiry, foreign-product token denial, incomplete archive
quarantine, exact source/restore/audit comparison, repeated decision,
conflict, unavailable provider and read-only receipt recovery. The
runtime may not dispatch, delete or retry a real mail item; all decisions
are synthetic review records. The same declared 2-second samples,
512 MiB Python-process peak RSS and zero unexpected errors remain.
Real HTTP logout must revoke every synthetic actor session. The original
source and earlier installed product regressions, timeout limits and
prior rollback fixture are retained; no production throughput or
independent provider/operator acceptance is implied.

### Explicitly disconnected mailbox administration

Compose the native `Operations` service with explicit `lookup=None` and
`package=None` when those adapters are not available. Local authentication,
licensing, mailbox state, pending revisions, local suspension reviews and
actor-bound historical receipts remain authoritative. Keep the password
adapter mandatory; do not substitute insecure credentials or fake verified
domains/entitlements. Operations requiring domain or package proof return
private no-store 503 for an absent/unreachable adapter; a trusted response
denying a domain or package retains its established rejection. DNS key and
queue failures likewise do not fabricate deliverability records or dispatch.
An optional iMail binding cannot be established without domain verification.
Recompose with approved scoped adapters to deliberately review activation;
never publish DNS, dispatch queue work, or automatically replay requests.

Use `python -m scripts.independence.mailbox_state_restore` for both local
Security profiles. The explicit no-provider case uses the restricted restored
store and fresh native sessions; a committed unavailable suspension reply,
exact receipt, denied restoration and quota increase, optional recovery,
complete-table reconciliation and unchanged source are required. Keep the
existing compiled browser, concurrent and rollback cases.
