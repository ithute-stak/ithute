# Local authentication and account-read measurements

These tests exercise the shared sign-in and account endpoints under each of the 14 product identities. They use the backend of ca81e9b in the disposable development workspace. Each identity receives its own PostgreSQL database, one synthetic user and one permission. No Identity provider, mail transport, production record or live endpoint participates.

## How to reproduce

From a full source tree on Linux with PostgreSQL 16 tools on PATH, install the local shared backend with its test dependencies, FastAPI TestClient dependencies and psycopg 3 in a disposable Python 3.12 environment. Run these commands sequentially. Each invocation creates and shuts down its own temporary cluster.

```sh
python -m scripts.independence.measure
python -m scripts.independence.measure
python -m scripts.independence.measure --reverse
```

Each run warms up the local password endpoint once, revokes that token, then measures five password logins. The test warms each client once before timing 30 serial account reads followed by four concurrent clients making 10 reads each. All reads verify the identity, product, tenant, authentication method and response cache policy. Cross-tenant reads must fail with 403. Revoked tokens must return 401. All 210 timed logins and 2,940 timed account reads passed these checks across the three runs. The timing excludes setup, warm-up, revocation and denial checks.

The values are milliseconds in run order. Each cell shows the first alphabetical run, the second alphabetical run and the reverse-order run. The account p95 is the nearest-rank value, measured per request. Only five password samples per product per run are available, so the table gives the median and maximum for that operation.

| Product | Login median | Login max | Serial account p95 | Four-client account p95 |
| --- | ---: | ---: | ---: | ---: |
| accounting | 904.74 / 780.94 / 1004.07 | 1056.05 / 1145.15 / 1179.66 | 34.71 / 21.37 / 31.91 | 85.17 / 73.10 / 117.37 |
| billing | 875.24 / 1261.23 / 792.93 | 1041.42 / 1659.49 / 909.32 | 32.83 / 23.54 / 26.17 | 139.18 / 91.39 / 220.97 |
| business_documents | 788.08 / 921.46 / 905.66 | 1227.77 / 1142.04 / 949.97 | 50.33 / 32.76 / 21.23 | 125.81 / 129.84 / 130.47 |
| customer_operations | 1259.26 / 728.83 / 839.20 | 1320.20 / 1350.23 / 920.74 | 24.18 / 49.51 / 24.71 | 415.28 / 600.73 / 88.57 |
| developer | 1177.82 / 1283.42 / 1451.67 | 1578.64 / 1776.21 / 2338.13 | 28.45 / 18.22 / 46.10 | 163.84 / 114.10 / 72.63 |
| domains | 999.01 / 934.40 / 846.73 | 1230.47 / 1523.44 / 1224.77 | 17.96 / 34.83 / 48.62 | 79.39 / 80.30 / 74.18 |
| hardware | 1142.70 / 809.14 / 805.62 | 1178.04 / 1277.01 / 942.28 | 30.32 / 33.08 / 21.24 | 116.91 / 84.42 / 74.70 |
| hosting | 755.09 / 1152.29 / 770.57 | 1457.94 / 1707.00 / 799.65 | 31.87 / 125.99 / 28.04 | 111.61 / 134.52 / 180.27 |
| identity | 1032.03 / 806.23 / 1113.02 | 1332.08 / 910.79 / 1393.88 | 32.53 / 112.69 / 35.85 | 77.06 / 85.93 / 84.06 |
| imail | 923.26 / 942.48 / 763.11 | 2372.30 / 1238.75 / 808.66 | 24.70 / 29.28 / 21.32 | 94.74 / 115.05 / 99.20 |
| mail_operations | 1377.37 / 818.69 / 1190.21 | 1701.76 / 996.17 / 1640.58 | 25.87 / 24.40 / 22.46 | 166.96 / 77.83 / 375.16 |
| office | 962.88 / 808.02 / 906.02 | 1033.44 / 855.23 / 2385.33 | 31.59 / 28.52 / 34.46 | 81.32 / 72.94 / 103.99 |
| operations | 1547.28 / 981.29 / 761.56 | 2801.10 / 1248.62 / 921.79 | 20.84 / 36.82 / 34.92 | 74.98 / 126.74 / 89.95 |
| security | 1288.72 / 729.03 / 833.65 | 1403.26 / 925.58 / 1367.52 | 23.18 / 22.83 / 24.69 | 108.81 / 73.96 / 89.76 |

## What the runs show

Median login times ranged from 728.83 to 1,547.28 ms. At least one login exceeded two seconds in iMail and Operations in the first run, and in Developer and Office in the reverse run. No login exceeded two seconds in the second run. The earlier slow Hosting sample did not recur in the 15 new timed logins. Keep password hashing and rate controls unchanged.

The fourth product in each run had the highest concurrent read p95. Customer Operations measured 415.28 and 600.73 ms in the first two runs. It measured 88.57 ms when run in reverse order. Mail Operations moved to fourth and measured 375.16 ms. This suggests a timing or position effect. The measurements do not establish a cause. Profile connection checkout, request scheduling and the database on a dedicated runner with randomized product order before attributing the variation to any product.

These in-process requests used FastAPI TestClient and loopback PostgreSQL on a shared executor. No other local test suite was intentionally run in parallel with these samples. The exercise excludes browser rendering, external networks, native product transactions, SSO and MFA. It cannot establish production throughput, latency targets or capacity. Compare each product against a representative business operation and dataset before release.

## Standalone workflow reads

Run `python -m scripts.independence.measure_workflows` with the same PostgreSQL tools and shared login prerequisites, plus the Customer Operations, Developer and Hardware backend packages. One isolated run on the draft changes following 12886d3 produced these results in milliseconds. Each row used a new database, one authenticated local reviewer and two organisations. Each of four clients warmed up once. The 30 serial and 40 concurrent reads per product verified the response data and no-store header. A second-tenant path was denied and the revoked session returned 401. All 210 timed requests passed. No other local suite ran alongside these samples.

| Product and operation | Serial median | Serial p95 | Four-client median | Four-client p95 |
| --- | ---: | ---: | ---: | ---: |
| Customer Operations application with simulated plan | 24.27 | 37.68 | 60.31 | 235.20 |
| Developer pending access reviews | 23.90 | 37.77 | 75.58 | 131.50 |
| Hardware equipment list | 25.98 | 39.49 | 94.89 | 223.58 |

Each organisation had one application, 25 access requests or 25 devices in its respective test. Login, fixture creation and session revocation were outside the timed interval. FastAPI TestClient and loopback PostgreSQL exclude network and browser delays. This small sample cannot establish a service objective or support a change to the existing readiness scores. Repeat under representative data volumes before capacity planning.

## Eight product workflows after a522077

The expanded `python -m scripts.independence.measure_workflows` run requires the same packages plus the Identity, Security, Billing, Operations and Hosting backends. These are milliseconds from the rerun after Billing provider validation changed. All 560 timed reads passed the scoped response and no-store checks. Every product also rejected the wrong tenant and the revoked session outside the timing interval.

| Workflow | Serial median | Serial p95 | Four-client median | Four-client p95 |
| --- | ---: | ---: | ---: | ---: |
| Customer Operations application | 15.52 | 24.96 | 54.90 | 91.42 |
| Developer pending review list | 24.20 | 36.35 | 69.63 | 184.20 |
| Hardware equipment list | 14.08 | 21.92 | 54.72 | 95.75 |
| Identity active sessions | 33.36 | 51.84 | 98.79 | 234.63 |
| Security summary | 10.94 | 15.98 | 31.33 | 73.10 |
| Billing summary | 21.94 | 30.34 | 67.67 | 130.79 |
| Operations threshold lookup | 22.91 | 35.64 | 65.18 | 115.74 |
| Hosting usage | 39.72 | 145.40 | 86.30 | 233.31 |

This run kept the same 30 serial and 40 concurrent reads, four warm-ups per product and one new database per product. The first three operations used the earlier fixture sizes. Identity listed two active sessions and excluded a second tenant. Security summarized a simulated 25-signal window. Billing checked a local synthetic subscription and simulated meter. Operations looked up one of 25 servers with identical hostnames in two tenants and different thresholds. Hosting counted 24 pending reservations and excluded one cancelled request. No other local test suite ran alongside the timings. No production latency, throughput or readiness score follows from these measurements.

## Catalog workflow sample following 1a8bee2

Run `python -m scripts.independence.measure_workflows` from the repository root with assertions enabled in a disposable environment. Include all 14 backend packages, the Business Documents engine, cryptography and the shared test dependencies above. Use only the temporary cluster created by the script. It accepts no connection string. This run used PostgreSQL 16.2 and no concurrent test suite. The script checks the product set against the catalog before allocating databases.

Each product used its own database. Four warm-ups precede 30 serial reads and four parallel lanes of ten reads each. All 980 timed reads passed. Times are milliseconds. The final row measures a different layer and should be evaluated separately.

| Product | Serial median | Serial p95 | Serial max | Parallel median | Parallel p95 | Parallel max |
|---|---:|---:|---:|---:|---:|---:|
| Customer Operations | 19.13 | 28.71 | 30.80 | 53.70 | 78.94 | 97.05 |
| Developer | 18.12 | 27.09 | 27.23 | 65.06 | 97.55 | 108.59 |
| Hardware | 19.12 | 25.30 | 28.28 | 60.87 | 83.38 | 98.13 |
| Identity | 17.75 | 29.57 | 31.96 | 72.45 | 187.71 | 208.03 |
| Security | 7.81 | 11.73 | 17.27 | 29.09 | 61.48 | 71.08 |
| Billing | 21.03 | 54.01 | 97.54 | 58.47 | 230.43 | 240.41 |
| Operations | 20.23 | 69.02 | 108.01 | 53.97 | 72.11 | 97.88 |
| Hosting | 30.95 | 37.78 | 43.54 | 76.77 | 102.88 | 106.04 |
| Domains | 23.91 | 36.97 | 46.12 | 62.05 | 177.01 | 197.62 |
| Business Documents | 28.18 | 43.01 | 91.94 | 69.44 | 106.79 | 120.73 |
| Mail Operations | 13.87 | 26.96 | 27.10 | 48.09 | 89.52 | 97.25 |
| Office | 15.12 | 18.03 | 20.78 | 52.36 | 84.94 | 109.74 |
| Accounting | 14.34 | 20.67 | 22.35 | 31.29 | 62.23 | 86.47 |
| iMail (storage only) | 7.26 | 11.57 | 95.72 | 14.64 | 41.45 | 45.68 |

The first 13 rows cover 910 in-process TestClient requests. Each product uses a local login and four clients sharing that session. Successful responses must have the expected scoped data and a no-store policy. After timing, each fixture checks foreign access (404 for Accounting and 403 elsewhere) and a revoked session (401). Login time is excluded. The first eight fixtures use the workloads above.

- Domains lists 25 draft records, checking the TTL and revision and excluding record contents.
- Business Documents reads 25 delivery notes for a subject with different owners in two organisations. The fixture stores encrypted documents.
- Mail Operations reads 25 deferred identifiers from a simulated queue, with two identifiers in the other organisation.
- Office opens revision two of an encrypted Word document. Two owners share the same synthetic address and document ID. The returned text and scope must belong to the requested owner.
- Accounting reads a configured company by ID. The viewer has two grants and a session limited to one company. This excludes ledger work and restored runtime privileges.

The 70 iMail reads time a new SQLAlchemy session and a mailbox-scoped scheduled message lookup through the repository. Each read checks the cancelled state, body and three-byte attachment. The fixture separately rejects a foreign mailbox and hides a foreign job. This excludes HTTP, authentication, Redis and mail transport.

## Reverse-order validation

Run `python -m scripts.independence.measure_workflows --reverse` in a fresh temporary cluster. The same 980 reads and access checks passed, starting with iMail and finishing with Customer Operations. Rows below follow the first table for comparison.

| Product | Serial median | Serial p95 | Serial max | Parallel median | Parallel p95 | Parallel max |
|---|---:|---:|---:|---:|---:|---:|
| Customer Operations | 17.48 | 25.37 | 28.09 | 45.08 | 96.01 | 114.14 |
| Developer | 22.12 | 30.78 | 32.23 | 58.17 | 106.11 | 142.60 |
| Hardware | 20.20 | 43.79 | 135.02 | 63.11 | 99.76 | 101.88 |
| Identity | 21.57 | 27.59 | 29.01 | 56.52 | 86.35 | 117.33 |
| Security | 11.08 | 19.95 | 22.35 | 26.54 | 61.13 | 70.73 |
| Billing | 24.49 | 49.78 | 167.63 | 51.70 | 95.50 | 119.09 |
| Operations | 28.27 | 55.87 | 107.42 | 61.08 | 108.01 | 128.03 |
| Hosting | 32.04 | 61.38 | 89.77 | 76.90 | 117.71 | 147.89 |
| Domains | 32.05 | 93.07 | 104.77 | 66.33 | 99.76 | 111.75 |
| Business Documents | 24.66 | 35.46 | 37.18 | 57.34 | 408.84 | 419.70 |
| Mail Operations | 16.25 | 24.42 | 26.09 | 42.48 | 75.99 | 81.15 |
| Office | 20.62 | 108.99 | 118.24 | 56.33 | 86.23 | 89.40 |
| Accounting | 11.84 | 20.03 | 52.46 | 47.56 | 80.83 | 98.35 |
| iMail (storage only) | 3.86 | 7.87 | 11.10 | 11.26 | 38.12 | 78.78 |

