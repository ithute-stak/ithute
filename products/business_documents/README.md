# Business Documents

The engine owns invoices, quotations, receipts, delivery notes, payslips,
payroll calculations, branded PDFs, revision checks, receivables, reports,
reminders and the mailbox accounting contract. It has no import of the host,
iMail or the Accounting app. Both backends install the same engine wheel.

## Independent backend

Use a Python 3.12 environment with Cairo and the GDK Pixbuf loader.
From the repository root run

```sh
python -m pip install ./shared/backend ./products/business_documents/engine ./products/business_documents/backend 'psycopg[binary]==3.3.6'
python -I -m unittest discover -s products/business_documents/backend/tests
```

The default factory exposes only session verification. To enable documents
in a dedicated installation, use the following steps in the composition root.

1. Use a separate PostgreSQL database and role. Explicitly call
   `ithute_business_documents.storage.initialize(engine)` once for an empty
   installation. The private schema is called `business_documents`. Repeated
   initialization fails. No application startup creates or copies records.
2. Provision local Owner records for verified tenant UUIDs and subjects, with
   unique lowercase addresses. The default status is inactive. Disable owners
   to retain their historical records. The private table named mailboxes
   contains document ownership only.
3. Construct `ithute_business_documents.service.BusinessDocuments` with
   a SQLAlchemy session factory, encryption, decryption, stable digest callbacks
   and the trusted internal Java totals worker URL. Use deployment-specific
   keys. The test callbacks are fixtures only. Optionally inject the Accounting
   port and a transactional mail relay. No worker starts automatically.
4. Call `create_app(verify=verify, service=service)`. Bind a verifier for the
   business_documents audience that checks current membership and expiry.

Under `/api/v1/business_documents/tenants/{tenant_id}`, the API resolves
ownership from the verified subject. Requests cannot select another owner.

| Permission | Routes |
| --- | --- |
| documents.read | GET documents, documents/{key}, documents/{key}/pdf, delivery-notes/receipt, quotations/receipt and POST reports |
| documents.write | POST preview, documents and delivery-detail |
| documents.read and documents.write | GET and POST delivery-notes and quotations, POST document-detail |

Preview returns a PDF and allocates a reference when blank. Save the document
with that reference in the data field. Include the previous id and revision
for edits. Tracked invoices cannot be edited. A failed totals reconciliation
rolls back numbering. Receipt rendering does not initiate a payment.

## Compatibility

iMail retains its routes, mailbox permissions, mail delivery, checkout adapter
and existing encrypted tables. Its old module paths re-export the engine.
The independent database does not synchronise with the existing tables.
The existing iMail Flutter editor remains available. The standalone Flutter
entry point supports creation and review of delivery notes, destination changes
and quotation creation, exact receipt recovery and deadline edits.

## Create a delivery note

Choose **New delivery note**, enter the issuer, recipient, address and issue date,
then add up to 50 descriptions and integer quantities. Review the entries and
choose **Save delivery note**. Preparation under GET delivery-notes returns
a fresh request ID and current owner scope. No reference is consumed at review.
POST delivery-notes confirms that same scope against the current session.
The issuing company is document text and does not grant ownership.

A successful save allocates a reference in the owner's annual delivery series,
archives the encrypted document and records one activity in a single transaction.
No totals provider, payment or mail relay is required. If the response is lost,
retry the **same** request in the current form. After a reload, check saved
documents before starting another request. A new request ID represents a new
note. Changed content or a later revision returns a conflict. Legacy preview and
save remain separate APIs.

For PostgreSQL regression tests, use a fresh disposable loopback database
called documents_tmp, a test postgres role and PGPORT. Run
`python -I scripts/regression/business_documents.py` with the dependencies
above. The test creates synthetic delivery notes and checks concurrent
numbering, owner retention and repeat provisioning.


## Create and recover a quotation

Choose **New quotation**. Enter the issuer, intended customer, issue and validity
dates, currency, tax percentage and up to 50 lines with whole quantities and
non-negative unit prices (at most two decimal places). Choose **Review quotation**
to view the exact line prices, subtotal, tax and quoted total before saving.
The frontend calculates integer cents and rounds tax half up once; the existing
product-owned document engine independently verifies the priced document against
the configured totals worker before any archive or series commit. There is no
fallback that substitutes local arithmetic for a failed verification.

The preparation GET `/quotations` returns the current verified owner and a fresh
request ID without reserving a reference. Confirm with the same payload using
POST `/quotations`. The owner-scoped annual QTN series, encrypted document and
one archive activity commit together. A failed verification or failed insert
rolls back without consuming a number. No invoice is tracked and no payment,
ledger posting or email is initiated by this action.

After an uncertain reply, **Check saved quotation** retrieves the original first
revision using GET `/quotations/receipt?request_id=...` rather than writing again.
The exact stored details, reference, revision and totals must match the reviewed
payload. This read does not contact the worker. A matching repeated POST returns
the same receipt; a changed request or later revision conflicts. If there is no
matching receipt, retry only the unchanged request in that form. Before starting
another after closing, check the document list. Keep one request per intended
quotation. Access is limited to the existing licensed product subject and owner;
read-only users can recover only their own archived quotes. Existing document
listing, quotation deadline editing, preview, invoice and linked iMail routes
remain independent.

The acceptance suite uses `test_quote_totals.py` and `test_documents.py`, native
and Chrome `create_quotation_test.dart`, the restricted restored two-profile
`documents_composite_restore` rehearsal, and actual compiled
`quotation_browser` on a disposable runner. The totals provider is synthetic;
no production operator, customer, financial or provider acceptance is asserted.
