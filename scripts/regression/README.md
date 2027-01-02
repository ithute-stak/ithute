# Ithute Phase 1B regression baseline

27 December 2026 • Source snapshot d78b7c766800af99b099c27d7991cecadd243acb • Local integration of Office #604, #605, #607 and Accounting #606, #608

**1,155 backend tests passed with no skips or errors.** All eight previously failing cases and the previously skipped Dovecot test passed. The baseline includes 30 additional cases. The comparison treats any new failure, missing test or skip as a regression.

Phase 4 adds four mandatory search tests for import compatibility, literal queries, attachment pagination and the connected-account HTTP contract. Phase 5 adds the hosted and external Contacts HTTP isolation test, bringing the baseline to 1,160 cases. Run the independent package tests separately with `python -I -m unittest discover -s products/imail/backend/tests` after installation.

## Run on a disposable test machine

Use a clean clone without production settings or .env files, an unprivileged user and a private network namespace. The scripts do not call release or deployment workflows. The Java worker listens on 8080. Do not expose it outside the test environment. Run scripts from the repository root.

### Backend

Use Python 3.12, PostgreSQL 16 with initdb and pg_ctl on PATH, Redis 6.2 or compatible, JDK 21, Cairo, curl and Bash. The runner needs free ports 55433, 16379 and 8080. It creates a temporary PostgreSQL cluster with local trust authentication, a separate Redis process and a Java worker compiled from this repository. It stops them on exit. It retains temporary test data and logs in the printed directory for inspection. Discard the disposable machine after review.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r apps/backend/requirements.txt -e ./products/business_documents/engine -e ./products/imail/backend pypdf==6.21.4
# Use a private Dovecot 2.3 stdio executable, or leave DOVECOT_IMAP_BIN unset
# when the imail-test-dovecot Docker image is installed as in webmail-auth-ci.
export IMAIL_DOVECOT_TEST=1
export DOVECOT_IMAP_BIN=/usr/lib/dovecot/imap
bash scripts/regression/backend.sh
```

Run the whole suite in normal pytest order. The runner applies the current Alembic history only to the new cluster. It does not run the production bootstrap. Domain discovery uses the test fixture. Real checkout and reminder processing are disabled. Use an environment without proxy settings, or install the matching HTTP client proxy extras. The local validation environment needed socksio.

The runner compares pytest JUnit output with backend.json. Use `python scripts/regression/compare.py /path/to/backend.xml` for an existing trusted report. A new failure, new skip, error, missing case or duplicate result fails comparison. New passing tests and resolved failures are reported. The runner preserves the pytest exit status on failure. Review case names and reasons manually before updating the snapshot. Status comparison cannot detect a different cause in an already failing test.

### Frontend

Use Node 24, npm, Python with Playwright and Chromium, Flutter 3.32.8, a working Chrome executable and port 3000. Install browser dependencies on the test machine. Set CHROME_EXECUTABLE if Chrome is outside the default search path.

```bash
python -m pip install playwright==1.62.0
python -m playwright install chromium
bash scripts/regression/frontend.sh
```

The runner copies tracked client files to a temporary directory so package resolution and build outputs stay outside the source tree. It uses the local test API origin at build time. Startup parity covers desktop hosted, mobile hosted and mobile external sign-in and inbox previews, including literal display of markup. The browser fixtures mock API traffic. No real mailbox is required.

| Check | Baseline |
|---|---|
| Next.js | Build passed, 109 generated pages |
| Browser flows | Central sign-in and sign-out, first-click navigation, reader privacy and six startup scenarios passed |
| Office | 18 tests passed, rebuilt preview bundle matched the tracked artifact |
| Flutter | Static analysis clean, 18 native and 117 browser tests passed |
| Flutter web build | Succeeded with a CupertinoIcons font warning |
| Push | Synthetic notification privacy and click handling passed |
| Offline reader | Startup recovery, encrypted storage, separate service-worker scopes, wrong password, literal HTML, search and deletion passed in a separate check |

The separate offline and routing checks used Playwright Chromium, local Nginx and Caddy, and inlined, compressed and versioned Flutter assets. The Dovecot test used a temporary Maildir, local stdio and captured SMTP. No production traffic, DNS, real mailboxes or Docker image deployment were involved.

## Phase 1B fixes

- The canonical route owns public pricing. Both public queries exclude legacy seed codes even if an older bootstrap marked them sellable. Existing subscriptions and historical rows are preserved.
- DNSSEC copy requires both the compatibility flag and recommended text. The backend still selects compatible records.
- A zero hardware error metric remains zero for promotion, scoring and rollback. Missing values keep the conservative fallback.
- The installer separates parameter interpolation from shell, JSON and embedded Python code. Tests check the resulting Bash syntax and token assignments without installing anything.
- Migration 0109_office_ledger_merge joins 0107_office_cloud and 0108_finance_posting. The hosting constraint revision 0110_hosting_retire follows the merge. It permits retire alongside restart and logs. Downgrade refuses to discard existing retirement records.

## Isolated migration checks

Fresh installation, 0106, Office 0107, ledger 0107, posting 0108 and the dual-head state converged to the same columns, indexes, constraints and triggers. Sample Office versions, accounts and posting policies survived where present. The empty retirement constraint was downgraded to the merge point and upgraded again. This exercise did not use a production snapshot.

## Scope of test repairs

- Restored Python collection, corrected root paths and used FastAPI's effective route contexts to retain duplicate-handler checks.
- Matched the current payment-change classification, capped authentication evidence, MFA response and versioned intelligence UI. These are behavioural snapshots, not approval of business rules.
- Distinguished a pending parent DS record from a failed lookup. Added a blocked-timeout case.
- Verified a two-page quotation with a PDF parser, independent of PDF byte layout.
- Corrected central-auth fixture session ownership and email verification. Registered hosting cleanup before the failing actions so database failures do not leave secondary fixture errors.
- Used representative model reference data, samples within the same PSI bins and a full held-out mailbox group. Existing drift and false-positive checks remain active.
- Added nine search cases covering IMAP criteria, dates, quoting, attachment selection and timestamps.

The four product-centred decisions remain design constraints for later work. Office and Business Documents will have separate boundaries. PostgreSQL stays shared initially. Next.js remains available during Flutter extraction. This integration includes the pending Office and Accounting stacks. No product folders have been moved.
