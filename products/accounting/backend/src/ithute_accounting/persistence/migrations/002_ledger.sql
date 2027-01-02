-- All money is in the company's base currency, in integer minor units.
CREATE TABLE accounting.posting_rules (
    company_id uuid REFERENCES accounting.companies,
    version bigint GENERATED ALWAYS AS IDENTITY,
    source text NOT NULL CHECK (source IN ('billing','corporate_finance','accounting')),
    kind text NOT NULL CHECK (kind IN ('invoice','payment','credit_note','refund','expense')),
    debit uuid NOT NULL,
    credit uuid NOT NULL,
    tax uuid,
    enabled boolean NOT NULL,
    configured_by text NOT NULL DEFAULT current_setting('accounting.subject'),
    PRIMARY KEY (company_id, version),
    FOREIGN KEY (company_id, debit) REFERENCES accounting.accounts,
    FOREIGN KEY (company_id, credit) REFERENCES accounting.accounts,
    FOREIGN KEY (company_id, tax) REFERENCES accounting.accounts,
    CHECK (debit <> credit AND tax IS DISTINCT FROM debit AND tax IS DISTINCT FROM credit),
    CHECK (kind NOT IN ('payment','refund') OR tax IS NULL)
);

CREATE TABLE accounting.journals (
    company_id uuid REFERENCES accounting.companies,
    id uuid DEFAULT gen_random_uuid(),
    reference text NOT NULL CHECK (length(reference) BETWEEN 1 AND 160 AND btrim(reference)<>''),
    description text NOT NULL CHECK (length(description) BETWEEN 1 AND 500 AND btrim(description)<>''),
    posted_on date NOT NULL,
    period_id uuid NOT NULL,
    currency text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('manual','opening','reversal','source')),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','posted','rejected')),
    submitted_by text NOT NULL,
    submitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    decided_by text,
    decided_at timestamptz,
    rejection text,
    reversal_of uuid,
    event jsonb,
    rule_version bigint,
    PRIMARY KEY (company_id,id),
    UNIQUE (company_id,reference),
    FOREIGN KEY (company_id,period_id) REFERENCES accounting.periods,
    FOREIGN KEY (company_id,reversal_of) REFERENCES accounting.journals,
    FOREIGN KEY (company_id,rule_version) REFERENCES accounting.posting_rules,
    CHECK ((kind='reversal') = (reversal_of IS NOT NULL)),
    CHECK ((kind='source') = (event IS NOT NULL) AND (kind='source') = (rule_version IS NOT NULL)),
    CHECK ((status='pending') = (decided_by IS NULL) AND (status='pending') = (decided_at IS NULL)),
    CHECK (kind='source' OR decided_by IS DISTINCT FROM submitted_by),
    CHECK ((status='rejected') = (rejection IS NOT NULL))
);
CREATE UNIQUE INDEX source_once ON accounting.journals
    (company_id,(event->>'source'),(event->>'kind'),(event->>'source_id')) WHERE kind='source';
CREATE UNIQUE INDEX reverse_once ON accounting.journals(company_id,reversal_of) WHERE status='posted';
CREATE UNIQUE INDEX opening_once ON accounting.journals(company_id) WHERE kind='opening' AND status='posted';
CREATE INDEX reporting ON accounting.journals(company_id,posted_on,id) WHERE status='posted';