The highest parallel HTTP p95 shifted from Billing (230.43 ms) to Business Documents (408.84 ms). Three isolated repeats of the Business Documents fixture produced parallel p95 values of 143.58, 108.88 and 113.18 ms. All 210 extra reads passed. The slower observation is retained. These samples cannot establish the cause of the variation.

To repeat that focused check with the same disposable setup, run the following with assertions enabled from the repository root.

```python
from scripts.independence.measure_workflows import disposable, measure

with disposable() as (fresh, _):
    for i in range(3):
        engine = fresh(f"workflow_documents_{i}")
        try:
            print(measure("business_documents", engine))
        finally:
            engine.dispose()
```

Repeat with larger fixtures and capture query, CPU and connection wait times before setting service targets. Measure authenticated iMail reads and restricted-role Accounting ledger queries separately. These synthetic runs leave operator acceptance and scores unchanged.

## Authenticated iMail signature reads

From the repository root run `python -m scripts.independence.measure_imail` three times sequentially. Use an isolated environment with iMail and its document engine, the shared test dependencies, FastAPI TestClient and a local redis-server executable. The program creates a fresh password-protected Redis process on loopback with persistence disabled, checks its process ID and shuts it down. It accepts no service address. The sample used Redis 6.2.14 and Python 3.12. IMAP was simulated. No message was fetched or sent.

Each run signs in four synthetic mailbox users with different signatures. Four TestClients share the temporary Redis store. After one warm-up per client, the first client makes 30 serial reads of GET /api/v1/webmail/signature. All four then make ten reads each in parallel. Every response must match that mailbox and carry no-store. The 210 measured reads exclude login, setup, response assertions and the outage drill. Times below are milliseconds.

| Run | Serial median | Serial p95 | Serial max | Parallel median | Parallel p95 | Parallel max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 6.59 | 11.91 | 16.90 | 11.36 | 46.80 | 79.19 |
| 2 | 8.21 | 14.54 | 16.02 | 31.25 | 55.44 | 73.92 |
| 3 | 2.15 | 7.29 | 131.17 | 11.91 | 42.90 | 50.01 |

The drill rejects unauthenticated reads, a wrong password, a foreign account header and a cross-origin update. A signed-out cookie must fail on replay while a second session still works. Stopping Redis must return 503 without leaking the signature. The 131.17 ms serial maximum is retained. This is a settings route with an authenticated session. Inbox rendering, IMAP, attachment download, public networks and production load are outside this measurement.

## Repeat samples after the mail sanitizer change

Using the same disposable workflow harness on a7c3d86, repeat `python -m scripts.independence.measure_workflows` and then add `--reverse`. The two orders use separate temporary clusters. Each row covers 30 serial and 40 four-client reads in each order. These 1,960 timings exclude warm-ups. The last column retains the slowest request across both runs. All values are milliseconds. Other local tests shared the machine. The samples cannot establish a production service level or isolate the effect of a change.

| Product | Fixture | Serial p95 forward | Reverse | Parallel p95 forward | Reverse | Worst |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| mail_operations | queue | 7.84 | 25.77 | 29.49 | 216.59 | 223.82 |
| accounting | companies | 8.59 | 7.3 | 207.62 | 29.53 | 221.87 |
| hardware | equipment | 18.17 | 35.97 | 49.84 | 52.21 | 109.54 |
| office | documents/open | 9.04 | 18.69 | 74.89 | 55.45 | 108.14 |
| business_documents | documents | 18.42 | 19.49 | 77.46 | 83.11 | 105.8 |
| operations | thresholds?hostname=test-0.example.invalid | 10.38 | 8.26 | 66.6 | 33.94 | 104.95 |
| developer | reviews/pending | 26.2 | 6.14 | 69.99 | 37.92 | 104.03 |
| domains | draft-ttl | 13.83 | 19.49 | 53.16 | 74.61 | 87.26 |
| customer_operations | application/review | 15.71 | 9.68 | 61.15 | 36.12 | 78.91 |
| hosting | usage | 21.79 | 23.01 | 66.15 | 46.53 | 71.34 |
| billing | summary | 14.42 | 5.63 | 39.43 | 27.64 | 71.24 |
| imail | repository.scheduled | 2.32 | 9.9 | 12.39 | 36.55 | 65.78 |
| identity | security/sessions | 9.66 | 14.68 | 63.18 | 35.22 | 65.63 |
| security | summary | 9.15 | 3.36 | 31.14 | 26.14 | 46.54 |

## Authenticated inbox and signature samples

Run `python -m scripts.independence.measure_imail` three times with local Redis available. The four private in-memory MIME messages share UID 1 but have distinct subjects, plain text and HTML. Every timed inbox request goes through the signed-in standalone HTTP reader. It must return only the correct content, retain approved color formatting, suppress remote media and script content, and prevent caching. A single simulated mailbox outage must fail without revealing its body while another remains readable. Recovery, sign-out, replay, foreign account headers and Redis loss are checked outside the timed sample.

| Run | Route | Serial median | Serial p95 | Serial max | Parallel median | Parallel p95 | Parallel max |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | webmail/messages/1 | 11.67 | 27.8 | 33.32 | 47.58 | 236.07 | 268.5 |
| 1 | webmail/signature | 4.44 | 8.53 | 10.4 | 25.98 | 42.67 | 55.4 |
| 2 | webmail/messages/1 | 7.56 | 11.42 | 12.72 | 66.66 | 217.12 | 240.47 |
| 2 | webmail/signature | 3.28 | 5.32 | 7.82 | 9.14 | 18.33 | 24.46 |
| 3 | webmail/messages/1 | 11.49 | 20.22 | 23.67 | 93.3 | 493.99 | 511.02 |
| 3 | webmail/signature | 10.25 | 21.78 | 34.2 | 21.63 | 92.42 | 113.29 |

Each route has 210 measured reads. Durations include in-process HTTP, Redis, and for inbox reads, simulated IMAP and MIME rendering. They exclude real server latency, Internet traffic, attachment download, browser painting and persistent mailbox storage. Repeat with a disposable mail server and a larger corpus before setting budgets.

## Scoped attachment downloads and restored ledger visibility

Run `python -m scripts.independence.measure_imail` in the same disposable environment. The four synthetic accounts now reuse UIDs 2–17 with different 64 KiB binary attachments. The drill compares every downloaded byte, verifies private response headers and filename handling, requires read-only IMAP fetches, and checks independent failure and recovery, session revocation and Redis loss. Timing starts after MIME creation. A complete untimed sweep covers all 64 files before the timed requests. This is simulated IMAP with actual HTTP application handlers and disposable Redis.

| Sample | Requests | Median ms | p95 ms | Maximum ms |
| --- | ---: | ---: | ---: | ---: |
| Sequential attachment downloads | 30 | 10.18 | 16.44 | 24.71 |
| Four concurrent readers | 40 | 42.30 | 91.27 | 120.49 |

In the Accounting PostgreSQL job for e8fc844 the restricted runtime portfolio took 1,136 ms to compare 205 companies. Three others lacked an active reader. Reproduce with the isolated `tests/postgres.sh` procedure. This single aggregate sample includes connection, authorisation, row visibility and journal validation. Repeat across representative volumes before setting service targets. Neither measurement includes a live network or production workload.

The supporting reverse-order checks on this working tree used `python -m scripts.independence.measure_workflows --reverse` followed by `python -m scripts.independence.measure --reverse`. Each included all 14 product IDs. Across products, the observed workflow p95 ranged from 4.63 to 77.97 ms sequentially and from 35.46 to 465.08 ms with four clients. Account reads ranged from 7.05 to 24.35 ms and 27.71 to 407.60 ms respectively. Each set used 420 sequential and 560 concurrent requests. The 70 login samples gave per-product p95 values between 639.32 and 1,061.45 ms with only five observations per product. Other local tests were running. Do not compare these numbers with isolated service-level targets.

## Same username in two independent tenants

Run `python -m scripts.independence.measure_tenant_sessions`. Each product receives its own temporary PostgreSQL database. Two synthetic accounts use the same username and subject, different tenants and separately generated passwords. A barrier starts two logins together three times. Every token must identify the correct account and fail against the opposite tenant. Deactivating one account must revoke all three of its tokens while keeping the other account's sessions valid. Each surviving session must then fail after local sign-out.

The fixture shuffles catalog order reproducibly with seed 609 and uses random credentials independent of that order. The table follows execution order. Each row contains six local login requests, including the first pair without warm-up. Other local regression work was active. No browser, live service, MFA or external identity provider is part of this timing sample.

| Product | Median ms | Maximum ms | Over two seconds |
| --- | ---: | ---: | ---: |
| hosting | 652.60 | 871.91 | 0 |
| hardware | 562.00 | 1124.85 | 0 |
| domains | 732.80 | 970.63 | 0 |
| office | 819.68 | 969.60 | 0 |
| security | 868.93 | 1082.14 | 0 |
| operations | 550.92 | 772.39 | 0 |
| billing | 550.78 | 641.83 | 0 |
| identity | 665.68 | 810.51 | 0 |
| customer_operations | 570.80 | 628.18 | 0 |
| business_documents | 529.60 | 897.08 | 0 |
| accounting | 608.36 | 905.41 | 0 |
| developer | 786.55 | 1034.20 | 0 |
| imail | 590.76 | 728.97 | 0 |
| mail_operations | 680.85 | 1014.14 | 0 |

All 84 login attempts passed. The sample is too small to resolve prior contention flags or estimate production tail latency. Keep the earlier slower observations and password protection controls unchanged.

## Paired workflow read samples at c32fe1c

Run `python -m scripts.independence.measure_workflows` and repeat with `--reverse`. Both orders completed on disposable fixtures. Each product and order used four warm-ups followed by 30 serial reads and 40 reads across four clients. The table shows p95 milliseconds. The two orders are separate observations.

| Product | Read | Serial forward | Serial reverse | Concurrent forward | Concurrent reverse |
| --- | --- | ---: | ---: | ---: | ---: |
| customer_operations | application/review | 15.03 | 46.24 | 244.29 | 198.87 |
| developer | reviews/pending | 46.14 | 28.19 | 116.78 | 82.96 |
| hardware | equipment | 45.15 | 22.54 | 108.72 | 217.94 |
| identity | security/sessions | 36.55 | 39.39 | 112.62 | 131.46 |
| security | summary | 12.10 | 13.46 | 39.01 | 57.24 |
| billing | summary | 18.91 | 21.70 | 105.67 | 119.41 |
| operations | thresholds?hostname=test-0.example.invalid | 37.20 | 56.13 | 119.42 | 108.83 |
| hosting | usage | 36.86 | 30.09 | 283.59 | 111.57 |
| domains | draft-ttl | 31.10 | 30.81 | 95.40 | 62.57 |
| business_documents | documents | 22.34 | 16.88 | 144.38 | 162.86 |
| mail_operations | queue | 25.52 | 11.15 | 139.37 | 38.37 |
| office | documents/open | 31.53 | 22.17 | 79.24 | 64.99 |
| accounting | companies | 12.67 | 15.17 | 64.04 | 58.58 |
| imail | repository.scheduled | 5.22 | 7.11 | 57.45 | 27.07 |

The largest observed serial p95 was Operations at 56.13 ms. The largest concurrent p95 was Hosting at 283.59 ms. Hosting varied substantially by order. Repeat on an isolated runner before attributing that difference to a handler. These samples shared a development environment with other checks. iMail reads a repository directly and Accounting lists companies. Neither sample measures end-to-end delivery or journal posting. The customer measurement covers application review only. No live service, browser rendering, acceptance threshold or score change is implied.

## Draft measurements following e71ac91

The two runs of `python -m scripts.independence.measure_tenant_sessions` each exercised 84 overlapping login requests on separate loopback PostgreSQL databases. Both included the later tenant denial and revocation checks. Two of the first six Customer Operations logins exceeded 2,000 ms. They peaked at 2,089.51 ms and the median was 832.95 ms. A later repeat peaked at 571.18 ms for Customer Operations and 913.51 ms overall. Retain the two slow requests. These concurrent measurements do not replace the single-login baseline or establish a cause.

