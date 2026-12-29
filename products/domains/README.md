# Domains and DNS

The Ithute host retains its public routes, database, entitlements, permissions, DNS discovery, PowerDNS client, edge probes and provider credentials. Its domains_product bridge imports ownership checks, claims, manual order rules, DNS validation, safe mail defaults and certificate parsing. The host continues to use its existing TXT and managed delegation policies.

## Standalone API

Install shared/backend and products/domains/backend. Construct ithute_domains.service.Domains with a SQLAlchemy session factory, trusted tenant package lookup, TXT resolver and mail hostname. Optionally supply autodiscovery and scoped certificate observations. Pass it to ithute_domains.create_app(verify=..., service=...). Without this configuration the app offers only a session endpoint. The independent Flutter package remains a session view.

For an empty dedicated PostgreSQL database call storage.initialize(engine) explicitly, then provision an Account for each allowed tenant. Initialization refuses an existing domains schema. Startup never initializes, imports or synchronizes customer data.

Under /api/v1/domains/tenants/{tenant_id} use dns.read or dns.manage grants for the matching tenant. Claims return a one-time TXT value. POST claims/{id}/verify checks independent TXT evidence. Read the verified claim to obtain the tenant, ID, hostname and status for Hosting. Only verified platform claims accept versioned zone drafts. GET claims/{id}/mail-preview compares mail defaults with the local draft only. Import and reconcile authoritative records separately before considering any future publication.

Orders and renewal reviews are pending requests only. No registrar, ACME, DNS write or payment transport is provided. The certificate endpoint parses a supplied snapshot and does not validate a live TLS handshake. Do not point the standalone service at production.

Run python -m unittest discover -s products/domains/backend/tests and use scripts/regression/domains.py only against a fresh loopback domains_tmp with PGPORT set.
