CREATE EXTENSION btree_gist WITH SCHEMA accounting;
SET LOCAL search_path = pg_catalog, accounting;

CREATE TABLE accounting.companies (
    company_id uuid PRIMARY KEY,
    slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name text NOT NULL CHECK (btrim(name) <> ''),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    timezone text NOT NULL CHECK (timezone <> '')
);

CREATE TABLE accounting.memberships (
    company_id uuid REFERENCES accounting.companies,
    subject text CHECK (subject ~ '^[A-Za-z0-9_.@-]{1,128}$'),
    role text NOT NULL CHECK (role IN ('viewer','clerk','approver','admin','owner')),
    active boolean NOT NULL DEFAULT true,
    PRIMARY KEY (company_id, subject)
);

CREATE TABLE accounting.accounts (
    company_id uuid REFERENCES accounting.companies,
    id uuid DEFAULT gen_random_uuid(),
    code text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9.-]{0,31}$'),
    name text NOT NULL CHECK (btrim(name) <> '' AND length(name) <= 160),
    kind text NOT NULL CHECK (kind IN ('asset','liability','equity','income','expense')),
    parent_id uuid,
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, code),
    UNIQUE (company_id, id, kind),
    CHECK (parent_id IS DISTINCT FROM id),
    FOREIGN KEY (company_id, parent_id, kind)
        REFERENCES accounting.accounts (company_id, id, kind)
);

CREATE TABLE accounting.fiscal_years (
    company_id uuid REFERENCES accounting.companies,
    id uuid DEFAULT gen_random_uuid(),
    starts date NOT NULL,
    ends date NOT NULL,
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, id, starts, ends),
    CHECK (isfinite(starts) AND isfinite(ends) AND starts <= ends),
    EXCLUDE USING gist (company_id WITH =, daterange(starts, ends, '[]') WITH &&)
);

CREATE TABLE accounting.periods (
    company_id uuid NOT NULL,
    id uuid DEFAULT gen_random_uuid(),
    year_id uuid NOT NULL,
    year_starts date NOT NULL,
    year_ends date NOT NULL,
    starts date NOT NULL,
    ends date NOT NULL,
    closed boolean NOT NULL DEFAULT false,
    PRIMARY KEY (company_id, id),
    FOREIGN KEY (company_id, year_id, year_starts, year_ends)
        REFERENCES accounting.fiscal_years (company_id, id, starts, ends),
    CHECK (year_starts <= starts AND starts <= ends AND ends <= year_ends),
    EXCLUDE USING gist (company_id WITH =, daterange(starts, ends, '[]') WITH &&)
);

CREATE TABLE accounting.audit (
    company_id uuid NOT NULL REFERENCES accounting.companies,
    seq bigint GENERATED ALWAYS AS IDENTITY,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor text NOT NULL,
    db_actor text NOT NULL DEFAULT session_user,
    entity text NOT NULL,
    operation text NOT NULL,
    previous jsonb,
    state jsonb NOT NULL,
    PRIMARY KEY (company_id, seq)
);

CREATE FUNCTION accounting.record_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    INSERT INTO accounting.audit(company_id, actor, entity, operation, previous, state)
    VALUES (NEW.company_id, coalesce(nullif(current_setting('accounting.subject', true), ''), session_user),
            TG_TABLE_NAME, TG_OP, to_jsonb(OLD), to_jsonb(NEW));
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION accounting.record_change() FROM PUBLIC;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['companies','memberships','accounts','fiscal_years','periods','audit']
    LOOP
        EXECUTE format('ALTER TABLE accounting.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE accounting.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY maintenance ON accounting.%I TO CURRENT_USER USING (true) WITH CHECK (true)', t);
        IF t <> 'audit' THEN
            EXECUTE format('CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON accounting.%I
                            FOR EACH ROW EXECUTE FUNCTION accounting.record_change()', t);
        END IF;
    END LOOP;
END
$$;

CREATE POLICY self_read ON accounting.memberships FOR SELECT USING (
    company_id = nullif(current_setting('accounting.company', true), '')::uuid
    AND subject = current_setting('accounting.subject', true) AND active
);

-- Invoker rights keep the membership query behind self_read.
CREATE FUNCTION accounting.permitted(target uuid, roles text[]) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog AS $$
    SELECT EXISTS (SELECT 1 FROM accounting.memberships
        WHERE company_id = target AND active AND role = ANY(roles)
          AND subject = current_setting('accounting.subject', true)
          AND company_id = nullif(current_setting('accounting.company', true), '')::uuid)
$$;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['companies','accounts','fiscal_years','periods']
    LOOP
        EXECUTE format($policy$CREATE POLICY scoped_read ON accounting.%I FOR SELECT
            USING (accounting.permitted(company_id, ARRAY['owner','admin','approver','clerk','viewer']))$policy$, t);
        IF t <> 'companies' THEN
            EXECUTE format($policy$CREATE POLICY scoped_create ON accounting.%I FOR INSERT
                WITH CHECK (accounting.permitted(company_id, ARRAY['owner','admin']))$policy$, t);
        END IF;
    END LOOP;
END
$$;
CREATE POLICY audit_read ON accounting.audit FOR SELECT
    USING (accounting.permitted(company_id, ARRAY['owner','admin','approver']));
CREATE POLICY close_only ON accounting.periods FOR UPDATE
    USING (NOT closed AND accounting.permitted(company_id, ARRAY['owner','admin']))
    WITH CHECK (closed AND accounting.permitted(company_id, ARRAY['owner','admin']));

-- A parent must already exist before each insert, even in multi-row SQL.
CREATE FUNCTION accounting.parent_exists() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.parent_id IS NOT NULL AND NOT EXISTS (
        SELECT FROM accounting.accounts WHERE company_id = NEW.company_id
        AND id = NEW.parent_id AND kind = NEW.kind
    ) THEN
        RAISE EXCEPTION 'Invalid account parent' USING ERRCODE = '23503';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER check_parent BEFORE INSERT ON accounting.accounts
    FOR EACH ROW EXECUTE FUNCTION accounting.parent_exists();
