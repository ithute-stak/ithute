# Domains and DNS

The Ithute host retains its public routes, database, entitlements, permissions, DNS discovery, PowerDNS client, edge probes and provider credentials. Its domains_product bridge imports ownership checks, claims, manual order rules, DNS validation, safe mail defaults and certificate parsing. The host continues to use its existing TXT and managed delegation policies.

## Standalone API

Install shared/backend and products/domains/backend. Construct ithute_domains.service.Domains with a SQLAlchemy session factory, trusted tenant package lookup, TXT resolver and mail hostname. Optionally supply autodiscovery and scoped certificate observations. Pass it to ithute_domains.create_app(verify=..., service=...). Without this configuration the app offers only a session endpoint. The independent Flutter package includes claim and order review, draft IPv4 creation and cache lifetime editing.

For an empty dedicated PostgreSQL database call storage.initialize(engine) explicitly, then provision an Account for each allowed tenant. Initialization refuses an existing domains schema. Startup never initializes, imports or synchronizes customer data.

Under /api/v1/domains/tenants/{tenant_id} use dns.read or dns.manage grants for the matching tenant. Claims return a one-time TXT value. POST claims/{id}/verify checks independent TXT evidence. Read the verified claim to obtain the tenant, ID, hostname and status for Hosting. Only verified platform claims accept versioned zone drafts. GET claims/{id}/mail-preview compares mail defaults with the local draft only. Import and reconcile authoritative records separately before considering any future publication.

Orders and renewal reviews are pending requests only. No registrar, ACME, DNS write or payment transport is provided. The certificate endpoint parses a supplied snapshot and does not validate a live TLS handshake. Do not point the standalone service at production.

Run python -m unittest discover -s products/domains/backend/tests and use scripts/regression/domains.py only against a fresh loopback domains_tmp with PGPORT set.

## Local order review

Sign in with `dns.read`, enter one bare domain in **Domain name**, then press Enter or choose **Check domain order**. The standalone screen requests `GET /api/v1/domains/tenants/{tenant_id}/order-review?name=example.invalid` with a canonical ASCII name. It shows the latest eight matching orders with the total, creation dates in UTC and terms. A completed registration does not verify ownership. Only a verified platform claim can show an unpublished draft count and revision. The review sends no provider requests. A conflict requires checking claim evidence and the complete local order history.

The existing orders, claims and zone APIs remain available. Use a matching backend for the new lookup. When the lookup is unavailable, the screen clears its result and does not fall back to downloading all tenant records.

## Add a draft IPv4 address set

Use a synthetic tenant with both `dns.read` and `dns.manage`, a verified platform claim and an active Domains package. In **Add an IPv4 draft**, enter the managed zone and the complete host name. Enter the zone itself to address its root. Supply one to eight distinct IPv4 addresses separated by commas and a lifetime of 60 to 86400 seconds.

Choose **Review address draft** to check the host at `GET /api/v1/domains/tenants/{tenant_id}/draft-address` with `domain` and `name`. Review the exact name, zone revision, addresses and lifetime. **Edit address details** returns without writing. **Create unpublished draft** posts the domain ID, domain, name, revision, addresses and lifetime to the same resource. It cannot overwrite an address set, replace an alias or publish DNS. The original zone API is unchanged.

