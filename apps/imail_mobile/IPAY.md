# iMail hosted M-PESA checkout

The integration is off by default. The invoice owner can request a link for the outstanding LSL balance of a tracked invoice. The payer approves in hosted iPay. iMail never collects a phone number, PIN or card details.

## Deployment order

1. Release the authenticated checkout collection endpoint from ithute-stak/ithute-pay#206 and validate it with the configured merchant. The hosted checkout must use the same application as the API key.
2. Apply Alembic 0105_imail_ipay following 0104_imail_reviews. Release the shared API and mobile client.
3. Mount a read-only JSON secret file outside the repository and image. Map each authorized mailbox UUID to an object with keys `merchant`, `application` (the internal UUIDs from iPay) and `key` (its live application API key). Set `IMAIL_IPAY_MERCHANTS_FILE` to the mounted path. Use dedicated merchant applications. No default or address-based fallback exists.
4. After operational approval set `IMAIL_IPAY_ENABLED=1` in the API environment. Verify key access and the application’s M-PESA routing before issuing a link. The worker starts at API startup. Keep an application binding stable while invoices are outstanding.

## Reconciliation

The signed merchant POST creates a 24-hour session using the invoice attempt reference as its idempotency key. Checks use merchant GET requests. A successful intent must match the application, merchant, session, amount, currency, attempt reference and provider. A payment ID is claimed once in the database transaction that records the receipt. The receipt date is the date of confirmation in iMail. No automatic sending or automatic retry of customer debits occurs.

Use Invoice balances to compare the IM reference and iPay intent ID with the merchant portal. Only a definitively failed or expired attempt allows a new checkout. Unknown, mismatched and unavailable states retain the lock on manual adjustments. Investigate these with the merchant before collecting elsewhere. Reversals of confirmed gateway payments require separate merchant reconciliation. This workflow does not handle provider refunds or bank settlement files.

Disabling the feature stops new checkouts and background reconciliation after restart. Existing hosted URLs remain subject to iPay expiry. Reconcile outstanding sessions before removing bindings. Do not roll back the migration while any sessions are open.
