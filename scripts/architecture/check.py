"""Validate the product and shared package layout and dependency policy from the repo root."""

import ast
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import yaml
from packaging.requirements import Requirement


def imports(file):
    for node in ast.walk(ast.parse(file.read_text(), filename=str(file))):
        if isinstance(node, ast.Import):
            for item in node.names:
                yield item.name, 0, node.lineno
        elif isinstance(node, ast.ImportFrom):
            yield node.module or "", node.level, node.lineno
            if not node.level:
                for item in node.names:
                    yield f"{node.module}.{item.name}", 0, node.lineno
        elif (
            isinstance(node, ast.Call)
            and node.args
            and getattr(node.func, "id", getattr(node.func, "attr", ""))
            in (
                "import_module",
                "__import__",
            )
        ):
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                yield arg.value, 0, node.lineno


SHARED_API = {
    "ithute_shared." + name
    for name in (
        "AccessDenied",
        "AccessError",
        "Authenticator",
        "Lifecycle",
        "Principal", "ProductAccess", "ProductSession", "Verifier",
        "Database",
        "DatabaseSettings",
        "install_api",
        "require_tenant",
    )
} | {"ithute_shared"}


# Only these adapters may re-export public iMail APIs.
SEARCH_BRIDGE = Path("apps/backend/app/services/mail_search.py")
SEARCH_EXPORTS = {
    "MailSearchPlan",
    "filter_attachment_rows",
    "literal_search_args",
    "message_timestamp",
    "parse_mail_search",
    "search_args",
}


ENGINE = Path("products/business_documents/engine")
ENGINE_SOURCE = ENGINE / "src/ithute_document_engine"
ENGINE_MODULES = {"archive", "accounting", "contracts", "documents", "payroll", "pdf", "reminders", "reports", "workspace"}
ENGINE_DEPS = {"fastapi>=0.115,<1", "sqlalchemy==2.1.1", "httpx==0.28.1", "pydantic[email]>=2.12,<3",
               "cairocffi==1.7.1", "imagesize==2.0.1", "openpyxl==3.1.5"}

