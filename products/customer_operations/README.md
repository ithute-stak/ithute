# Customer Operations

The package owns customer applications, approval decisions, profiles, support conversations, notifications, service incidents and product context persistence. Host endpoints retain authorization, signup controls, authentication, existing ORM bindings, Billing and email adapters. Existing host service incidents remain public. PATCH now preserves profile fields omitted from a request. Explicit null still clears nullable fields.

## Independent mode

Install shared/backend and products/customer_operations/backend. Explicitly initialize a fresh PostgreSQL database using storage.initialize(engine). Initialization refuses an existing customer_operations schema. Provision Account records separately for allowed tenants. No startup migrations, host imports or changes to existing users occur.

Construct service.Customers with a session factory and trusted adapters for tenant plan eligibility, product references and staff assignments. Pass it with an Identity verifier to create_app(verify=..., service=...). Without a configured service the backend offers sessions only. Standalone Flutter remains a session view.

The API uses /api/v1/customer_operations/tenants/{tenant_id}. All grants must match both product and tenant. Assign customer.read to members, customer.apply to applicants and billing.manage to profile editors. Reserve platform.owner for authorized platform staff. It controls ticket assignment, internal notes, context links, service incidents and application decisions. Staff need customer.read to view the ordinary member endpoints. Product reference lookups must verify the tenant, product and reference together.

Standalone applicants already have an identity. A different authorized reviewer must approve the application. Approval records one pending 14-day trial request after checking plan eligibility again. No subscription or payment is dispatched. The host retains its existing trial activation workflow. Notifications are database records only in standalone mode. Standalone service incidents are scoped to the tenant and are never published automatically.

Run python -m unittest discover -s products/customer_operations/backend/tests. Run scripts/regression/customer_operations.py only against a fresh loopback customer_operations_tmp database with PGPORT set. No production data is required.
