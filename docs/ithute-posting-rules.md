# Corporate automatic journals · Phase 3

Apply 0108_finance_posting after 0107_general_ledger. The migration starts with no rules and no postings. This integration covers the corporate finance API and its recurring invoice sender. It does not read iMail mailbox records or initiate money movement.

## Configuration

1. Read GET /api/v1/finance/general-ledger/posting-rules. A new installation returns version 0 with automatic posting disabled. Finance viewers can read. Finance admins and platform owners can save.
2. Configure the chart first. Adapt ithute-posting-rules.example.json and PUT the complete object to the same endpoint using the current version. The sample assumes completed development services and bank-paid expenses. It is illustrative and is never imported by the application.
3. Reconcile existing receivables and other opening balances before activation. Historical invoices are not reposted on resend. New settlements of older issued invoices affect the configured accounts. Use the latest returned version and set enabled to true only after reviewing the mappings, opening balances and test journals.
4. Each change appends a snapshot. Stale edits return 409. To pause new postings, save a disabled version. Transactions during a pause will need separate reconciliation. Existing linked entries remain protected and their cancellations still reverse.

Each supported sales currency needs fallback rules for invoice, payment, refund and credit_note. Set expense_currency explicitly because FinanceExpense has no currency column. The expense fallback must use this currency. Blank match selects a fallback. Other matches use a case-insensitive exact expense category or payment/refund method. An unsupported currency or unavailable account stops an enabled operation. Account codes and classifications remain a business decision. Confirm that the selected receivables, tax, cash and income accounts reconcile across related events.

## Behaviour

| Event | Posting basis |
| --- | --- |
| Invoice | First successful issue through individual, bulk or scheduled delivery. Validated before SMTP and committed with the invoice. Uses UTC issue day. |
| Payment | Payment date and amount, including bank matches. The matched bank row creates no second journal. |
| Expense | Posted expense date, amount plus tax. Voiding reverses the original entry. |
| Refund | Processed refund date and amount. Net collections account for refunds when checking later payments. |
| Credit note | Creation date and credited amount. Optional tax split uses differences of cumulative rounded proportional tax shares. |

With tax_account omitted the full amount posts to the two selected accounts. When supplied, invoice tax is credited separately and expense or credit-note tax is debited separately. Payment and refund rules cannot post a second tax split. No tax rate is inferred. The invoice fallback covers every invoice in its currency. Do not enable a single income mapping across mixed earned and deferred services without reviewing that limitation.

Each source ID has one journal link with the policy version. Search GET /api/v1/finance/general-ledger/journals by reference finance:auto:{event}:{source_uuid}. Replaying a source cannot duplicate its journal. Two independently created source records have distinct IDs. External SMTP acceptance cannot be rolled back if a later database commit fails.

While enabled, settlements require an issued invoice. Cancel an untouched invoice or void an expense to reverse in the original open period. Use credit notes and refunds for settled or partially settled invoices. Direct deletion and manual reversal of linked transactions are blocked. Closed periods stay locked.

Run the backend tests for test_finance_posting.py, test_general_ledger.py, test_finance_role_boundaries.py and test_alembic_single_head.py. Downgrade only in disposable environments because it removes the rule history and source links.
