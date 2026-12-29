# Developer Platform

The host composes the product through developer_product. The Developer package owns API key lifecycle rules, registry workflows, secret reference persistence and the access request gateway. Existing Identity accounts, OAuth clients, provider credentials, host records and integrations stay in place. The host still enforces tenant membership, Billing, session revocation, same-origin checks, platform ownership and elevated review. Central Auth retains its access request records and decisions.

## Standalone service

Install shared/backend and products/developer/backend. Initialize a fresh PostgreSQL database explicitly with storage.initialize(engine). That operation rejects an existing developer schema. Provision an Account row for each authorized tenant. No automatic schema creation, identity duplication or key import occurs.

Pass service.Developer with a session factory, a live policy adapter and a secret reference lookup to create_app(verify=..., service=...). The verifier must check revocation and supply current product-specific grants. Only assert developer.step_up after verifying fresh elevation for that session. The policy adapter must derive the verified identity, active membership, service eligibility, allowed product scopes and tenant-wide key limit from trusted sources. An unknown user or product must return no entitlement. The reference adapter must match tenant, subject, product and opaque ID. Never pass raw signing secrets.

Under /api/v1/developer/tenants/{tenant_id} the standalone API uses these grants.

- developer.read lists the current subject's requests, key metadata, clients and webhook registrations.
- developer.request requires verified email and allows up to five submissions per tenant identity per rolling day. A different reviewer with developer.review, platform.owner and developer.step_up may decide a pending request. Approval alone provisions nothing.
- developer.keys permits separately issuing and revoking owned keys. Issuance requires approval and permitted scopes. Only the creation response contains the raw key. Store it securely on receipt. Developer.authenticate checks expiration, revocation, tenant, product, required scope and current eligibility on every call.
- developer.clients and developer.webhooks also require elevated platform ownership. Client registration targets an approved subject. Webhooks require an authorized event scope and a matching signing reference. They remain disabled and there is no dispatcher. Standalone client records do not issue central OAuth tokens.

The default backend and Flutter screen expose sessions only. The existing web developer portal remains in the host. No automatic production cutover is included.

Run python -m unittest discover -s products/developer/backend/tests and use scripts/regression/developer.py only against a fresh loopback developer_tmp database with PGPORT set. Tests use synthetic credentials only.
