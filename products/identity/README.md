# Identity and product sessions

Identity owns the existing tenant permission matrix, local session-version checks,
central-only account policy and provider selection. The legacy API keeps the
public sign-in routes, password and JWT verification, central account mapping,
membership queries, reseller delegation, suspension checks and record storage.
Its RBAC module only re-exports the public policy. No account record is copied,
created or linked by the new standalone session endpoint.

## Authentication boundaries

- iMail continues to resolve hosted and connected mailbox sessions itself.
- Accounting continues to resolve its own member credentials and company roles.
- Office cloud requires an authenticated owner resolver supplied at composition.
  Local document editing requires no account.
- Identity, Billing, Business Documents, Customer Operations, Developer, Domains,
  Hardware, Hosting, Mail Operations, Operations and Security each bind a fixed
  product key in their own backend and Flutter entry points. These services still
  have their original business workflows in the host or other providers.

## Running a standalone session endpoint

Install the shared package with the chosen backend from the repository root.
For example, use `python -m pip install ./shared/backend ./products/identity/backend`
and `uvicorn ithute_identity:create_app --factory --host 127.0.0.1`. The Flutter
client expects the corresponding API on the same HTTPS origin or loopback.
Reverse proxy `/api/v1/identity/session` to that product's service.

Each new endpoint accepts a single Bearer header at
`GET /api/v1/<product>/session`. It returns a read-only view of the current
subject, product, tenant, exact permissions and expiry. The client discards
the input after submission. Clearing the view does not revoke a credential
at its issuer. An unconfigured service denies access.

Bind a trusted async verifier via `create_app(verify=...)`. It must verify the
credential and intended audience, check current membership and revocation,
and return an immutable `ithute_shared.ProductSession` or None. The boundary
checks the product and expiry again. A failed provider never falls through
to another provider. Do not trust client-supplied roles or product names.
Use `Depends(app.state.access.require("billing.read"))` on a Billing resource
with a tenant_id path parameter. Scope the resource query to that verified tenant.

For isolated deployments without a provider, a service may read an externally
managed session file specified by `ITHUTE_<PRODUCT>_SESSIONS_FILE`, for example
`ITHUTE_MAIL_OPERATIONS_SESSIONS_FILE`. Keep the file outside source control,
readable only by the service. It holds a JSON array with one record per
credential. The fields are product, subject, tenant, permissions (list of
exact strings), active (boolean), expires_at (Unix seconds) and token_sha256
(lowercase hex digest of the full opaque token). Tokens must start with the
product key and a dot followed by high-entropy URL-safe random material.
Never use passwords or existing host credentials in this file. Refresh the
file atomically. Deleting a row revokes access on the next request. Duplicate
matches fail closed. No shared token issuer or database is required.

## Verification

Run `python -m scripts.regression.product_sessions` from the repository root
with the shared test dependencies installed. This covers all standalone
session endpoints against all fourteen synthetic credential audiences.
Native mailbox, company and Office owner checks run in their product suites.
