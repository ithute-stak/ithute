"""Corporate chart and append-only double-entry journals."""

from alembic import op

revision = "0107_general_ledger"
down_revision = "0106_imail_accounting"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gl_accounts (
    code VARCHAR(48) NOT NULL,
    name VARCHAR(160) NOT NULL,
    kind VARCHAR(16) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    active BOOLEAN NOT NULL,
    PRIMARY KEY (code),
    CHECK (kind IN ('asset','liability','equity','income','expense'))
)""")
    op.execute("""CREATE TABLE gl_journals (
    id UUID NOT NULL,
    reference VARCHAR(160) NOT NULL,
    posted_on DATE NOT NULL,
    description VARCHAR(500) NOT NULL,
    currency VARCHAR(3) NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL,
    reversal_of UUID,
    line_count INTEGER NOT NULL,
    PRIMARY KEY (id),
    CHECK (line_count >= 2),
    CHECK (reversal_of <> id),
    UNIQUE (reference),
    UNIQUE (reversal_of),
    FOREIGN KEY(reversal_of) REFERENCES gl_journals (id)
)""")
    op.execute("""CREATE INDEX ix_gl_date ON gl_journals (posted_on, id)""")
    op.execute("""CREATE TABLE gl_postings (
    journal_id UUID NOT NULL,
    position INTEGER NOT NULL,
    account VARCHAR(48) NOT NULL,
    debit_minor BIGINT NOT NULL,
    credit_minor BIGINT NOT NULL,
    PRIMARY KEY (journal_id, position),
    CHECK (position > 0),
    CHECK ((debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)),
    FOREIGN KEY(journal_id) REFERENCES gl_journals (id),
    FOREIGN KEY(account) REFERENCES gl_accounts (code)
)""")
    op.execute("""CREATE INDEX ix_gl_account ON gl_postings (account, journal_id)""")
    # The deferred count plus unique bounded positions also prevent later appends.
    op.execute("""
    CREATE FUNCTION gl_validate_entry() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM gl_postings p
            WHERE p.journal_id = NEW.id
            HAVING count(*) = NEW.line_count AND count(DISTINCT p.account) >= 2
                AND sum(p.debit_minor) = sum(p.credit_minor)
        ) THEN
            RAISE EXCEPTION 'Invalid or incomplete journal' USING ERRCODE = '23514';
        END IF;
        IF NEW.reversal_of IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM gl_journals j
            WHERE j.id = NEW.reversal_of AND j.reversal_of IS NULL
                AND j.posted_on <= NEW.posted_on AND j.line_count = NEW.line_count
                AND (SELECT count(*) FROM gl_postings p JOIN gl_postings q
                     ON p.position = q.position AND p.account = q.account
                     AND p.debit_minor = q.credit_minor AND p.credit_minor = q.debit_minor
                     WHERE p.journal_id = j.id AND q.journal_id = NEW.id) = j.line_count
        ) THEN
            RAISE EXCEPTION 'Invalid reversal' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END $$""")
    op.execute("""
    CREATE CONSTRAINT TRIGGER gl_balanced AFTER INSERT ON gl_journals
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION gl_validate_entry()""")
    op.execute("""
    CREATE FUNCTION gl_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP <> 'INSERT' THEN
            RAISE EXCEPTION 'Posted entries are immutable' USING ERRCODE = '23514';
        ELSIF TG_TABLE_NAME = 'gl_postings' THEN
            IF NOT EXISTS (
                SELECT 1 FROM gl_journals j JOIN gl_accounts a ON a.code = NEW.account
                WHERE j.id = NEW.journal_id AND NEW.position <= j.line_count
                AND j.currency = a.currency AND (a.active OR j.reversal_of IS NOT NULL)
                FOR SHARE OF a
            ) THEN
                RAISE EXCEPTION 'Invalid posting' USING ERRCODE = '23514';
            END IF;
        ELSE
            -- Serialize with period close even if no row exists for this month yet.
            LOCK TABLE finance_accounting_periods IN SHARE MODE;
            IF EXISTS (SELECT 1 FROM finance_accounting_periods
                WHERE year = extract(year FROM NEW.posted_on)
                AND month = extract(month FROM NEW.posted_on) AND status = 'locked') THEN
                RAISE EXCEPTION 'Period locked' USING ERRCODE = '23514';
            END IF;
        END IF;
        RETURN NEW;
    END $$""")
    for table in ("gl_journals", "gl_postings"):
        op.execute(f"""CREATE TRIGGER gl_guard_entry BEFORE INSERT OR UPDATE OR DELETE
            ON {table} FOR EACH ROW EXECUTE FUNCTION gl_guard()""")
    op.execute("""
    CREATE FUNCTION gl_account_identity() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'Account identity is immutable' USING ERRCODE = '23514';
    END $$""")
    op.execute("""CREATE TRIGGER gl_account_identity BEFORE UPDATE OF code, currency, kind
        OR DELETE ON gl_accounts FOR EACH ROW EXECUTE FUNCTION gl_account_identity()""")


def downgrade():
    op.drop_table("gl_postings")
    op.drop_table("gl_journals")
    op.drop_table("gl_accounts")
    for name in ("gl_guard", "gl_validate_entry", "gl_account_identity"):
        op.execute(f"DROP FUNCTION {name}()")
