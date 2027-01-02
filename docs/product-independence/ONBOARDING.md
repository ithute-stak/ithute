# Evaluating an individual Ithute product

Use this guide for a private evaluation with synthetic records. Each product can be evaluated against a distinct business outcome. A standalone demonstration does not establish that every host feature, provider or operational dependency is ready for a customer.

## Choose a product

| Product and local setup | First task in an isolated trial | Confirm before offering the capability |
| --- | --- | --- |
| [iMail](../../products/imail/README.md) | Open a synthetic mailbox and review an existing conversation. | Verify IMAP, submission, Redis, storage, TLS and deliverability separately. Use fake transports for testing. |
| [Office](../../products/office/README.md) | Create a document locally, edit it and reopen the export. | Distinguish browser editing from cloud version storage. Verify the private storage key recovery procedure separately. |
| [Accounting](../../products/accounting/README.md) | Select a test company and review a balanced journal. | Verify company membership, role separation, fiscal controls and the accounting database extension. Never grant company access through a licence alone. |
| [Business Documents](../../products/business_documents/README.md) | Open a synthetic delivery note or quotation. Check the revision before changing the destination or validity date. | Review tax, currency and branding rules. No outbound reminder or checkout service is implied. |
| [Billing](../../products/billing/README.md) | Inspect the invoice list and verify a simulated subscription through its API. | Agree plan limits, bundle terms, grace periods and cancellation policy. Payment execution is outside this trial. |
| [Hosting](../../products/hosting/README.md) | Inspect usage and verify a simulated project request against a quota. | Separate request acceptance from infrastructure provisioning. No agent or DNS write is enabled. |
| [Domains](../../products/domains/README.md) | Review domain claims and validate a proposed record through the service. | Confirm ownership and authoritative provider separately. Do not publish changes. |
| [Mail Operations](../../products/mail_operations/README.md) | Inspect the mailbox list and review a simulated queue request through the service. | Separate approval from execution. SMTP delivery, key installation and queue actions remain off. |
| [Hardware](../../products/hardware/README.md) | Inspect equipment and check a simulated reading through the service. | Verify device ownership, signed ingestion and retention before connecting equipment. |
| [Customer Operations](../../products/customer_operations/README.md) | Review the company profile. Use separate API identities to test approval history. | Agree support roles, retention and notification channels. In-app notices do not imply email delivery. |
| [Developer](../../products/developer/README.md) | Review access requests and use the API to revoke a test grant. | Confirm portal ownership and token issuer. Test records do not issue central OAuth tokens. |
| [Identity](../../products/identity/README.md) | Inspect local sign-in details. Link a simulated identity through the operator flow. | Verify issuer trust, recovery, enrolment and session revocation. Each product owns its sessions. |
| [Security](../../products/security/README.md) | Review the security summary. Exercise approvals and MFA through the API. | Central oversight is optional, scoped and read-only. No shared administrator credentials. |
| [Operations](../../products/operations/README.md) | Review server inventory and check a synthetic incident through the API. | Configure retention and collection independently. Monitoring does not imply remote command execution. |

The eleven shared Flutter clients provide a scoped read-only overview when their service is installed. Editing, approvals and administrative workflows may require the API. Accounting uses a native company selector, Office has a standalone browser editor and iMail uses its own mailbox interface.

## Set up a trial

1. Choose the catalog key and identify the customer administrator, separate reviewer, support contact and data owner. Record which capabilities need a native client, an API integration or an optional provider. Treat untested features as exclusions.
2. Follow [the isolated build guide](ISOLATED_OPERATIONS.md). Use a fresh product store and a separate, least-privilege application identity. Run the product's own setup in a disposable environment. Keep integrations disabled initially.
3. Configure the product's own tenant and invite a synthetic user with minimum permissions. Verify access and denial from another tenant. Check password recovery and sign-out. An invitation does not grant a role. Existing memberships and credentials stay unchanged.
4. Grant only the agreed trial features. Test activation, expiry, cancellation and bundle removal with synthetic subscription snapshots. Pricing and renewal terms require a separate commercial agreement. Confirm that a bundle never conveys a new user role or administrative access.
5. Complete the first task above with optional providers unavailable. For a suite evaluation, enable one explicit integration at a time, link identities with consent and repeat the task with a simulated outage. Keep a local sign-in path. Never reuse a product token across applications.
6. Check recovery, support access, keyboard navigation, narrow-screen layout and accessible labels with the customer-facing interface. Record evidence per product, including any actions available only through API clients.

## Reviewing signed-in devices

When product security is enabled, use the shared password sign-in or complete the product MFA challenge. Open **Active sessions** to load the list from this product. Check the device, method, local sign-in time and MFA status. The current session is marked and has no remote sign-out control. On another device entry, choose **Sign out this device**, review the prompt and confirm or cancel. If the service cannot confirm the action, refresh the list before trying again. The main **Sign out** control ends the current product session. Other products and the central Identity session are separate.

