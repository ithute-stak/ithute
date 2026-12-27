from functools import lru_cache
from ipaddress import ip_address

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Mailbox DNS"
    environment: str = "development"
    platform_mode: str = "bootstrap"
    platform_bootstrap_signup_enabled: bool = False
    platform_domain_signup_enabled: bool = True
    legacy_local_auth_production_enabled: bool = False
    local_auth_enabled: bool = True
    bootstrap_public_ip: str | None = None
    caddy_admin_url: str = "http://caddy:2019"
    caddy_runtime_file: str = "/platform-runtime/Caddyfile"

    secret_key: str
    dkim_encryption_key: str | None = None
    dkim_encryption_key_id: str = "v1"
    billing_webhook_secret: str | None = None
    billing_grace_days: int = 7
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    invitation_expire_hours: int = 72
    email_verification_expire_hours: int = 24

    database_url: str
    redis_url: str = "redis://redis:6379/0"
    rspamd_redis_url: str = "redis://rspamd-redis:6379/0"
    backup_status_dir: str = "/backup-status/status"
    backup_max_age_seconds: int = 93600
    backup_require_offsite: bool = False
    backup_offsite_max_age_seconds: int = 10800
    security_dual_control_enabled: bool = False
    security_approval_ttl_minutes: int = 30
    prometheus_url: str = "http://prometheus:9090"
    prometheus_timeout_seconds: float = 5.0
    operations_slo_target: float = 0.999
    frontend_url: str = "http://localhost:3006"

    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: str = "ChangeMe123!"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    access_cookie_name: str = "mdns_access"
    refresh_cookie_name: str = "mdns_refresh"

    signup_rate_window_seconds: int = 3600
    signup_rate_max_attempts: int = 20

    system_email_from: str | None = None
    system_smtp_host: str | None = None
    system_smtp_port: int = 587
    system_smtp_username: str | None = None
    system_smtp_password: str | None = None
    system_smtp_ssl: bool = False
    system_smtp_starttls: bool = True

    nameserver_1: str = "ns1.mailbox-dns.example"
    nameserver_2: str = "ns2.mailbox-dns.example"

    mail_hostname: str = "mail.phase8.test"
    mail_public_ip: str | None = None
    postmaster_client_id: str = ""
    postmaster_client_secret: str = ""
    postmaster_refresh_token: str = ""
    mail_tls_mode: str = "selfsigned"
    mail_data_path: str = "/srv/vmail"
    mail_ops_url: str = "http://postfix:9080"
    mail_ops_token: str = "development-mail-ops-token-change-me"
    mail_ops_timeout_seconds: float = 5.0

    recovery_ops_url: str = "http://backup-recovery:9081"
    recovery_ops_token: str = "development-recovery-ops-token-change-me"
    recovery_ops_timeout_seconds: float = 120.0

    webmail_session_cookie_name: str = "mdns_webmail"
    webmail_session_ttl_seconds: int = 28800
    webmail_imap_host: str = "dovecot"
    webmail_imap_port: int = 143
    webmail_smtp_host: str = "postfix"
    webmail_smtp_port: int = 587
    webmail_transport_timeout_seconds: int = 15
    webmail_login_max_attempts: int = 8
    webmail_login_window_seconds: int = 900
    webmail_login_lock_seconds: int = 900

    transactional_smtp_host: str = "postfix"
    transactional_smtp_port: int = 587
    transactional_smtp_verify_tls: bool = True
    transactional_default_daily_limit: int = 1000
    transactional_tenant_per_minute_limit: int = 120
    transactional_api_key_per_minute_limit: int = 60
    transactional_tenant_daily_limit: int = 10000
    transactional_max_recipients: int = 100

    groupware_public_url: str = "http://localhost:5232"
    groupware_auth_file: str = "/groupware-auth/users"

    mail_node_token: str | None = None
    mail_node_stale_seconds: int = 180
    mail_routing_dir: str | None = None
    mail_gateway_internal_host: str = "mail.ithute.co.ls"
    mail_node_provisioner_url: str | None = None
    mail_node_provisioner_token: str | None = None
    mail_node_provisioner_timeout_seconds: float = 60.0
    mail_node_control_plane_url: str = "https://ithute.co.ls"
    mail_mta_sts_enabled: bool = True
    mail_mta_sts_mode: str = "enforce"
    mail_mta_sts_max_age_seconds: int = 604800
    mail_mta_sts_policy_id: str = "20261003"
    mail_tls_reporting_address: str = "tls-reports@ithute.co.ls"
    dkim_rotation_days: int = 90

    domain_verification_min_interval_seconds: int = 10
    domain_verification_max_attempts_per_hour: int = 20

    powerdns_api_url: str = "http://powerdns:8081/api/v1"
    powerdns_api_key: str = "development-powerdns-api-key-change-me"
    powerdns_server_id: str = "localhost"
    powerdns_api_timeout_seconds: float = 5.0
    powerdns_default_ttl: int = 3600

    external_provider_timeout_seconds: float = 20.0
    domain_intelligence_enrichment_enabled: bool = True
    domain_intelligence_enrichment_poll_seconds: int = 60
    domain_intelligence_enrichment_stale_seconds: int = 86400
    domain_intelligence_enrichment_timeout_seconds: float = 5.0
    domain_intelligence_enrichment_batch_size: int = 20

    hardware_notification_email_enabled: bool = True
    hardware_notification_push_enabled: bool = False
    hardware_notification_auth_token_url: str = "http://ithute-auth:8080/v1/auth/service-token"
    hardware_notification_push_url: str = "http://ithute-push:8080"
    hardware_notification_client_id: str = "ithute-notification"
    hardware_notification_client_secret: str | None = None
    hardware_notification_retry_seconds: int = 60
    hardware_notification_max_attempts: int = 5

    dpo_api_url: str = "https://secure.3gdirectpay.com/API/v6/"
    dpo_checkout_url: str = "https://secure.3gdirectpay.com/payv2.php?ID={token}"
    dpo_company_token: str | None = None
    dpo_service_type: str | None = None
    dpo_redirect_url: str = "http://localhost:3006/billing"
    dpo_back_url: str = "http://localhost:8006/api/v1/payments/dpo/callback"
    dpo_payment_time_limit_hours: int = 48

    opensrs_api_url: str = "https://rr-n1-tor.opensrs.net:55443/"
    opensrs_username: str | None = None
    opensrs_api_key: str | None = None

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    @model_validator(mode="after")
    def validate_security(self):
        if len(self.secret_key) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        if self.platform_mode not in {"bootstrap", "domain"}:
            raise ValueError("PLATFORM_MODE must be bootstrap or domain")
        if not self.caddy_admin_url.startswith(("http://", "https://")):
            raise ValueError("CADDY_ADMIN_URL must be an HTTP(S) URL")
        if not self.caddy_runtime_file.startswith("/"):
            raise ValueError("CADDY_RUNTIME_FILE must be an absolute path")
        if self.dkim_encryption_key:
            self.dkim_encryption_key = self.dkim_encryption_key.strip()
            if len(self.dkim_encryption_key) < 32:
                raise ValueError("DKIM_ENCRYPTION_KEY must be at least 32 characters")
        else:
            self.dkim_encryption_key = None
        if self.billing_webhook_secret:
            self.billing_webhook_secret = self.billing_webhook_secret.strip()
            if len(self.billing_webhook_secret) < 32:
                raise ValueError("BILLING_WEBHOOK_SECRET must be at least 32 characters when configured")
        else:
            self.billing_webhook_secret = None
        if not 1 <= self.billing_grace_days <= 90:
            raise ValueError("BILLING_GRACE_DAYS must be between 1 and 90")
        if not 1 <= self.email_verification_expire_hours <= 168:
            raise ValueError("EMAIL_VERIFICATION_EXPIRE_HOURS must be between 1 and 168")
        if not 60 <= self.signup_rate_window_seconds <= 86400 or not 1 <= self.signup_rate_max_attempts <= 1000:
            raise ValueError("Signup rate limit configuration is invalid")
        if not self.dkim_encryption_key_id.strip() or len(self.dkim_encryption_key_id) > 32:
            raise ValueError("DKIM_ENCRYPTION_KEY_ID must be a non-empty value up to 32 characters")
        if not self.rspamd_redis_url.startswith(("redis://", "rediss://")):
            raise ValueError("RSPAMD_REDIS_URL must be a Redis URL")
        if not self.backup_status_dir.startswith("/"):
            raise ValueError("BACKUP_STATUS_DIR must be an absolute path")
        if not 3600 <= self.backup_max_age_seconds <= 604800:
            raise ValueError("BACKUP_MAX_AGE_SECONDS must be between 3600 and 604800")
        if not 900 <= self.backup_offsite_max_age_seconds <= 86400:
            raise ValueError("BACKUP_OFFSITE_MAX_AGE_SECONDS must be between 900 and 86400")
        if not 5 <= self.security_approval_ttl_minutes <= 240:
            raise ValueError("SECURITY_APPROVAL_TTL_MINUTES must be between 5 and 240")
        if not self.prometheus_url.startswith(("http://", "https://")):
            raise ValueError("PROMETHEUS_URL must be an HTTP(S) URL")
        if not 0.5 <= self.prometheus_timeout_seconds <= 30:
            raise ValueError("PROMETHEUS_TIMEOUT_SECONDS must be between 0.5 and 30")
        if not 0.9 <= self.operations_slo_target < 1.0:
            raise ValueError("OPERATIONS_SLO_TARGET must be between 0.9 and 1.0")
        if len(self.bootstrap_admin_password) < 12:
            raise ValueError("BOOTSTRAP_ADMIN_PASSWORD must be at least 12 characters")
        if self.cookie_samesite not in {"lax", "strict", "none"}:
            raise ValueError("COOKIE_SAMESITE must be lax, strict, or none")
        if self.mail_tls_mode not in {"selfsigned", "acme", "external"}:
            raise ValueError("MAIL_TLS_MODE must be selfsigned, acme, or external")
        if self.mail_mta_sts_mode not in {"testing", "enforce"}:
            raise ValueError("MAIL_MTA_STS_MODE must be testing or enforce")
        if not 86400 <= self.mail_mta_sts_max_age_seconds <= 31557600:
            raise ValueError("MAIL_MTA_STS_MAX_AGE_SECONDS must be between 1 day and 1 year")
        if not 7 <= self.dkim_rotation_days <= 365:
            raise ValueError("DKIM_ROTATION_DAYS must be between 7 and 365")
        if not 1 <= self.transactional_tenant_per_minute_limit <= 100000:
            raise ValueError("TRANSACTIONAL_TENANT_PER_MINUTE_LIMIT is invalid")
        if not 1 <= self.transactional_api_key_per_minute_limit <= self.transactional_tenant_per_minute_limit:
            raise ValueError("TRANSACTIONAL_API_KEY_PER_MINUTE_LIMIT is invalid")
        if self.environment.lower() == "production" and not self.transactional_smtp_verify_tls:
            raise ValueError("TRANSACTIONAL_SMTP_VERIFY_TLS must be enabled in production")
        if not self.mail_data_path.startswith("/"):
            raise ValueError("MAIL_DATA_PATH must be absolute")
        if not self.recovery_ops_url.startswith(("http://", "https://")) or len(self.recovery_ops_token) < 24:
            raise ValueError("Recovery service configuration is invalid")
        if not 2 <= self.recovery_ops_timeout_seconds <= 600:
            raise ValueError("RECOVERY_OPS_TIMEOUT_SECONDS must be between 2 and 600")
        if not 900 <= self.webmail_session_ttl_seconds <= 86400:
            raise ValueError("WEBMAIL_SESSION_TTL_SECONDS must be between 900 and 86400")
        if not 3 <= self.webmail_login_max_attempts <= 100:
            raise ValueError("WEBMAIL_LOGIN_MAX_ATTEMPTS must be between 3 and 100")
        if not 60 <= self.webmail_login_window_seconds <= 86400:
            raise ValueError("WEBMAIL_LOGIN_WINDOW_SECONDS must be between 60 and 86400")
        if not 60 <= self.webmail_login_lock_seconds <= 86400:
            raise ValueError("WEBMAIL_LOGIN_LOCK_SECONDS must be between 60 and 86400")
        if not 1 <= self.webmail_imap_port <= 65535 or not 1 <= self.webmail_smtp_port <= 65535:
            raise ValueError("Webmail IMAP/SMTP ports must be valid TCP ports")
        if not self.webmail_imap_host.strip() or not self.webmail_smtp_host.strip():
            raise ValueError("Webmail IMAP/SMTP hosts must be non-empty")
        if not 2 <= self.webmail_transport_timeout_seconds <= 60:
            raise ValueError("WEBMAIL_TRANSPORT_TIMEOUT_SECONDS must be between 2 and 60")
        if not 1 <= self.transactional_smtp_port <= 65535:
            raise ValueError("TRANSACTIONAL_SMTP_PORT must be a valid TCP port")
        if not 1 <= self.transactional_default_daily_limit <= 1_000_000 or not 1 <= self.transactional_tenant_daily_limit <= 10_000_000:
            raise ValueError("Transactional mail limits are invalid")
        if not 1 <= self.transactional_max_recipients <= 1000:
            raise ValueError("TRANSACTIONAL_MAX_RECIPIENTS must be between 1 and 1000")
        if not self.groupware_auth_file.startswith("/"):
            raise ValueError("GROUPWARE_AUTH_FILE must be absolute")
        if not 30 <= self.mail_node_stale_seconds <= 3600:
            raise ValueError("MAIL_NODE_STALE_SECONDS must be between 30 and 3600")
        if self.mail_routing_dir is not None:
            self.mail_routing_dir = self.mail_routing_dir.strip() or None
            if self.mail_routing_dir and not self.mail_routing_dir.startswith("/"):
                raise ValueError("MAIL_ROUTING_DIR must be absolute when configured")
        if not self.mail_gateway_internal_host.strip():
            raise ValueError("MAIL_GATEWAY_INTERNAL_HOST must be non-empty")
        if self.mail_node_provisioner_url:
            self.mail_node_provisioner_url = self.mail_node_provisioner_url.strip()
            if not self.mail_node_provisioner_url.startswith(("http://", "https://")):
                raise ValueError("MAIL_NODE_PROVISIONER_URL must be an HTTP(S) URL")
            if not self.mail_node_provisioner_token or len(self.mail_node_provisioner_token.strip()) < 24:
                raise ValueError("MAIL_NODE_PROVISIONER_TOKEN must be at least 24 characters when a provisioner URL is configured")
        else:
            self.mail_node_provisioner_url = None
            self.mail_node_provisioner_token = None
        if not 5 <= self.mail_node_provisioner_timeout_seconds <= 300:
            raise ValueError("MAIL_NODE_PROVISIONER_TIMEOUT_SECONDS must be between 5 and 300")
        self.mail_node_control_plane_url = self.mail_node_control_plane_url.strip().rstrip("/")
        if not self.mail_node_control_plane_url.startswith(("http://", "https://")):
            raise ValueError("MAIL_NODE_CONTROL_PLANE_URL must be an HTTP(S) URL")
        if not self.nameserver_1.strip() or not self.nameserver_2.strip() or self.nameserver_1.lower() == self.nameserver_2.lower():
            raise ValueError("NAMESERVER_1 and NAMESERVER_2 must be distinct non-empty hostnames")
        if not self.mail_hostname.strip() or "." not in self.mail_hostname.strip().rstrip("."):
            raise ValueError("MAIL_HOSTNAME must be a fully-qualified hostname")
        if self.bootstrap_public_ip:
            try:
                bootstrap_ip = ip_address(self.bootstrap_public_ip.strip())
            except ValueError as exc:
                raise ValueError("BOOTSTRAP_PUBLIC_IP must be a valid IP address") from exc
            if self.environment.lower() == "production" and not bootstrap_ip.is_global:
                raise ValueError("Production BOOTSTRAP_PUBLIC_IP must be globally routable")
        if self.mail_public_ip:
            try:
                parsed = ip_address(self.mail_public_ip.strip())
            except ValueError as exc:
                raise ValueError("MAIL_PUBLIC_IP must be a valid IP address") from exc
            if parsed.is_loopback or parsed.is_unspecified or parsed.is_multicast:
                raise ValueError("MAIL_PUBLIC_IP must identify a usable mail-server address")
        if not self.mail_ops_url.startswith(("http://", "https://")):
            raise ValueError("MAIL_OPS_URL must be an HTTP(S) URL")
        if len(self.mail_ops_token) < 24:
            raise ValueError("MAIL_OPS_TOKEN must be at least 24 characters")
        if not 0.5 <= self.mail_ops_timeout_seconds <= 30:
            raise ValueError("MAIL_OPS_TIMEOUT_SECONDS must be between 0.5 and 30")
        if not 5 <= self.domain_verification_min_interval_seconds <= 3600:
            raise ValueError("DOMAIN_VERIFICATION_MIN_INTERVAL_SECONDS must be between 5 and 3600")
        if not 1 <= self.domain_verification_max_attempts_per_hour <= 100:
            raise ValueError("DOMAIN_VERIFICATION_MAX_ATTEMPTS_PER_HOUR must be between 1 and 100")
        if not self.powerdns_api_url.startswith(("http://", "https://")):
            raise ValueError("POWERDNS_API_URL must be an HTTP(S) URL")
        if not 0.5 <= self.powerdns_api_timeout_seconds <= 30:
            raise ValueError("POWERDNS_API_TIMEOUT_SECONDS must be between 0.5 and 30")
        if not 60 <= self.powerdns_default_ttl <= 86400:
            raise ValueError("POWERDNS_DEFAULT_TTL must be between 60 and 86400")
        if not 2 <= self.external_provider_timeout_seconds <= 120:
            raise ValueError("EXTERNAL_PROVIDER_TIMEOUT_SECONDS must be between 2 and 120")
        if not 10 <= self.domain_intelligence_enrichment_poll_seconds <= 3600:
            raise ValueError("DOMAIN_INTELLIGENCE_ENRICHMENT_POLL_SECONDS must be between 10 and 3600")
        if not 300 <= self.domain_intelligence_enrichment_stale_seconds <= 2_592_000:
            raise ValueError("DOMAIN_INTELLIGENCE_ENRICHMENT_STALE_SECONDS must be between 300 and 2592000")
        if not 1 <= self.domain_intelligence_enrichment_timeout_seconds <= 15:
            raise ValueError("DOMAIN_INTELLIGENCE_ENRICHMENT_TIMEOUT_SECONDS must be between 1 and 15")
        if not 1 <= self.domain_intelligence_enrichment_batch_size <= 200:
            raise ValueError("DOMAIN_INTELLIGENCE_ENRICHMENT_BATCH_SIZE must be between 1 and 200")
        if not self.hardware_notification_auth_token_url.startswith(("http://", "https://")):
            raise ValueError("HARDWARE_NOTIFICATION_AUTH_TOKEN_URL must be an HTTP(S) URL")
        if not self.hardware_notification_push_url.startswith(("http://", "https://")):
            raise ValueError("HARDWARE_NOTIFICATION_PUSH_URL must be an HTTP(S) URL")
        if not 10 <= self.hardware_notification_retry_seconds <= 3600:
            raise ValueError("HARDWARE_NOTIFICATION_RETRY_SECONDS must be between 10 and 3600")
        if not 1 <= self.hardware_notification_max_attempts <= 20:
            raise ValueError("HARDWARE_NOTIFICATION_MAX_ATTEMPTS must be between 1 and 20")
        if self.hardware_notification_push_enabled:
            if not self.hardware_notification_client_secret or len(self.hardware_notification_client_secret.strip()) < 24:
                raise ValueError("HARDWARE_NOTIFICATION_CLIENT_SECRET must be configured when Push delivery is enabled")
        if self.dpo_company_token and not self.dpo_service_type:
            raise ValueError("DPO_SERVICE_TYPE is required when DPO_COMPANY_TOKEN is configured")
        if self.opensrs_username and not self.opensrs_api_key:
            raise ValueError("OPENSRS_API_KEY is required when OPENSRS_USERNAME is configured")
        if not 1 <= self.dpo_payment_time_limit_hours <= 168:
            raise ValueError("DPO_PAYMENT_TIME_LIMIT_HOURS must be between 1 and 168")

        if self.environment.lower() == "production":
            insecure_markers = ("change-this", "change-me", "changeme", "replace-with", "example-secret", "development-only")
            if not self.dkim_encryption_key:
                raise ValueError("Production requires a dedicated DKIM_ENCRYPTION_KEY")
            if not self.billing_webhook_secret:
                raise ValueError("Production requires BILLING_WEBHOOK_SECRET")
            secret_values = (
                self.secret_key.lower(),
                self.dkim_encryption_key.lower(),
                self.billing_webhook_secret.lower(),
                self.bootstrap_admin_password.lower(),
                self.powerdns_api_key.lower(),
                self.mail_ops_token.lower(),
                self.recovery_ops_token.lower(),
            )
            if any(marker in value for marker in insecure_markers for value in secret_values):
                raise ValueError("Production refuses placeholder application, DKIM, billing, bootstrap, PowerDNS, mail-operations, or recovery secrets")
            if self.dkim_encryption_key == self.secret_key:
                raise ValueError("Production DKIM_ENCRYPTION_KEY must be distinct from SECRET_KEY")
            if self.billing_webhook_secret in {self.secret_key, self.dkim_encryption_key}:
                raise ValueError("Production BILLING_WEBHOOK_SECRET must be distinct from application and DKIM secrets")
            if self.rspamd_redis_url == self.redis_url:
                raise ValueError("Production RSPAMD_REDIS_URL must be isolated from application REDIS_URL")
            if len(self.powerdns_api_key) < 24:
                raise ValueError("Production POWERDNS_API_KEY must be at least 24 characters")
            if not self.bootstrap_public_ip:
                raise ValueError("Production requires BOOTSTRAP_PUBLIC_IP")
            if not self.mail_public_ip:
                raise ValueError("Production requires MAIL_PUBLIC_IP for PTR/HELO deliverability validation")
            parsed = ip_address(self.mail_public_ip.strip())
            if not parsed.is_global:
                raise ValueError("Production MAIL_PUBLIC_IP must be globally routable")
            if self.mail_ops_url.startswith("https://") is False and not any(host in self.mail_ops_url for host in ("postfix", "127.0.0.1", "localhost")):
                raise ValueError("Production MAIL_OPS_URL must use HTTPS unless it targets the private Postfix service")
            if not self.mail_node_token or len(self.mail_node_token) < 24:
                raise ValueError("Production requires a strong MAIL_NODE_TOKEN")

            if self.mail_node_provisioner_url and not self.mail_node_provisioner_url.startswith("https://"):
                raise ValueError("Production MAIL_NODE_PROVISIONER_URL must use HTTPS")
            if not self.mail_node_control_plane_url.startswith("https://"):
                raise ValueError("Production MAIL_NODE_CONTROL_PLANE_URL must use HTTPS")

            if self.platform_mode == "domain":
                if not self.cookie_secure:
                    raise ValueError("Domain production mode requires COOKIE_SECURE=true")
                if self.nameserver_1.endswith(".example") or self.nameserver_2.endswith(".example"):
                    raise ValueError("Domain production mode requires real authoritative nameserver hostnames")
                if self.mail_hostname.endswith((".test", ".example", ".localhost")):
                    raise ValueError("Domain production mode requires a real public MAIL_HOSTNAME")
                if self.mail_tls_mode == "selfsigned":
                    raise ValueError("Domain production mode requires MAIL_TLS_MODE=acme or external")
                if not self.system_email_from or not self.system_smtp_host:
                    raise ValueError("Domain production mode requires SYSTEM_EMAIL_FROM and SYSTEM_SMTP_HOST for customer verification")
                if not self.system_smtp_username or not self.system_smtp_password:
                    raise ValueError("Domain production mode requires authenticated SYSTEM_SMTP credentials for security email")
                if not (self.system_smtp_ssl or self.system_smtp_starttls):
                    raise ValueError("Domain production mode system SMTP must use TLS")
                if not self.groupware_public_url.startswith("https://"):
                    raise ValueError("Domain production mode GROUPWARE_PUBLIC_URL must use HTTPS")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
