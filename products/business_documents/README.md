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
| documents.read | GET documents, documents/{key}, documents/{key}/pdf and POST reports |
| documents.write | POST preview, documents and delivery-detail |
| documents.read and documents.write | GET and POST delivery-notes, POST document-detail |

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
and quotation deadline edits.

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
