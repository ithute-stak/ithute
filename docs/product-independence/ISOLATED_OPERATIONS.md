# Isolated product operations

These are non-production exercises for a clean, disposable Linux workspace. Use synthetic identities and local adapters only. No script in this guide performs release, deployment or live delivery.

## Optional version 1 integrations

Create one `ithute_shared.integrations.Integrations(product, timeout=...)` instance for each product. Register an async adapter only for an approved tuple of tenant, destination and topic. Set timeouts in seconds at application startup. Adapters must use bounded, cancellable I/O. A blocking adapter cannot be preempted by asyncio. No network adapter is supplied. Route selection is local and never uses a URL supplied in an event.

Use a trusted producer after its own authorisation check. Provide an immutable Event containing the source product, tenant, destination, topic and a stable UUID. Send a reference only. The adapter must authorize any follow-up access with the destination service separately. Return a Receipt with that same Event and Result. Missing routes are disabled. Mismatched receipts are rejected. Timeouts and provider exceptions yield a retry without exposing error bodies. A caller may explicitly re-enable integration by configuring an adapter and creating a new authorised event.

## Local background processing

Use `ithute_shared.workers.initialize(engine, product)` once in a new disposable PostgreSQL store. Configure Worker with matching routes, an attempt budget (1 through 16) and a lease longer than the provider timeout plus one second. Use synchronized clocks. Only local trusted code should enqueue or cancel. A tenant and UUID identify one immutable job, even after completion. The caller supplies the same UUID when replaying a request.

The process supervisor calls `await worker.run_once()` for one claim at a time, with idle backoff. Claims use PostgreSQL row locks with SKIP LOCKED. No transaction remains open across provider calls. Retries use exponential delays capped at five minutes. Rejected, disabled, failed and cancelled items do not run again. A crashed process leaves a lease until expiry. An obsolete completion cannot overwrite a newer claim or cancellation. Cancellation cannot recall a completed external effect. Delivery is at least once, so the receiver must deduplicate on source, tenant and UUID. Producers must reconcile gaps between a business transaction and enqueue when the two stores differ. This is not a transactional outbox.

No native mail transport or scheduler changes are required. For rollback, stop intake, stop claiming, wait for leases and inspect outstanding work. Keep tables and identifiers. Avoid replay of real operations.

## Source packaging

Run `python scripts/independence/package_product.py billing /tmp/billing-kit.zip` from a clean, reviewed local checkout. Choose an absent output path and replace billing with a catalog key. The script reads committed Git objects at HEAD, excludes untracked material, rejects links and unsupported file names, and packages only the product backend, Flutter frontend, common libraries and the document engine where explicitly required. The JSON manifest records the commit and SHA-256 hashes. Review the source for embedded secrets before any distribution. Hashes support local integrity checks only.

Run `python -m unittest discover -s scripts/independence` for packaging regressions. Build wheels inside an extracted disposable kit with an approved offline build environment. For Billing use `python -m pip wheel --no-index --no-deps --no-build-isolation shared/backend products/billing/backend -w wheels`. Include the engine for packages that require it. Run the selected product tests with the resulting wheels and compatible locally available dependencies. Use the product frontend's standalone build steps from Product architecture. The kit excludes platform deployment settings and desktop wrappers. It does not bundle third-party dependencies, images or compiled web assets.

## Private monitoring

Use `ithute_shared.health.management` on a separate restricted management listener. The product app does not publish these routes. Supply mandatory probes for local services and optional probes only for nonessential capabilities. Use `database(engine, deployment, accounts, sessions)` for a login schema and `worker_health(engine, max_delay=...)` for delayed or failed jobs. Configure connection, pool and statement timeouts on engines. Liveness checks only the process. Readiness returns 503 on mandatory failure. Metrics include only readiness and optional degradation flags. A missing provider must not disable independent login.

## Disposable recovery and timing

Use a non-root test environment with PostgreSQL 16 tools on PATH, Python 3.12, psycopg 3 and the current shared backend installed. Run `python -I scripts/independence/rehearse.py`. The drill creates its own temporary cluster on a loopback port with a fresh random password. No database URL is accepted. For each catalog key it provisions a new source database, seeds a local user, permissions, a revoked session, notice, document handle and queued event, then restores a custom dump to a separate new database in a single transaction. It checks login and permissions, the revoked token, message and document summaries, handle equality, queue deduplication and cancellation. The fixture does not perform delivery. The cluster stops on exit.

Measure dump and restore separately. The login sample is one post-restore password login. Session measurements cover thirty repeated local resolutions of the same valid token. The median and nearest-rank 95th percentile use milliseconds. Record runtime load and repeat in a dedicated environment before setting thresholds. These timings exclude networking beyond loopback, real application workloads, large datasets and frontend rendering.

This drill covers common product services only. It does not establish recovery of every native business schema, external blob or encryption key. A full rehearsal must include those dependencies, prove data consistency and invalidate stale access before reopening service. No recovery time or recovery point objective is inferred from fixture timings.

### First local result

PostgreSQL 16.2, Python 3.12.16, shared cloud executor with other regressions active. Each row covers the common services instantiated for that catalog key. All 14 restore assertions passed. Single login samples vary substantially under contention and should not be used to rank products.

| Product | Dump ms | Restore ms | Login ms | Session median ms | Session p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| imail | 474.43 | 117.14 | 1384.8 | 6.08 | 14.25 |
| office | 276.7 | 177.76 | 955.33 | 4.03 | 10.23 |
| accounting | 267.75 | 217.07 | 1156.54 | 4.26 | 9.91 |
| business_documents | 329.96 | 221.89 | 1347.37 | 4.99 | 12.29 |
| billing | 370.57 | 270.79 | 1509 | 7.46 | 12.02 |
| hosting | 628.43 | 280.67 | 4380.84 | 7.08 | 14.42 |
| domains | 224.71 | 275.32 | 2971.84 | 9.13 | 13.86 |
| mail_operations | 220.46 | 271.12 | 3028.05 | 10.76 | 21.46 |
| hardware | 479.53 | 321.89 | 2139.11 | 11.06 | 23.82 |
| customer_operations | 322.67 | 419.29 | 1527.67 | 8.48 | 13.08 |
| developer | 422.19 | 266.7 | 1841.69 | 9.54 | 20.94 |
| identity | 428.55 | 269.37 | 1422.23 | 4.38 | 7.71 |
| security | 524.26 | 268.22 | 1860.05 | 12.64 | 30.82 |
| operations | 167.55 | 170.09 | 1641.26 | 2.69 | 4.99 |