Across 14 products, `measure_workflows` and its `--reverse` run exercised 420 serial and 560 concurrent reads each. The highest serial p95 was 95.80 ms for Domains in the first order and 174.14 ms for Customer Operations in reverse. Concurrent p95 peaked at 245.66 ms for Mail Operations and 286.55 ms for Operations respectively. The slowest read was 358.21 ms. This is a local fixture measurement.

One separate `measure_imail` run had concurrent p95 values of 129.60 ms for attachments, 80.53 ms for a simulated IMAP message and 32.45 ms for the signature. Each case used 30 serial and 40 concurrent requests. The attachment fixture used 64 files of 65,536 bytes each. Keep production sizing and device performance open.


## Private notification pages under concurrent reads

Run `python -m scripts.independence.measure_notices` with the disposable PostgreSQL tools and shared package. These results are from a local fixture based on 72e9347 with notification paging. Each database contained two tenants with 1,001 synthetic visible notices each. All notices shared a timestamp. Four clients, two per tenant, each followed 21 pages. The harness checked exact descending IDs, private responses, unread state and rejection of a cursor from the other tenant.

The run covered 1,176 page requests and 56 foreign cursor checks. Timings include the in-process client and API through response receipt. They exclude fixture setup, initial authentication and the foreign cursor checks. Other local tests overlapped part of the run. These are short samples without network, device or sustained production load.

| Product | Pages | Median ms | p95 ms | Maximum ms |
| --- | ---: | ---: | ---: | ---: |
| accounting | 84 | 86.78 | 216.55 | 455.43 |
| billing | 84 | 62.91 | 92.81 | 125.46 |
| business_documents | 84 | 68.94 | 217.23 | 255.58 |
| customer_operations | 84 | 125.19 | 355.75 | 489.46 |
| developer | 84 | 79.70 | 157.74 | 173.91 |
| domains | 84 | 68.88 | 93.08 | 231.47 |
| hardware | 84 | 64.46 | 91.50 | 99.24 |
| hosting | 84 | 63.02 | 127.14 | 164.84 |
| identity | 84 | 81.45 | 168.92 | 304.71 |
| imail | 84 | 40.95 | 75.76 | 138.90 |
| mail_operations | 84 | 90.78 | 265.35 | 381.83 |
| office | 84 | 102.99 | 165.78 | 287.11 |
| operations | 84 | 64.64 | 104.13 | 296.44 |
| security | 84 | 73.06 | 146.43 | 257.85 |

## Paired local samples through 9dfda9a

Run the modules below in separate disposable environments. All times in the table are milliseconds. The workflow columns show the 95th percentile of 40 concurrent reads per run after 30 serial reads. The inbox columns use 84 pages per product and four clients. The first inbox run overlapped other local regressions at f0e8539. The repeat at 9dfda9a ran with those jobs stopped. The machine was shared, so this is not a controlled comparison or a capacity guarantee.

```sh
python -m scripts.independence.measure_notices
python -m scripts.independence.measure_workflows
python -m scripts.independence.measure_workflows --reverse
python -m scripts.independence.measure_tenant_sessions
```

| Product | Workflow | Forward p95 | Reverse p95 | Inbox p95 with other tests | Inbox p95 repeat | Slowest of six logins |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| imail | repository.scheduled | 23.28 | 33.13 | 147.96 | 180.72 | 709.05 |
| office | documents/open | 98.37 | 81.75 | 340.29 | 84.29 | 1110.60 |
| accounting | companies | 283.49 | 326.76 | 227.61 | 141.54 | 582.84 |
| business_documents | documents | 94.19 | 149.54 | 556.26 | 170.35 | 667.47 |
| billing | summary | 151.44 | 136.55 | 115.87 | 76.99 | 536.17 |
| hosting | usage | 421.18 | 129.30 | 93.05 | 173.58 | 720.13 |
| domains | draft-ttl | 128.58 | 200.61 | 295.41 | 314.32 | 720.07 |
| mail_operations | queue | 68.62 | 297.36 | 311.15 | 121.98 | 987.21 |
| hardware | equipment | 138.35 | 80.32 | 137.80 | 95.24 | 835.26 |
| customer_operations | application/review | 135.26 | 85.56 | 154.91 | 179.73 | 653.27 |
| developer | reviews/pending | 196.44 | 103.33 | 207.50 | 137.43 | 1155.45 |
| identity | security/sessions | 129.05 | 150.78 | 92.95 | 65.62 | 639.72 |
| security | summary | 73.66 | 46.05 | 263.31 | 112.65 | 620.17 |
| operations | thresholds?hostname=test-0.example.invalid | 102.76 | 241.82 | 346.75 | 174.88 | 795.43 |

Each workflow run exercised 980 reads. The iMail workflow reads a repository fixture and the Accounting workflow uses a synthetic company directory. Neither establishes provider or ledger throughput. The separate `python -m scripts.independence.measure_imail` run used disposable Redis and four synthetic mailboxes. Concurrent attachment, message and signature p95 values were 72.73, 134.24 and 113.15 ms. The harness checked loss of Redis and cross-mailbox isolation. No real messages were sent.

The login exercise checked tenant denial and independent revocation with matching usernames. All 84 samples were under two seconds in this repeat. Retain earlier exceptions. Investigate Business Documents paging and Hosting workflow variance on a dedicated runner before assigning any service target.

## Workflow repeat at 752ebef

Run `python -m scripts.independence.measure_workflows` and then the same command with `--reverse`, each in its own disposable cluster. Both orders finished for all 14 products. Each used 30 timed serial reads and 40 timed reads from four concurrent clients per product, giving 1,960 timed reads across both orders. Warmups are excluded. These are local fixture results in milliseconds. Accounting reads the synthetic company directory, iMail uses scheduled repository records and Billing reads its summary with simulated usage. No external providers are involved.

| Product | Serial p95 forward | Serial p95 reverse | Concurrent p95 forward | Concurrent p95 reverse |
| --- | ---: | ---: | ---: | ---: |
| customer_operations | 22.12 | 104.75 | 249.43 | 105.91 |
| developer | 26.89 | 31.16 | 166.44 | 107.93 |
| hardware | 74.18 | 17.75 | 128.65 | 183.16 |
| identity | 32.83 | 30.85 | 212.45 | 145.91 |
| security | 21.69 | 17.08 | 61.78 | 67.06 |
| billing | 24.92 | 29.01 | 170.05 | 100.66 |
| operations | 36.99 | 36.86 | 142.93 | 288.98 |
| hosting | 43.28 | 43.94 | 140.72 | 124.21 |
| domains | 34.26 | 41.86 | 58.52 | 186.84 |
| business_documents | 47.24 | 44.42 | 186.79 | 147.96 |
| mail_operations | 13.87 | 28.24 | 144.97 | 310.93 |
| office | 18.13 | 23.48 | 63.67 | 122.94 |
| accounting | 17.91 | 18.59 | 511.77 | 174.70 |
| imail | 15.53 | 3.24 | 38.02 | 30.77 |

The earlier slow Billing reverse and Customer Operations forward samples remain in the evidence. They did not recur at the same magnitude here. Accounting's forward concurrent p95 reached 511.77 ms, compared with 174.70 ms in reverse. To isolate the variation, run `measure("accounting", engine)` from the same module three times using a fresh database per call in another disposable cluster. The concurrent p95 values were 467.62, 103.39 and 52.63 ms in order. The workload is too small to attribute the difference to a cause. Retain all samples and profile the directory and session path under sustained contention before making throughput claims. No ledger writes, live traffic or score changes were involved.

## Tenant isolation repeat at 89a0dad

The disposable `python -m scripts.independence.measure_tenant_sessions` run used three pairs of simultaneous password sign-ins per product. All 84 logins passed, including the associated checks for cross-tenant denials, account deactivation and local revocation. Measurements are in milliseconds. For six observations the nearest-rank p95 is the maximum.

| Product | Median | Maximum | Over 2 seconds |
| --- | ---: | ---: | ---: |
| hosting | 884.61 | 1060.22 | 0 |
| hardware | 1146.41 | 1231.55 | 0 |
| domains | 622.08 | 738.80 | 0 |
| office | 684.91 | 900.54 | 0 |
| security | 829.37 | 962.64 | 0 |
| operations | 1249.89 | 1507.56 | 0 |
| billing | 658.48 | 945.37 | 0 |
| identity | 731.54 | 890.28 | 0 |
| customer_operations | 975.86 | 1009.80 | 0 |
| business_documents | 638.68 | 815.90 | 0 |
| accounting | 761.40 | 978.36 | 0 |
| developer | 1025.49 | 1151.02 | 0 |
| imail | 597.55 | 897.32 | 0 |
| mail_operations | 646.64 | 684.64 | 0 |

Earlier slower samples still count. This two-client exercise did not measure sustained demand, MFA or browser latency. Repeat on a dedicated runner with larger datasets before changing criterion 13.

## Extended product reads and Accounting directory review

From the repository root, run both orders against their own disposable PostgreSQL clusters. Each client issues one request at a time. The four clients overlap. The standard commands without --sustained retain their 30 serial and 40 parallel observations per product.

```sh
python -m scripts.independence.measure_workflows --sustained
python -m scripts.independence.measure_workflows --sustained --reverse
python -m scripts.independence.measure_directory
```

Both extended runs passed locally. Each performed 30 serial reads and 400 reads across four clients per product, for a combined 840 serial and 11,200 concurrent observations. Warmups and denial checks were excluded. The table shows concurrent p95 by order and maximum observed concurrent latency in milliseconds. Product tokens were checked against another tenant and after sign-out. The iMail case checks a cancelled job and attachment through the scoped repository and rejects the other mailbox. It does not measure delivery. Other regression tests were active during these samples.

| Product | Resource | Forward p95 | Reverse p95 | Maximum |
| --- | --- | ---: | ---: | ---: |
| customer_operations | application/review | 208.12 | 208.24 | 461.36 |
| developer | reviews/pending | 209.21 | 328.71 | 715.07 |
| hardware | equipment | 177.43 | 236.04 | 531.2 |
| identity | security/sessions | 260.29 | 281.15 | 856.5 |
| security | summary | 135.33 | 154.31 | 367.31 |
| billing | summary | 146.16 | 224.03 | 379.34 |
| operations | thresholds?hostname=test-0.example.invalid | 204.79 | 231.33 | 416.86 |
| hosting | usage | 233.7 | 337.27 | 601.87 |
| domains | draft-ttl | 211.26 | 237.45 | 702.59 |
| business_documents | documents | 144.5 | 234.86 | 482.23 |
| mail_operations | queue | 124.65 | 158.34 | 475.77 |
| office | documents/open | 163.33 | 108.35 | 600.74 |
| accounting | companies | 101.97 | 100.07 | 352.19 |
| imail | repository.scheduled | 43.98 | 34.33 | 221.91 |

### Accounting scope cost

