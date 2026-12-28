CREATE TABLE accounting.customers (
    company_id uuid REFERENCES accounting.companies,
    id uuid DEFAULT gen_random_uuid(),
    code text NOT NULL CHECK (code ~ '^[A-Z0-9_-]{1,32}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
    email text CHECK (length(email)<=254 AND email ~ '^[^@[:space:]]+@[^@[:space:]]+$'),
    active boolean NOT NULL DEFAULT true,
    PRIMARY KEY(company_id,id),
    UNIQUE(company_id,code)
);

CREATE TABLE accounting.sales (
    company_id uuid,
    id uuid,
    sequence bigint GENERATED ALWAYS AS IDENTITY,
    customer_id uuid NOT NULL,
    customer_name text NOT NULL,
    reference text NOT NULL CHECK (reference ~ '^[A-Za-z0-9_-]{1,24}$'),
    kind text NOT NULL CHECK (kind IN ('quotation','invoice','payment','credit_note','refund')),
    issued date NOT NULL CHECK (isfinite(issued)),
    deadline date CHECK (isfinite(deadline) AND deadline>=issued),
    quote_id uuid,
    payment_id uuid,
    currency text NOT NULL,
    tax_bps integer NOT NULL CHECK (tax_bps BETWEEN 0 AND 10000),
    gross_minor bigint NOT NULL CHECK (gross_minor>0),
    tax_minor bigint NOT NULL CHECK (tax_minor BETWEEN 0 AND gross_minor),
    journal_id uuid,
    request jsonb NOT NULL,
    PRIMARY KEY(company_id,id),
    UNIQUE(company_id,customer_id,id),
    UNIQUE(company_id,reference),
    UNIQUE(company_id,quote_id),
    UNIQUE(company_id,journal_id),
    FOREIGN KEY(company_id,customer_id) REFERENCES accounting.customers,
    FOREIGN KEY(company_id,customer_id,quote_id) REFERENCES accounting.sales(company_id,customer_id,id),
    FOREIGN KEY(company_id,customer_id,payment_id) REFERENCES accounting.sales(company_id,customer_id,id),
    FOREIGN KEY(company_id,journal_id) REFERENCES accounting.journals,
    CHECK ((kind='quotation') = (journal_id IS NULL)),
    CHECK ((kind IN ('quotation','invoice')) = (deadline IS NOT NULL)),
    CHECK ((kind='refund') = (payment_id IS NOT NULL)),
    CHECK (quote_id IS NULL OR kind='invoice')
);
CREATE INDEX sales_statement ON accounting.sales(company_id,customer_id,issued,sequence);

CREATE TABLE accounting.allocations (
    company_id uuid,
    customer_id uuid NOT NULL,
    document_id uuid,
    invoice_id uuid,
    amount_minor bigint NOT NULL CHECK (amount_minor>0),
    PRIMARY KEY(company_id,document_id,invoice_id),
    FOREIGN KEY(company_id,customer_id,document_id) REFERENCES accounting.sales(company_id,customer_id,id),
    FOREIGN KEY(company_id,customer_id,invoice_id) REFERENCES accounting.sales(company_id,customer_id,id)
);
CREATE INDEX invoice_history ON accounting.allocations(company_id,invoice_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['customers','sales','allocations'] LOOP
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
CREATE POLICY add_customer ON accounting.customers FOR INSERT WITH CHECK
    (accounting.permitted(company_id,ARRAY['owner','admin','approver','clerk']));
CREATE POLICY edit_customer ON accounting.customers FOR UPDATE USING
    (accounting.permitted(company_id,ARRAY['owner','admin','approver']));

-- An independent reversal would leave the subledger unchanged.
CREATE FUNCTION accounting.protect_sale() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF NEW.reversal_of IS NOT NULL AND EXISTS (SELECT FROM accounting.sales
        WHERE company_id=NEW.company_id AND journal_id=NEW.reversal_of) THEN
        RAISE EXCEPTION 'Use a credit note or refund for sales' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER protect_receivable BEFORE INSERT ON accounting.journals
    FOR EACH ROW EXECUTE FUNCTION accounting.protect_sale();

CREATE FUNCTION accounting.record_sale(cid uuid, doc jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    mode text := doc->>'kind';
    customer uuid := (doc->>'customer_id')::uuid;
    ref text := doc->>'reference';
    day date := (doc->>'issued')::date;
    deadline date := (doc->>'deadline')::date;
    quote uuid := (doc->>'quote_id')::uuid;
    payment uuid := (doc->>'payment_id')::uuid;
    company accounting.companies%ROWTYPE;
    buyer accounting.customers%ROWTYPE;
    prior accounting.sales%ROWTYPE;
    inv accounting.sales%ROWTYPE;
    rule accounting.posting_rules%ROWTYPE;
    original accounting.posting_rules%ROWTYPE;
    sale_id uuid := gen_random_uuid();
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
    instant timestamptz;
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver']) AND
       NOT (mode='quotation' AND accounting.permitted(cid,ARRAY['clerk'])) THEN
        RAISE insufficient_privilege;
    END IF;
    SELECT * INTO STRICT company FROM accounting.companies WHERE company_id=cid;
    IF doc->>'currency' IS DISTINCT FROM company.currency THEN
        RAISE EXCEPTION 'Currency mismatch' USING ERRCODE='23514';
    END IF;
    -- Allocation checks rely on fresh statement snapshots after the row lock.
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'Sales requires read committed isolation' USING ERRCODE='25000';
    END IF;
    -- Serialize allocations for the same customer, including split payments.
    SELECT * INTO buyer FROM accounting.customers WHERE company_id=cid AND id=customer FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Customer unavailable' USING ERRCODE='23514'; END IF;
    SELECT * INTO prior FROM accounting.sales WHERE company_id=cid AND reference=ref;
    IF FOUND THEN
        IF prior.request<>doc THEN RAISE EXCEPTION 'Reference already used' USING ERRCODE='23505'; END IF;
        RETURN prior.id;
    END IF;
    IF NOT buyer.active AND mode IN ('quotation','invoice') THEN
        RAISE EXCEPTION 'Inactive customer' USING ERRCODE='23514';
    END IF;

    IF mode IN ('quotation','invoice') THEN
        IF jsonb_typeof(doc->'items') IS DISTINCT FROM 'array' OR jsonb_array_length(doc->'items') NOT BETWEEN 1 AND 50
           OR splits IS NOT NULL OR jsonb_typeof(doc->'tax_bps') IS DISTINCT FROM 'number'
           OR doc->>'tax_bps' !~ '^[0-9]+$' THEN
            RAISE EXCEPTION 'Invalid sale terms' USING ERRCODE='23514';
        END IF;
        rate := (doc->>'tax_bps')::integer;
        FOR item IN SELECT jsonb_array_elements(doc->'items') LOOP
            IF jsonb_typeof(item->'quantity') IS DISTINCT FROM 'number' OR item->>'quantity' !~ '^[1-9][0-9]{0,4}$'
               OR jsonb_typeof(item->'unit_minor') IS DISTINCT FROM 'number' OR item->>'unit_minor' !~ '^[0-9]{1,11}$'
               OR jsonb_typeof(item->'description') IS DISTINCT FROM 'string'
               OR length(btrim(coalesce(item->>'description',''))) NOT BETWEEN 1 AND 100 THEN
                RAISE EXCEPTION 'Invalid sale item' USING ERRCODE='23514';
            END IF;
            total := total + (item->>'quantity')::numeric * (item->>'unit_minor')::numeric;
        END LOOP;
        vat := div(total*rate+5000,10000);
        total := total+vat;
        IF quote IS NOT NULL THEN
            SELECT * INTO prior FROM accounting.sales WHERE company_id=cid AND customer_id=customer AND id=quote
                AND kind='quotation' AND day BETWEEN issued AND accounting.sales.deadline;
            IF NOT FOUND OR prior.tax_bps<>rate OR prior.request->'items'<>doc->'items' THEN
                RAISE EXCEPTION 'Quotation unavailable or changed' USING ERRCODE='23514';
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
            SELECT * INTO inv FROM accounting.sales WHERE company_id=cid AND customer_id=customer
                AND id=(item->>'invoice_id')::uuid AND kind='invoice' AND issued<=day;
            IF NOT FOUND THEN RAISE EXCEPTION 'Invoice unavailable' USING ERRCODE='23514'; END IF;
            SELECT coalesce(sum(CASE WHEN s.kind='refund' THEN -a.amount_minor ELSE a.amount_minor END),0),
                coalesce(sum(a.amount_minor) FILTER (WHERE s.kind='credit_note'),0),max(s.issued)
                INTO applied,credited,last_day FROM accounting.allocations a JOIN accounting.sales s
                ON s.company_id=a.company_id AND s.id=a.document_id
                WHERE a.company_id=cid AND a.invoice_id=inv.id;
            IF day<last_day THEN RAISE EXCEPTION 'Allocation precedes existing activity' USING ERRCODE='23514'; END IF;
            IF mode='refund' THEN
                SELECT sum(CASE WHEN s.id=payment THEN a.amount_minor ELSE -a.amount_minor END) INTO applied
                FROM accounting.allocations a JOIN accounting.sales s ON s.company_id=a.company_id AND s.id=a.document_id
                WHERE a.company_id=cid AND a.invoice_id=inv.id
                    AND ((s.kind='payment' AND s.id=payment) OR s.payment_id=payment);
                IF part>coalesce(applied,0) THEN RAISE EXCEPTION 'Excess refund' USING ERRCODE='23514'; END IF;
            ELSIF part+applied>inv.gross_minor THEN
                RAISE EXCEPTION 'Exceeds invoice balance' USING ERRCODE='23514';
            END IF;
            IF mode='credit_note' THEN
                -- Cumulative rounding returns every tax cent on a full credit.
                vat := div(2*(credited+part)*inv.tax_minor+inv.gross_minor,2::numeric*inv.gross_minor)
                     - div(2*credited*inv.tax_minor+inv.gross_minor,2::numeric*inv.gross_minor);
            END IF;
            total := total+part;
        END LOOP;
        IF total<>(doc->>'amount_minor')::bigint THEN
            RAISE EXCEPTION 'Unallocated amount' USING ERRCODE='23514';
        END IF;
    END IF;

    IF mode<>'quotation' THEN
        instant := (day + time '12:00') AT TIME ZONE company.timezone;
        jid := accounting.submit(cid,jsonb_build_object('kind','source','currency',company.currency,
            'reference','ar-'||sale_id,'description',mode||' '||ref,
            'event',jsonb_build_object('version','1','source','accounting','kind',mode,'source_id','ar:'||sale_id,
                'company_id',cid,'occurred_at',instant,'currency',company.currency,'gross_minor',total,'tax_minor',vat)));
        SELECT r.* INTO STRICT rule FROM accounting.journals j JOIN accounting.posting_rules r
            ON r.company_id=j.company_id AND r.version=j.rule_version
            WHERE j.company_id=cid AND j.id=jid AND j.posted_on=day;
        IF mode='invoice' THEN
            IF NOT EXISTS(SELECT FROM accounting.accounts WHERE company_id=cid AND id=rule.debit AND kind='asset')
              OR NOT EXISTS(SELECT FROM accounting.accounts WHERE company_id=cid AND id=rule.credit AND kind='income')
              OR (vat>0 AND NOT EXISTS(SELECT FROM accounting.accounts WHERE company_id=cid AND id=rule.tax AND kind='liability')) THEN
                RAISE EXCEPTION 'Invalid invoice accounts' USING ERRCODE='23514';
            END IF;
        ELSE
            FOR item IN SELECT jsonb_array_elements(splits) LOOP
                SELECT r.* INTO STRICT original FROM accounting.sales s JOIN accounting.journals j
                    ON j.company_id=s.company_id AND j.id=s.journal_id JOIN accounting.posting_rules r
                    ON r.company_id=j.company_id AND r.version=j.rule_version
                    WHERE s.company_id=cid AND s.id=coalesce(payment,(item->>'invoice_id')::uuid);
                IF rule.credit<>original.debit OR
                    (mode='payment' AND NOT EXISTS(SELECT FROM accounting.accounts WHERE company_id=cid AND id=rule.debit AND kind='asset'))
                    OR (mode<>'payment' AND rule.debit<>original.credit)
                    OR (mode='credit_note' AND rule.tax IS DISTINCT FROM original.tax) THEN
                    RAISE EXCEPTION 'Posting rule does not reconcile with original' USING ERRCODE='23514';
                END IF;
            END LOOP;
        END IF;
    END IF;
    INSERT INTO accounting.sales(company_id,id,customer_id,customer_name,reference,kind,issued,deadline,
        quote_id,payment_id,currency,tax_bps,gross_minor,tax_minor,journal_id,request)
    VALUES (cid,sale_id,customer,buyer.name,ref,mode,day,deadline,quote,payment,company.currency,rate,total,vat,jid,doc);
    INSERT INTO accounting.allocations(company_id,customer_id,document_id,invoice_id,amount_minor)
        SELECT cid,customer,sale_id,(x->>'invoice_id')::uuid,(x->>'amount_minor')::bigint
        FROM jsonb_array_elements(splits) x;
    RETURN sale_id;
END
$$;
REVOKE ALL ON FUNCTION accounting.record_sale(uuid,jsonb) FROM PUBLIC;