BRIDGES = {
    Path("apps/backend/app/services/hardware_product.py"): ("ithute_hardware.contracts", {'diagnostics', 'hardware_ai', 'hardware_model_evaluation', 'hardware_model_registry', 'hardware_prediction', 'hardware_remediation_verification', 'hardware_shadow_validation', 'hardware_supervised_learning', 'hardware_training_dataset'}),
    Path("apps/backend/app/services/developer_product.py"): ("ithute_developer.contracts", {'issue_key', 'key_fields', 'live_key', 'owned_keys', 'registry_create_developer_client', 'registry_create_secret_reference', 'registry_create_webhook', 'registry_developer_clients', 'registry_list_secret_references', 'request_access', 'request_history', 'review_decision', 'review_queue', 'revoke_key'}),
    Path("apps/backend/app/services/customer_operations_product.py"): ("ithute_customer_operations.contracts", {'Applications', 'CustomerDesk', 'ProfileUpdate', '_incident_out', '_profile_out', '_slug', '_ticket_number', '_ticket_out', 'save_context'}),
    Path("apps/backend/app/services/operations_product.py"): ("ithute_operations.contracts", {'AGENT_BLOCKED_SERVICES', 'AGENT_COMMAND_KINDS', 'AGENT_CONTAINER_RE', 'AGENT_SERVICE_RE', 'ALLOWED_ROLES', 'ALLOWED_STATUSES', 'HEARTBEAT_GRACE_SECONDS', 'InfrastructureAgentCommandCreate', 'InfrastructureAgentCommandResult', 'InfrastructureAgentHeartbeat', 'InfrastructureServerCreate', 'InfrastructureServerUpdate', '_container_key', '_current_alerts', '_fresh', '_hostname', '_json_roles', '_network_probe_targets', '_number', '_parse_time', '_pct', '_roles', '_rounded', '_runtime_alert', '_state', '_telemetry_values', '_validated_agent_command', 'apply_update', 'drill_history', 'evaluate_backup', 'product_report', 'readiness', 'registration', 'runtime_report', 'service_health', 'service_level'}),
    Path("apps/backend/app/services/mail_operations_product.py"): ("ithute_mail_operations.contracts", {'DeliveryQueue', 'LOCAL_PART_RE', 'MailDNSReconcileError', 'MailRoutingSyncError', 'Mailboxes', 'QUEUE_ID_RE', 'SELECTOR_RE', '_confidence', '_queue_id', '_safe_host', '_score', '_state', 'mailbox_address', 'mailbox_home', 'next_selector', 'node_ready', 'normalize_destination', 'normalize_local_part', 'normalize_selector', 'overall_status', 'recommended_records', 'route_tables', 'sender_identity', 'utcnow', 'validate_mailbox_password'}),
    Path("apps/backend/app/services/domains_product.py"): ("ithute_domains.contracts", {'DomainOrderCreate', 'OPEN_STATUSES', 'OwnerDomainOrderPatch', '_canonical_hostname', '_certificate_expiry', '_certificate_issuer', '_clean_nameservers', '_next_soa_serial', '_normalize_domain', '_normalize_mx', '_normalize_nameservers', '_normalize_srv', '_normalize_txt', '_out', 'change_order', 'check_ownership', 'confirm', 'create_claim', 'desired_package_records', 'merge_defaults', 'new_verification_token', 'normalize_domain', 'normalize_record_name', 'record_name', 'request_order', 'token_hash', 'validate_record', 'verification_value'}),
    Path("apps/backend/app/services/hosting_product.py"): ("ithute_hosting.contracts", {'ACTIVE_WORKFLOW_STATUSES', 'AGING_INTERVAL_SECONDS', 'ALLOWED_RUNTIMES', 'DEFAULT_NODE_OPERATION_CONCURRENCY', 'Databases', 'HOSTING_RULES', 'HostingDatabaseCreate', 'HostingProjectCreate', 'HostingProjectUpdate', 'MAX_AGING_BONUS', 'MAX_NODE_OPERATION_CONCURRENCY', 'Projects', '_APPROVED_IMAGE_PREFIX', '_BASE_PRIORITY', '_COMMIT_RE', '_DIGEST_REF_RE', '_claim_sort_key', '_db_out', '_effective_limits', '_normalize_hostname', '_project_out', '_safe_db_name', '_safe_git_source', '_slug', '_validate_image_ref', '_validate_source_commit', 'database_decision', 'hosting_usage', 'operation_effective_priority', 'plan_meter', 'project_usage', 'reconcile', 'source_decision'}),
    **{
        Path("products/imail/backend/src/ithute_imail/business") / (name + ".py"):
            ("ithute_document_engine." + name, {"*", "_render"} if name == "documents" else {"*"})
        for name in ENGINE_MODULES
    },
    Path("apps/backend/app/services/billing_policy.py"): ("ithute_billing.contracts", {'calculate_overage', 'verify_webhook_signature', 'invoice_out', 'LEGACY_PLAN_CODES', 'Billing', 'DEFAULT_PLANS'}),
    Path("apps/backend/app/services/security_policy.py"): ("ithute_security.policy", {
        'COMMERCIAL_SERVICE_MUTATIONS', 'RESELLER_DELEGATED_PERMISSIONS', 'SEVERITY_ORDER', 'SecurityApprovalError', 'approval_log', 'audit_health', 'audit_metadata', 'audit_security_severity', 'canonical', 'consume', 'decision', 'finance_required_role', 'parse_metadata', 'permits_finance', 'request_values', 'serialize_security_event', 'sign_entry', 'summarize', 'verify_entry'
    }),
    Path("apps/backend/app/core/rbac.py"): (
        "ithute_identity.policy",
        {"ROLE_PERMISSIONS", "has_permission", "select_provider", "validate_local_session"},
    ),
    Path("apps/backend/app/services/mail_workflows.py"): (
        "ithute_imail.workflows",
        {
            "ReceiptAttribution",
            "attribute_receipt",
            "MailBackend",
            "MailRouters",
            "preserve_business_schema",
            "MailEvents",
            "lifespan_for",
            "bind_accounts_routes",
            "bind_business_checkout",
            "bind_business_routes",
            "bind_drafts_full",
            "bind_external_aliases",
            "bind_external_automatic",
            "bind_external_compose",
            "bind_external_counts",
            "bind_external_events",
            "bind_external_known",
            "bind_external_preferences",
            "bind_external_registration",
            "bind_external_routes",
            "bind_hosted_intelligence",
            "bind_hosted_messages",
            "bind_hosted_reputation",
            "bind_hosted_session",
            "bind_inbox_content",
            "bind_migration_connected",
            "bind_migration_external",
            "bind_migration_transfer",
            "bind_notifications_stream",
            "bind_productivity_followups",
            "bind_productivity_routes",
            "bind_productivity_scheduler",
            "evidence",
            "ingestion",
            "install",
            "parse_mdn",
        },
    ),
    Path("apps/backend/app/services/mail_settings.py"): (
        "ithute_imail.settings",
        {"personalisation", "preferences", "routes", "storage"},
    ),
    Path("apps/backend/app/services/mail_notifications.py"): (
        "ithute_imail.notifications",
        {"events", "push"},
    ),
    Path("apps/backend/app/services/mail_office.py"): (
        "ithute_office.cloud",
        {
            "Cell",
            "Document",
            "Library",
            "Model",
            "Page",
            "Revision",
            "Snapshot",
            "Style",
            "KEEP",
            "MAX_DOCUMENTS",
            "VersionStore",
            "register_versions",
            "endpoints",
        },
    ),
    Path("apps/backend/app/services/mail_business.py"): (
        "ithute_imail.business",
        {
            "pdf",
            "documents",
            "archive",
            "accounting",
            "reports",
            "payroll",
            "reminders",
            "workspace",
            "contracts",
        },
    ),
    Path("apps/backend/app/services/mail_auth.py"): (
        "ithute_imail.auth",
        {
            "hosted",
            "external",
            "registry",
            "discovery",
            "accounts",
            "external_login",
            "known",
            "connected",
            "automatic",
            "oauth",
            "registration",
            "state",
            "limits",
        },
    ),
    Path("apps/backend/app/services/mail_inbox.py"): (
        "ithute_imail.inbox",
        {
            "hosted",
            "providers",
            "quote",
            "reader",
            "routes",
            "sync",
            "threads",
            "unified",
            "watch",
        },
    ),
    Path("apps/backend/app/services/mail_compose.py"): (
        "ithute_imail.compose",
        {"external", "hosted", "markup", "providers", "routes"},
    ),
    Path("apps/backend/app/services/mail_drafts.py"): (
        "ithute_imail.drafts",
        {
            "DraftService",
            "DraftSelection",
            "WebmailDraftVersion",
            "make_draft_model",
            "register_hosted_drafts",
            "append_plain",
            "identity",
            "locking",
            "mime",
            "rich",
        },
    ),
    SEARCH_BRIDGE: ("ithute_imail.search", SEARCH_EXPORTS),
    Path("apps/backend/app/services/mail_contacts.py"): (
        "ithute_imail.contacts",
        {
            "register_hosted_contacts",
            "register_external_contacts",
            "ContactHandlers",
            "ContactStore",
            "PRESENCE_TTL_SECONDS",
            "ExternalContact",
            "WebmailBusinessChat",
            "WebmailBusinessNote",
            "WebmailBusinessPin",
            "WebmailBusinessTask",
            "WebmailContact",
        },
    ),
}


