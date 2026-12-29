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

Dedicated workflow timings remain outstanding for Accounting, Business Documents, Domains, iMail, Mail Operations and Office.