## Product checks in a trial

In Billing, sign in to a synthetic tenant, select a resource under **Plan capacity** and choose **Check capacity**. For storage use whole MiB. For a mailbox, project or database enter zero if no extra storage is requested. A metered result can imply additional charges. The preview does not buy or reserve capacity. If verification fails, leave the request pending.

In Hardware, open **Equipment** and select an item. In Operations, open **Servers** and select a server. Review incident severity and timestamps. Each view shows up to 20 entries. Use the back button above the incidents to reload the list. An error means that history could not be verified. Neither view acknowledges incidents or sends commands.

## Revising a delivery note

In a synthetic Business Documents account with document read and write access, open **Documents**, page through the list and select an existing delivery note. Check the reference and revision before changing **Delivery detail**. Choose **Discard changes** to leave the note untouched, or **Save revision** to update that field only. Reopen the document to verify the result. No delivery, payment or email is triggered.

For an untracked quotation, check the issue date and current deadline. Enter a different **Valid until** date in YYYY-MM-DD format on or after the issue date. Saving changes only the deadline. If a second editor saved first, reopen the quotation and compare the new date and revision before deciding whether to edit again. If the totals service is unavailable or the receipt does not match, reopen to check the actual result. Invoices, receipts and payslips cannot be changed in this editor.

If a colleague has already saved a change, reopen the latest revision and compare it before editing again. If the save result is uncertain, check the stored revision before retrying. Other document types remain outside this editor.

## Reviewing security events

Use a local, MFA-verified Security session with the `guard.audit` permission on the trial tenant. Choose **Audit history** to see recent actions with UTC timestamps and event numbers. A full page of 100 entries offers **Older events**. **Latest events** returns to the newest page. **Hide history** removes the loaded page. Sign out when finished. The viewer omits actor, target and reference values.

## Reviewing accounts

In standalone Accounting, use the trial credential, select an assigned company and choose **Chart of accounts**. The view lists codes, account names and types. It cannot post entries or change balances. An empty chart means the request succeeded with no accounts. If no Accounting database is configured, the company directory remains available and shows an unavailable message for the chart. Switch companies or sign out to clear the list.

## Reviewing a proposed role change

Use only a synthetic tenant in a disposable trial. In a client with the shared session screen, a reviewer with the `guard.review` grant can choose **Review role requests**. The service requires an MFA-verified session. The requester, reviewer and affected account must be distinct. The list omits your own requests and changes to your account.

Check the target, requester, role, individual permissions and expiry before choosing **Approve** or **Reject**. This first selection only opens the confirmation step. **Cancel decision** makes no change. Confirming approval replaces the assigned role and ends the target's sessions. Confirming rejection leaves the previous role in place. Removing an assigned role does not erase the account's original permissions. After an uncertain result, refresh the queue and review the audit record before deciding whether further work is needed.

## Handoff and exit

Record the evaluated commit, product and tenant, tested tasks, provider assumptions, unresolved gaps, exact licence scope and who owns support and recovery. Before any commercial handoff, agree on retention, export format, access revocation, service levels and escalation channels. A trial may end by disabling its grants and revoking its synthetic sessions. Preserve records and audit history. Never remove customer data as part of the exercise.

Use the [16-category audit](MASTER_PLAN.md) to assess each product separately. A missing critical control blocks rollout even when the numeric target is met.

## Provider review in a standalone installation

- For a hosting database request, keep the initial request ID with its assigned node. Check the resulting state after the trusted adapter records a receipt. Escalate a conflicting result without creating a second request.
- For a domain order, check registrar progress separately from the TXT challenge. A completed order does not prove domain control. Check the draft zone only after verification.
- For a deferred mail item, use separate requester and approver accounts. Assign `mail.queue.approve` explicitly to a designated reviewer. Approval records intent only. It does not send or delete messages. If the snapshot changes, collect a fresh review.

In Hosting, enter the exact database name or request ID and select **Check reservation**. Use the ID to distinguish duplicate names. In Domains, select **Check domain order** with a bare domain name to compare orders with the separate ownership and draft status. In Mail Operations, authorised reviewers can load outstanding queue reviews, select a decision, then confirm or cancel. Unconfirmed decisions require reconciliation before retrying.

The simulated adapters cannot provision infrastructure or establish provider readiness.

## Read a company statement

Select a company in Accounting, open **Financial statements** and enter both dates in YYYY-MM-DD format. **View statements** shows period income, expenses and profit, followed by closing balances through the end date. Check the company and currency before reading the amounts. All amounts are displayed as integer minor units to preserve precision. The result excludes unposted journals. Editing a date clears the previous totals. Switch company or sign out to clear the selection. The statement screen cannot post entries or initiate payments.