def python_errors(file, own, names, *, uses_shared=False):
    if file in BRIDGES:
        public_module, expected = BRIDGES[file]
        tree = ast.parse(file.read_text())
        exports = set()
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "__all__"
                and set(ast.literal_eval(node.value)) == expected
            ):
                continue
            if (
                isinstance(node, ast.ImportFrom)
                and not node.level
                and node.module == public_module
                and all(item.asname is None for item in node.names)
            ):
                exports.update(item.name for item in node.names)
                continue
            yield f"{file}:{node.lineno} bridge may only re-export its public API"
        if exports != expected:
            yield f"{file}: unexpected bridge exports"
        return

    for module, level, line in imports(file):
        root = module.partition(".")[0]
        if file.is_relative_to(ENGINE_SOURCE):
            allowed = level == 1 if level else root in sys.stdlib_module_names | {
                "fastapi", "sqlalchemy", "httpx", "pydantic", "cairocffi", "imagesize", "openpyxl"
            }
        elif file.is_relative_to("shared"):
            package = Path("shared/backend/src/ithute_shared")
            if level:
                allowed = file.is_relative_to(package) and level <= len(
                    file.relative_to(package).parts
                )
            else:
                allowed = root in sys.stdlib_module_names | {
                    "ithute_shared",
                    "fastapi",
                    "sqlalchemy",
                } or (file == package / "security/__init__.py" and root == "pyotp") or (file == package / "login/oidc.py" and root in {"jwt","httpx"})
        elif own:
            package = Path("products", own, "backend", "src", "ithute_" + own)
            if level:
                allowed = file.is_relative_to(package) and level <= len(
                    file.relative_to(package).parts
                )
            else:
                allowed = (
                    (
                        own == "imail"
                        and file
                        == Path(
                            "products/imail/backend/src/ithute_imail/notifications/push.py"
                        )
                        and root in {"httpx", "jwt", "cryptography"}
                    )
                    or (own == "imail" and file.is_relative_to(package / "identity")
                        and root in {"sqlalchemy", "cryptography", "httpx", "jwt", "dns"})
                    or (file == Path("products/imail/backend/tests/test_identity.py")
                        and root in {"sqlalchemy", "cryptography", "jwt"})
                    or (own == "imail" and root == "cryptography" and file == Path("products/imail/backend/src/ithute_imail/standalone/runtime.py"))
                    or (
                        own == "imail"
                        and root == "sqlalchemy"
                        and file.is_relative_to(package)
                        and file.relative_to(package).parts[0] in {
                            "accounts", "hosted", "external", "migration", "productivity", "persistence", "workers"
                        }
                    )
                    or (
                        own == "imail" and root == "alembic"
                        and file.is_relative_to(package / "persistence/migrations")
                    )
                    or (
                        file == Path("products/imail/backend/tests/test_persistence.py")
                        and root in {"sqlalchemy", "alembic"}
                    )
                    or (own == "imail" and root == "httpx" and file == package / "hosted/messages.py")
                    # These synthetic fixture tests alone exercise the shared
                    # database internals and local workload helper. Runtime
                    # packages still require the supported public composition API.
                    or (uses_shared and file == Path("products/identity/backend/tests/test_independent_lifecycle.py")
                        and module in {
                            "sqlalchemy", "sqlalchemy.create_engine", "sqlalchemy.select",
                            "sqlalchemy.pool", "sqlalchemy.pool.StaticPool",
                            "ithute_shared.login", "ithute_shared.login.ProductLogin",
                            "ithute_shared.login.lifecycle", "ithute_shared.login.lifecycle.Lifecycle",
                            "ithute_shared.login.lifecycle.initialize", "ithute_shared.login.lifecycle.tickets",
                            "ithute_shared.login.storage", "ithute_shared.login.storage.accounts",
                            "ithute_shared.login.storage.deployment", "ithute_shared.login.storage.metadata",
                            "ithute_shared.login.storage.sessions", "ithute_shared.security",
                            "ithute_shared.security.ProductSecurity", "ithute_shared.security.storage",
                            "ithute_shared.security.storage.metadata", "pyotp",
                        })
                    or (file == Path("products/accounting/backend/tests/test_restored_statement_workload.py")
                        and module in {
                            "measure_restored_statements",
                            "measure_restored_statements.LANES",
                            "measure_restored_statements.MAX_BATCHES",
                            "measure_restored_statements.MIN_BATCHES",
                            "measure_restored_statements.compare_under_load",
                            "measure_restored_statements.latency",
                            "measure_restored_statements.workload_order",
                        })
                    or (own == "accounting" and root == "pydantic")
                    or (own == "accounting" and root == "psycopg" and (
                        file.is_relative_to(package / "persistence")
                        or file == Path("products/accounting/backend/tests/test_postgres.py")
                    ))
                    or (own == "imail" and root in {"redis", "pydantic"})
                    or (own == "imail" and root == "nh3" and file == package / "sanitizer.py")
                    or (
                        own == "imail"
                        and file.is_relative_to(
                            "products/imail/backend/src/ithute_imail/business"
                        )
                        and root
                        in {"httpx", "cairocffi", "sqlalchemy", "imagesize", "openpyxl"}
                    )
                    or (
                        file == Path("products/imail/backend/tests/test_business.py")
                        and module in {"sqlalchemy", "sqlalchemy.MetaData"}
                    )
                    or (
                        own == "office"
                        and root in {"sqlalchemy", "pydantic"}
                        and (
                            file.is_relative_to(
                                "products/office/backend/src/ithute_office/cloud"
                            )
                            or file.is_relative_to("products/office/backend/tests")
                        )
                    )
                    or (own == "business_documents" and root in {
                        "ithute_document_engine", "sqlalchemy", "httpx", "pydantic"
                    })
                    or (own == "hardware" and (
                        root in {"sqlalchemy", "pydantic"}
                        or (root == "httpx" and file.is_relative_to("products/hardware/backend/tests"))
                    ))
                    or (own == "developer" and (
                        root in {"sqlalchemy", "pydantic"}
                        or (root == "httpx" and file.is_relative_to("products/developer/backend/tests"))
                    ))
                    or (own == "customer_operations" and (
                        root in {"sqlalchemy", "pydantic"}
                        or (root == "httpx" and file.is_relative_to("products/customer_operations/backend/tests"))
                    ))
                    or (own == "operations" and (
                        root in {"sqlalchemy", "pydantic"}
                        or (root == "httpx" and file.is_relative_to("products/operations/backend/tests"))
                    ))
                    or (own == "mail_operations" and (
                        root in {"sqlalchemy", "pydantic"}
                        or (root == "httpx" and file.is_relative_to("products/mail_operations/backend/tests"))
                    ))
                    or (own == "domains" and (
                        root in {"sqlalchemy", "pydantic"}
                        or (root == "httpx" and file.is_relative_to("products/domains/backend/tests"))
                    ))
                    or (own == "hosting" and (
                        root in {"sqlalchemy", "pydantic"}
                        or (root == "httpx" and file.is_relative_to("products/hosting/backend/tests"))
                    ))
                    or (own == "billing" and root == "sqlalchemy" and (
                        file.name in {"models.py", "service.py", "database.py"} or file.is_relative_to("products/billing/backend/tests")
                    ))
                    # Explicit native migration capabilities are only available
                    # to the opt-in versioned schema module, never API/startup.
                    or (uses_shared and own in {"developer", "customer_operations", "hardware", "operations",
                                              "hosting", "domains", "mail_operations", "billing", "business_documents"}
                        and file == package / "migrations.py"
                        and module in {
                            "ithute_shared.schema_migrations",
                            "ithute_shared.schema_migrations.IndexSpec",
                            "ithute_shared.schema_migrations.MigrationConflict",
                            "ithute_shared.schema_migrations.MigrationPlan",
                        })
                    # The measured PostgreSQL spelling equivalence is a
                    # Billing-only explicit migration contract, not a new
                    # generally available shared/runtime capability.
                    or (uses_shared and own == "billing"
                        and file == package / "migrations.py"
                        and module == "ithute_shared.schema_migrations.VarcharAnyCheck")
                    or (uses_shared and module in SHARED_API)
                    or root
                    in sys.stdlib_module_names
                    | {
                        "fastapi",
                        "uvicorn",
                        "ithute_" + own,
                    }
                )
        else:
            allowed = root not in names and root not in {"products", "ithute_document_engine"}
            if file == Path("apps/imail_backend/main.py") and root in names:
                allowed = module in {
                    "ithute_imail.identity", "ithute_imail.identity.create_app",
                    "ithute_office.cloud.database", "ithute_office.cloud.database.OfficeDatabase",
                }
            if file == Path("apps/backend/app/main.py") and root in names:
                allowed = module in {root, root + ".create_app"}
        if not allowed:
            yield f"{file}:{line} forbidden import {'.' * level}{module}"