CREATE TABLE accounting.journal_lines (
    company_id uuid,
    journal_id uuid,
    position integer CHECK (position BETWEEN 1 AND 500),
    account_id uuid NOT NULL,
    debit_minor bigint NOT NULL CHECK (debit_minor >= 0),
    credit_minor bigint NOT NULL CHECK (credit_minor >= 0),
    PRIMARY KEY (company_id,journal_id,position),
    FOREIGN KEY (company_id,journal_id) REFERENCES accounting.journals,
    FOREIGN KEY (company_id,account_id) REFERENCES accounting.accounts,
    CHECK ((debit_minor>0) <> (credit_minor>0))
);
CREATE INDEX account_movements ON accounting.journal_lines(company_id,account_id,journal_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['posting_rules','journals','journal_lines'] LOOP
        EXECUTE format('ALTER TABLE accounting.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE accounting.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY maintenance ON accounting.%I TO CURRENT_USER USING (true) WITH CHECK (true)',t);
        EXECUTE format($p$CREATE POLICY scoped_read ON accounting.%I FOR SELECT USING
          (accounting.permitted(company_id, ARRAY['owner','admin','approver','clerk','viewer']))$p$,t);
        EXECUTE format('CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON accounting.%I
            FOR EACH ROW EXECUTE FUNCTION accounting.record_change()', t);
    END LOOP;
END
$$;
CREATE POLICY configure ON accounting.posting_rules FOR INSERT WITH CHECK (
    accounting.permitted(company_id, ARRAY['owner','admin'])
);

-- Called only by the controlled write functions. Lock the period against closing.
CREATE FUNCTION accounting.open_period(cid uuid, day date) RETURNS uuid
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE pid uuid;
BEGIN
    SELECT id INTO pid FROM accounting.periods
     WHERE company_id=cid AND day BETWEEN starts AND ends AND NOT closed FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Open period required' USING ERRCODE='23514'; END IF;
    RETURN pid;
END
$$;
REVOKE ALL ON FUNCTION accounting.open_period(uuid,date) FROM PUBLIC;

CREATE FUNCTION accounting.submit(cid uuid, doc jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    actor text := current_setting('accounting.subject',true);
    mode text := doc->>'kind';
    day date := (doc->>'posted_on')::date;
    original uuid := (doc->>'reversal_of')::uuid;
    company accounting.companies%ROWTYPE;
    rule accounting.posting_rules%ROWTYPE;
    prior accounting.journals%ROWTYPE;
    ev jsonb := doc->'event';
    gross bigint;
    vat bigint;
    split bigint;
    jid uuid;
    pid uuid;
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver','clerk']) OR
       (mode IN ('opening','source') AND NOT accounting.permitted(cid,ARRAY['owner','admin','approver'])) THEN
        RAISE insufficient_privilege;
    END IF;
    SELECT * INTO STRICT company FROM accounting.companies WHERE company_id=cid;
    IF doc->>'currency' IS DISTINCT FROM company.currency THEN
        RAISE EXCEPTION 'Currency mismatch' USING ERRCODE='23514';
    END IF;
    IF mode='source' THEN
        IF jsonb_typeof(ev->'source_id') IS DISTINCT FROM 'string'
           OR jsonb_typeof(ev->'gross_minor') IS DISTINCT FROM 'number'
           OR jsonb_typeof(ev->'tax_minor') IS DISTINCT FROM 'number'
           OR (ev->>'company_id')::uuid IS DISTINCT FROM cid OR ev->>'currency' IS DISTINCT FROM company.currency
           OR ev->>'version' IS DISTINCT FROM '1' OR coalesce(ev->>'source_id','') !~ '^[A-Za-z0-9_.:/-]{1,160}$'
           OR coalesce(ev->>'gross_minor','') !~ '^[1-9][0-9]*$' OR coalesce(ev->>'tax_minor','') !~ '^[0-9]+$'
           OR coalesce(ev->>'occurred_at','') !~ '(Z|[+-][0-9]{2}:[0-9]{2})$' THEN
            RAISE EXCEPTION 'Invalid source' USING ERRCODE='23514';
        END IF;
        PERFORM pg_advisory_xact_lock(hashtextextended(cid::text || (ev->>'source') || (ev->>'kind') || (ev->>'source_id'),0));
        SELECT * INTO prior FROM accounting.journals WHERE company_id=cid AND kind='source'
            AND event->>'source'=ev->>'source' AND event->>'kind'=ev->>'kind' AND event->>'source_id'=ev->>'source_id';
        IF FOUND THEN
            IF prior.event <> ev THEN RAISE EXCEPTION 'Conflicting source retry' USING ERRCODE='23505'; END IF;
            RETURN prior.id;
        END IF;
        SELECT * INTO rule FROM accounting.posting_rules WHERE company_id=cid AND source=ev->>'source'
            AND kind=ev->>'kind' ORDER BY version DESC LIMIT 1;
        IF NOT FOUND OR NOT rule.enabled THEN RAISE EXCEPTION 'No enabled rule' USING ERRCODE='23514'; END IF;
        day := ((ev->>'occurred_at')::timestamptz AT TIME ZONE company.timezone)::date;
        gross := (ev->>'gross_minor')::bigint;
        vat := (ev->>'tax_minor')::bigint;
        IF vat>gross OR (rule.kind IN ('payment','refund') AND vat<>0) THEN
            RAISE EXCEPTION 'Invalid tax' USING ERRCODE='23514';
        END IF;
        split := CASE WHEN rule.tax IS NULL THEN 0 ELSE vat END;
    ELSIF mode='reversal' THEN
        SELECT * INTO prior FROM accounting.journals WHERE company_id=cid AND id=original
          AND status='posted' AND kind<>'reversal' AND posted_on<=day;
        IF NOT FOUND OR EXISTS(SELECT FROM accounting.journals WHERE company_id=cid
            AND reversal_of=original AND status='posted') THEN
            RAISE EXCEPTION 'Invalid reversal' USING ERRCODE='23514';
        END IF;
    END IF;
    pid := accounting.open_period(cid,day);
    IF mode='opening' AND day<>(SELECT year_starts FROM accounting.periods WHERE company_id=cid AND id=pid) THEN
        RAISE EXCEPTION 'Opening must be at year start' USING ERRCODE='23514';
    END IF;
    INSERT INTO accounting.journals(company_id,reference,description,posted_on,period_id,currency,
        kind,submitted_by,reversal_of,event,rule_version)
    VALUES(cid,doc->>'reference',doc->>'description',day,pid,company.currency,mode,actor,original,ev,rule.version)
    RETURNING id INTO jid;

    IF mode='reversal' THEN
        INSERT INTO accounting.journal_lines
        SELECT cid,jid,position,account_id,credit_minor,debit_minor FROM accounting.journal_lines
        WHERE company_id=cid AND journal_id=original;
    ELSIF mode='source' THEN
        INSERT INTO accounting.journal_lines
        SELECT cid,jid,n,account,d,c FROM (VALUES
            (1,rule.debit,gross-CASE WHEN rule.kind='invoice' THEN 0 ELSE split END,0::bigint),
            (2,rule.credit,0::bigint,gross-CASE WHEN rule.kind='invoice' THEN split ELSE 0 END),
            (3,rule.tax,CASE WHEN rule.kind='invoice' THEN 0 ELSE split END,
                CASE WHEN rule.kind='invoice' THEN split ELSE 0 END)
        ) AS x(n,account,d,c) WHERE d+c>0;
    ELSE
        IF EXISTS (SELECT FROM jsonb_array_elements(doc->'lines') item
            WHERE jsonb_typeof(item->'debit_minor') IS DISTINCT FROM 'number'
               OR jsonb_typeof(item->'credit_minor') IS DISTINCT FROM 'number') THEN
            RAISE EXCEPTION 'Use integer minor units' USING ERRCODE='23514';
        END IF;
        INSERT INTO accounting.journal_lines
        SELECT cid,jid,n,(item->>'account_id')::uuid,(item->>'debit_minor')::bigint,(item->>'credit_minor')::bigint
        FROM jsonb_array_elements(doc->'lines') WITH ORDINALITY AS x(item,n);
    END IF;
    IF NOT EXISTS (SELECT FROM accounting.journal_lines l JOIN accounting.accounts a
        ON a.company_id=l.company_id AND a.id=l.account_id WHERE l.company_id=cid AND l.journal_id=jid
        HAVING count(DISTINCT l.account_id)>=2 AND sum(l.debit_minor)=sum(l.credit_minor)
        AND (mode<>'opening' OR bool_and(a.kind IN ('asset','liability','equity')))) THEN
        RAISE EXCEPTION 'Invalid double entry' USING ERRCODE='23514';
    END IF;
    IF mode='source' THEN
        UPDATE accounting.journals SET status='posted',decided_at=clock_timestamp(),decided_by=actor
        WHERE company_id=cid AND id=jid;
    END IF;
    RETURN jid;
END
$$;

CREATE FUNCTION accounting.decide(cid uuid,jid uuid,reason text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    actor text := current_setting('accounting.subject',true);
    entry accounting.journals%ROWTYPE;
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver']) THEN RAISE insufficient_privilege; END IF;
    SELECT * INTO entry FROM accounting.journals WHERE company_id=cid AND id=jid AND status='pending' FOR UPDATE;
    IF NOT FOUND OR actor=entry.submitted_by THEN
        RAISE EXCEPTION 'Independent review of a pending journal required' USING ERRCODE='23514';
    END IF;
    IF reason IS NULL THEN
        PERFORM accounting.open_period(cid,entry.posted_on);
    ELSIF length(btrim(reason)) NOT BETWEEN 1 AND 500 THEN
        RAISE EXCEPTION 'Rejection reason required' USING ERRCODE='23514';
    END IF;
    UPDATE accounting.journals SET status=CASE WHEN reason IS NULL THEN 'posted' ELSE 'rejected' END,
        rejection=reason,decided_at=clock_timestamp(),decided_by=actor WHERE company_id=cid AND id=jid;
END
$$;
REVOKE ALL ON FUNCTION accounting.submit(uuid,jsonb), accounting.decide(uuid,uuid,text) FROM PUBLIC;

-- Acquire before GiST exclusion checks. Simultaneous overlapping inserts
-- otherwise can each wait for the other's uncommitted index tuple.
CREATE FUNCTION accounting.serialize_calendar() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.company_id::text, 27));
    RETURN NEW;
END
$$;
CREATE TRIGGER calendar_lock BEFORE INSERT ON accounting.fiscal_years
    FOR EACH ROW EXECUTE FUNCTION accounting.serialize_calendar();
CREATE TRIGGER calendar_lock BEFORE INSERT ON accounting.periods
    FOR EACH ROW EXECUTE FUNCTION accounting.serialize_calendar();
