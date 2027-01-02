CREATE TABLE accounting.suppliers (
    company_id uuid REFERENCES accounting.companies,
    id uuid DEFAULT gen_random_uuid(),
    code text NOT NULL CHECK (code ~ '^[A-Z0-9_-]{1,32}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
    email text CHECK (length(email)<=254 AND email ~ '^[^@[:space:]]+@[^@[:space:]]+$'),
    active boolean NOT NULL DEFAULT true,
    PRIMARY KEY(company_id,id),
    UNIQUE(company_id,code)
);

CREATE TABLE accounting.purchases (
    company_id uuid,
    id uuid,
    sequence bigint GENERATED ALWAYS AS IDENTITY,
    supplier_id uuid NOT NULL,
    supplier_name text NOT NULL,
    supplier_reference text,
    reference text NOT NULL CHECK (reference ~ '^[A-Za-z0-9][A-Za-z0-9_-]{0,23}$'),
    kind text NOT NULL CHECK (kind IN ('order','bill','expense','payment','credit_note','refund')),
    issued date NOT NULL CHECK (isfinite(issued)),
    deadline date CHECK (isfinite(deadline) AND deadline>=issued),
    order_id uuid,
    payment_id uuid,
    currency text NOT NULL,
    tax_bps integer NOT NULL CHECK (tax_bps BETWEEN 0 AND 10000),
    gross_minor bigint NOT NULL CHECK (gross_minor>0),
    tax_minor bigint NOT NULL CHECK (tax_minor BETWEEN 0 AND gross_minor),
    journal_id uuid,
    request jsonb NOT NULL,
    PRIMARY KEY(company_id,id),
    UNIQUE(company_id,supplier_id,id),
    UNIQUE(company_id,reference),
    UNIQUE(company_id,order_id),
    UNIQUE(company_id,journal_id),
    FOREIGN KEY(company_id,supplier_id) REFERENCES accounting.suppliers,
    FOREIGN KEY(company_id,supplier_id,order_id) REFERENCES accounting.purchases(company_id,supplier_id,id),
    FOREIGN KEY(company_id,supplier_id,payment_id) REFERENCES accounting.purchases(company_id,supplier_id,id),
    FOREIGN KEY(company_id,journal_id) REFERENCES accounting.journals,
    CHECK ((kind='order') = (journal_id IS NULL)),
    CHECK ((kind IN ('order','bill')) = (deadline IS NOT NULL)),
    CHECK ((kind='refund') = (payment_id IS NOT NULL)),
    CHECK ((kind IN ('bill','expense','credit_note')) = (supplier_reference IS NOT NULL)),
    CHECK (supplier_reference ~ '^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$'),
    CHECK (order_id IS NULL OR kind='bill')
);
CREATE UNIQUE INDEX supplier_document_number
    ON accounting.purchases(company_id,supplier_id,upper(supplier_reference));
CREATE INDEX purchases_statement ON accounting.purchases(company_id,supplier_id,issued,sequence);

CREATE TABLE accounting.ap_allocations (
    company_id uuid,
    supplier_id uuid NOT NULL,
    document_id uuid,
    bill_id uuid,
    amount_minor bigint NOT NULL CHECK (amount_minor>0),
    PRIMARY KEY(company_id,document_id,bill_id),
    FOREIGN KEY(company_id,supplier_id,document_id) REFERENCES accounting.purchases(company_id,supplier_id,id),
    FOREIGN KEY(company_id,supplier_id,bill_id) REFERENCES accounting.purchases(company_id,supplier_id,id)
);
CREATE INDEX bill_history ON accounting.ap_allocations(company_id,bill_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['suppliers','purchases','ap_allocations'] LOOP
        EXECUTE format('ALTER TABLE accounting.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE accounting.%I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY maintenance ON accounting.%I TO CURRENT_USER USING (true) WITH CHECK (true)',t);
        EXECUTE format($p$CREATE POLICY scoped_read ON accounting.%I FOR SELECT USING
            (accounting.permitted(company_id, ARRAY['owner','admin','approver','clerk','viewer']))$p$,t);
        EXECUTE format('CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON accounting.%I
            FOR EACH ROW EXECUTE FUNCTION accounting.record_change()', t);
    END LOOP;
END
$$;
CREATE POLICY add_vendor ON accounting.suppliers FOR INSERT WITH CHECK
    (accounting.permitted(company_id,ARRAY['owner','admin','approver','clerk']));
CREATE POLICY edit_vendor ON accounting.suppliers FOR UPDATE USING
    (accounting.permitted(company_id,ARRAY['owner','admin','approver']));

-- An independent reversal would leave the subledger unchanged.
CREATE FUNCTION accounting.protect_purchase() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF NEW.reversal_of IS NOT NULL AND EXISTS (SELECT FROM accounting.purchases
        WHERE company_id=NEW.company_id AND journal_id=NEW.reversal_of) THEN
        RAISE EXCEPTION 'Use a credit note or refund for purchases' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER protect_payable BEFORE INSERT ON accounting.journals
    FOR EACH ROW EXECUTE FUNCTION accounting.protect_purchase();

-- Only the purchase command may post a purchases journal. The deferred
-- link also rejects attempts to call the generic source entry point directly.
ALTER TABLE accounting.posting_rules DROP CONSTRAINT posting_rules_source_check,
    DROP CONSTRAINT posting_rules_kind_check,
    ADD CONSTRAINT permitted_posting_pair CHECK (
        (source IN ('billing','corporate_finance','accounting') AND kind IN ('invoice','payment','credit_note','refund','expense'))
        OR (source='purchases' AND kind IN ('bill','payment','credit_note','refund','expense'))
    );

CREATE FUNCTION accounting.require_purchase() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT FROM accounting.purchases WHERE company_id=NEW.company_id AND journal_id=NEW.id) THEN
        RAISE EXCEPTION 'Missing purchase document' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END
$$;
CREATE CONSTRAINT TRIGGER require_purchase AFTER INSERT ON accounting.journals
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.event->>'source'='purchases')
    EXECUTE FUNCTION accounting.require_purchase();

CREATE FUNCTION accounting.post_purchase(cid uuid, purchase_id uuid, ref text, day date,
    currency_code text, rule accounting.posting_rules, gross bigint, vat bigint) RETURNS uuid
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE
    actor text := current_setting('accounting.subject');
    jid uuid;
    credit boolean := rule.kind='credit_note';
BEGIN
    INSERT INTO accounting.journals(company_id,reference,description,posted_on,period_id,currency,
        kind,submitted_by,event,rule_version,status,decided_by,decided_at)
    VALUES (cid,'ap-'||purchase_id,rule.kind||' '||ref,day,accounting.open_period(cid,day),currency_code,
        'source',actor,jsonb_build_object('source','purchases','version','1','source_id',purchase_id,
        'kind',rule.kind,'company_id',cid,'currency',currency_code,'posted_on',day,
        'gross_minor',gross,'tax_minor',vat),rule.version,'posted',actor,clock_timestamp())
    RETURNING id INTO jid;

    INSERT INTO accounting.journal_lines
    SELECT cid,jid,n,account,d,c FROM (VALUES
        (1,rule.debit,CASE WHEN credit THEN gross ELSE gross-vat END,0::bigint),
        (2,rule.credit,0::bigint,CASE WHEN credit THEN gross-vat ELSE gross END),
        (3,rule.tax,CASE WHEN credit THEN 0 ELSE vat END,CASE WHEN credit THEN vat ELSE 0 END)
    ) AS x(n,account,d,c) WHERE d>0 OR c>0;
    IF NOT EXISTS (SELECT FROM accounting.journal_lines WHERE company_id=cid AND journal_id=jid
        HAVING count(DISTINCT account_id)>=2 AND sum(debit_minor)=gross AND sum(credit_minor)=gross) THEN
        RAISE EXCEPTION 'Invalid purchase double entry' USING ERRCODE='23514';
    END IF;
    RETURN jid;
END
$$;
REVOKE ALL ON FUNCTION accounting.post_purchase(uuid,uuid,text,date,text,accounting.posting_rules,bigint,bigint) FROM PUBLIC;

CREATE FUNCTION accounting.record_purchase(cid uuid, doc jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    mode text := doc->>'kind';
    supplier_key uuid := (doc->>'supplier_id')::uuid;
    ref text := doc->>'reference';
    day date := (doc->>'issued')::date;
    deadline date := (doc->>'deadline')::date;
    order_key uuid := (doc->>'order_id')::uuid;
    payment uuid := (doc->>'payment_id')::uuid;
    company accounting.companies%ROWTYPE;
    supplier accounting.suppliers%ROWTYPE;
    prior accounting.purchases%ROWTYPE;
    bill_row accounting.purchases%ROWTYPE;
    rule accounting.posting_rules%ROWTYPE;
    original accounting.posting_rules%ROWTYPE;
    purchase_id uuid := gen_random_uuid();
    jid uuid;
    item jsonb;
    part bigint;
    total numeric := 0;
    vat bigint := 0;
    rate integer := 0;
    applied numeric;
    credited numeric;
    last_day date;
    splits jsonb := doc->'allocations';

BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver']) AND
       NOT (mode='order' AND accounting.permitted(cid,ARRAY['clerk'])) THEN
        RAISE insufficient_privilege;
    END IF;
    SELECT * INTO STRICT company FROM accounting.companies WHERE company_id=cid;
    IF doc->>'currency' IS DISTINCT FROM company.currency THEN
        RAISE EXCEPTION 'Currency mismatch' USING ERRCODE='23514';
    END IF;
    -- Allocation checks rely on fresh statement snapshots after the row lock.
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'Purchases requires read committed isolation' USING ERRCODE='25000';
    END IF;
    -- Serialize allocations for the same supplier, including split payments.
    SELECT * INTO supplier FROM accounting.suppliers WHERE company_id=cid AND id=supplier_key FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Supplier unavailable' USING ERRCODE='23514'; END IF;
    SELECT * INTO prior FROM accounting.purchases WHERE company_id=cid AND reference=ref;
    IF FOUND THEN
        IF prior.request<>doc THEN RAISE EXCEPTION 'Reference already used' USING ERRCODE='23505'; END IF;
        RETURN prior.id;
    END IF;
    IF mode NOT IN ('order','bill','expense','payment','credit_note','refund') OR mode IS NULL THEN
        RAISE EXCEPTION 'Unknown purchase type' USING ERRCODE='23514';
    END IF;
    IF NOT supplier.active AND mode IN ('order','bill','expense') THEN
        RAISE EXCEPTION 'Inactive supplier' USING ERRCODE='23514';
    END IF;

    IF mode IN ('order','bill','expense') THEN
        IF jsonb_typeof(doc->'items') IS DISTINCT FROM 'array' OR jsonb_array_length(doc->'items') NOT BETWEEN 1 AND 50
           OR splits IS NOT NULL OR jsonb_typeof(doc->'tax_bps') IS DISTINCT FROM 'number'
           OR doc->>'tax_bps' !~ '^[0-9]+$' THEN
            RAISE EXCEPTION 'Invalid purchase terms' USING ERRCODE='23514';
        END IF;
        rate := (doc->>'tax_bps')::integer;
        FOR item IN SELECT jsonb_array_elements(doc->'items') LOOP
            IF jsonb_typeof(item->'quantity') IS DISTINCT FROM 'number' OR item->>'quantity' !~ '^[1-9][0-9]{0,4}$'
               OR jsonb_typeof(item->'unit_minor') IS DISTINCT FROM 'number' OR item->>'unit_minor' !~ '^[0-9]{1,11}$'
               OR jsonb_typeof(item->'description') IS DISTINCT FROM 'string'
               OR length(btrim(coalesce(item->>'description',''))) NOT BETWEEN 1 AND 100 THEN
                RAISE EXCEPTION 'Invalid purchase item' USING ERRCODE='23514';
            END IF;
            total := total + (item->>'quantity')::numeric * (item->>'unit_minor')::numeric;
        END LOOP;
        vat := div(total*rate+5000,10000);
        total := total+vat;
        IF order_key IS NOT NULL THEN
            SELECT * INTO prior FROM accounting.purchases WHERE company_id=cid AND supplier_id=supplier_key AND id=order_key
                AND kind='order' AND day >= issued;
            IF NOT FOUND OR prior.tax_bps<>rate OR prior.request->'items'<>doc->'items' THEN
                RAISE EXCEPTION 'Purchase order unavailable or changed' USING ERRCODE='23514';
            END IF;
        END IF;
    ELSE
        IF jsonb_typeof(splits) IS DISTINCT FROM 'array' OR jsonb_array_length(splits) NOT BETWEEN 1 AND 200
            OR jsonb_typeof(doc->'detail') IS DISTINCT FROM 'string'
            OR length(btrim(doc->>'detail')) NOT BETWEEN 1 AND 100
            OR (mode='credit_note' AND jsonb_array_length(splits)<>1) OR doc ? 'items'
            OR jsonb_typeof(doc->'amount_minor') IS DISTINCT FROM 'number' OR doc->>'amount_minor' !~ '^[1-9][0-9]*$' THEN
            RAISE EXCEPTION 'Invalid allocations' USING ERRCODE='23514';
        END IF;
        FOR item IN SELECT jsonb_array_elements(splits) LOOP
            IF jsonb_typeof(item->'amount_minor') IS DISTINCT FROM 'number' OR item->>'amount_minor' !~ '^[1-9][0-9]*$' THEN
                RAISE EXCEPTION 'Invalid amount' USING ERRCODE='23514';
            END IF;
            part := (item->>'amount_minor')::bigint;
            SELECT * INTO bill_row FROM accounting.purchases WHERE company_id=cid AND supplier_id=supplier_key
                AND id=(item->>'bill_id')::uuid AND kind='bill' AND issued<=day;
            IF NOT FOUND THEN RAISE EXCEPTION 'Bill unavailable' USING ERRCODE='23514'; END IF;
            SELECT coalesce(sum(CASE WHEN s.kind='refund' THEN -a.amount_minor ELSE a.amount_minor END),0),
                coalesce(sum(a.amount_minor) FILTER (WHERE s.kind='credit_note'),0),max(s.issued)
                INTO applied,credited,last_day FROM accounting.ap_allocations a JOIN accounting.purchases s
                ON s.company_id=a.company_id AND s.id=a.document_id
                WHERE a.company_id=cid AND a.bill_id=bill_row.id;
            IF day<last_day THEN RAISE EXCEPTION 'Allocation precedes existing activity' USING ERRCODE='23514'; END IF;
            IF mode='refund' THEN
                SELECT sum(CASE WHEN s.id=payment THEN a.amount_minor ELSE -a.amount_minor END) INTO applied
                FROM accounting.ap_allocations a JOIN accounting.purchases s ON s.company_id=a.company_id AND s.id=a.document_id
                WHERE a.company_id=cid AND a.bill_id=bill_row.id
                    AND ((s.kind='payment' AND s.id=payment) OR s.payment_id=payment);
                IF part>coalesce(applied,0) THEN RAISE EXCEPTION 'Excess refund' USING ERRCODE='23514'; END IF;
            ELSIF part+applied>bill_row.gross_minor THEN
                RAISE EXCEPTION 'Exceeds bill balance' USING ERRCODE='23514';
            END IF;
            IF mode='credit_note' THEN
                -- Cumulative rounding returns every tax cent on a full credit.
                vat := div(2*(credited+part)*bill_row.tax_minor+bill_row.gross_minor,2::numeric*bill_row.gross_minor)
                     - div(2*credited*bill_row.tax_minor+bill_row.gross_minor,2::numeric*bill_row.gross_minor);
            END IF;
            total := total+part;
        END LOOP;
        IF total<>(doc->>'amount_minor')::bigint THEN
            RAISE EXCEPTION 'Unallocated amount' USING ERRCODE='23514';
        END IF;
    END IF;

    IF mode<>'order' THEN
        SELECT * INTO rule FROM accounting.posting_rules
            WHERE company_id=cid AND source='purchases' AND kind=mode ORDER BY version DESC LIMIT 1;
        IF NOT FOUND OR NOT rule.enabled THEN
            RAISE EXCEPTION 'No enabled purchase posting rule' USING ERRCODE='23514';
        END IF;
        IF mode IN ('bill','expense') THEN
            IF NOT EXISTS (SELECT FROM accounting.accounts WHERE company_id=cid AND id=rule.debit AND kind='expense')
               OR NOT EXISTS (SELECT FROM accounting.accounts WHERE company_id=cid AND id=rule.credit
                    AND kind=CASE mode WHEN 'bill' THEN 'liability' ELSE 'asset' END)
               OR (vat>0 AND NOT EXISTS (SELECT FROM accounting.accounts
                    WHERE company_id=cid AND id=rule.tax AND kind='asset')) THEN
                RAISE EXCEPTION 'Check purchase expense, payable, cash and input tax accounts' USING ERRCODE='23514';
            END IF;
        ELSE
            FOR item IN SELECT jsonb_array_elements(splits) LOOP
                SELECT r.* INTO STRICT original FROM accounting.purchases p JOIN accounting.journals j
                    ON j.company_id=p.company_id AND j.id=p.journal_id JOIN accounting.posting_rules r
                    ON r.company_id=j.company_id AND r.version=j.rule_version
                    WHERE p.company_id=cid AND p.id=coalesce(payment,(item->>'bill_id')::uuid);
                IF rule.debit<>original.credit OR
                    (mode='payment' AND NOT EXISTS (SELECT FROM accounting.accounts
                        WHERE company_id=cid AND id=rule.credit AND kind='asset' AND id IS DISTINCT FROM original.tax))
                    OR (mode<>'payment' AND rule.credit<>original.debit)
                    OR (mode='credit_note' AND rule.tax IS DISTINCT FROM original.tax) THEN
                    RAISE EXCEPTION 'Posting rule does not reconcile with original' USING ERRCODE='23514';
                END IF;
            END LOOP;
        END IF;
        jid := accounting.post_purchase(cid,purchase_id,ref,day,company.currency,rule,total::bigint,vat);
    END IF;
    INSERT INTO accounting.purchases(company_id,id,supplier_id,supplier_name,supplier_reference,reference,kind,issued,deadline,
        order_id,payment_id,currency,tax_bps,gross_minor,tax_minor,journal_id,request)
    VALUES (cid,purchase_id,supplier_key,supplier.name,doc->>'supplier_reference',ref,mode,day,deadline,order_key,payment,company.currency,rate,total,vat,jid,doc);
    INSERT INTO accounting.ap_allocations(company_id,supplier_id,document_id,bill_id,amount_minor)
        SELECT cid,supplier_key,purchase_id,(x->>'bill_id')::uuid,(x->>'amount_minor')::bigint
        FROM jsonb_array_elements(splits) x;
    RETURN purchase_id;
END
$$;
REVOKE ALL ON FUNCTION accounting.record_purchase(uuid,jsonb) FROM PUBLIC;
