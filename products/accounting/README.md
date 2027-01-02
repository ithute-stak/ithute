# Ithute Accounting · Phase 32

Accounting is a standalone multi-company product. The first directory entry is
Ithute Digital Solutions. Its UUID is stable and must never be recycled. LSL
and Africa/Maseru are initial settings. No production company, user, fiscal
period, tax policy, journal, opening balance or external connection is created.

## Ownership

- Backend composition lives in `ithute_accounting/main.py`. The host can mount
  the factory. Configuration, companies, access, HTTP routes and integration
  contracts live in their own folders and import no host or sibling product.
- The Flutter entry point runs `AccountingApp`. Its company selector rechecks
  the selected ID, clears context on errors and keeps credentials in memory.
  Serve the release bundle and API on one HTTPS origin or loopback for development.
  Native embedders supply a CompanyDirectory with an explicit API origin.
- The original Finance implementation still owns all current transactions,
  approvals, close controls, reminders and audit history. Billing retains
  subscriptions and settlement. Mailbox Accounting remains private to iMail.
  Neither a mailbox nor an existing platform owner grants Accounting access.

## Company password access

Choose **Sign in with password** on the standalone company selector. Enter the company UUID, local username and password. Enter a fresh six-digit authenticator code for an enrolled account. Press Done in the code field or choose **Sign in**. Check the company name and currency before opening its accounts. Sign out before switching to a different company. Use **Use directory token** for an existing directory credential.

The backend must have its own Accounting login installed, the `accounting.read` permission and a corresponding active membership. A local session is accepted only for the requested company and the Accounting product. The UI clears fields on submission and drops local state on expiry. Signing out of a password session requests server revocation. If the screen cannot confirm revocation, use the independent session controls to verify or revoke the session. Existing directory tokens remain externally managed. Authenticator enrolment stays with the trusted operator.

### Optional Ithute Identity

Open the standalone Accounting site in a secure browser on the same origin as the Accounting API. Choose **Sign in with Ithute Identity**, enter the company ID and select **Continue to Identity**. The API must already have Identity configured and your local account must have an explicit link. Complete the redirect in the same tab. If prompted for a second factor, enter the Accounting authenticator code.

A successful sign-in must return exactly the company you requested. If your tab changed, the code expired or the company differs, start again at the Accounting site. Use the password or directory token option when Identity is unavailable. Signing out ends the local Accounting session. It does not sign you out of the provider.