def check_package(folder):
    name = "ithute_" + folder.name
    backend, frontend = folder / "backend", folder / "frontend"
    for file in (
        backend / "src" / name / "__init__.py",
        backend / "src" / name / "main.py",
        backend / "tests" / f"test_{folder.name}.py",
        frontend / "lib/main.dart",
        frontend / "lib" / f"{name}.dart",
        frontend / "test/app_test.dart",
        frontend / "web/index.html",
        folder / "README.md",
    ):
        if not file.is_file():
            yield f"missing {file}"

    data = tomllib.loads((backend / "pyproject.toml").read_text())
    project = data["project"]
    if project["name"] != name.replace("_", "-"):
        yield f"{backend}: unexpected distribution name"
    deps = [Requirement(dep) for dep in project["dependencies"]]
    extra = (
        {
            "pydantic[email]>=2.10,<3",
            "redis>=6,<9",
            "nh3==0.3.8",
            "sqlalchemy==2.1.1",
            "httpx==0.28.1",
            "cairocffi==1.7.1",
            "imagesize==2.0.1",
            "openpyxl==3.1.5",
            "PyJWT==2.15.1",
            "cryptography==50.0.2",
        }
        if folder.name == "imail"
        else set()
    )
    if folder.name in {"imail", "business_documents"}:
        extra.add("ithute-document-engine==0.1.0")
    if folder.name == "business_documents":
        engine = tomllib.loads((ENGINE / "pyproject.toml").read_text())
        if (engine["project"]["name"] != "ithute-document-engine"
                or engine["project"]["version"] != "0.1.0"
                or set(engine["project"]["dependencies"]) != ENGINE_DEPS
                or engine["build-system"] != data["build-system"]
                or set(engine["project"]) != {"name", "version", "dependencies", "requires-python"}):
            yield f"{ENGINE}: unapproved document engine manifest"
    if folder.name == "hardware":
        extra = {"sqlalchemy>=2,<3","psycopg[binary]==3.3.6","pydantic>=2.10,<3","httpx==0.28.1"}
    if folder.name == "developer":
        extra = {"sqlalchemy>=2,<3","psycopg[binary]==3.3.6","pydantic>=2.10,<3","httpx==0.28.1"}
    if folder.name == "customer_operations":
        extra = {"sqlalchemy>=2,<3","psycopg[binary]==3.3.6","pydantic>=2.10,<3","httpx==0.28.1","email-validator==2.3.0"}
    if folder.name == "operations":
        extra = {"sqlalchemy>=2,<3","psycopg[binary]==3.3.6","pydantic>=2.10,<3","httpx==0.28.1"}
    if folder.name == "mail_operations":
        extra = {"sqlalchemy>=2,<3","psycopg[binary]==3.3.6","pydantic>=2.10,<3","httpx==0.28.1"}
    if folder.name == "domains":
        extra = {"sqlalchemy>=2,<3","psycopg[binary]==3.3.6","pydantic>=2.10,<3","httpx==0.28.1"}
    if folder.name == "hosting":
        extra = {"sqlalchemy>=2,<3","psycopg[binary]==3.3.6","pydantic>=2.10,<3","httpx==0.28.1"}
    if folder.name == "billing":
        extra = {"sqlalchemy>=2,<3", "psycopg[binary]==3.3.6"}
    if folder.name == "office":
        extra = {"sqlalchemy==2.1.1", "pydantic>=2.10,<3"}
    if folder.name == "accounting":
        extra = {"pydantic>=2.10,<3", "psycopg[binary]==3.3.6"}
    base = [
        d
        for d in deps
        if str(d) != "ithute-shared==0.1.0" and d.name in {"fastapi", "uvicorn"}
    ]
    if (
        sorted(d.name for d in base) != ["fastapi", "uvicorn"]
        or any(d.url or d.extras for d in base)
        or sorted(
            d
            for d in project["dependencies"]
            if Requirement(d).name not in {"fastapi", "uvicorn"}
            and d != "ithute-shared==0.1.0"
        )
        != sorted(extra)
        or project.get("optional-dependencies", {}) != (
            {"postgres": ["psycopg[binary]==3.3.6", "alembic==1.20.0", "dnspython==2.9.2", "websockets==17.4"]}
            if folder.name == "imail" else {}
        )
        or project.get("dynamic")
        or data.get("dependency-groups")
        or data.get("build-system")
        != {"requires": ["setuptools>=68"], "build-backend": "setuptools.build_meta"}
    ):
        yield f"{backend}: unapproved dependencies or build system"

    pub = yaml.safe_load((frontend / "pubspec.yaml").read_text())
    flutter_deps = {"flutter": {"sdk": "flutter"}}
    if folder.name == "accounting":
        flutter_deps["http"] = "^1.3.0"
    if folder.name == "office":
        flutter_deps.update({"web": "^1.1.1", "file_picker": "^10.1.9"})
    if folder.name == "imail":
        flutter_deps.update(
            {
                "http": "^1.3.0",
                "html": "^0.15.6",
                "url_launcher": "^6.3.1",
                "flutter_widget_from_html_core": "0.16.0",
                "pdfrx": "^1.1.24",
            }
        )
        flutter_deps["web"] = "^1.1.1"
        flutter_deps["file_picker"] = "^10.1.9"
        flutter_deps["flutter_bloc"] = "^9.1.1"
    if (
        pub["name"] != name
        or pub["publish_to"] != "none"
        or pub["dependencies"]
        not in (
            flutter_deps,
            {**flutter_deps, "ithute_shared": {"path": "../../../shared/frontend"}},
        )
        or pub["dev_dependencies"] != {"flutter_test": {"sdk": "flutter"}}
        or {"dependency_overrides", "resolution", "workspace"} & pub.keys()
        or (frontend / "pubspec_overrides.yaml").exists()
    ):
        yield f"{frontend}: unexpected package identity, dependencies or overrides"


