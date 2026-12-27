# iMail deliverability health

Open **Deliverability** from iMail or **Mail platform → Deliverability (owner)** in the control panel. The responsive page at `/imail/deliverability` requires a platform owner session. Mailbox credentials grant no access. Each refresh reads the non-archived, mail-enabled domain inventory and active public signing keys. No message, mailbox, or private key queries are needed.

## Google reporting

DNS and SpamCop checks work independently of Google. For optional aggregate Gmail reporting, enable the Gmail Postmaster Tools API in a Google Cloud project and authorize a server-side OAuth client with offline access using a Postmaster account that has access to the sending domains. Request only `https://www.googleapis.com/auth/postmaster.traffic.readonly`. Store the resulting credentials in the production secret environment and recreate the API service. Never put these values in frontend settings, Git, tickets, or logs.

| Production variable | API setting |
| --- | --- |
| ITHUTE_POSTMASTER_CLIENT_ID | POSTMASTER_CLIENT_ID |
| ITHUTE_POSTMASTER_CLIENT_SECRET | POSTMASTER_CLIENT_SECRET |
| ITHUTE_POSTMASTER_REFRESH_TOKEN | POSTMASTER_REFRESH_TOKEN |

The server exchanges the refresh token once per dashboard load and requests [daily domain statistics](https://developers.google.com/workspace/gmail/postmaster/reference/rest/v2/domains.domainStats/query) for verified domains only. Each metric shows its most recent available day from the previous 14 UTC calendar dates. Different dates may appear across columns. Avoid comparing counts from different dates. Spam rate measures reports by recipients. Delivery errors include temporary failures and rejections. Low IP reputation rejects are a subset and cannot be attributed to a specific IP from these aggregates alone.

- **Disconnected** means credentials are missing. **Authorization failed** means the token exchange failed.
- **Check domain access** means Google denied access or did not find the domain. Check verification and account permissions.
- **No data** means no value was returned for that period. **Unavailable** means a request or response failed. Neither counts as zero.

## Interpreting DNS

SPF publication does not evaluate the sender against mechanisms. DKIM compares the latest active iMail key with public DNS. Without a managed key, the fallback probe uses the mail selector and cannot confirm a match. DMARC shows the domain's explicit policy without checking organizational inheritance. A missing record may therefore require investigation. Unknown indicates a DNS lookup failure.

SpamCop checks the configured shared public IPv4 address with positive and negative DNS controls. Inconclusive means the resolver could not provide a reliable result. A negative result applies only to this list. To investigate a listing, check the shared sender on SpamCop before considering remediation. The dashboard changes neither DNS nor routing.
