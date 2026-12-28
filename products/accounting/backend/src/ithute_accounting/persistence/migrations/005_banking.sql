-- A cashbook is a projection of a single asset account. No second balance store.
CREATE TABLE accounting.cashbooks (
    company_id uuid,
    account_id uuid,
    kind text NOT NULL CHECK (kind IN ('bank','cash','petty_cash')),
    asset text GENERATED ALWAYS AS ('asset'::text) STORED,
    PRIMARY KEY(company_id,account_id),
    FOREIGN KEY(company_id,account_id,asset) REFERENCES accounting.accounts(company_id,id,kind)
);
CREATE TABLE accounting.cash_commands (
    company_id uuid,
    account_id uuid NOT NULL,
    reference text,
    journal_id uuid NOT NULL,
    request jsonb NOT NULL,
    PRIMARY KEY(company_id,reference),
    UNIQUE(company_id,journal_id),
    FOREIGN KEY(company_id,account_id) REFERENCES accounting.cashbooks,
    FOREIGN KEY(company_id,journal_id) REFERENCES accounting.journals
);

CREATE TABLE accounting.bank_statements (
    company_id uuid,
    id uuid DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL,
    reference text NOT NULL CHECK (length(btrim(reference)) BETWEEN 1 AND 100),
    starts date NOT NULL,
    ends date NOT NULL,
    opening_minor bigint NOT NULL,
    closing_minor bigint NOT NULL,
    currency text NOT NULL,
    PRIMARY KEY(company_id,id),
    UNIQUE(company_id,account_id,id),
    UNIQUE(company_id,account_id,reference),
    FOREIGN KEY(company_id,account_id) REFERENCES accounting.cashbooks,
    CHECK (isfinite(starts) AND isfinite(ends) AND starts<=ends)
);
CREATE TABLE accounting.bank_rows (
    company_id uuid,
    account_id uuid NOT NULL,
    statement_id uuid NOT NULL,
    id uuid DEFAULT gen_random_uuid(),
    external_id text NOT NULL CHECK (length(btrim(external_id)) BETWEEN 1 AND 160),
    booked date NOT NULL,
    amount_minor bigint NOT NULL CHECK (amount_minor<>0),
    description text NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 500),
    PRIMARY KEY(company_id,id),
    UNIQUE(company_id,account_id,external_id),
    FOREIGN KEY(company_id,account_id,statement_id)
        REFERENCES accounting.bank_statements(company_id,account_id,id)
);
CREATE INDEX bank_statement_rows ON accounting.bank_rows(company_id,statement_id);
CREATE TABLE accounting.bank_matches (
    company_id uuid,
    id uuid DEFAULT gen_random_uuid(),
    row_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    position integer NOT NULL,
    matched_by text NOT NULL DEFAULT current_setting('accounting.subject'),
    matched_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    removed_by text,
    removal_reason text,
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,row_id) REFERENCES accounting.bank_rows,
    FOREIGN KEY(company_id,journal_id,position) REFERENCES accounting.journal_lines,
    CHECK ((removed_by IS NULL)=(removal_reason IS NULL))
);
CREATE UNIQUE INDEX match_row_once ON accounting.bank_matches(company_id,row_id) WHERE removed_by IS NULL;
CREATE UNIQUE INDEX match_line_once ON accounting.bank_matches(company_id,journal_id,position) WHERE removed_by IS NULL;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['cashbooks','cash_commands','bank_statements','bank_rows','bank_matches'] LOOP
        EXECUTE format('ALTER TABLE accounting.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE accounting.%I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY maintenance ON accounting.%I TO CURRENT_USER USING (true) WITH CHECK (true)',t);
        EXECUTE format($p$CREATE POLICY scoped_read ON accounting.%I FOR SELECT USING
            (accounting.permitted(company_id, ARRAY['owner','admin','approver','clerk','viewer']))$p$,t);
        EXECUTE format('CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON accounting.%I
            FOR EACH ROW EXECUTE FUNCTION accounting.record_change()',t);
    END LOOP;
END
$$;
CREATE POLICY register ON accounting.cashbooks FOR INSERT WITH CHECK
    (accounting.permitted(company_id,ARRAY['owner','admin']));

-- Guard physical cash on every posting path, including AP, AR, manual and reversal.
-- Serialize checks before reading a fresh snapshot, including backdated activity.
CREATE FUNCTION accounting.check_physical_cash() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE cid uuid := NEW.company_id; affected uuid[]; acct uuid;
BEGIN
    IF TG_TABLE_NAME='cashbooks' THEN
        IF NEW.kind='bank' THEN RETURN NEW; END IF;
        affected := ARRAY[NEW.account_id];
    ELSIF TG_TABLE_NAME='journal_lines' THEN
        IF NOT EXISTS (SELECT FROM accounting.journals WHERE company_id=cid AND id=NEW.journal_id AND status='posted')
            THEN RETURN NEW; END IF;
        affected := ARRAY[NEW.account_id];
    ELSE
        SELECT array_agg(DISTINCT account_id ORDER BY account_id) INTO affected
            FROM accounting.journal_lines WHERE company_id=cid AND journal_id=NEW.id;
    END IF;
    IF current_setting('transaction_isolation')<>'read committed' THEN
        RAISE EXCEPTION 'Cash controls require read committed' USING ERRCODE='25000';
    END IF;
    FOREACH acct IN ARRAY affected LOOP
        PERFORM pg_advisory_xact_lock(hashtextextended(cid::text||acct::text,31));
    END LOOP;
    IF NOT EXISTS (SELECT FROM accounting.cashbooks WHERE company_id=cid AND account_id=ANY(affected)
                   AND kind<>'bank') THEN RETURN NEW; END IF;
    IF EXISTS (
        SELECT FROM (
            SELECT sum(sum(l.debit_minor-l.credit_minor)) OVER (PARTITION BY l.account_id ORDER BY j.posted_on) AS balance
            FROM accounting.cashbooks b JOIN accounting.journal_lines l USING(company_id,account_id)
            JOIN accounting.journals j ON j.company_id=l.company_id AND j.id=l.journal_id
            WHERE b.company_id=cid AND b.account_id=ANY(affected) AND b.kind<>'bank' AND j.status='posted'
            GROUP BY l.account_id,j.posted_on
        ) daily WHERE balance<0
    ) THEN RAISE EXCEPTION 'Insufficient physical cash' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER cash_register AFTER INSERT ON accounting.cashbooks
    FOR EACH ROW EXECUTE FUNCTION accounting.check_physical_cash();
CREATE TRIGGER cash_post AFTER UPDATE OF status ON accounting.journals
    FOR EACH ROW WHEN (NEW.status='posted') EXECUTE FUNCTION accounting.check_physical_cash();
CREATE TRIGGER cash_direct AFTER INSERT ON accounting.journal_lines
    FOR EACH ROW EXECUTE FUNCTION accounting.check_physical_cash();

CREATE FUNCTION accounting.request_cash(cid uuid, doc jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    src uuid := (doc->>'account_id')::uuid;
    other uuid := (doc->>'counterpart_id')::uuid;
    mode text := doc->>'kind';
    ref text := doc->>'reference';
    amount bigint := (doc->>'amount_minor')::bigint;
    prior accounting.cash_commands%ROWTYPE;
    book text;
    category text;
    internal boolean;
    incoming boolean := mode IN ('deposit','interest');
    jid uuid;
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver','clerk']) THEN RAISE insufficient_privilege; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(cid::text||ref,32));
    SELECT * INTO prior FROM accounting.cash_commands WHERE company_id=cid AND reference=ref;
    IF FOUND THEN
        IF prior.request<>doc THEN RAISE EXCEPTION 'Conflicting cash reference' USING ERRCODE='23505'; END IF;
        RETURN prior.journal_id;
    END IF;
    SELECT kind INTO book FROM accounting.cashbooks WHERE company_id=cid AND account_id=src;
    SELECT kind INTO category FROM accounting.accounts WHERE company_id=cid AND id=other;
    internal := EXISTS(SELECT FROM accounting.cashbooks WHERE company_id=cid AND account_id=other);
    IF book IS NULL OR category IS NULL OR src=other OR
       jsonb_typeof(doc->'amount_minor') IS DISTINCT FROM 'number' OR amount<=0 OR
       mode IS NULL OR mode NOT IN ('deposit','withdrawal','fee','interest','transfer') OR
       (mode='transfer')<>internal OR
       (mode IN ('fee','interest') AND book<>'bank') OR
       (mode='fee' AND category<>'expense') OR (mode='interest' AND category<>'income') THEN
        RAISE EXCEPTION 'Invalid cash movement' USING ERRCODE='23514';
    END IF;
    -- Use the existing journal review, period and maker/checker controls.
    jid := accounting.submit(cid,jsonb_build_object(
        'kind','manual','reference',ref,'description',doc->>'description',
        'currency',doc->>'currency','posted_on',doc->>'posted_on',
        'lines',jsonb_build_array(
            jsonb_build_object('account_id',src,'debit_minor',CASE WHEN incoming THEN amount ELSE 0 END,
                'credit_minor',CASE WHEN incoming THEN 0 ELSE amount END),
            jsonb_build_object('account_id',other,'debit_minor',CASE WHEN incoming THEN 0 ELSE amount END,
                'credit_minor',CASE WHEN incoming THEN amount ELSE 0 END))));
    INSERT INTO accounting.cash_commands VALUES (cid,src,ref,jid,doc);
    RETURN jid;
END
$$;
REVOKE ALL ON FUNCTION accounting.request_cash(uuid,jsonb) FROM PUBLIC;

CREATE FUNCTION accounting.import_statement(cid uuid, doc jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    acct uuid := (doc->>'account_id')::uuid;
    first_day date := (doc->>'starts')::date;
    last_day date := (doc->>'ends')::date;
    opening bigint := (doc->>'opening_minor')::bigint;
    closing bigint := (doc->>'closing_minor')::bigint;
    ref text := doc->>'reference';
    items jsonb := doc->'rows';
    prior accounting.bank_statements%ROWTYPE;
    sid uuid;
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver','clerk']) THEN RAISE insufficient_privilege; END IF;
    IF current_setting('transaction_isolation')<>'read committed' THEN
        RAISE EXCEPTION 'Statement imports require read committed' USING ERRCODE='25000';
    END IF;
    PERFORM 1 FROM accounting.cashbooks b JOIN accounting.companies c USING(company_id)
        WHERE b.company_id=cid AND b.account_id=acct AND b.kind='bank'
        AND c.currency=doc->>'currency' FOR UPDATE OF b;
    IF NOT FOUND THEN RAISE EXCEPTION 'Bank account or currency unavailable' USING ERRCODE='23514'; END IF;
    IF jsonb_typeof(items) IS DISTINCT FROM 'array' OR jsonb_array_length(items)>5000 OR
       jsonb_typeof(doc->'opening_minor') IS DISTINCT FROM 'number' OR
       jsonb_typeof(doc->'closing_minor') IS DISTINCT FROM 'number' OR EXISTS (
        SELECT FROM jsonb_array_elements(items) r WHERE
            jsonb_typeof(r->'amount_minor') IS DISTINCT FROM 'number'
            OR (r->>'booked')::date NOT BETWEEN first_day AND last_day
       ) THEN RAISE EXCEPTION 'Invalid statement rows' USING ERRCODE='23514'; END IF;
    SELECT * INTO prior FROM accounting.bank_statements
        WHERE company_id=cid AND account_id=acct AND reference=ref;
    IF FOUND THEN
        IF (prior.starts,prior.ends,prior.opening_minor,prior.closing_minor)
                IS DISTINCT FROM (first_day,last_day,opening,closing)
           OR (SELECT coalesce(jsonb_agg(jsonb_build_object('external_id',external_id,'booked',booked,
                'amount_minor',amount_minor,'description',description) ORDER BY external_id),'[]'::jsonb)
                FROM accounting.bank_rows WHERE company_id=cid AND statement_id=prior.id)
                <> (SELECT coalesce(jsonb_agg(x ORDER BY x->>'external_id'),'[]'::jsonb) FROM jsonb_array_elements(items) x)
        THEN RAISE EXCEPTION 'Conflicting statement retry' USING ERRCODE='23505'; END IF;
        RETURN prior.id;
    END IF;
    IF EXISTS(SELECT FROM accounting.bank_statements WHERE company_id=cid AND account_id=acct AND
        ((starts<=last_day AND ends>=first_day) OR
         (ends=first_day-1 AND closing_minor<>opening) OR (starts=last_day+1 AND opening_minor<>closing))) THEN
        RAISE EXCEPTION 'Overlapping or discontinuous balances' USING ERRCODE='23514';
    END IF;
    INSERT INTO accounting.bank_statements(company_id,account_id,reference,starts,ends,opening_minor,closing_minor,currency)
    VALUES(cid,acct,ref,first_day,last_day,opening,closing,doc->>'currency') RETURNING id INTO sid;
    INSERT INTO accounting.bank_rows(company_id,account_id,statement_id,external_id,booked,amount_minor,description)
    SELECT cid,acct,sid,r->>'external_id',(r->>'booked')::date,(r->>'amount_minor')::bigint,r->>'description'
    FROM jsonb_array_elements(items) r;
    IF opening+(SELECT coalesce(sum(amount_minor),0) FROM accounting.bank_rows
        WHERE company_id=cid AND statement_id=sid)<>closing THEN
        RAISE EXCEPTION 'Closing balance mismatch' USING ERRCODE='23514';
    END IF;
    RETURN sid;
END
$$;

CREATE FUNCTION accounting.match_bank(cid uuid,rid uuid,jid uuid,pos integer) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE mid uuid;
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver']) THEN RAISE insufficient_privilege; END IF;
    PERFORM 1 FROM accounting.bank_rows r JOIN accounting.journal_lines l
      ON r.company_id=l.company_id AND r.account_id=l.account_id
      JOIN accounting.journals j ON j.company_id=l.company_id AND j.id=l.journal_id
      WHERE r.company_id=cid AND r.id=rid AND l.journal_id=jid AND l.position=pos
        AND j.status='posted' AND j.kind<>'opening' AND j.posted_on<=r.booked AND l.debit_minor-l.credit_minor=r.amount_minor
      FOR UPDATE OF r;
    IF NOT FOUND THEN RAISE EXCEPTION 'No matching posted line' USING ERRCODE='23514'; END IF;
    SELECT id INTO mid FROM accounting.bank_matches WHERE company_id=cid AND row_id=rid
        AND journal_id=jid AND position=pos AND removed_by IS NULL;
    IF NOT FOUND THEN
        INSERT INTO accounting.bank_matches(company_id,row_id,journal_id,position)
        VALUES (cid,rid,jid,pos) RETURNING id INTO mid;
    END IF;
    RETURN mid;
END
$$;

CREATE FUNCTION accounting.unmatch_bank(cid uuid,mid uuid,reason text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver']) THEN RAISE insufficient_privilege; END IF;
    IF reason IS NULL OR length(btrim(reason)) NOT BETWEEN 1 AND 500 THEN
        RAISE EXCEPTION 'Reason required' USING ERRCODE='23514';
    END IF;
    UPDATE accounting.bank_matches SET removed_by=current_setting('accounting.subject'),removal_reason=reason
        WHERE company_id=cid AND id=mid AND removed_by IS NULL;
    IF NOT FOUND THEN RAISE EXCEPTION 'No active match' USING ERRCODE='23514'; END IF;
END
$$;
REVOKE ALL ON FUNCTION accounting.import_statement(uuid,jsonb),accounting.match_bank(uuid,uuid,uuid,integer),
    accounting.unmatch_bank(uuid,uuid,text) FROM PUBLIC;