def catalog():
    entries = tomllib.loads(Path("products/catalog.toml").read_text())["products"]
    if not entries or any(not re.fullmatch("[a-z][a-z0-9_]*", key) for key in entries):
        raise ValueError("invalid product catalog")
    return sorted(entries)


def sources(root):
    for directory, dirs, files in os.walk(root):
        for name in dirs + files:
            path = Path(directory, name)
            if path.is_symlink() or name in files:
                yield path
        dirs[:] = [
            d
            for d in dirs
            if d not in {".dart_tool", ".venv", "__pycache__"}
            and Path(directory, d)
            not in {root / "frontend/build", root / "backend/build"}
        ]


def shared_errors():
    backend = tomllib.loads(Path("shared/backend/pyproject.toml").read_text())
    project = backend["project"]
    if (
        project["name"] != "ithute-shared"
        or project["version"] != "0.1.0"
        or project["dependencies"] != ["fastapi>=0.115,<1", "sqlalchemy>=2,<3"]
        or project["optional-dependencies"] != {"test": ["httpx>=0.27,<0.29"], "security": ["pyotp==2.9.0"], "sso": ["PyJWT[crypto]>=2.10,<3", "httpx>=0.27,<0.29"]}
        or project.get("dynamic")
        or backend.get("dependency-groups")
        or backend["build-system"]
        != {"requires": ["setuptools>=68"], "build-backend": "setuptools.build_meta"}
    ):
        yield "unapproved shared backend manifest"
    pub = yaml.safe_load(Path("shared/frontend/pubspec.yaml").read_text())
    if (
        pub["name"] != "ithute_shared"
        or pub["publish_to"] != "none"
        or pub["dependencies"] != {"flutter": {"sdk": "flutter"}, "http": "^1.3.0"}
        or pub["dev_dependencies"] != {"flutter_test": {"sdk": "flutter"}}
        or {"dependency_overrides", "resolution", "workspace"} & pub.keys()
    ):
        yield "unapproved shared frontend manifest"
    for path in sources(Path("shared")):
        if path.is_symlink():
            yield f"{path}: symlink in shared infrastructure"
        elif path.name in {
            "pyproject.toml",
            "pubspec.yaml",
            "pubspec_overrides.yaml",
        } and str(path) not in (
            "shared/backend/pyproject.toml",
            "shared/frontend/pubspec.yaml",
        ):
            yield f"{path}: nested or overridden shared package"
        elif path.suffix == ".py":
            yield from python_errors(path, None, set())


