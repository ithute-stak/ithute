# Ithute corporate accounting · Phases 1 and 2

## Finance audit at d78b7c7

| Area in apps/backend/app | Finding | Follow-up |
| --- | --- | --- |
| services/finance_ledger.py | Calculates invoice credits, net payments, refunds and ageing. It has no balancing journal. | Reconcile receivables against this subledger before switching reports. |
| api/v1/finance_accounting.py | Management P&L uses invoice creation dates and excludes only cancelled invoices. Drafts may contribute. Totals have no currency grouping. Posted expenses include tax. | Keep this report separate. Validate invoice eligibility, service periods, currency and recoverable tax before automation. |
| api/v1/finance_reports.py | Period totals and customer statements aggregate operational documents. | Compare with posted amounts by currency and date before cutover. |
| api/v1/finance_accounting.py and finance_control.py | Bank matching creates a payment. Refunds and credit adjustments change invoice balances. | Post the resulting payment once. Give refunds and credits distinct source references. |
| services/billing.py | Subscription usage, invoices and payment events have their own lifecycle. | Resolve overlaps with finance invoices before recognising sales. Separate earned and deferred amounts. |
| services/imail_accounting.py | Records are scoped to customer mailboxes. | Exclude them from the corporate ledger. |
| api/deps.py and services/finance_periods.py | Most finance writes default to clerk. Periods lock by year and month. | New mutations require admin or platform owner. Reuse period checks and finance audit logging. |

This is a source review. It does not attest to balances or change existing reports. Journals are manual in this release. No backfill, scheduled postings, tax calculations or money movement.

## Setup and example

Apply Alembic revision 0107_general_ledger in a test database after 0106_imail_accounting. The migration creates empty tables. Review ithute-chart.example.json with the business owner, adapt codes, names and currencies and submit the complete JSON to POST /api/v1/finance/general-ledger/accounts. The sample uses Lesotho maloti. No template is loaded automatically. Duplicate codes reject the entire batch. To extend a chart submit only new accounts.

All paths below are relative to /api/v1/finance/general-ledger. Use the existing finance authentication. Finance viewers and higher can read. Owners and finance admins can write.

- GET /accounts lists the chart. PUT /accounts/{code} accepts name and active. Code, class and currency are permanent. Use separate codes per currency.
- POST /journals accepts positive integer minor units on one side per line. Include at least two distinct accounts. Reference is a unique, case-sensitive business event ID. For a completed service invoiced on credit using the sample chart, submit

```json
{
  "reference": "example:completed-service:1",
  "description": "Completed development work on credit",
  "posted_on": "2026-12-01",
  "currency": "LSL",
  "lines": [
    {"account": "1040", "debit_minor": 50000},
    {"account": "4050", "credit_minor": 50000}
  ]
}
```

- GET /journals?reference=example:completed-service:1 finds the receipt of posting. GET /journals/{id} returns the journal and ordered lines. Retrying an identical request returns its ID. A concurrent duplicate may receive 409 and can retry after the first commit.
- POST /journals/{id}/reverse accepts a new reference, description and posted_on. It swaps every debit and credit once. Use an open period on or after the original date. Reversals can offset inactive accounts. Post a corrected journal separately.
- GET /accounts/1040/ledger?start=2026-12-01&end=2026-12-31 returns opening, running and closing balances. Positive is net debit, negative is net credit. Dates are inclusive. Both lists of journals and ledger movements accept limit and offset. Balances include earlier pages.

## Verification and release

Run the backend tests for test_general_ledger.py and test_finance_role_boundaries.py. In disposable PostgreSQL apply the migration and check rejection at commit for an incomplete or unbalanced journal. Check direct updates, deletes, extra lines, invalid reversals and locked periods. Roll back failed test transactions. A downgrade drops accounting history. Use it only on empty or disposable books.

Before enabling automatic posting, approve opening balances and a cutover date, map source events to configured account codes, and reconcile sample invoices, credit notes, bank payments and refunds. Keep automatic posting off until reconciliation and retry tests pass.
