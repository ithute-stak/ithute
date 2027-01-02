# Shared backend

Install from the repository root with Python 3.12. The test suite reads the sibling contracts directory and uses disposable SQLite storage.

```sh
python -m pip install './shared/backend[test]'
python -I -m unittest discover -s shared/backend/tests
```

To opt in, add `ithute-shared==0.1.0` to the product dependencies and install both local directories together. Import from `ithute_shared` only. The composition root owns configuration, credentials, logger setup and engine disposal.

- Pass a configuration mapping to `DatabaseSettings.load`. It reads only `DATABASE_URL` and omits the URL from its representation. The host supplies its database driver and remains responsible for validating its environment.
- Create one `Database(settings)` per lifecycle. Inject `Depends(db.get_db)` for request sessions. Closing a session discards uncommitted changes. For explicit units of work, `with db.transaction() as session` commits on success and rolls back on failure. Call `db.close()` at shutdown. The package owns no schemas, migrations or product tables.
- Call `install_api(app, logger)` once before startup on an opted-in FastAPI app. It handles shared access failures and logs the response status and generated request ID as structured fields. The host configures handlers and formatters.
- Use `Depends(require_tenant(verify))` on routes with a `{tenant_id}` path parameter. The async verifier receives the request and must validate credentials, membership and account status before returning a `Principal(subject, tenant)`. Return `None` for anonymous callers. Infrastructure exceptions propagate. The product still enforces action permissions and tenant filters on every data operation.

The shared dependency does not replace any existing login, cookie handling, role policy or session lifecycle.

### Explicit product-local login configuration

A separately composed deployment can load its own `ProductSettings` from an
explicit mapping. The product prefix is `ITHUTE_<PRODUCT>_PRODUCT_` (uppercase
catalog ID, including underscores). Session and account-ticket lifetimes
are bounded seconds; Security, SSO, organisation and account-ticket switches
must be exactly `true` or `false`. The supplied local providers must match
their switches and the dedicated login database; no automatic provider
discovery, account creation or schema initialization occurs.

For an exclusively local deployment set
`ITHUTE_<PRODUCT>_PRODUCT_LEGACY_SESSIONS_FILE=false` to reject any implicitly
configured product-specific compatibility session file. The default remains
`true` for existing installations, so this is an explicit independent
composition decision, not a migration or breaking change. An explicitly
injected trusted legacy verifier is separate from the ambient file policy.
Do not set this switch on an existing deployment without reviewing its
legacy grants. Provision account tickets separately before explicitly
installing the lifecycle; configuration never grants a permission, tenant
membership or entitlement.