def check():
    keys = catalog()
    names = {"ithute_" + key for key in keys}
    if {d.name for d in Path("products").iterdir() if d.is_dir()} != set(keys):
        yield "product directories must match products/catalog.toml"
    flutter_shared = []
    for key in keys:
        folder = Path("products", key)
        if folder.is_symlink():
            yield f"{folder}: symlinked package"
            continue
        backend = tomllib.loads((folder / "backend/pyproject.toml").read_text())
        uses_shared = "ithute-shared==0.1.0" in backend["project"]["dependencies"]
        frontend = yaml.safe_load((folder / "frontend/pubspec.yaml").read_text())
        if "ithute_shared" in frontend["dependencies"]:
            flutter_shared.append("--shared=" + key)
        for path in sources(folder):
            if path.is_symlink():
                yield f"{path}: symlinks are forbidden"
                continue
            if path.suffix == ".py":
                yield from python_errors(path, key, names, uses_shared=uses_shared)
            if path.name in {
                "pyproject.toml",
                "pubspec.yaml",
                "pubspec_overrides.yaml",
            } and path not in (
                ENGINE / "pyproject.toml",
                folder / "backend/pyproject.toml",
                folder / "frontend/pubspec.yaml",
            ):
                yield f"{path}: nested package"
        yield from check_package(folder)
    for bridge in BRIDGES:
        if not bridge.is_file():
            yield f"missing compatibility bridge {bridge}"
    mobile = yaml.safe_load(Path("apps/imail_mobile/pubspec.yaml").read_text())
    if mobile["dependencies"].get("ithute_imail") != {
        "path": "../../products/imail/frontend"
    }:
        yield "mobile must use the local iMail package"
    if mobile["dependencies"].get("ithute_office") != {
        "path": "../../products/office/frontend"
    }:
        yield "mobile must use the local Office package"
    for scope, assets in {
        "": ("appearance.js", "flutter_bootstrap.js"),
        "alerts": ("index.html", "settings.js", "settings.css", "sw.js"),
        "offline": ("index.html", "library.js", "style.css", "sw.js"),
    }.items():
        for asset in assets:
            host = Path("apps/imail_mobile/web", scope, asset)
            owner = Path("products/imail/frontend/web", scope, asset)
            if (
                not owner.is_file()
                or owner.is_symlink()
                or not host.is_symlink()
                or host.resolve() != owner.resolve()
            ):
                yield f"{host} must link to {owner}"
    desktop = Path("products/imail/desktop")
    integrated = Path("products/imail/frontend/integrated")
    links = {
        Path("apps/imail_mobile/web/fast-start.js"): desktop / "fast-start.js",
        Path("apps/imail_mobile/web/index.html"): integrated / "index.html",
        Path("apps/imail_mobile/nginx.conf"): integrated / "nginx.conf",
        Path("apps/imail_mobile/version-assets.sh"): integrated / "version-assets.sh",
    }
    for name in ("fast-start.js", "install-start.cjs", "public/webmail-sw.js"):
        links[Path("apps/frontend", name)] = desktop / name
    for host in Path("apps/frontend/app/webmail").rglob("*"):
        if not host.is_dir():
            links[host] = desktop / host.relative_to("apps/frontend")
    for host, owner in links.items():
        if (not owner.is_file() or owner.is_symlink() or not host.is_symlink()
                or host.resolve() != owner.resolve()):
            yield f"{host} must link to {owner}"
    yield from shared_errors()
    for file in Path("apps/imail_backend").rglob("*.py"):
        yield from python_errors(file, None, names | {"app", "apps"})
    for file in Path("apps/backend/app").rglob("*.py"):
        yield from python_errors(file, None, names)
    result = subprocess.run(
        ["dart", "scripts/architecture/bin/check.dart", *keys, *flutter_shared],
        check=False,
    )
    if result.returncode:
        yield "Flutter boundary check failed"


if __name__ == "__main__":
    errors = list(check())
    if errors:
        sys.exit("\n".join(errors))
    print(f"Validated {len(catalog())} product pairs")
    if len(sys.argv) == 2:
        with open(sys.argv[1], "a") as output:
            print("products=" + json.dumps(catalog()), file=output)
