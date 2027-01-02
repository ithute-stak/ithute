"""Frozen initial schema. Do not import live models into historical revisions."""

from alembic import op

revision = "imail_0001"
down_revision = None

TABLES = (
    "mailboxes",
    "connected_mail_accounts",
    "imail_accounting",
    "imail_activity",
    "imail_archive",
    "imail_series",
    "mail_migration_jobs",
    "mail_read_receipt_evidence",
    "mail_relationships",
    "imail_receivables",
    "imail_reviews",
    "mail_snoozes",
    "mailbox_rules",
    "scheduled_mail",
    "imail_ipay_jobs",
)


def upgrade():
    op.execute("""CREATE TYPE mailboxstoragetype AS ENUM ('internal', 'external')""")
    op.execute(
        """CREATE TYPE mailboxstatus AS ENUM ('active', 'suspended', 'archived')"""
    )
    op.execute("""CREATE TABLE mailboxes (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    domain_id UUID NOT NULL,
    local_part VARCHAR(64) NOT NULL,
    address VARCHAR(320) NOT NULL,
    display_name VARCHAR(150),
    password_hash VARCHAR(255) NOT NULL,
    quota_bytes BIGINT NOT NULL,
    storage_type mailboxstoragetype NOT NULL,
    mail_node_id UUID,
    storage_path VARCHAR(500),
    status mailboxstatus NOT NULL,
    created_by_user_id UUID NOT NULL,
    password_changed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_mailboxes_address UNIQUE (address),
    CONSTRAINT uq_mailboxes_domain_local_part UNIQUE (domain_id, local_part),
    UNIQUE (id, tenant_id)
)""")
    op.execute("""CREATE INDEX ix_mailboxes_mail_node_id ON mailboxes (mail_node_id)""")
    op.execute("""CREATE INDEX ix_mailboxes_tenant_id ON mailboxes (tenant_id)""")
    op.execute("""CREATE INDEX ix_mailboxes_address ON mailboxes (address)""")
    op.execute("""CREATE INDEX ix_mailboxes_storage_type ON mailboxes (storage_type)""")
    op.execute("""CREATE INDEX ix_mailboxes_status ON mailboxes (status)""")
    op.execute("""CREATE INDEX ix_mailboxes_domain_id ON mailboxes (domain_id)""")
    op.execute("""CREATE TABLE connected_mail_accounts (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    provider VARCHAR(40) NOT NULL,
    address VARCHAR(320) NOT NULL,
    display_name VARCHAR(255) NOT NULL,
    auth_type VARCHAR(32) NOT NULL,
    credential_encrypted TEXT,
    oauth_refresh_token_encrypted TEXT,
    oauth_access_token_encrypted TEXT,
    oauth_access_token_expires_at TIMESTAMP WITH TIME ZONE,
    oauth_scopes_json JSON NOT NULL,
    imap_host VARCHAR(253) NOT NULL,
    imap_port INTEGER NOT NULL,
    imap_security VARCHAR(20) NOT NULL,
    smtp_host VARCHAR(253) NOT NULL,
    smtp_port INTEGER NOT NULL,
    smtp_security VARCHAR(20) NOT NULL,
    status VARCHAR(32) NOT NULL,
    sync_enabled BOOLEAN NOT NULL,
    last_connected_at TIMESTAMP WITH TIME ZONE,
    last_sync_at TIMESTAMP WITH TIME ZONE,
    last_error TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_connected_mail_account_mailbox_address UNIQUE (mailbox_id, address),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    UNIQUE (id, mailbox_id),
    FOREIGN KEY(mailbox_id, tenant_id) REFERENCES mailboxes (id, tenant_id) ON DELETE CASCADE
)""")
    op.execute(
        """CREATE INDEX ix_connected_mail_accounts_mailbox_id ON connected_mail_accounts (mailbox_id)"""
    )
    op.execute(
        """CREATE INDEX ix_connected_mail_accounts_tenant_id ON connected_mail_accounts (tenant_id)"""
    )
    op.execute(
        """CREATE INDEX ix_connected_mail_account_mailbox_status ON connected_mail_accounts (mailbox_id, status)"""
    )
    op.execute("""CREATE TABLE mail_read_receipt_evidence (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    original_message_id VARCHAR(998) NOT NULL,
    recipient VARCHAR(320) NOT NULL,
    disposition VARCHAR(32) NOT NULL,
    evidence_status VARCHAR(48) NOT NULL,
    evidence_key VARCHAR(128) NOT NULL,
    received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_mail_mdn_mailbox_key UNIQUE (mailbox_id, evidence_key),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE
)""")
    op.execute(
        """CREATE INDEX ix_mail_mdn_message ON mail_read_receipt_evidence (mailbox_id, original_message_id)"""
    )
    op.execute(
        """CREATE INDEX ix_mail_read_receipt_evidence_mailbox_id ON mail_read_receipt_evidence (mailbox_id)"""
    )
    op.execute("""CREATE TABLE mail_relationships (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    peer_address VARCHAR(320) NOT NULL,
    state VARCHAR(24) NOT NULL,
    messages_sent BIGINT NOT NULL,
    replies_received BIGINT NOT NULL,
    first_contact_at TIMESTAMP WITH TIME ZONE,
    last_sent_at TIMESTAMP WITH TIME ZONE,
    last_reply_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_mail_relationship_mailbox_peer UNIQUE (mailbox_id, peer_address),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    FOREIGN KEY(mailbox_id, tenant_id) REFERENCES mailboxes (id, tenant_id) ON DELETE CASCADE
)""")
    op.execute(
        """CREATE INDEX ix_mail_relationships_state ON mail_relationships (state)"""
    )
    op.execute(
        """CREATE INDEX ix_mail_relationships_mailbox_id ON mail_relationships (mailbox_id)"""
    )
    op.execute(
        """CREATE INDEX ix_mail_relationships_tenant_id ON mail_relationships (tenant_id)"""
    )
    op.execute(
        """CREATE INDEX ix_mail_relationships_peer_address ON mail_relationships (peer_address)"""
    )
    op.execute("""CREATE TABLE mail_migration_jobs (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    source_provider VARCHAR(40) NOT NULL,
    source_host VARCHAR(253) NOT NULL,
    source_port INTEGER NOT NULL,
    source_username VARCHAR(320) NOT NULL,
    status VARCHAR(32) NOT NULL,
    folders_total INTEGER NOT NULL,
    folders_done INTEGER NOT NULL,
    messages_copied INTEGER NOT NULL,
    bytes_copied BIGINT NOT NULL,
    error TEXT,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_by_user_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    FOREIGN KEY(mailbox_id, tenant_id) REFERENCES mailboxes (id, tenant_id) ON DELETE CASCADE
)""")
    op.execute(
        """CREATE INDEX ix_mail_migration_jobs_status ON mail_migration_jobs (status)"""
    )
    op.execute(
        """CREATE INDEX ix_mail_migration_jobs_tenant_id ON mail_migration_jobs (tenant_id)"""
    )
    op.execute(
        """CREATE INDEX ix_mail_migration_jobs_mailbox_id ON mail_migration_jobs (mailbox_id)"""
    )
    op.execute("""CREATE TABLE imail_archive (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    category VARCHAR(12) NOT NULL,
    revision INTEGER NOT NULL,
    updated TIMESTAMP WITH TIME ZONE NOT NULL,
    caption TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    UNIQUE (id, mailbox_id)
)""")
    op.execute(
        """CREATE INDEX ix_imail_archive_owner ON imail_archive (mailbox_id, category, updated)"""
    )
    op.execute("""CREATE TABLE imail_series (
    mailbox_id UUID NOT NULL,
    series VARCHAR(16) NOT NULL,
    number BIGINT NOT NULL,
    PRIMARY KEY (mailbox_id, series),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE
)""")
    op.execute("""CREATE TABLE imail_activity (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    recorded TIMESTAMP WITH TIME ZONE NOT NULL,
    event TEXT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE
)""")
    op.execute(
        """CREATE INDEX ix_imail_activity_owner ON imail_activity (mailbox_id, recorded)"""
    )
    op.execute("""CREATE TABLE imail_accounting (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    reference_key VARCHAR(64) NOT NULL,
    parent_id UUID,
    payload TEXT NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_imail_accounting_reference UNIQUE (mailbox_id, reference_key),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    FOREIGN KEY(parent_id) REFERENCES imail_accounting (id) DEFERRABLE INITIALLY DEFERRED,
    UNIQUE (id, mailbox_id),
    FOREIGN KEY(parent_id, mailbox_id) REFERENCES imail_accounting (id, mailbox_id) DEFERRABLE INITIALLY DEFERRED
)""")
    op.execute(
        """CREATE INDEX ix_imail_accounting_parent ON imail_accounting (mailbox_id, parent_id)"""
    )
    op.execute("""CREATE TABLE mail_snoozes (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    connected_account_id UUID,
    source_key VARCHAR(80) NOT NULL,
    folder VARCHAR(255) NOT NULL,
    message_uid VARCHAR(128) NOT NULL,
    message_id VARCHAR(998),
    wake_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_mail_snooze_source_message UNIQUE (mailbox_id, source_key, folder, message_uid),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    FOREIGN KEY(connected_account_id, mailbox_id) REFERENCES connected_mail_accounts (id, mailbox_id) ON DELETE CASCADE,
    CHECK ((connected_account_id IS NULL AND (source_key = 'hosted')) OR (connected_account_id IS NOT NULL AND source_key = connected_account_id::text))
)""")
    op.execute(
        """CREATE INDEX ix_mail_snooze_mailbox_wake ON mail_snoozes (mailbox_id, wake_at)"""
    )
    op.execute("""CREATE INDEX ix_mail_snoozes_wake_at ON mail_snoozes (wake_at)""")
    op.execute(
        """CREATE INDEX ix_mail_snoozes_mailbox_id ON mail_snoozes (mailbox_id)"""
    )
    op.execute(
        """CREATE INDEX ix_mail_snoozes_connected_account_id ON mail_snoozes (connected_account_id)"""
    )
    op.execute("""CREATE TABLE scheduled_mail (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    connected_account_id UUID,
    source_key VARCHAR(80) NOT NULL,
    to_json JSON NOT NULL,
    cc_json JSON NOT NULL,
    bcc_json JSON NOT NULL,
    subject VARCHAR(998) NOT NULL,
    body_text TEXT NOT NULL,
    body_html TEXT NOT NULL,
    attachments_json JSON NOT NULL,
    request_read_receipt BOOLEAN DEFAULT 'false' NOT NULL,
    auth_secret_encrypted TEXT,
    scheduled_at TIMESTAMP WITH TIME ZONE NOT NULL,
    status VARCHAR(24) NOT NULL,
    error TEXT,
    sent_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    FOREIGN KEY(connected_account_id, mailbox_id) REFERENCES connected_mail_accounts (id, mailbox_id) ON DELETE NO ACTION,
    CHECK ((connected_account_id IS NULL AND (source_key = 'hosted' OR source_key ~ '^hosted:draft:[0-9]+:[0-9]+$')) OR (connected_account_id IS NOT NULL AND source_key = connected_account_id::text))
)""")
    op.execute(
        """CREATE INDEX ix_scheduled_mail_due ON scheduled_mail (status, scheduled_at)"""
    )
    op.execute(
        """CREATE INDEX ix_scheduled_mail_mailbox_created ON scheduled_mail (mailbox_id, created_at)"""
    )
    op.execute(
        """CREATE INDEX ix_scheduled_mail_scheduled_at ON scheduled_mail (scheduled_at)"""
    )
    op.execute(
        """CREATE INDEX ix_scheduled_mail_mailbox_id ON scheduled_mail (mailbox_id)"""
    )
    op.execute(
        """CREATE INDEX ix_scheduled_mail_connected_account_id ON scheduled_mail (connected_account_id)"""
    )
    op.execute("""CREATE INDEX ix_scheduled_mail_status ON scheduled_mail (status)""")
    op.execute("""CREATE TABLE mailbox_rules (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    connected_account_id UUID,
    name VARCHAR(160) NOT NULL,
    enabled BOOLEAN NOT NULL,
    conditions_json JSON NOT NULL,
    actions_json JSON NOT NULL,
    run_count INTEGER NOT NULL,
    last_run_at TIMESTAMP WITH TIME ZONE,
    last_error TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_mailbox_rule_name UNIQUE (mailbox_id, name),
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    FOREIGN KEY(connected_account_id, mailbox_id) REFERENCES connected_mail_accounts (id, mailbox_id) ON DELETE CASCADE
)""")
    op.execute(
        """CREATE INDEX ix_mailbox_rules_connected_account_id ON mailbox_rules (connected_account_id)"""
    )
    op.execute(
        """CREATE INDEX ix_mailbox_rules_mailbox_id ON mailbox_rules (mailbox_id)"""
    )
    op.execute(
        """CREATE INDEX ix_mailbox_rule_mailbox_enabled ON mailbox_rules (mailbox_id, enabled)"""
    )
    op.execute("""CREATE TABLE imail_receivables (
    id UUID NOT NULL,
    mailbox_id UUID NOT NULL,
    reference_key VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_imail_receivable_reference UNIQUE (mailbox_id, reference_key),
    FOREIGN KEY(id) REFERENCES imail_archive (id) ON DELETE CASCADE,
    FOREIGN KEY(mailbox_id) REFERENCES mailboxes (id) ON DELETE CASCADE,
    FOREIGN KEY(id, mailbox_id) REFERENCES imail_archive (id, mailbox_id) ON DELETE CASCADE
)""")
    op.execute("""CREATE TABLE imail_reviews (
    document UUID NOT NULL,
    revision INTEGER NOT NULL,
    reviewer UUID NOT NULL,
    status VARCHAR(16) NOT NULL,
    PRIMARY KEY (document),
    FOREIGN KEY(document) REFERENCES imail_archive (id) ON DELETE CASCADE,
    FOREIGN KEY(reviewer) REFERENCES mailboxes (id) ON DELETE CASCADE
)""")
    op.execute("""CREATE INDEX ix_imail_reviews_reviewer ON imail_reviews (reviewer)""")
    op.execute("""CREATE TABLE imail_ipay_jobs (
    invoice UUID NOT NULL,
    due TIMESTAMP WITH TIME ZONE,
    settlement VARCHAR(64),
    PRIMARY KEY (invoice),
    FOREIGN KEY(invoice) REFERENCES imail_receivables (id) ON DELETE CASCADE,
    UNIQUE (settlement)
)""")
    op.execute("""CREATE INDEX ix_imail_ipay_jobs_due ON imail_ipay_jobs (due)""")
    # Reviewers can differ from the author, but must belong to the same tenant.
    op.execute("""
        CREATE FUNCTION imail_review_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM imail_archive a
            JOIN mailboxes owner ON owner.id = a.mailbox_id
            JOIN mailboxes reviewer ON reviewer.id = NEW.reviewer
            WHERE a.id = NEW.document AND owner.tenant_id = reviewer.tenant_id
          ) THEN
            RAISE EXCEPTION 'Invalid review ownership' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER imail_review_guard BEFORE INSERT OR UPDATE ON imail_reviews
        FOR EACH ROW EXECUTE FUNCTION imail_review_scope()
    """)
    op.execute("""
        CREATE FUNCTION imail_owner_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'Owner reassignment requires migration' USING ERRCODE = '23514';
        END $$
    """)
    for table in TABLES:
        if table in ("imail_ipay_jobs", "imail_reviews"):
            continue
        key = "tenant_id" if table == "mailboxes" else "mailbox_id"
        op.execute(f"""
            CREATE TRIGGER imail_owner_guard BEFORE UPDATE OF {key} ON {table}
            FOR EACH ROW WHEN (OLD.{key} IS DISTINCT FROM NEW.{key})
            EXECUTE FUNCTION imail_owner_guard()
        """)


def downgrade():
    connection = op.get_bind()
    connection.exec_driver_sql(
        "LOCK TABLE " + ", ".join(TABLES) + " IN ACCESS EXCLUSIVE MODE"
    )
    for table in TABLES:
        if connection.exec_driver_sql(
            f"SELECT EXISTS (SELECT FROM {table})"
        ).scalar_one():
            raise RuntimeError("Refusing rollback of a populated iMail database")
    for table in reversed(TABLES):
        op.drop_table(table)
    op.execute("DROP FUNCTION imail_review_scope()")
    op.execute("DROP FUNCTION imail_owner_guard()")
    op.execute("DROP TYPE mailboxstatus")
    op.execute("DROP TYPE mailboxstoragetype")