## Review Developer access

With an elevated owner session and review permission, choose **Load access requests**. The list shows up to 50 of the oldest pending requests from other applicants in your tenant. Check the product, applicant ID, request ID and stated reason. Choose **Approve** or **Reject** and review the choice before confirming. **Cancel** leaves the request pending. The decision creates no key. Reload after a decision to see the next batch. If confirmation is missing, check the current review and audit record before retrying.

## Review an application in Customer Operations

Use a separate authorised owner account. Choose **Load application** and verify the company, applicant ID, submission time, plan code and trial duration against the application. If the plan is unavailable, reload after the provider recovers. Approval is disabled until the current tenant is eligible. Choose **Approve** and **Confirm approval** to record a local trial request, or **Reject**, enter the reason and confirm. Cancel to return without recording a decision. A plan change requires a fresh review. If the reply is lost, read the application again and inspect the audit history before taking further action. No money moves through this screen.

## Set an equipment maintenance window

An authorised hardware owner with read and management permissions can enter the exact tag and choose **Check equipment**. Verify the equipment name, server ID and previous deadline. Enter the end time in UTC using YYYY-MM-DD HH:mm and choose **Review deadline**. Confirm only after checking the UTC value. The stored window suppresses the open incident indication while readings continue. It does not resolve the incident, contact a server or perform maintenance. To end the window, check the tag again, choose **Clear window** and confirm. A stale response or concurrent edit requires a new lookup.

## Review Operations alert thresholds

With Operations read and management permissions, enter the registered hostname and choose **Load thresholds**. Compare the server ID with your inventory. Enter CPU, memory and disk thresholds as whole percentages from 50 to 100. Set the offline alert interval in minutes from 2 to 1440. Choose **Review changes** and check each previous and proposed value. **Cancel** lets you revise the proposal. **Confirm thresholds** updates the local policy only. A new successful observation reconciles incidents. If another edit intervenes or the response is unclear, load the current values and compare them with your proposal before deciding whether to try again. No agent command is sent.

## Sign out other Identity sessions

In the standalone Identity client with local session security enabled, choose **Review other sessions**. Check each device, sign-in method and UTC sign-in time. **Cancel** leaves all sessions unchanged. **Confirm sign-out** ends the reviewed sessions for this account and keeps the current session open. Other products and pending sign-in attempts are outside this operation. If the list changes or a reply cannot be confirmed, refresh the list before making another decision. Single-device sign-out remains available separately.

## Cancel an unclaimed Hosting database reservation

Use **Check reservation** to find the unique request ID. Sign in as the original requester with an active hosting package and both read and management permissions. Under **Cancel a pending reservation**, paste the ID, then choose **Review cancellation**. Confirm the database name, engine, node, project and reserved storage. **Keep reservation** makes no change. **Confirm cancellation** releases the local slot and storage quota. The original name and history stay reserved. Use a different name for a future request. If the result is uncertain, check the reservation again. A claimed or completed request requires separate reconciliation. This workflow never connects to a database server to remove a hosted resource.

## Request a Mail Operations review

With queue read and review permissions, enter an item ID from a trusted deferred queue snapshot and choose **Check queue ID**. Choose **Request retry review** or **Request deletion review**, check the ID and snapshot, then choose **Confirm request**. **Cancel request** discards the proposal. A different operator with approval permission decides. A review decision never sends a queue command. For an outage, conflict or missing receipt, check the snapshot and existing review before retrying.

## Edit a Domains draft

Use a synthetic tenant with DNS read and management permissions and an active Domains package. Choose **Load draft records**, then select an existing record from a verified managed zone. Check the zone, name, record type, revision and current cache lifetime. Enter a different whole number of seconds from 60 to 86400. Choose **Cancel draft edit** to discard it or **Save draft lifetime** to update only that draft field. No DNS record is published. If the revision changed or confirmation is missing, reload and compare the saved value before trying again.

## Propose a Security role change

Use a disposable tenant with an MFA-verified local requester who has `guard.request`. Choose **Request a role change** and enter the exact **Local subject ID**. Select **Check assignment**. Compare the tenant, requester, target and current assignment. Choose a configured role and review the permissions, or choose **Remove assigned role**. Direct permissions remain in place. Cancel to discard or select **Submit for review**.

A pending request grants no access. A separate MFA-verified reviewer with `guard.review` can inspect it under **Review role requests**. The requester and target cannot decide. Recheck the assignment after an approval using a fresh session. After an uncertain submission, ask the independent reviewer to check the queue before retrying. A conflict requires a fresh preview. No shared administrator or central service is required.