Use the same measure_directory module with the Accounting package at [7ffe272](https://github.com/ithute-stak/ithute/commit/7ffe272142e361efc50b413b1946bf4dc9acb790) and with the updated package. The module creates two synthetic grants per member, checks both roles and a foreign company, then reports the median of six batch times divided by 300 checks. Each configuration performs 1,800 checks. The previous implementation took 3.07, 17.05 and 632.85 microseconds per lookup for 1, 128 and 2,048 members respectively. The configuration index took 0.75, 0.82 and 1.47 microseconds in the same order. The two runs shared the runner with other tests. Results include scope assertions and exclude constructing the index. Index storage grows with configured grants. No database decision, membership status or session is cached. DatabaseDirectory still checks current grants on every call.

This component cost does not explain the full variation in HTTP times. The two-company workflow uses a single configured member. No external load test or service objective has been established. Keep the historical performance scores pending independent measurements.

## Session cleanup under contention

The shared login at 717963a attempted to remove all expired sessions on each successful sign-in. On a disposable Hosting database, hold a row lock on a committed expired session for tenant A, then sign in as tenant B on another connection with a 350 ms PostgreSQL lock timeout. The earlier delete blocked with SQLSTATE 55P03. The same isolated exercise passed with bounded cleanup. This demonstrates one source of contention. It cannot establish why earlier uninstrumented sign-ins were slow.

Run `python -m scripts.independence.test_session_cleanup` from the repository root with the shared backend, security and test dependencies, psycopg and local PostgreSQL tools. Each disposable product store is exercised first with local credentials and then with security enabled. The first tenant has a locked expired session, 129 other expired sessions and a valid session. The second tenant signs in while the lock is held. Exactly two expired rows must remain and the locked token must still be denied. The next sign-in after release removes the backlog, leaving valid sessions usable until explicit logout. Cross-tenant reads must fail. The lock timeout belongs to the fixture only. Password processing, MFA, token expiry and explicit revocation are unchanged.

The first two columns below show one local sign-in per security mode while the row was locked. The last two show maximum latency across six sign-ins per product from two runs of `python -m scripts.independence.measure_tenant_sessions`. This separate workload pairs two tenants with equal usernames and distinct passwords. The first run overlapped local regressions and the second ran after they exited. All values are milliseconds.

| Product | Locked row, security off | Locked row, security on | Paired maximum with other tests | Paired maximum on repeat |
| --- | ---: | ---: | ---: | ---: |
| accounting | 786.03 | 1276.12 | 770.88 | 1513.42 |
| billing | 922.23 | 1041.47 | 1188.5 | 1135.12 |
| business_documents | 862.52 | 1326.83 | 1024.09 | 1280.99 |
| customer_operations | 917.29 | 730.85 | 1207.22 | 1019.47 |
| developer | 1003.88 | 558.44 | 913.95 | 933.83 |
| domains | 872.16 | 1205.15 | 1494.19 | 1789.48 |
| hardware | 1322.48 | 626.9 | 3173.67 | 1588.37 |
| hosting | 1027.78 | 1435.4 | 1642.15 | 1690.12 |
| identity | 1110.24 | 1200.16 | 1821.63 | 1735.21 |
| imail | 615.01 | 1032.22 | 1085.68 | 782.15 |
| mail_operations | 765.8 | 720.0 | 1489.93 | 814.87 |
| office | 639.19 | 667.85 | 934.89 | 1287.13 |
| operations | 1109.69 | 815.45 | 1659.34 | 1439.66 |
| security | 763.83 | 1182.48 | 1940.04 | 1303.58 |

All 28 locked-row checks and 168 paired sign-ins passed identity, tenant and revocation checks. Two Hardware sign-ins in the first paired run exceeded two seconds. Retain earlier timing flags for all products. A login may defer cleanup if rows stay locked, and idle products do no login-driven cleanup. Check expired backlog and lock duration under sustained representative load before assessing capacity. Never count an expired row as an active session solely because it is still stored.

## Hosting usage during reservation cancellation

Run `python -I scripts/independence/rehearse.py --native hosting` on the disposable PostgreSQL setup. The fixture opens a reader with two valid reservations and commits a cancellation through the product API on a separate connection after the database count has been computed. At f7ac53c the reader mixed the old count with the new storage total. The updated reader obtains all five fields in one SQL statement. It returns the entire earlier view, then one database and its correct storage on the next read. An unrelated tenant sees zeros. The two aggregates each return exactly one row, including on an empty store. Suspended projects remain metered. Legacy database counts still include cancelled records by default.

For the timing comparison, call `measure("hosting", engine, sustained=True)` in `scripts.independence.measure_workflows` on a fresh disposable database per run. Use separate Python processes for the original and changed packages in the order shown. Each exercises the existing data and tenant assertions, 30 sequential reads and four clients performing 100 reads each. The local run overlapped unrelated regressions. Values are milliseconds.

| Package | Sequential p95 | Four-client median | Four-client p95 | Four-client maximum |
| --- | ---: | ---: | ---: | ---: |
| f7ac53c | 192.30 | 140.55 | 364.64 | 928.42 |
| Single statement | 169.49 | 87.12 | 209.36 | 653.15 |
| Single statement | 34.76 | 115.85 | 269.00 | 588.12 |
| f7ac53c | 52.27 | 111.00 | 276.13 | 396.87 |

All 1,720 measured requests passed, along with the foreign tenant and revoked session checks. The previous design ran five aggregate queries per usage read. The new version ran one. The second comparison shows a smaller p95 difference and a higher maximum on the changed version. Repeat with a larger inventory on a dedicated runner before assigning a service target. These observations cannot resolve the password login flag or establish external billing correctness.

## Concurrent tenant repeat at a84bbdd

Run `python -m scripts.independence.measure_tenant_sessions` with the shared package and disposable PostgreSQL tools. The [tested revision](https://github.com/ithute-stak/ithute/commit/a84bbdd346bee98fe204aa55c62dbd4f436c5ad1) used the same username and subject in two different tenants with different passwords. Three simultaneous pairs per product yielded 84 distinct session checks. Each token worked for its own account and failed in the opposite tenant. Disabling one account preserved access in the second tenant. Sign-out then revoked each remaining token.

| Product | Median login (ms) | Slowest login (ms) |
| --- | ---: | ---: |
| hosting | 1299.09 | 1687.23 |
| hardware | 726.22 | 828.25 |
| domains | 754.26 | 864.53 |
| office | 628.13 | 752.78 |
| security | 923.12 | 1409.46 |
| operations | 795.94 | 1045.48 |
| billing | 807.01 | 1184.65 |
| identity | 633.07 | 857.84 |
| customer_operations | 633.33 | 772.75 |
| business_documents | 630.63 | 680.14 |
| accounting | 876.15 | 912.89 |
| developer | 647.94 | 675.79 |
| imail | 979.85 | 1147.73 |
| mail_operations | 905.33 | 1278.17 |

All 84 sign-ins finished within two seconds. The 1,687.23 ms maximum was in Hosting. Six observations per product do not resolve the earlier contention flags. Repeat on dedicated hardware with larger tenant histories, sustained traffic and independent review before reassessing performance.

## Sustained workflow repeat at abbcb89

The [Billing adapter correction](https://github.com/ithute-stak/ithute/commit/abbcb89493a036e2cc4b84152d2c6ded36998d42) was measured in both orders using separate disposable clusters. Run from the repository root with the product adapters installed.

```sh
python -m scripts.independence.measure_workflows --sustained
python -m scripts.independence.measure_workflows --sustained --reverse
```

Each product completed 30 serial and 400 concurrent observations per order with four clients. The 12,040 observations exclude warmups. Thirteen workflows checked authenticated in-process responses, tenant isolation and rejection after revocation. iMail measured a mailbox-scoped repository read separately. Times are milliseconds. F and R denote forward and reverse order. The maximum covers both concurrent samples.

| Product | Resource | Serial p95 F | Serial p95 R | Concurrent p95 F | Concurrent p95 R | Concurrent max |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| customer_operations | application/review | 72.59 | 36.01 | 259.52 | 186.77 | 446.58 |
| developer | reviews/pending | 38.61 | 60.01 | 268.85 | 152.98 | 554.11 |
| hardware | equipment | 38.33 | 59.71 | 213.96 | 284.21 | 556.94 |
| identity | security/sessions | 79.78 | 68.35 | 223.75 | 245.26 | 655.07 |
| security | summary | 68.5 | 20.49 | 123.81 | 128.62 | 344.98 |
| billing | summary | 43.06 | 43.11 | 258.78 | 167.65 | 739.19 |
| operations | thresholds?hostname=test-0.example.invalid | 68.92 | 49.41 | 288.99 | 267.65 | 501.55 |
| hosting | usage | 67.71 | 73.79 | 203.44 | 207.95 | 552.24 |
| domains | draft-ttl | 25.58 | 32.68 | 204.45 | 227.34 | 625.1 |
| business_documents | documents | 52.38 | 63.01 | 202.49 | 248.21 | 549.81 |
| mail_operations | queue | 29.33 | 40.19 | 153.46 | 194.06 | 424.16 |
| office | documents/open | 34.91 | 15.21 | 218.99 | 250.26 | 590.4 |
| accounting | companies | 18.77 | 13.25 | 119.19 | 175.13 | 723.09 |
| imail | repository.scheduled | 15.74 | 6.67 | 59.36 | 36.85 | 236.87 |

Operations had the highest concurrent p95 in the forward run and Hardware in reverse. Billing had the longest single concurrent observation. This workspace also ran independent regressions during sampling. Different contention, small synthetic histories and in-process requests limit comparisons with earlier measurements. Keep the reviewed scores unchanged. Repeat on dedicated hardware with larger synthetic histories and sustained concurrent writes before drawing capacity conclusions.

## Two-tenant repeat at b786def

After the other local regressions finished, `python -m scripts.independence.measure_tenant_sessions` ran on [b786def](https://github.com/ithute-stak/ithute/commit/b786defda50dd2644c3f313775659dfcef082f5c). For each product three pairs signed in concurrently with the same synthetic username in separate tenants. Each session had to read its own account, reject the other tenant and respect scoped deactivation or logout. None of the 84 sign-ins exceeded two seconds. These six samples per product cannot close the earlier contention findings. They exclude provider traffic and network delay.

| Product | Median ms | Maximum ms |
| --- | ---: | ---: |
| hosting | 597.84 | 793.05 |
| hardware | 650.23 | 940.51 |
| domains | 971.96 | 1653.76 |
| office | 781.37 | 1094.47 |
| security | 792.08 | 1029.69 |
| operations | 1189.74 | 1240.22 |
| billing | 734.44 | 865.03 |
| identity | 727.96 | 1254.01 |
| customer_operations | 816.73 | 1093.79 |
| business_documents | 1197.74 | 1363.7 |
| accounting | 1101.58 | 1396.1 |
| developer | 1239.38 | 1293.86 |
| imail | 708.9 | 824.99 |
| mail_operations | 1340.12 | 1508.3 |

## Expired session backlog

The two workflow runs used [17411c4](https://github.com/ithute-stak/ithute/commit/17411c4a44780c1cfa4c3a7a26be1a4b66b13b79). Run `python -m scripts.independence.measure_workflows --sustained` then repeat with `--sustained --reverse`. Each product completed 30 serial and 400 four-client reads per direction, including the tenant denial and logout checks outside the timed samples. The two runs totalled 12,040 timed reads. The highest concurrent p95 was 447.38 ms in Developer going forward and 257.30 ms in Hardware going backward.

For the subsequent sign-in comparison run `python -m scripts.independence.measure_tenant_sessions --backlog` then `python -m scripts.independence.measure_tenant_sessions` in separate disposable clusters. The first command inserts 8,192 expired entries for a third inactive account per product. Each pair signs into two distinct tenants using the same synthetic username. Check the expired and live counts after each pair and again after scoped deactivation and logout. All stores retained exactly 7,424 expired rows and zero live sessions after the final check. The default exercise creates no backlog.

All times below are milliseconds. The login columns give the maximum of six requests and the count exceeding two seconds. Workflow columns give the p95 for concurrent reads only.

| Product | Backlog max | Over 2 s | Default max | Over 2 s | Forward p95 | Reverse p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| hosting | 1739.39 | 0 | 1041.37 | 0 | 208.72 | 244.58 |
| hardware | 813.27 | 0 | 847.3 | 0 | 326.21 | 257.3 |
| domains | 1347.79 | 0 | 986.36 | 0 | 188.04 | 241.2 |
| office | 1253.35 | 0 | 1118.75 | 0 | 217.95 | 186.64 |
| security | 659.27 | 0 | 881.61 | 0 | 64.46 | 122.2 |
| operations | 869.39 | 0 | 727.35 | 0 | 145.83 | 222.46 |
| billing | 1208.04 | 0 | 909 | 0 | 220.89 | 166.73 |
| identity | 1466.72 | 0 | 614.93 | 0 | 274.41 | 179.86 |
| customer_operations | 663.32 | 0 | 873.37 | 0 | 189.91 | 146.75 |
| business_documents | 1295.08 | 0 | 980.55 | 0 | 234.35 | 220.56 |
| accounting | 827.88 | 0 | 955.96 | 0 | 227.7 | 122.93 |
| developer | 1440.72 | 0 | 1426.93 | 0 | 447.38 | 241.34 |
| imail | 1058.17 | 0 | 1078.42 | 0 | 106.13 | 51.81 |
| mail_operations | 1185.54 | 0 | 605.71 | 0 | 184.39 | 190.68 |

There were 0 of 84 requests over two seconds with a backlog and 0 of 84 in the default repeat. These were sequential runs on a shared development executor with synthetic fixtures. Contention, order and small sample sizes limit comparisons. Keep historical exceptions and require sustained representative load and independent measurement before raising any performance rating.

### Independent runner comparison

The product architecture workflow repeats `python -m scripts.independence.measure_tenant_sessions --backlog` in the existing PostgreSQL persistence job. The script creates its own loopback cluster. It prints a single aggregate row for each product. Check that all 14 products appear exactly once, with six timed sign-ins and 7,424 expired rows remaining per product. Inspect maximum latency and counts above two seconds separately for each product. The job must fail on an isolation, revocation or cleanup discrepancy. Latency remains a review signal. Six observations per product cannot establish production capacity or resolve historical contention on their own.

## Two-order sign-in check at be91555

The [draft revision](https://github.com/ithute-stak/ithute/commit/be915557413bfce03aad936f422ecb92e1caa31f) passed local `python -m scripts.independence.measure` and the same command with `--reverse`, each in a fresh disposable cluster. Across both runs 140 timed logins, 840 serial reads and 1,120 concurrent reads passed. The [separate CI exercise](https://github.com/ithute-stak/ithute/actions/runs/52810712997/job/163472648762) ran six concurrent sign-ins in pairs per product against 8,192 expired sessions. It verified 7,424 remaining per store. All timings below are milliseconds.

| Product | Login max forward | Login max reverse | Concurrent account p95 forward | Concurrent account p95 reverse | CI backlog login max |
| --- | ---: | ---: | ---: | ---: | ---: |
| accounting | 689.39 | 777.35 | 225.77 | 253.85 | 431.89 |
| billing | 690.34 | 775.51 | 148.83 | 370.82 | 428.93 |
| business_documents | 775.97 | 879.10 | 65.23 | 92.56 | 433.49 |
| customer_operations | 791.46 | 704.38 | 217.12 | 271.16 | 445.46 |
| developer | 771.68 | 735.84 | 58.48 | 92.62 | 428.76 |
| domains | 790.51 | 1029.02 | 132.60 | 79.55 | 432.73 |
| hardware | 765.90 | 763.75 | 167.15 | 43.08 | 451.47 |
| hosting | 596.60 | 655.20 | 51.76 | 139.01 | 427.79 |
| identity | 839.20 | 971.82 | 193.46 | 105.78 | 437.25 |
| imail | 684.93 | 1013.00 | 62.19 | 115.07 | 426.74 |
| mail_operations | 790.30 | 901.96 | 74.48 | 70.15 | 432.03 |
| office | 673.88 | 635.39 | 72.78 | 186.15 | 458.04 |
| operations | 863.29 | 764.68 | 57.75 | 157.62 | 429.90 |
| security | 611.17 | 820.48 | 52.35 | 251.48 | 427.28 |

The largest local sign-in time was 1,029.02 ms for Domains in reverse order. The maximum with a backlog on CI was 458.04 ms for Office. No sample exceeded two seconds. Different machines and concurrency make direct speed comparisons unreliable. Retain the historical flags. These small synthetic tests do not establish sustained latency under representative workloads.

## Sustained paired sign-ins

Run the following from the repository root with the shared package and psycopg installed, PostgreSQL tools on PATH and no existing database. Each command creates a new disposable cluster.

```sh
python -m scripts.independence.measure_tenant_sessions --backlog --sustained
python -m scripts.independence.measure_tenant_sessions --backlog --sustained --reverse
python -m scripts.independence.measure_tenant_sessions --backlog
```

Two tenants use the same name and subject with different synthetic passwords. Each pair starts at a barrier. Check every token against both tenants, then revoke one account and sign the other out session by session. Require distinct sessions, the intended tenant and product, denial across tenant boundaries and rejection after revocation. Keep the password policy fixed. Measure only the in-process login request.

Each long run covers 50 pairs per product. The first 64 successful sign-ins remove 8,192 expired records in batches of 128. Verify the count after every pair and measure the next 36 sign-ins separately. Keep the original three-pair sample with 7,424 expired rows still pending. Preserve two-second exceedances as observations.

Local observations in milliseconds. A preliminary forward run used the 2153d91 runtime and the long loop before adding split metrics. The reverse run started on the same runtime and overlapped other disposable regression work. The short run used the revised shared cleanup. These orders and different workloads cannot establish a speedup.

| Product | Forward p95 | Reverse p95 | Reverse draining p95 | Reverse drained p95 | Reverse max | Revised short max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| accounting | 785.24 | 847.61 | 886.22 | 759.19 | 1041.33 | 621.85 |
| billing | 757.86 | 784.44 | 869.16 | 784.44 | 1103.53 | 783.14 |
| business_documents | 692.18 | 846.57 | 846.57 | 888.41 | 1015.07 | 883.74 |
| customer_operations | 733.13 | 1229.65 | 1229.65 | 1416.22 | 1508.30 | 802.06 |
| developer | 770.21 | 760.23 | 776.36 | 716.78 | 870.52 | 1170.86 |
| domains | 873.01 | 1058.34 | 1058.34 | 1148.94 | 1367.98 | 848.57 |
| hardware | 798.32 | 1368.19 | 1457.81 | 967.88 | 1585.44 | 827.42 |
| hosting | 824.18 | 1197.68 | 1197.68 | 1198.30 | 2322.70 | 1265.16 |
| identity | 700.74 | 1055.57 | 1021.08 | 1262.15 | 1678.86 | 712.92 |
| imail | 807.14 | 799.32 | 777.50 | 972.52 | 1019.62 | 759.80 |
| mail_operations | 700.87 | 756.98 | 766.59 | 725.80 | 1024.78 | 796.57 |
| office | 845.65 | 1046.87 | 1046.87 | 1096.45 | 1165.29 | 1130.47 |
| operations | 750.79 | 902.59 | 1012.27 | 803.35 | 1348.22 | 1176.31 |
| security | 742.83 | 826.91 | 833.83 | 693.79 | 966.57 | 712.24 |

Above two seconds in forward, reverse and short order respectively were 0/1,400, 2/1,400 and 0/84. Peaks were 1290.41, 2322.70, 1265.16 ms respectively. Both reverse-order exceptions occurred in Hosting while draining the backlog (peak 2,322.70 ms). The following 36 requests there peaked at 1,323.95 ms. Other regression work overlapped this run. The samples do not isolate the cause of the delay. Both long runs drained every backlog. Retain earlier exceptions for Domains, Hardware, Hosting and Mail Operations. Two in-process clients cannot establish capacity under representative traffic, network delays, independent devices or Identity service latency. Review the new sustained step on the exact draft commit separately.

## Bounded cleanup repeat at 41d42b6

[41d42b6](https://github.com/ithute-stak/ithute/commit/41d42b655a018adb8dae81a7db0df3c20c984af1) passed all 16 workflows and [20 architecture jobs](https://github.com/ithute-stak/ithute/actions/runs/52842867456). The [persistence job](https://github.com/ithute-stak/ithute/actions/runs/52842867456/job/163581517371) verified locked-row cleanup for all products with security off and on. The [shared job](https://github.com/ithute-stak/ithute/actions/runs/52842867456/job/163581517390) verified 1,400 sign-ins across 14 disposable stores. The [same commands](#sustained-paired-sign-ins) used forward order locally with no concurrent local regression suite, reverse order in the shared job, and the short forward check in persistence. Each long run checked all 1,400 sessions and reached zero expired records in every store. The short run stopped at 7,424 expired records per store as intended.

| Product | Local p95 ms | Local max ms | CI draining p95 ms | CI drained p95 ms | CI p95 ms | CI max ms | CI above 2 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| accounting | 742.32 | 825.02 | 439.09 | 436.56 | 438.00 | 443.13 | 0 |
| billing | 916.54 | 1073.48 | 437.38 | 436.26 | 437.32 | 495.33 | 0 |
| business_documents | 802.45 | 1060.65 | 439.51 | 433.60 | 438.33 | 440.76 | 0 |
| customer_operations | 843.07 | 889.91 | 436.26 | 437.80 | 436.26 | 464.55 | 0 |
| developer | 749.72 | 821.51 | 444.70 | 444.69 | 444.69 | 492.92 | 0 |
| domains | 760.83 | 829.84 | 437.81 | 437.96 | 437.81 | 440.01 | 0 |
| hardware | 1153.33 | 1479.18 | 442.69 | 439.78 | 439.78 | 525.11 | 0 |
| hosting | 1022.66 | 1240.64 | 437.28 | 436.17 | 436.63 | 439.05 | 0 |
| identity | 1070.81 | 1393.60 | 441.19 | 435.75 | 437.49 | 530.60 | 0 |
| imail | 801.11 | 899.13 | 444.57 | 439.63 | 441.50 | 456.07 | 0 |
| mail_operations | 876.36 | 1029.58 | 444.77 | 454.92 | 445.27 | 461.59 | 0 |
| office | 1073.96 | 1282.21 | 437.59 | 436.64 | 437.35 | 560.64 | 0 |
| operations | 1250.03 | 1546.94 | 439.53 | 436.18 | 438.11 | 521.36 | 0 |
| security | 1107.68 | 1163.64 | 437.27 | 440.69 | 437.36 | 446.90 | 0 |

The local run recorded 0/1,400 requests above two seconds and a peak of 1546.94 ms. CI recorded 0/1,400 in the long run and 0/84 in the short run. CI maxima were 560.64 and 307.24 ms respectively. Keep the two earlier Hosting exceptions. These runs do not isolate the cause of prior delays or demonstrate full application capacity. Criterion 13 remains 5/10 for Hosting, Hardware, Domains and Mail Operations and 6/10 for the other ten products.

## Standalone iMail inbox paging

Run `python -m scripts.independence.measure_imail --pages` using the [isolated procedure](ISOLATED_OPERATIONS.md#standalone-imail-inbox-paging). These local TestClient samples use four accounts, simulated IMAP and temporary Redis. Each workload has 30 serial and 40 concurrent samples. Archive timings cover the first 50 rows, with one individual fallback. Latencies are milliseconds.

| Workload | Serial median | Serial p95 | Serial max | Concurrent median | Concurrent p95 | Concurrent max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Archive page | 79.02 | 257.75 | 353.09 | 495.16 | 1016.18 | 1179.63 |
| Attachment | 10.74 | 30.04 | 33.90 | 42.38 | 215.52 | 242.96 |
| Message | 10.35 | 21.56 | 24.18 | 62.25 | 296.95 | 357.97 |
| Signature | 4.11 | 10.61 | 10.62 | 29.53 | 61.94 | 64.94 |

Each 257-message traversal used three page fetches and two individual fallbacks. A separate paired check of two archives used 514 FETCH commands on 6207099 and 10 with batching. Elapsed times overlapped (1.046 and 1.415 seconds before, 1.333 and 1.389 after). This demonstrates fewer requests in that fixture only. Keep criterion 13 at 6/10. Measure sustained use with concurrent writes, larger messages, server latency and memory pressure separately.

## Office at the document limit

Run `python -m scripts.independence.measure_office` with the [disposable Office drills](ISOLATED_OPERATIONS.md#restored-office-revision-and-format-checks). Two synthetic tenants share the same subject, address and 100 document identifiers. Each holds five encrypted revisions per document. Four authenticated clients alternate owners across lanes and verify the exact document set, latest title, revision, scope and cache policy for every response. The 30 serial requests use the first tenant. The four concurrent lanes issue 100 requests each.

| Local run in milliseconds | Serial median | Serial p95 | Serial peak | Concurrent median | Concurrent p95 | Concurrent peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Revision selection fix | 10.65 | 15.14 | 18.63 | 55.17 | 190.78 | 331.82 |
| Revision and format checks | 18.21 | 60.36 | 99.48 | 78.94 | 144.70 | 291.52 |

The second sample overlapped local regressions. Neither sample isolates the cost of the write checks. These are list requests against 1,000 retained synthetic revisions using TestClient and loopback PostgreSQL. They exclude document rendering, large payload downloads, remote key services and production traffic. Performance remains 6/10.

## Product reads with verified Domains fixtures

On the first local pass at [4449f3d](https://github.com/ithute-stak/ithute/commit/4449f3daaaa7599bf853245785cf738a43b41a45), the Domains check rejected the old synthetic fixture after eight products. It had a verified status without an ownership timestamp. Preserve the original 25-record assertion. The updated fixture supplies both pieces of evidence. The separate [negative rehearsal](ISOLATED_OPERATIONS.md#domains-ownership-checks-after-restore) still checks that missing evidence hides records and blocks edits.

The corrected runs below started from fresh clusters. Use `python -m scripts.independence.measure_workflows --sustained`, then repeat with `--reverse`. Each order measures 30 serial and 400 concurrent reads per product across four concurrent lanes, excluding warm-ups. Times below are milliseconds. Each peak is the slowest concurrent request in that run.

| Product | Read | Forward serial p95 | Forward concurrent p95 | Forward peak | Reverse serial p95 | Reverse concurrent p95 | Reverse peak |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| imail | repository.scheduled | 2.70 | 10.07 | 126.73 | 2.99 | 30.02 | 71.38 |
| office | documents/open | 12.64 | 45.42 | 138.13 | 18.58 | 122.29 | 284.91 |
| accounting | companies | 9.49 | 31.91 | 132.90 | 8.63 | 35.45 | 122.76 |
| business_documents | documents | 57.41 | 154.69 | 296.52 | 26.40 | 103.01 | 254.13 |
| billing | summary | 46.60 | 117.90 | 211.48 | 11.70 | 61.33 | 174.70 |
| hosting | usage | 64.03 | 97.97 | 195.91 | 40.45 | 88.70 | 141.70 |
| domains | draft-ttl | 22.24 | 93.71 | 184.52 | 14.72 | 100.21 | 342.08 |
| mail_operations | queue | 7.55 | 49.29 | 196.84 | 64.03 | 217.43 | 436.90 |
| hardware | equipment | 15.28 | 274.62 | 745.35 | 28.76 | 165.83 | 480.02 |
| customer_operations | application/review | 58.57 | 204.73 | 593.04 | 86.30 | 96.96 | 629.91 |
| developer | reviews/pending | 60.29 | 114.15 | 273.41 | 23.30 | 135.36 | 457.02 |
| identity | security/sessions | 20.00 | 99.09 | 344.32 | 17.75 | 110.42 | 288.57 |
| security | summary | 12.15 | 49.16 | 202.41 | 20.72 | 58.71 | 108.04 |
| operations | thresholds | 44.20 | 160.42 | 283.04 | 18.51 | 98.33 | 206.59 |

All 12,040 measured reads passed. The serial peak was 166.82 ms. The two highest concurrent peaks were Hardware at 745.35 ms and Customer Operations at 629.91 ms. These samples overlapped local regression work. They exercise selected synthetic reads, including an iMail repository query and an Accounting company lookup. They exclude delivery, posting and external providers. Retain the earlier password latency exceptions and existing scores. A fast read cannot resolve an unrelated sign-in discrepancy.

## Paired sign-ins over local HTTP

Run `python -m scripts.independence.measure_tenant_sessions --loopback --backlog` and then repeat with `--reverse`. Use a disposable environment with the existing prerequisites and Uvicorn. Each product identity uses the shared login API, a new PostgreSQL database and a temporary HTTP server restricted to an ephemeral IPv4 loopback socket. Two clients ignore proxy settings and redirects. The 8,192 expired rows belong to a separate disabled tenant. The test checks the remaining count after each pair, tenant denial, revocation and all session identities. The short sample intentionally leaves 7,424 expired sessions before the temporary store is discarded.

Run `python -m scripts.independence.test_session_cleanup` separately. Under the existing account lock, a successful password check only writes the account row if a failure or retry value needs clearing. Earlier clean sign-ins wrote a new PostgreSQL row version even with both fields at zero. Check the account row version before and after two clean sign-ins, then verify failed-password recording, reset of an elapsed block and continued tenant isolation in both security modes. The session and security event writes remain necessary.

All values below are milliseconds. Each HTTP maximum covers six password sign-ins. The last two columns show a single in-process sign-in with an unrelated expired row locked.

| Product | HTTP forward maximum | HTTP reverse maximum | Locked, security off | Locked, security on |
| --- | ---: | ---: | ---: | ---: |
| hosting | 1060.73 | 602.93 | 564.48 | 548.78 |
| hardware | 571.30 | 751.99 | 662.39 | 569.89 |
| domains | 821.12 | 1089.27 | 835.53 | 528.91 |
| office | 961.77 | 891.07 | 578.57 | 541.88 |
| security | 806.08 | 729.96 | 571.57 | 662.93 |
| operations | 1022.36 | 573.82 | 555.40 | 648.68 |
| billing | 955.98 | 910.34 | 588.09 | 568.37 |
| identity | 866.31 | 1059.91 | 807.61 | 648.15 |
| customer_operations | 769.65 | 964.51 | 663.22 | 1041.69 |
| business_documents | 579.18 | 1155.33 | 861.76 | 644.11 |
| accounting | 1071.98 | 902.51 | 834.78 | 645.40 |
| developer | 716.78 | 891.21 | 621.04 | 604.12 |
| imail | 1014.16 | 878.34 | 549.17 | 558.77 |
| mail_operations | 1193.88 | 1218.25 | 789.11 | 622.89 |

All 168 HTTP sign-ins passed. None exceeded two seconds. Concurrent local test work and different ordering limit comparison. Keep all previous exceptions. The row version check demonstrates fewer writes and makes no latency claim. These synthetic HTTP checks exclude TLS, mobile devices, production scale, optional providers and product-specific business activity. Keep the 1,400-request in-process regression separate.

## Sustained local HTTP at 86118e5

Run `python -m scripts.independence.measure_tenant_sessions --loopback --backlog --sustained` on [86118e5](https://github.com/ithute-stak/ithute/commit/86118e53142a5df0d6ff7e8645150e9739d46108) in the same isolated environment. Each product completed 50 paired rounds across two tenants. Each started with 8,192 expired rows and ended with zero. Each row below covers 100 sign-ins, 64 while draining the backlog and 36 after it cleared. No sign-in exceeded two seconds.

| Product | Median ms | p95 ms | Maximum ms |
| --- | ---: | ---: | ---: |
| hosting | 558.37 | 697.70 | 1267.81 |
| hardware | 565.19 | 862.52 | 961.11 |
| domains | 542.62 | 735.55 | 833.53 |
| office | 550.38 | 726.71 | 838.91 |
| security | 549.47 | 687.19 | 766.52 |
| operations | 608.93 | 800.21 | 1018.56 |
| billing | 538.42 | 679.91 | 789.83 |
| identity | 545.62 | 757.86 | 959.38 |
| customer_operations | 587.08 | 854.54 | 917.18 |
| business_documents | 564.20 | 838.40 | 946.98 |
| accounting | 552.65 | 804.88 | 1027.51 |
| developer | 696.63 | 1303.95 | 1714.08 |
| imail | 568.64 | 1080.03 | 1230.72 |
| mail_operations | 613.40 | 864.88 | 1354.87 |

The separate [CI run](https://github.com/ithute-stak/ithute/actions/runs/52862860880) peaked at 541.26 ms over 1,400 in-process sign-ins, 331.35 ms for the short in-process run and 345.23 ms for the short reverse HTTP run. The short runs each covered 84 requests. These samples retain the earlier exceptions. The two-client HTTP test measures synthetic product login traffic on loopback. It excludes TLS, provider delays, browser rendering and business workflow load. A representative workload review is still required.

## Concurrent operator reads during sign-in

The four products with historical two-second flags now have a mixed workload. Use the shared backend with its security dependencies, the four product backends, PostgreSQL tools and Python 3.12. From the repository root run each command separately. The persistence job runs the last command. Each invocation creates fresh stores.

```sh
python -m scripts.independence.measure_mixed_sessions
python -m scripts.independence.measure_mixed_sessions --reverse
python -m scripts.independence.measure_mixed_sessions --security
python -m scripts.independence.measure_mixed_sessions --security --reverse
```

Two tenants use the same synthetic username and subject with separate passwords. Two clients sign in at each barrier while two existing sessions request eight reads apiece. They read Hosting usage, Domains draft record lifetimes, Hardware inventory or the Mail Operations queue. Validate the returned tenant-specific data on each read. Verify 403 for foreign reads, 401 after each logout, and that disabling one account leaves the other tenant usable. The first 64 timed logins clear 8,192 expired sessions. Another 36 follow. With optional security enabled, check device ownership after every round, then require no devices and reconcile each actor’s password and logout events. No second factors are enrolled in this timing exercise.

Local measurements use the product code at [2081192](https://github.com/ithute-stak/ithute/commit/2081192e9ed8af23ab88d3a72fe31edf7e11cf95). Each pair below shows forward and reverse runs, in milliseconds. Each individual run measures 100 logins and 800 reads for each product. It excludes session setup, denial checks and revocation.

| Product | Security | Login p95 | Login max | Read p95 | Read max |
| --- | --- | ---: | ---: | ---: | ---: |
| hosting | off | 1176.80 / 1028.83 | 1319.73 / 1220.76 | 97.10 / 79.22 | 308.09 / 355.52 |
| domains | off | 871.05 / 1116.97 | 1055.55 / 1559.18 | 74.98 / 98.53 | 243.06 / 302.70 |
| hardware | off | 889.53 / 783.20 | 1236.50 / 897.03 | 71.62 / 47.88 | 223.76 / 251.74 |
| mail_operations | off | 699.86 / 851.86 | 849.73 / 1209.37 | 40.07 / 44.34 | 219.95 / 178.21 |
| hosting | on | 805.52 / 687.37 | 931.83 / 1286.54 | 52.56 / 50.70 | 173.47 / 220.09 |
| domains | on | 859.22 / 723.01 | 1080.65 / 1047.58 | 67.32 / 62.73 | 297.87 / 263.69 |
| hardware | on | 992.69 / 722.26 | 1138.93 / 1012.45 | 91.37 / 50.39 | 372.94 / 194.45 |
| mail_operations | on | 778.42 / 798.39 | 1092.39 / 1111.00 | 55.01 / 64.81 | 263.70 / 241.89 |

None of 1,600 logins or 12,800 measured reads exceeded two seconds. These loopback observations use small synthetic datasets, a simulated queue and no external network. They cannot establish production capacity or isolate the cost of optional security on a shared executor. Keep the earlier contention flags and repeat with representative data sizes and sustained mixed activity on a separately assessed test environment.

## Exact Domains draft lifetime comparison

Run each command in a fresh local environment with the shared backend, Domains backend, PostgreSQL tools and Python 3.12.

```sh
python -m scripts.independence.measure_domain_ttl
python -m scripts.independence.measure_domain_ttl --security
```

The fixture retains 512 unpublished synthetic records in each of two tenants, four independently authenticated readers, and an unusable external provider. Each invocation measures 100 serial and 400 concurrent exact metadata reads, including records outside the first listing page. Validate each result's domain ID, host, type, revision, lifetime and unpublished state. Reject a foreign record in the current tenant, reject the other tenant's route and confirm each reader is revoked after logout. Compare all product tables before and after. There is no real DNS query or publication.

| Optional security | Serial median ms | Serial p95 ms | Serial max ms | Four-client median ms | Four-client p95 ms | Four-client max ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Off (repeat) | 9.06 | 14.56 | 32.67 | 29.93 | 46.98 | 146.81 |
| On | 12.83 | 25.93 | 73.77 | 28.63 | 56.07 | 137.47 |

None of the 1,000 measured requests exceeded two seconds. The initial security-off comparison (100 serial and 400 concurrent reads) peaked at 138.00 ms. No product table changed. The isolated loopback samples exclude sign-in timings, MFA enrolment, writes, browser rendering, TLS, external network and production volumes. Keep the historical performance deductions and repeat with representative workloads on a separately assessed environment. These results do not establish production capacity or ownership evidence.

## Exact delivery receipt comparison

Run `python -m scripts.independence.measure_delivery_receipt` and again with `--security` on a dedicated non-production runner. Each local sample retained 512 encrypted quantity-only notes across four owners in two tenants, with 100 serial reads and 400 reads on four concurrent signed-in clients. The product provider is disabled; a second owner in the same tenant receives 404 and another tenant receives 403. Independent logout is verified and all product tables remain unchanged during reads.

| Optional local security | Serial p95 (ms) | Four-client p95 (ms) | Four-client max (ms) | Over 2 seconds |
| --- | ---: | ---: | ---: | ---: |
| Off | 17.99 | 66.93 | 189.76 | 0 |
| On | 21.94 | 97.97 | 210.84 | 0 |

These are 1,000 bounded synthetic receipt reads, not sustained write capacity, live customer load, an authentication timing sample or production throughput. Retain the earlier timing exceptions and independent performance acceptance gaps.

## Representative reviewed workflows with concurrent reads and sign-ins

Run in a fresh disposable test environment with the four product packages, Python 3.12, shared sign-in and optional security dependencies, PostgreSQL tools and loopback HTTP:

```sh
python -m scripts.independence.measure_reviewed_changes
python -m scripts.independence.measure_reviewed_changes --security --reverse
```

Each product uses two independent synthetic tenants, 512 records each, 24 reviewed operator workflows per tenant, 384 authenticated read batches, and 48 additional concurrent password logins with explicit logout. Domain writes compare the reviewed revision and exact TTL without publishing DNS. Hardware writes compare the immutable equipment and reviewed maintenance window without contacting a real agent. Hosting cancels only pre-existing synthetic, audited, unclaimed reservations, comparing quota metering and inventory without allocating a database. Mail Operations retains 488 previously approved synthetic queue reviews per tenant; new requests require a different local reviewer, and neither approval nor replay dispatches mail. Pending lists and queue identities remain exact. Every product rejects unauthorized, cross-tenant or stale/conflicting changes; verifies receipts and all final rows and audit evidence. The six concurrent lanes span two writers, two readers and two sign-in/sign-out workers; Mail Operations additionally uses separate authenticated reviewer clients. Report count, median, p95, maximum and two-second review flags for complete reviewed workflows, read batches and sign-ins. All stores are newly created and removed; provider callbacks fail if an external operation is attempted.

Local **SQLite sequential fixture-only** evidence (not a performance or real authentication result): `python -m scripts.independence.measure_reviewed_changes --fixture-only` passed all four products. Each passed 48 reviewed workflows and 384 read batches; reconciled 1,024 product records and, respectively, 48 Domains, 1,072 Hardware, 1,072 Hosting and 2,048 Mail Operations audit events. The real PostgreSQL/loopback security-off and security-on runs in both orders remain required. Existing flags remain at 5/10 until the additional measurements and independent representative-workload assessment justify a rubric decision. No production throughput or external acceptance claim.

## Exact Operations threshold comparison

Run `python -m scripts.independence.measure_operations_thresholds` and again with `--security`, using isolated PostgreSQL, the Operations package and shared authentication dependencies. Each fixture includes 512 synthetic servers and 3,328 audit events across two tenants with identical hostnames, differing settings and distinct version histories. Four independently signed-in readers make 100 serial and 400 concurrent threshold comparisons. Each response must match the exact owned server, hostname, tenant, limits and history revision; unknown hosts, foreign routes and use after logout are rejected. No provider is available; the original and final product snapshots must be identical.

| Optional local security | Serial median ms | Serial p95 ms | Serial max ms | Four-client median ms | Four-client p95 ms | Four-client max ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Off | 8.22 | 15.44 | 18.06 | 42.61 | 92.64 | 171.73 |
| On | 9.75 | 15.92 | 58.01 | 44.12 | 86.33 | 134.65 |

All 1,000 local loopback comparisons passed; none exceeded two seconds. The timing excludes logins, MFA enrolment, writes, observation collection, TLS, browser rendering and production network conditions. Repeat on a dedicated runner with representative mixed workloads. Retain the historical performance deductions and independent acceptance requirements.


## Restricted Accounting statements after restore — acceptance candidate

The prior [755b564 Accounting job](https://github.com/ithute-stak/ithute/actions/runs/52953491299/job/163949192599) reported 216 synthetic companies, 126 journals and 285 lines across the full portfolio, 211 companies with current readers and five without. That was an untimed coverage/visibility rehearsal, not representative concurrent statement latency.

The next acceptance package extends the existing disposable Accounting `tests/postgres.sh` recovery exercise, without connecting to any deployed database. After all-table archive comparison and exact restricted portfolio checks, the source maintenance role inventories posted date ranges only. Every active grant on a company with posted journals receives a case. The actual separate `books_api` runtime obtains consolidated statements and independent income/balance, trial-balance and permitted-audit results through product transactions, including fresh grant/revision checks. Each restored case must match the source exactly; the already-revoked viewer, wrong role and wrong company are interleaved as explicit denials. The measured workload uses six bounded concurrent lanes, at least 120 batches per pass, every case at least twice, forward/reverse order, and alternates the source/restore order. A pass cannot exceed 512 batches. It reports exact covered posted journal/line counts, approved grants, readerless companies, denials, median/p95/max, count over two seconds and process peak RSS. The predeclared local CI objective is p95 at most 2,000 ms and every batch at most 5,000 ms, using unrounded observations. No real data, credentials, production workload, provider or payment is used.

The existing full source/restore snapshot and later privilege/role/revocation checks remain required. Local scheduling, mismatch, coverage and budget tests passed (4); the applicable Accounting suite ran 121 cases with 50 passing and 71 PostgreSQL-only skipped. Actual restricted concurrent reads and timings remain pending on the hosted disposable PostgreSQL gate. Review Performance 6→7 only when the exact acceptance result and independent evidence review warrant it. This does not establish production throughput, memory capacity or commercial acceptance; no earned score has changed.


## Complete encrypted Office content after restore — acceptance candidate

Run `python -m scripts.independence.office_restore_workload` with the existing disposable PostgreSQL prerequisites and installed Office/shared packages. This is separate from the earlier maximum-library listing measurement. It uses two independent synthetic owners with the same address and the same document IDs, six documents per format per owner (Word, spreadsheet, presentation), and all five retained revisions. The actual Office API and Fernet-backed local store populate 180 encrypted versions; every source revision is opened and the byte-for-byte ciphertext rows must match after database archive recovery. Each timed batch opens the exact retained content, compares full history and rejects another owner's scope. Four concurrent lanes perform 180 batches in each direction, with p95 ≤2 seconds and max ≤5 seconds required. Verify all three library listings and a deliberate restored edit whose successful reply becomes synthetic 503: compare the actual read-only history/content before replay, retain exactly five versions, accept the exact idempotent replay, reject conflicting content and preserve the other owner/source. Check both local session revocations.

The separate `--sqlite-fixture` mode uses a real temporary SQLite backup and an explicitly simulated session verifier, never the production login database. In the local fixture, both orders passed all 360 measured content/history/denial batches. Forward median/p95/max 107.87/171.81/238.94 ms; reverse 97.36/184.25/254.40 ms; none above two seconds. All 180 ciphertext rows, three formats and two owners matched, and the unavailable-reply, retention, replay, conflict and revocation checks passed. This is evidence for local fixture behavior only. Actual PostgreSQL archive, native login and isolated hosted workload remain pending. Do not award Office Performance 6→7 before exact-SHA hosted acceptance and independent review.

## Integrated candidate: disposable PostgreSQL 16.2 prepublication repeat (31 December 2026)

The six-package candidate based on bf22deb1cbd8a11288ffd37657ab767a390cfe04 ran on an existing bundled PostgreSQL 16.2 test runtime, using fresh loopback-only clusters and synthetic records. These are local candidate results, not exact hosted CI or independently accepted hardware/service capacity. The earlier fixture-only observations remain historical.

| Product | Security | Workflow p95 / max ms | Read p95 / max ms | Login p95 / max ms | Workflow / read / login above 2s |
| --- | --- | ---: | ---: | ---: | ---: |
| domains | off | 550.53 / 573.88 | 95.48 / 223.46 | 805.80 / 946.02 | 0 / 0 / 0 |
| hardware | off | 353.34 / 426.93 | 67.30 / 219.07 | 707.79 / 766.59 | 0 / 0 / 0 |
| hosting | off | 541.85 / 554.54 | 209.48 / 490.65 | 792.97 / 1073.88 | 0 / 0 / 0 |
| mail_operations | off | 3417.33 / 3555.80 | 686.07 / 1567.85 | 1499.21 / 1543.00 | 25 / 0 / 0 |
| mail_operations | on (reverse) | 3209.44 / 3871.02 | 638.43 / 904.54 | 1135.50 / 1243.68 | 27 / 0 / 0 |
| hosting | on (reverse) | 962.95 / 1208.91 | 396.24 / 736.55 | 1187.63 / 1832.36 | 0 / 0 / 0 |
| hardware | on (reverse) | 1002.70 / 1054.20 | 168.85 / 540.90 | 1401.33 / 1422.85 | 0 / 0 / 0 |
| domains | on (reverse) | 703.94 / 1071.21 | 167.46 / 337.87 | 1009.88 / 1576.55 | 0 / 0 / 0 |

Both passes completed 384 reviewed workflows, 3,072 checked concurrent read batches, 384 additional password logins and 8,480 audit comparisons across two distinct synthetic fixture sets. Mail Operations exceeded the two-second workflow flag in 25/48 and 27/48 cases; read and password-login batches in both modes remained below it. The report is not a latency guarantee or an award of criterion 13. Device, MFA-enrolled workload, process/database memory, independently accepted capacity and separate hosted verification remain open.

Operations independently repeated 512-server, 3,328-audit-event fixtures in both security modes. Serial p95 was 24.39 and 22.74 ms; four-client read p95 was 128.44 and 133.61 ms; max 226.75 and 209.86 ms. All 1,000 comparisons passed; none exceeded two seconds. Office native-login PostgreSQL restore compared 180 ciphertext rows, three formats and two owners; 360 four-lane content/history/denial batches passed (forward p95/max 333.51/439.77 ms; reverse 218.04/313.15 ms). No batch exceeded two seconds.

Accounting: all four local harness tests passed. The actual unmodified migration/recovery shell was attempted but six PostgreSQL test classes could not initialize because this bundled installation lacks btree_gist. The cluster was stopped. Do not bypass the extension. The hosted Accounting job must run the complete restricted statement source/restore comparison.


## Mixed post-restore Accounting and Office workflow acceptance

Reproduce on the isolated architecture jobs, with the existing regressions still enabled. Fixtures use synthetic companies, owners, document contents, credentials and archive keys only. No provider or live system is contacted.

- Accounting: the existing `products/accounting/backend/tests/postgres.sh` creates and removes the disposable test cluster. Its final additional module builds separate synthetic books with 256 prior balanced journals (512 lines), closes the prior month, captures all tables and restores twice. Two writer lanes submit and separately approve 48 new manual journals while two viewer lanes perform 384 prior-period statement and trial balance comparisons across 16 nonempty date windows per order. Each journal receipt checks the exact lines, actor and status; clerk decision, viewer write, closed period, wrong company, duplicate reference and duplicate decision are rejected. Compare every old row, exactly 48 new journals, 96 lines and 192 audit rows, exact account/currency totals, and unchanged source. This uses actual constrained `books_api` transactions and real grants, not an API-login benchmark; optional shared product security is not exercised here. The existing authentication/security workflows remain required.
- Office: `python -m scripts.independence.office_restore_workload --mixed` creates four fresh disposable native PostgreSQL login/source/restore groups (forward/reverse, optional security off/on). Each contains 72 documents (three formats, two owners, 360 retained encrypted revisions), same document IDs and address across owners, with different content and ownership. Two writers rotate exactly 48 versions while two readers perform 384 history/open comparisons on unchanged documents per configuration; each writer verifies the real committed receipt after synthetic 503 before replay, rejects conflicting titles and foreign-owner writes. Deny missing permission, anonymous access and an expired explicitly installed synthetic licence even when the owner binding exists. The measured calls travel over an ephemeral real loopback HTTP server, with separate authenticated clients. Reconcile every retained ciphertext byte and all 48 new title/payload decryptions, all retained editable content, exact library heads and source preservation, then sign out. The prior full read/recovery run still executes independently.

Predeclared gate: 48 checked writes and 384 checked reads per order/configuration, zero unexpected errors, no measured read or reviewed-write receipt batch over 2,000 ms, Python runner peak RSS at most 512 MiB (not database/container or physical client memory). Failed replay and isolation assertions remain mandatory but outside measured receipt latency; setup, full reconciliation and sign-out likewise are not timed. These are representative bounded synthetic workflows, not unbounded concurrency, independent operator review, production SLOs, actual provider performance or release approval. Results pending exact hosted PostgreSQL regression; no scores awarded for proposed tests.

### Reviewed exact 77d5617 mixed workflow and login gate

At exact draft `77d56172ab0a1ce3ae17a323d4834ae8ba3da3a2`, all 16 workflows and all 20 architecture jobs passed, including [persistence](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738522) and the separate [shared login load](https://github.com/ithute-stak/ithute/actions/runs/53003134744/job/164114738500). The measured mixed work ran on disposable PostgreSQL and isolated loopback clients; the hosted runner reproduced the previously flagged contention conditions and the earlier local fixture workloads without a new flag. All four earlier flagged products met the existing small-fixture 6/10 criterion; no 7/10 points are awarded to those four. Operations and Business Documents meet the existing GAP_REGISTER 6→7 next-level acceptance: bounded mixed reviewed writes and readers across two tenants, both orders and both security modes, recorded median/p95/max, zero unexpected errors, all predeclared latency and process-memory limits, and full exact audit/receipt/ownership and prior-row reconciliation on a separate hosted runner. This is an acceptance of the existing criterion, not a new rubric. Historic login and Mail Operations local workflow flags remain recorded; the current results do not erase them or guarantee production performance.

- **business_documents** — criterion 13 6 → 7. Each of 4 configurations: 512 records across two tenants, 48 reviewed writes, 384 checked reader batches; security off/forward: reviewed median/p95/max 126.33/130.38/130.72 ms, reads 47.98/55.52/58.18 ms, RSS 250.56 MiB; security off/reverse: reviewed median/p95/max 126.44/184.34/239.52 ms, reads 47.72/55.77/118.9 ms, RSS 248.9 MiB; security on/forward: reviewed median/p95/max 131.9/172.57/178.72 ms, reads 48.08/57.88/62.97 ms, RSS 251.01 MiB; security on/reverse: reviewed median/p95/max 132.03/148.54/175.16 ms, reads 48.03/57.89/116.49 ms, RSS 249.85 MiB. All required audit/replay/ownership comparisons passed and every declared bound held. Separate shared job: 100 contended/drained logins 375.48/386.14/425.94 ms, no >2-second flag. All expected write audit events reconciled.
- **operations** — criterion 13 6 → 7. Each of 4 configurations: 512 records across two tenants, 48 reviewed writes, 384 checked reader batches; security off/forward: reviewed median/p95/max 111.26/243.17/399.12 ms, reads 47.03/53.88/62.97 ms, RSS 224.92 MiB; security off/reverse: reviewed median/p95/max 110.91/131.29/162.88 ms, reads 47.01/54.66/57.81 ms, RSS 224.91 MiB; security on/forward: reviewed median/p95/max 112.46/141.12/170.06 ms, reads 47.97/54.96/70.76 ms, RSS 225.3 MiB; security on/reverse: reviewed median/p95/max 113.17/155.97/168.37 ms, reads 47.99/54.54/62.21 ms, RSS 225.35 MiB. All required audit/replay/ownership comparisons passed and every declared bound held. Separate shared job: 100 contended/drained logins 377.54/388.25/428.44 ms, no >2-second flag. All expected write audit events reconciled.
- **domains** — criterion 13 5 → 6. Each of 2 configurations: 1024 records across two tenants, 48 reviewed writes, 384 checked reader batches; security off/forward: reviewed median/p95/max 195.6/204.95/240.65 ms, reads 47.97/58.59/77.35 ms, 48 logins 452.44/479.3/482.83 ms, RSS 354.32 MiB; security on/reverse: reviewed median/p95/max 205.03/221.87/268.76 ms, reads 49.91/61.83/81.17 ms, 48 logins 461.64/496.39/535.33 ms, RSS 392.41 MiB. All required audit/replay/ownership comparisons passed and every declared bound held. Separate shared job: 100 contended/drained logins 375.76/383.28/389.42 ms, no >2-second flag. Per-config audited records: 48.
- **hardware** — criterion 13 5 → 6. Each of 2 configurations: 1024 records across two tenants, 48 reviewed writes, 384 checked reader batches; security off/forward: reviewed median/p95/max 190.49/245.14/287.27 ms, reads 48.92/58.62/78.79 ms, 48 logins 448.55/486.23/502.25 ms, RSS 358.78 MiB; security on/reverse: reviewed median/p95/max 199.27/252.6/270.33 ms, reads 49.81/61.34/92.99 ms, 48 logins 457.38/555.2/625.48 ms, RSS 392.17 MiB. All required audit/replay/ownership comparisons passed and every declared bound held. Separate shared job: 100 contended/drained logins 376.54/388.53/450.73 ms, no >2-second flag. Per-config audited records: 1072.
- **hosting** — criterion 13 5 → 6. Each of 2 configurations: 1024 records across two tenants, 48 reviewed writes, 384 checked reader batches; security off/forward: reviewed median/p95/max 270.64/327.42/347.77 ms, reads 53.67/161.89/258.04 ms, 48 logins 453.21/466.17/479.76 ms, RSS 391.11 MiB; security on/reverse: reviewed median/p95/max 280.44/327.2/394.74 ms, reads 55.42/164/260.12 ms, 48 logins 484.79/536.19/565.36 ms, RSS 391.99 MiB. All required audit/replay/ownership comparisons passed and every declared bound held. Separate shared job: 100 contended/drained logins 376.43/385.04/435.67 ms, no >2-second flag. Per-config audited records: 1072.
- **mail_operations** — criterion 13 5 → 6. Each of 2 configurations: 1024 records across two tenants, 48 reviewed writes, 384 checked reader batches; security off/forward: reviewed median/p95/max 582.31/777.17/796.71 ms, reads 157.61/257.13/337.51 ms, 48 logins 466.73/546.68/556.47 ms, RSS 392.14 MiB; security on/reverse: reviewed median/p95/max 763.68/903.4/956.76 ms, reads 194.96/294.5/355.89 ms, 48 logins 500.86/595.82/630.24 ms, RSS 367.83 MiB. All required audit/replay/ownership comparisons passed and every declared bound held. Separate shared job: 100 contended/drained logins 375.52/385.47/430.78 ms, no >2-second flag. Per-config audited records: 2048.

Across all fourteen products, the separate shared login job recorded 1,400 samples, zero above two seconds (maximum 666.39 ms). No production data, provider dispatch, operator acceptance, physical client/device measurements, sustained production-volume evidence or externally approved SLOs are implied. The new Accounting and Office mixed post-restore candidate changes are not part of this SHA; their scores remain unchanged pending their own exact native gate. Node 20 runtime deprecation warnings remain visible; installed database-dependent skips remain explicit.


### Bounded native iMail restored queue workflow

The isolated `imail_batch_restore` acceptance runs two freshly restored native PostgreSQL targets in opposing group orders. Per configuration: 96 jobs, 2 tenants, 4 hosted mailboxes, 4 connected sender accounts, 192 attachments with distinct synthetic bytes, 48 accepted jobs, 48 unchanged jobs. Two writers per tenant race overlapping two-receipt batches (24 committed and 24 matched batches in total); two concurrent reader lanes independently check 384 unchanged message/content reads. Report median, p95, maximum and two-second flags separately for committed, replay and read batches; peak Python process RSS must be at most 512 MiB. These are scoped recovery transactions under a separate restricted database login, not authenticated browser, optional Security adapter or actual transport load. Each database batch includes its real transaction and assertion work; setup and full independent snapshot validation are not timed. Native acceptance and criterion review remain pending. The batch test is an addition, not a replacement for the existing signed-in reader, attachment, Maildir, queue or full persistence regressions.

### Exact a7d78b4 mixed post-restore acceptance review

The terminal [integrated run](https://github.com/ithute-stak/ithute/actions/runs/53012235638) on `a7d78b4f6efdf22caa6f936ebb7b0434fe703feb` passed all 16 workflows and 20 architecture jobs. The temporary PR test checkout `e8a09a3d367e278b0c44b55d15c1921c7f2d950e` includes this draft as a parent and has the identical reviewed tree `5c5fed0a196a24a3ff475e8ed6dd65f3dceee1d3`. All measurements below are actual disposable hosted PostgreSQL (Office includes real loopback HTTP) and synthetic evidence, not real traffic or commercial acceptance. Bounds were predeclared: no unexpected errors, no operation over 2,000 ms, Python peak RSS at most 512 MiB.

- **office**, forward, security off: 72 documents, 360 exact retained encrypted revision rows, 48 committed unavailable replies, 48 exact reconciled new revisions and 48 replay conflicts, expired-licence denial. 48 checked writes median/p95/max 167.27/186.51/202.82 ms; 384 reads 91.10/105.52/139.12 ms; peak RSS 236.86 MiB, no unexpected error or over-bound sample.
- **office**, reverse, security off: 72 documents, 360 exact retained encrypted revision rows, 48 committed unavailable replies, 48 exact reconciled new revisions and 48 replay conflicts, expired-licence denial. 48 checked writes median/p95/max 169.56/180.22/199.42 ms; 384 reads 97.61/107.11/133.41 ms; peak RSS 247.84 MiB, no unexpected error or over-bound sample.
- **office**, forward, security on: 72 documents, 360 exact retained encrypted revision rows, 48 committed unavailable replies, 48 exact reconciled new revisions and 48 replay conflicts, expired-licence denial. 48 checked writes median/p95/max 173.89/184.50/210.50 ms; 384 reads 100.27/110.52/143.18 ms; peak RSS 249.71 MiB, no unexpected error or over-bound sample.
- **office**, reverse, security on: 72 documents, 360 exact retained encrypted revision rows, 48 committed unavailable replies, 48 exact reconciled new revisions and 48 replay conflicts, expired-licence denial. 48 checked writes median/p95/max 180.77/192.79/209.82 ms; 384 reads 100.13/109.40/152.24 ms; peak RSS 250.75 MiB, no unexpected error or over-bound sample.
- **accounting**, forward, security not exercised in this database fixture: two companies, 256 prior journals, 48 new posted journals, exact 96 lines and 192 audit entries, 48 duplicate conflicts, actual books_api non-superuser runtime and 16 stable read windows. 48 checked writes median/p95/max 121.64/132.46/135.83 ms; 384 reads 44.98/63.92/71.80 ms; peak RSS 65.54 MiB, no unexpected error or over-bound sample.
- **accounting**, reverse, security not exercised in this database fixture: two companies, 256 prior journals, 48 new posted journals, exact 96 lines and 192 audit entries, 48 duplicate conflicts, actual books_api non-superuser runtime and 16 stable read windows. 48 checked writes median/p95/max 123.42/129.91/138.00 ms; 384 reads 44.65/64.14/71.81 ms; peak RSS 66.16 MiB, no unexpected error or over-bound sample.

The [Accounting standalone job](https://github.com/ithute-stak/ithute/actions/runs/53012235638/job/164145579920) measured both orders after restricted restore, preserving exact source state; the [Office persistence job](https://github.com/ithute-stak/ithute/actions/runs/53012235638/job/164145579485) measured both orders in both security modes with actual restored encrypted history and ownership checks. Independent review against the existing criterion 13 next-level acceptance approves Accounting 6→7 and Office 6→7, one point each; retain prior measurements and flags. Office backup and recovery criterion remains unchanged (complete independently approved historical key custody and restricted full-store recovery still missing); Accounting optional Security is not tested by these database transaction timings. No extrapolation to live capacity, no release approval, and no claims from skipped cases.


### Exact 74fadfa mixed iMail queue acceptance review

The [native PostgreSQL persistence job](https://github.com/ithute-stak/ithute/actions/runs/53020382602/job/164172873730) on exact draft `74fadfa55522e59767c9a65ffe65546f00a6dece` passed, as did the complete 16-workflow/20-architecture-job gate. Hosted checkout `0489b4e8015ea548a6e65f08422232370ac6e03a` has the exact draft tree `975242011bb077f8e8707334106b6acf83e2d6c4` and includes the draft as parent. Reproduce with `python -m scripts.independence.imail_batch_restore` in the isolated CI environment.

In each fresh forward/reverse disposable source/restore group: two tenants, four owners and connected accounts, 96 scheduled jobs with 192 ordered attachments, 48 explicitly approved receipts reconciled, 48 exact replays, 48 unapproved jobs unchanged. Restricted non-superuser role, full modeled store and source integrity, rejected mismatched ownership/content and actual late rollback were verified; zero transport dispatches. Concurrent measured operations comprised 24 committed batches, 24 replayed batches, and 384 scoped content reads per order.

| Order | Commit median/p95/max (ms) | Replay median/p95/max (ms) | Read median/p95/max (ms) | Python RSS MiB |
| --- | --- | --- | --- | --- |
| forward | 55.55 / 115.60 / 123.17 | 64.35 / 126.38 / 129.50 | 3.63 / 16.80 / 50.25 | 163.16 |
| reverse | 56.45 / 67.24 / 71.31 | 65.74 / 75.40 / 80.60 | 3.65 / 14.76 / 33.43 | 164.79 |

All predeclared bounds held (zero unexpected errors, zero timed samples above 2,000 ms, Python process ≤512 MiB). The actual bounded mixed multi-tenant workload meets the existing criterion 13 6→7 candidate definition. This review awards one performance point (132→133 total), does not establish production throughput, operator or provider acceptance, recipient acceptance or historical authority, and does not change backup/recovery: independent historical mapping, Maildir custody and restricted full historical restore acceptance remain open.

### Restored Mail Operations reviewed decision workload — candidate

The prior mixed source-database benchmark does not prove bounded performance
from restricted restored history. This additional acceptance uses two tenants,
512 existing requests per tenant (including 32 prior terminal decisions each),
48 reviewed independent decisions (alternating approval/rejection and retry/delete
intent), and 384 concurrent receipt reads per run. Run all four combinations of
security off/on (enrolled synthetic factors) and forward/reverse order. Existing request IDs, actors, audit
timestamps, terminal history and unrelated tables are exact; append exactly one
new decision audit per reviewed request, read each requester's original receipt,
reconcile whole source/restored tables and require no write on same-decision
replay, opposite decision, wrong tenant/product, requester self-review or
unavailable simulated queue. No transport executes. The predeclared bounds are
2,000 ms for each measured complete five-call decision workflow or receipt read
and 512 MiB Python-process peak RSS, not a total service capacity or real queue
SLA. Report every mode with median, p95, max, counts, errors and peak RSS.
No points or performance result before actual exact-head disposable CI.

### Restored Hosting and Domains local review workload — candidate

Once the exact independently reviewed project and renewal workflows pass,
run the same predeclared four security/order modes for each product:
two tenants with 512 existing project/claim records each, 48 actual
GET-review / deliberate POST / exact GET-receipt transactions and 384
concurrent independent review reads per mode. Use restricted runtime roles,
repository schemas and synthetic local packages; enforce complete original
and restored table equality before work, exact per-receipt deltas afterward,
no unrelated row changes and no additional writes on replay or denied reads.
Hosting changes only local project metadata; Domains records pending renewal
intent, never issues a certificate or changes DNS. Report every mode with
counts, median, p95, max and Python-process peak RSS. The existing boundaries
are 2,000 ms per complete operation and 512 MiB process peak RSS. Prove
enrolled synthetic factor authentication when security is enabled, and
product/tenant/actor scope in both modes. No production capacity, provider
acceptance, or score is claimed until exact hosted evidence is reviewed.

Each of the twelve modes also restores an intentionally audit-data-incomplete
archive into a separate new disposable database. Exact comparison must reject
that archive (all unrelated rows preserved, a known nonempty audit table
missing its data), quarantine it from the restricted runtime and verify the
complete source is unchanged before opening the valid restored store. This
is an additional recovery acceptance candidate, not production history,
approved retention/backup custody or a point award.