A conflict requires another review. If the connection drops after submission, the editor checks the exact host once. A matching draft proves the current values. Check the recorded actor before attributing the change. If the result is uncertain, inspect the zone and audit history before another attempt. See the [isolated exercise](../../docs/product-independence/ISOLATED_OPERATIONS.md#domains-address-drafts).

## Request a local certificate renewal review

With both dns.read and dns.manage on an active package and a verified existing
claim, enter its exact canonical domain in **Certificate domain name**. The
read-only GET certificate-review returns the current claim ID, ownership
verification time, DNS mode, zone revision, tenant, actor and generated request
reference. Review these values before choosing **Confirm pending renewal
review**. The POST atomically records one pending review and its exact audit
reference without changing the claim, DNS records, issuing a certificate or
contacting a registrar, ACME, TLS or payment provider. The legacy renewal-review
route remains unchanged; its prior requests cannot be presented as new receipts.

If the reply is uncertain, retain the reference. Choose **Check stored renewal
receipt** or reuse the reference in a fresh sign-in via **Find renewal review
receipt**. This is a GET and never repeats the POST. Same-actor tenant-scoped
receipt lookup does not require the package adapter to be reachable; existing
product grants and entitlement checks still apply. Missing, changed, ambiguous,
or old local audit history must be independently reconciled. Do not delete or
overwrite pending reviews to make another request.

## Restored representative control-plane workload (disposable acceptance)

On an isolated runner, install this product, the shared security extra and
the repository's pinned PostgreSQL dependencies. From the repository root run:

```sh
python -m unittest scripts.independence.test_reviewed_control_plane_delta scripts.independence.test_workload_archive
python -m scripts.independence.control_plane_restore_workload domains
```

The executable creates a new loopback database cluster for each mode. It
does not take an external database URL. Two tenants each have 512 synthetic
subjects. The deliberately incomplete archive has missing audit data, must
be detected and quarantined from runtime; the complete archive must match
the untouched source. After the valid restore, actual local verified claim and pending-only renewal review
uses restricted grants, two simultaneous writers and two concurrent
reader lanes. Check 48 exact reviewed transactions and 384 scoped reads per
mode, both security modes (enrolled synthetic factors when enabled) and
both execution orders, exact actor-bound receipts, same-reference replay
and whole-table reconciliation. No credential is printed or persisted by the
fixture outside its disposable auth store/in-memory factor provider. No
infrastructure, DNS, TLS, provider, purchase, payment or deployment occurs.

The predeclared bounds and actual hosted evidence are tracked in
[Performance](../../docs/product-independence/PERFORMANCE.md). A failed,
incomplete or mismatched restore is not a passing workload; do not replay
changes or use a real server to get a passing result.

### Reviewed replacement of an existing unpublished IPv4 draft

The standalone editor **Replace an existing IPv4 draft** reviews the exact
tenant, actor, managed zone, host, current revision, retained lifetime and
previous A record addresses. It accepts 1–8 distinct canonical IPv4
addresses different from the old set. Confirm deliberately. The existing
record is updated locally, preserves the owner/type/TTL and other records,
and increments the revision once. The existing tenant account lock
serializes the legacy zone PUT, TTL change, address insertion and reviewed
replacement. It cannot create or remove a set, replace an alias, or publish
DNS. The old routes and their response shapes are unchanged.

- GET /api/v1/domains/tenants/{tenant_id}/draft-address-replacement?domain=...&name=...
  returns a version-one exact snapshot and a new reference, only to a
  licensed operator with both dns.read and dns.manage.
- POST the returned review and replacement addresses to that same route.
  Exact tenant/actor, snapshot, current package and revision are checked;
  state and uniquely referenced dns.draft.address.replace.reviewed.v1 audit
  receipt commit in one transaction. No startup or schema migration.
- GET the same route's /receipt?request_id=... for a read-only original
  operator result. Keep the reference when the reply is unavailable. The
  receipt records the actual previous and replacement address sets and
  original lifetime, with the original resulting revision. It is not a
  current DNS observation, does not require a package-provider request,
  and does not infer an earlier unreferenced operation. A same-reference 404
  allows a deliberate fresh review with the old reference retained, not an
  automatic retry; the editor reads the latest draft before any new write. Current product
  role, licence and ownership still apply. Do not repeat a write to find
  its outcome.

Rehearsal (disposable local PostgreSQL and compiled loopback browser only):
python -m unittest scripts.independence.test_domain_address_replacement_contract
and python -m scripts.independence.domain_address_replacement_browser.
The fixture uses reserved example addresses, synthetic claim verification,
an independent competing operator, explicit optional local MFA, restricted
restored runtime, forced audit rollback, package outage, committed lost
reply, fresh receipt lookup, later legacy TTL edit, and second backup and
restore. Actual DNS, registrar and certificate actions are forbidden.
The first-party offline capsule includes the real HTTP workflow in both
Security profiles; no actual external service support or production
readiness is implied.