The tab retains only a pending company ID and deadline for the redirect. The application checks the five-minute deadline on return and removes the entry when handling the callback. Tokens stay out of browser storage. The server uses separate short-lived HTTP-only cookies. See [verification with a simulated issuer](../../docs/product-independence/ISOLATED_OPERATIONS.md#accounting-identity-return).

### Accept an invitation or reset a password

On **Sign in with password**, choose **Use invitation** or **Use recovery code**. Enter the company ID, the matching one-use code from your administrator and the new password twice. The password must contain 12 to 256 characters. Use **Accept invitation** or **Reset password**, then sign in with the username associated with the code.

Your administrator must enable this feature and verify your identity before issuing the code. An invitation creates an account without permissions. Ask the administrator to confirm membership and read access separately. A reset ends existing sessions in that company, keeps your authenticator enrolled and leaves other companies alone.

If the response is lost, try signing in with the new password before requesting a replacement code. Request a new code through your trusted administrator if the original expires. Never send codes through support logs or include them in a URL. See [isolated verification](../../docs/product-independence/ISOLATED_OPERATIONS.md#accounting-invitation-and-recovery).

For synthetic verification run `python -m scripts.independence.test_accounting_access` from the repository root in the isolated test environment. From `products/accounting/frontend`, run `flutter test test/app_test.dart` and `flutter test --platform chrome test/app_test.dart`. The Flutter tests simulate the HTTP transport. The backend drill uses the actual product login with disposable PostgreSQL and a synthetic company directory. No ledger mutation, provider request, persistent browser credential or production connection is required.

## Local directory configuration

From backend, install with Python 3.12 and an IANA timezone database available.

```sh
python -m pip install . httpx==0.28.1
python -I -m unittest discover -s tests
uvicorn ithute_accounting:create_app --factory --host 127.0.0.1 --port 8026
```

The packaged configuration/companies.toml supplies the default catalog.
ACCOUNTING_COMPANIES_FILE replaces it entirely. Repeat the companies block
with a fresh UUID and unique slug for each additional company.

Only GET /health is public. With no ACCOUNTING_ACCESS_FILE all directory requests
receive 401. For local verification point that variable to a private TOML file
outside version control. Generate a fresh token with secrets.token_urlsafe(32)
and store only its lowercase SHA-256 hex digest in the file.

```toml
[[members]]
subject = "local-reviewer"
token_sha256 = "<replace with the 64-character digest>"
[[members.grants]]
company_id = "5724528b-0a0c-41e5-9459-8871701f3a07"
role = "viewer"
```

Restart after changes or revocation. This mechanism is for local directory
verification only. All five roles have read-only access in this phase. Production
identity, expiry, revocation and financial permissions still need implementation.
Send the token only in the Authorization bearer header. GET
/api/v1/accounting/companies lists memberships. Append /{company_id} for detail.
Missing and unauthorized IDs both return 404. No company is implicitly selected.

## Independent PostgreSQL storage

Run `tests/postgres.sh` from backend after installing the package. The script
needs the PostgreSQL 17 binaries, the btree_gist extension and free loopback
port 55457. It creates a disposable password-protected cluster, runs the full
Accounting suite and removes the cluster on exit. The basic unittest command
alone skips the database cases.

For a separate development database on a shared server, create an empty database
owned by a dedicated migration login and a distinct runtime login. Neither may
have elevated privileges or inherited roles. Restrict server access to the
Accounting database for these logins. Use a private environment for credentials.
The migration process reads ACCOUNTING_MIGRATION_URL. Use a PostgreSQL URL
with an explicit host and database. Keep this login out of the running API.

Run these commands from the installed package, replacing books_api with the
actual runtime login. Use the same catalog for all three operations.

```sh
python -m ithute_accounting.persistence.migrate upgrade --runtime books_api
python -m ithute_accounting.persistence.migrate bootstrap
python -m ithute_accounting.persistence.migrate provision
```

- Upgrade locks the migration history, verifies checksums and runs pending
  numbered SQL files in one transaction. Initial setup revokes public database
  access, grants runtime connect, installs btree_gist and creates the accounting
  schema. Add new revisions instead of editing applied SQL. Failure rolls back
  the transaction. Successful revisions are forward-only.
- Bootstrap registers configured companies by UUID and rejects conflicting
  metadata. No accounts, dates, balances or accounting policies are assumed.
- Provision reads ACCOUNTING_ACCESS_FILE and adds explicitly configured
  memberships. It stores no credentials and refuses to overwrite a changed
  role or reactivate a revoked membership. To revoke access, disable the
  membership using the maintenance login. Removal from a file alone does
  not update stored grants.

Set ACCOUNTING_DATABASE_URL to the runtime URL in the API process. Directory
requests require a matching active database membership and configured identity.
Database failures never fall back to file access. With the variable absent,
the original file-only directory remains available for local previews. There
is no automatic migration, host DATABASE_URL fallback or startup provisioning.

The backend is trusted to derive the actor from verified credentials. Keep
database credentials private. Row policies rely on transaction-local company
and actor settings supplied by the backend. They protect against missing
query filters. They cannot authenticate someone holding the runtime password.

Internal repositories accept a resolved scope. Owners and admins can add
accounts, fiscal years and periods and close an open period once. All active
roles can read the chart and calendar. Owners, admins and approvers can read
the audit history. Every inserted record and period closure writes an audit
entry in the same transaction. The runtime role cannot edit or delete audit
entries. The maintenance login remains trusted. No financial mutation routes
are exposed.

## General ledger

Revision 002 adds journals, lines and versioned rules. Upgrade the standalone
database with the same explicit upgrade command above. It preserves revision
001. The API directory and host Finance routes are unchanged. No adapter
subscribes to business events, imports legacy journals or opens a financial
write endpoint.

Use the ledger inside an authorized repository transaction. Supply trusted
scopes from independent authenticated requests for preparation and approval.
Each context commits on clean exit and rolls back on error.

```python
from ithute_accounting.persistence.repository import transaction

with transaction(url, preparer) as books:
    journal_id = books.ledger.submit(journal)

with transaction(url, reviewer) as books:
    books.ledger.approve(journal_id)

with transaction(url, reader) as books:
    rows = books.ledger.reports.trial_balance(through)
```

- Journal and Line in ledger/models.py use company account UUIDs, the company
  currency and integer minor units. Each line has exactly one positive side.
  Totals must match across at least two accounts. References are unique inside
  the company, including rejected entries.
- Clerks, approvers, admins and owners can submit manual entries and reversals.
  Opening balances require an approver, admin or owner. One opening journal
  per company can post at fiscal year start using balance-sheet accounts only.
  These rules are local design choices. No year-end rollover runs automatically.
- A different approver, admin or owner approves or rejects a pending journal.
  Rejection requires a reason. An open period is required at submission and
  approval. A reversal swaps the original lines and posts once on or after
  the original date. Use a new open period if the original period is closed.
- Runtime access cannot rewrite or delete journal history. The migration owner
  remains trusted. The database checks company membership and records changes
  in the same transaction. Concurrent calendar inserts serialize per company.
- Owners and admins append a Rule version for a source and event type. The
  latest version controls new events. Rules default to disabled. No account
  numbers or rates are assumed. When a separate tax account is configured,
  invoice tax credits it and expense or credit-note tax debits it. Without a
  tax account the gross amount posts to the pair. Payment and refund tax must
  be zero.
- Only trusted adapters may call PostgresPostingRepository.post_once after
  source authentication. A permitted approver, admin or owner can post an
  event directly under an enabled rule. The company time zone determines
  the date. Identical retries return the original ID even after close or
  reversal. A changed payload with the same company, source, kind and source
  ID is rejected. Corrections need a reversal and a new source identity.
- All active members may read the ledger. Reports include only posted entries.
  Account movements carry forward earlier activity with debit-positive signs.
  Trial balance and balance sheet are cumulative through the selected date.
  The income statement uses an inclusive date range. The balance sheet lists
  unclosed earnings separately from equity.

## Sales and Accounts Receivable

Revision 003 extends the independent database. In the same transaction used
by the ledger, use `books.sales` to register customers and issue documents and
`books.receivables` to query invoices, ageing and statements. Use PostgreSQL
READ COMMITTED. The service locks the customer before checking current balances.
A failed financial command rolls back its document, allocations, journal and
audit entries together.

```python
with transaction(url, scope) as books:
    customer_id = books.sales.add_customer(customer)

with transaction(url, scope) as books:
    invoice_id = books.sales.record(invoice)

with transaction(url, scope) as books:
    open_items = books.receivables.outstanding(as_of, customer_id)
    ages = books.receivables.ageing(as_of, customer_id)
    statement = books.receivables.statement(customer_id, dates)
```

- Supply Customer, Sale, Item, Settlement and Allocation from sales/models.
  Use integer minor units and the company's currency. The caller explicitly
  chooses the tax rate in basis points for each quotation or invoice. Prices
  exclude tax. Round half up once on the document subtotal.
- Clerks, approvers, admins and owners may register customers and issue
  quotations. An approver, admin or owner may edit a customer or record a
  financial document. Deactivation blocks new sales and allows settlement.
  Customer name changes leave issued documents unchanged.
- A quotation carries no balance. Convert it once by supplying its quote_id
  with matching customer, items and rate before or on its expiry date.
  Use a unique reference for each document within a company. An identical
  retry returns the prior ID. Changed content under the same reference fails.
- Allocate a payment fully across one or more invoices for one customer.
  A refund references its original payment, is capped by that payment's
  remaining allocation per invoice and reopens the balance. A credit note
  reduces one unpaid balance with cumulative proportional tax rounding.
  Refund the paid portion first if needed. Enter allocations in date order
  per invoice. Unapplied cash and advance deposits are outside this phase.
- Invoice debits receivables and credits income, with a liability account for
  tax when applicable. Payment debits a cash or bank asset and credits the
  original receivables account. Credit notes and refunds mirror the respective
  invoice and payment rules. Configure enabled rules for source `accounting`
  before use. No default accounts are chosen. Missing or incompatible rules,
  direct journal reversals of sales and closed-period postings are rejected.
- Outstanding invoices and ageing use the requested date and include activity
  through that date. Invoices due that day are current. Statements carry earlier
  balances forward, omit quotations and show debits, credits and running balances.

### iMail handoff

Use integrations/imail.MailDocuments with trusted company, subject and mailbox
bindings. The default binding set is empty. The caller must separately
authenticate the mailbox. Preparation rechecks Accounting access and projects
only quotation, invoice or receipt fields. It omits internal customer IDs,
mailbox credentials and payment links. No mail is sent, no mailbox tables are
written and no host transactions are imported. The CI check in
scripts/regression/accounting_imail.py validates iMail document shapes, Java
totals and PDF rendering with synthetic data.

## Purchases and Accounts Payable

Revision 004 adds suppliers, purchases, allocations and dedicated posting rules.
The same explicit upgrade command applies. No supplier records, accounts or
rates are inferred from host Finance or mailbox data. The API remains read-only.

Use the authenticated transaction boundary above. The purchases package owns
Supplier, Purchase, Settlement and Allocation. Shared trading-party and priced
item types live in contracts/trade.py. A purchase captures the supplier name
and does not inherit later name changes.

```python
with transaction(url, scope) as books:
    supplier_id = books.purchases.add_supplier(supplier)

with transaction(url, scope) as books:
    bill_id = books.purchases.record(bill)

with transaction(url, scope) as books:
    open_bills = books.payables.outstanding(as_of, supplier_id)
    ages = books.payables.ageing(as_of, supplier_id)
    statement = books.payables.statement(supplier_id, dates)
```

- Active clerks, approvers, admins and owners can add suppliers and record
  orders. Financial documents and supplier changes require approver, admin
  or owner. Deactivation blocks new purchases while allowing settlement.
- Orders are non-posting commitments. A bill may convert one whole order
  once with identical supplier, lines and tax rate on or after its issue date.
  A paid expense goes directly to cash and never enters the unpaid balance.
- Use unique company references. An identical retry returns the original
  document. Bills, paid expenses and credit notes also require a supplier
  reference, checked case-insensitively across those types for each supplier.
- Use explicit tax-exclusive prices and a recoverable input tax rate in basis
  points. Tax rounds half up once per document. Set the rate to zero and
  include non-recoverable tax in cost when appropriate. The system does not
  determine tax eligibility.
- Allocate the entire payment to bills of one supplier. A supplier refund
  reopens the original paid amounts, capped per bill and payment. A credit
  note reduces one outstanding bill and reverses the original cost and tax
  proportionally. Record a refund first for an already paid portion. The
  paid-expense shortcut has no refund workflow. Use a bill and payment for
  purchases that may require later credits or refunds.
- Use chronological allocations and READ COMMITTED transactions. The database
  serializes allocations per supplier and writes the journal, allocations,
  audit and document together. Direct journal reversals of purchases are
  blocked. Recording a payment initiates no bank transfer.
- Statements use credit-positive balances, exclude orders and paid expenses,
  and include prior balances. Ageing uses the same date bands as receivables.

Configure enabled ledger rules under source `purchases`. The latest version
applies to new entries. Settlements must reconcile to the original accounts.

| Type | Debit | Credit |
| --- | --- | --- |
| bill | Expense and input tax | Trade payables |
| expense | Expense and input tax | Cash or bank |
| payment | Trade payables | Cash or bank |
| credit_note | Trade payables | Expense and input tax |
| refund | Cash or bank | Trade payables |

### iMail purchasing handoff

Use integrations/imail_purchases.MailPurchases with trusted mappings from
company, subject and mailbox to the corresponding supplier. A converted bill
requires the matching mailbox order ID. Preparation accepts only orders, bills
and paid expenses that fit iMail's currency and amount limits. The caller must
authenticate the mailbox and verify the mapping. There is no automatic mailbox
posting, payment synchronization or email delivery. The disposable Business
regression exercises order PDF creation, mailbox isolation, conversion and
expense recording.

## Banking and cash management

Revision 005 adds the independent banking and cash modules. All operations
use a resolved company scope. The HTTP directory stays read-only. No service
calls a bank, initiates payments or stores banking credentials.

### Cashbooks and posting

An owner or admin registers each base-currency asset account once as
`bank`, `cash` or `petty_cash`. Register dedicated cash assets only. Their
entire posted ledger history becomes visible, including customer receipts,
supplier payments, manual journals and reversals. The ledger is the only
source of balances. No opening journal is generated.

```python
with transaction(url, owner) as books:
    books.cash.register(bank_account_id, "bank")

with transaction(url, clerk) as books:
    journal_id = books.cash.request(movement)

with transaction(url, independent_reviewer) as books:
    books.ledger.approve(journal_id)

with transaction(url, reader) as books:
    balances = books.cash.balances(through)
    movements = books.cash.cashbook(bank_account_id, dates)
    summary = books.cash.flow(dates)
```

Movement uses a positive integer amount in minor units. The selected account
receives deposits and interest and pays withdrawals, transfers and fees. A
transfer moves between two registered books in one balanced journal. For
other movement types, supply an unregistered counterpart. Bank fees require
an expense account and interest received requires income. Use the original
sales or purchases workflow for customer and supplier payments.

Clerks and higher roles may request movements. A different approver, admin
or owner must approve them. Resubmitting an identical request returns its
journal ID. Never recycle a reference for a correction. Closed-period and
review rules apply to the journal. Physical cash and petty cash cannot have
negative end-of-day balances, including after backdated postings. Bank
overdrafts are visible. No bank credit limit is inferred.

The consolidated flow report groups posted amounts by journal before
classifying inflows and outflows. This excludes internal transfers. Opening
journals contribute to opening cash. This is a cash movement summary without
operating, investing and financing classifications.

### Statement import and reconciliation

Use Statement.from_csv from banking/statements.py with UTF-8 bytes and explicit
account_id, reference, currency, starts, ends, opening_minor and closing_minor.
The header must be exactly as shown. Use stable bank transaction IDs, ISO
dates and signed integer minor units. Positive amounts are money in.

```csv
external_id,booked,amount_minor,description
EXAMPLE-1,2027-01-07,10000,Deposit
EXAMPLE-2,2027-01-08,-250,Service fee
```

Clerks and higher roles may import with `books.banking.import_statement`.
The limits are 5 MB and 5,000 rows. Statement ranges cannot overlap. Adjacent
statements must agree on the carried balance. The database validates closing
totals, rejects duplicate IDs within an account and accepts identical retries.
Committed statements are immutable. Review the input before import. Native
bank formats and statement replacements are outside this phase.

Use `books.banking.rows` and `books.cash.cashbook` to identify the bank row
and posted line. An approver, admin or owner can call
`books.banking.match(row_id, journal_id, position)` for one equal signed
amount on the same account. The posting must be on or before the bank date.
Opening balances are excluded. Use `unmatch(match_id, reason)` to correct
a match while retaining its history. Neither action creates a payment.
The reconciliation report lists unresolved bank rows and book lines through
the statement end. A zero difference alone does not establish reconciliation.

## Contracts and regression

The versioned OpenAPI and source-event JSON schemas in contracts are reviewed
fixtures. Backend tests compare generated contracts. Source events carry
positive integer minor units, tax included, an offset-aware timestamp and a
company-scoped source identity. Direction comes from event type. Runtime checks
also enforce tax bounds and company currency. An adapter must authenticate the
source and authorize the actor before posting. The PostgreSQL posting repository implements
the posting contract. Document delivery remains a specification. There is no financial write endpoint.

From frontend run flutter pub get, flutter analyze, flutter test, flutter test
--platform chrome and flutter build web --release. From the repository root run
scripts/architecture/check.sh and scripts/regression/backend.sh in an isolated
test environment per the regression guide.

The host runner checks scripts/regression/accounting.json against 103 operations
on 80 Finance paths, 42 referenced schemas, 25 model definitions, 13 migration
files, 13 page locations and 88 named tests. Additional passing tests are allowed.
Page checks cover route presence only. Review intentional contract changes
before updating the fixture. Use the same Python and backend dependencies when
comparing AST and OpenAPI output. Never refresh from live data.

## Inventory and stock control

Revision 006 adds `books.inventory` inside the existing company transaction.
The Flutter and HTTP company directories stay read-only. This module does
not connect to external stock systems or import historical balances.

Owners and admins define warehouses, locations and products. Each stocked
SKU requires an unused inventory asset (shareable by stocked SKUs), a cost
of sales expense, a variance expense and a costing method. The database
reserves the asset against direct journals and cashbook use. Services have
no inventory settings. Use whole units and base-currency minor units.

```python
from ithute_accounting.inventory.models import Entry, Product, StockMove

with transaction(url, owner) as books:
    inv = books.inventory
    warehouse = inv.add_warehouse(Entry(code="MAIN", name="Main warehouse"))
    shelf = inv.add_location(warehouse, Entry(code="A", name="Shelf A"))
    sku = inv.add_product(Product(
        code="P01", name="Part", costing="fifo", reorder_level=2,
        stock_account=asset_id, cogs_account=cogs_id, variance_account=variance_id,
    ))
    inv.move(StockMove(
        reference="COUNT-01", kind="count", product_id=sku, location_id=shelf,
        day=day, expected=0, quantity=5, unit_minor=110, reason="Physical count",
    ))
    low = inv.balances(day, low_only=True)
```

- Owners, admins and approvers may record movements. All company members
  may query catalog, locations, history and as-of balances. Low stock means
  quantity at or below the SKU threshold at each location, including zero.
- A receipt without a supplier document credits the variance account.
  For purchased goods, use a linked bill or paid expense alone. It receives
  stock and reclassifies the net line cost from purchase expense to stock.
  VAT, payable and cash entries stay on the original document.
- Set both `product_id` and `location_id` on stocked trade lines. For a
  service supply only its product ID. Unlinked lines keep their existing
  treatment. Orders and quotations validate links without reserving stock.
  Invoices and manual issues debit cost of sales at carrying cost. Financial
  credits and refunds do not infer a physical return or its condition.
- Use a positive quantity for issues, receipts and transfers. A transfer
  needs a distinct destination and carries layer costs without a journal.
  Signed adjustments and physical counts post differences against variance.
  Counts require the expected book quantity. Supply a unit cost only for
  new units. Zero-value changes still appear in history.
- Costing is per location. FIFO consumes the oldest available layers first.
  Moving average (`average`) pools quantity and value. Partial relief rounds
  half up to a minor unit and the final issue clears the remaining value.
- Movements use read committed isolation, a product lock, an open period
  and nondecreasing dates per SKU. Retry with the identical reference and
  payload. A conflicting retry, stale quantity, insufficient stock or
  posting failure rolls back the transaction. Correct errors with new
  documented movements. Stock history is append-only for the runtime role.

## Explicit standalone manual-journal rehearsal (non-production)

The narrow new manual journal workspace is **off by default**. Existing
directory-token and read-only APIs, native repository callers, statements and
migration revisions are unchanged. Only a trusted local composition using
`create_app(settings, login=login, manual_journals=True)` with an explicitly
configured dedicated Accounting database enables these routes. The current
host composition does not enable them. Do not enable this candidate against
production data, historical account mappings or a live deployment.

A signed-in local Accounting user must have `accounting.read` and the explicit
`accounting.journal.prepare` or `accounting.journal.review` permission and a
matching active company membership. A clerk, approver, admin or owner can
prepare; only an approver, admin or owner with review permission can decide.
A viewer and a directory credential cannot write. When a product licence is
installed it must permit read and explicitly map and permit each new action.
The existing ledger SQL still controls company scope, account ownership,
open period, distinct reviewer, balance, uniqueness and append-only audit.

Choose **Open manual journals**, enter a unique reference (letters, digits,
dot, underscore or hyphen), description, posting date, two distinct chart
account codes and an exact positive integer amount in company minor units.
For larger charts, expand the configured-account picker, search by name or
code, page through results and choose the debit or credit code without leaving
the draft. Review the debit, credit, currency and date before intentionally selecting
**Submit pending journal**. The entry does not affect statements until a
separate authorised operator checks its reference and independently approves.
A rejection must include its reason and never changes posted statements.
After an unavailable reply use **Check stored journal**; it is GET-only and
does not retry the action. A mismatched reference, amount, preparer, reviewer,
decision or reason cannot confirm the uncertain write. A later sign-in can
look up an accessible immutable reference. No credentials are stored in
browser storage or returned with journal receipts.

The narrow form does not support multi-line, opening, source, reversal, trade,
stock, cash or bank operations; those established repository contracts are
not weakened or implicitly exposed. This is not real operator approval,
production reconciliation or a migration. See the [disposable acceptance
rehearsal](../../docs/product-independence/ISOLATED_OPERATIONS.md#accounting-restricted-standalone-manual-journal-review).
