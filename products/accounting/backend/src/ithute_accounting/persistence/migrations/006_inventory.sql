CREATE TABLE accounting.warehouses (
    company_id uuid REFERENCES accounting.companies,
    id uuid DEFAULT gen_random_uuid(),
    code text NOT NULL CHECK (code ~ '^[A-Z0-9_-]{1,32}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,code)
);
CREATE TABLE accounting.locations (
    company_id uuid,
    id uuid DEFAULT gen_random_uuid(),
    warehouse_id uuid NOT NULL,
    code text NOT NULL CHECK (code ~ '^[A-Z0-9_-]{1,32}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,warehouse_id,code),
    FOREIGN KEY(company_id,warehouse_id) REFERENCES accounting.warehouses
);
CREATE TABLE accounting.products (
    company_id uuid REFERENCES accounting.companies,
    id uuid DEFAULT gen_random_uuid(),
    code text NOT NULL CHECK (code ~ '^[A-Z0-9_-]{1,32}$'),
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
    kind text NOT NULL CHECK (kind IN ('stock','service')),
    costing text CHECK (costing IN ('average','fifo')),
    reorder_level bigint NOT NULL CHECK (reorder_level>=0),
    stock_account uuid, cogs_account uuid, variance_account uuid,
    asset text GENERATED ALWAYS AS ('asset'::text) STORED,
    expense text GENERATED ALWAYS AS ('expense'::text) STORED,
    PRIMARY KEY(company_id,id), UNIQUE(company_id,code),
    FOREIGN KEY(company_id,stock_account,asset) REFERENCES accounting.accounts(company_id,id,kind),
    FOREIGN KEY(company_id,cogs_account,expense) REFERENCES accounting.accounts(company_id,id,kind),
    FOREIGN KEY(company_id,variance_account,expense) REFERENCES accounting.accounts(company_id,id,kind),
    CHECK (CASE WHEN kind='stock' THEN num_nonnulls(costing,stock_account,cogs_account,variance_account)=4
        ELSE num_nonnulls(costing,stock_account,cogs_account,variance_account)=0 AND reorder_level=0 END)
);
CREATE INDEX inventory_control ON accounting.products(company_id,stock_account);
CREATE TABLE accounting.stock_moves (
    company_id uuid, id uuid DEFAULT gen_random_uuid(),
    sequence bigint GENERATED ALWAYS AS IDENTITY,
    product_id uuid NOT NULL, location_id uuid NOT NULL, destination_id uuid,
    day date NOT NULL CHECK (isfinite(day)),
    reference text NOT NULL, kind text NOT NULL, request jsonb NOT NULL,
    quantity bigint NOT NULL, value_minor bigint NOT NULL,
    journal_id uuid, document_journal uuid,
    actor text NOT NULL DEFAULT current_setting('accounting.subject'),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,reference), UNIQUE(company_id,journal_id),
    FOREIGN KEY(company_id,product_id) REFERENCES accounting.products,
    FOREIGN KEY(company_id,location_id) REFERENCES accounting.locations,
    FOREIGN KEY(company_id,destination_id) REFERENCES accounting.locations,
    FOREIGN KEY(company_id,journal_id) REFERENCES accounting.journals,
    FOREIGN KEY(company_id,document_journal) REFERENCES accounting.journals,
    CHECK ((kind='transfer')=(destination_id IS NOT NULL) AND destination_id IS DISTINCT FROM location_id),
    CHECK ((journal_id IS NOT NULL)=(value_minor<>0 AND kind<>'transfer'))
);
CREATE INDEX stock_history ON accounting.stock_moves(company_id,product_id,day);
CREATE TABLE accounting.stock_layers (
    company_id uuid, product_id uuid, location_id uuid,
    sequence bigint GENERATED ALWAYS AS IDENTITY,
    quantity bigint NOT NULL CHECK (quantity>=0),
    value_minor bigint NOT NULL CHECK (value_minor>=0 AND (quantity>0 OR value_minor=0)),
    PRIMARY KEY(company_id,product_id,location_id,sequence),
    FOREIGN KEY(company_id,product_id) REFERENCES accounting.products,
    FOREIGN KEY(company_id,location_id) REFERENCES accounting.locations
);
CREATE INDEX available_layers ON accounting.stock_layers(company_id,product_id,location_id,sequence) WHERE quantity>0;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['products','warehouses','locations','stock_moves','stock_layers'] LOOP
        EXECUTE format('ALTER TABLE accounting.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE accounting.%I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY maintenance ON accounting.%I TO CURRENT_USER USING (true) WITH CHECK (true)',t);
        EXECUTE format($p$CREATE POLICY scoped_read ON accounting.%I FOR SELECT USING
            (accounting.permitted(company_id,ARRAY['owner','admin','approver','clerk','viewer']))$p$,t);
        IF t IN ('products','warehouses','locations') THEN
            EXECUTE format($p$CREATE POLICY setup ON accounting.%I FOR INSERT WITH CHECK
                (accounting.permitted(company_id,ARRAY['owner','admin']))$p$,t);
        END IF;
        EXECUTE format('CREATE TRIGGER record_change AFTER INSERT OR UPDATE ON accounting.%I
            FOR EACH ROW EXECUTE FUNCTION accounting.record_change()', t);
    END LOOP;
END
$$;

-- A dedicated stock control account can only change via the stock ledger.
CREATE FUNCTION accounting.stock_control() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE aid uuid;
BEGIN
    IF TG_TABLE_NAME='products' THEN
        aid:=NEW.stock_account;
    ELSE
        aid:=NEW.account_id;
        IF TG_TABLE_NAME='journal_lines' THEN
            IF EXISTS (SELECT FROM accounting.journals WHERE company_id=NEW.company_id
                AND id=NEW.journal_id AND kind='inventory') THEN RETURN NEW; END IF;
        END IF;
    END IF;
    IF aid IS NULL THEN RETURN NEW; END IF;
    IF NOT accounting.permitted(NEW.company_id,ARRAY['owner','admin','approver','clerk']) THEN
        RAISE EXCEPTION 'Account unavailable' USING ERRCODE='42501';
    END IF;
    IF TG_TABLE_NAME='products' THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(aid::text,32));
    ELSE
        PERFORM pg_advisory_xact_lock_shared(hashtextextended(aid::text,32));
    END IF;
    IF TG_TABLE_NAME='products' THEN
        IF EXISTS (SELECT FROM accounting.cashbooks WHERE company_id=NEW.company_id AND account_id=aid)
            OR EXISTS (SELECT FROM accounting.journal_lines l JOIN accounting.journals j
                ON j.company_id=l.company_id AND j.id=l.journal_id
                WHERE l.company_id=NEW.company_id AND l.account_id=aid AND j.kind<>'inventory') THEN
            RAISE EXCEPTION 'Use a dedicated inventory account' USING ERRCODE='23514';
        END IF;
    ELSIF EXISTS (SELECT FROM accounting.products WHERE company_id=NEW.company_id AND stock_account=aid) THEN
        RAISE EXCEPTION 'Inventory account is reserved' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION accounting.stock_control() FROM PUBLIC;
CREATE TRIGGER reserve_stock BEFORE INSERT ON accounting.products FOR EACH ROW EXECUTE FUNCTION accounting.stock_control();
CREATE TRIGGER reserve_stock BEFORE INSERT ON accounting.cashbooks FOR EACH ROW EXECUTE FUNCTION accounting.stock_control();
CREATE TRIGGER reserve_stock BEFORE INSERT ON accounting.journal_lines FOR EACH ROW EXECUTE FUNCTION accounting.stock_control();

-- Only the private inventory function inserts posted stock journals. submit() starts pending.
ALTER TABLE accounting.journals DROP CONSTRAINT journals_kind_check,
    ADD CHECK (kind IN ('manual','opening','reversal','source') OR (kind='inventory' AND status='posted'));
DO $$
DECLARE guard_name text;
BEGIN
    SELECT conname INTO STRICT guard_name FROM pg_constraint
    WHERE conrelid='accounting.journals'::regclass AND contype='c'
        AND pg_get_constraintdef(oid) LIKE '%decided_by IS DISTINCT FROM submitted_by%';
    EXECUTE format('ALTER TABLE accounting.journals DROP CONSTRAINT %I',guard_name);
END $$;
ALTER TABLE accounting.journals ADD CONSTRAINT independent_review
    CHECK (kind IN ('source','inventory') OR decided_by IS DISTINCT FROM submitted_by);

CREATE FUNCTION accounting.receive_layer(cid uuid,pid uuid,loc uuid,method text,units bigint,cost bigint)
RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF method='average' THEN
        UPDATE accounting.stock_layers SET quantity=quantity+units,value_minor=value_minor+cost
            WHERE company_id=cid AND product_id=pid AND location_id=loc;
        IF FOUND THEN RETURN; END IF;
    END IF;
    INSERT INTO accounting.stock_layers(company_id,product_id,location_id,quantity,value_minor)
    VALUES(cid,pid,loc,units,cost);
END $$;
REVOKE ALL ON FUNCTION accounting.receive_layer(uuid,uuid,uuid,text,bigint,bigint) FROM PUBLIC;

CREATE FUNCTION accounting.apply_stock(cid uuid,doc jsonb,origin uuid,offset_account uuid)
RETURNS uuid LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE
    p accounting.products;
    prior accounting.stock_moves;
    layer accounting.stock_layers;
    loc uuid := (doc->>'location_id')::uuid;
    dest uuid := (doc->>'destination_id')::uuid;
    ref text := doc->>'reference';
    mode text := doc->>'kind';
    dt date := (doc->>'day')::date;
    qty bigint := (doc->>'quantity')::bigint;
    unit bigint := (doc->>'unit_minor')::bigint;
    available bigint;
    cost bigint := 0;
    remaining bigint;
    taken bigint;
    portion bigint;
    mid uuid := gen_random_uuid();
    jid uuid;
    period uuid;
    actor text := current_setting('accounting.subject');
    counterpart uuid;
BEGIN
    IF current_setting('transaction_isolation')<>'read committed' THEN
        RAISE EXCEPTION 'Stock requires read committed isolation' USING ERRCODE='23514';
    END IF;
    SELECT * INTO p FROM accounting.products WHERE company_id=cid AND id=(doc->>'product_id')::uuid
        AND kind='stock' FOR UPDATE;
    IF NOT FOUND OR NOT EXISTS (SELECT FROM accounting.locations WHERE company_id=cid AND id=loc)
        OR (dest IS NOT NULL AND (dest=loc OR NOT EXISTS (SELECT FROM accounting.locations
            WHERE company_id=cid AND id=dest))) THEN
        RAISE EXCEPTION 'Invalid stock item or location' USING ERRCODE='23514';
    END IF;
    SELECT * INTO prior FROM accounting.stock_moves WHERE company_id=cid AND reference=ref;
    IF FOUND THEN
        IF prior.request=doc AND prior.document_journal IS NOT DISTINCT FROM origin THEN RETURN prior.id; END IF;
        RAISE EXCEPTION 'Stock reference already used' USING ERRCODE='23505';
    END IF;
    IF EXISTS (SELECT FROM accounting.stock_moves WHERE company_id=cid AND product_id=p.id AND day>dt)
        OR qty IS NULL OR mode IS NULL OR (mode='transfer')<>(dest IS NOT NULL)
        OR (mode='count')<>(doc->>'expected' IS NOT NULL)
        OR (mode='count' AND qty<0) OR (mode='adjustment' AND qty=0)
        OR (mode NOT IN ('count','adjustment') AND qty<=0) THEN
        RAISE EXCEPTION 'Invalid or backdated movement' USING ERRCODE='23514';
    END IF;
    period:=accounting.open_period(cid,dt);
    IF mode='count' THEN
        SELECT coalesce(sum(quantity),0) INTO available FROM accounting.stock_layers
            WHERE company_id=cid AND product_id=p.id AND location_id=loc AND quantity>0;
        IF available<>(doc->>'expected')::bigint THEN
            RAISE EXCEPTION 'Stale stocktake' USING ERRCODE='23514';
        END IF;
        qty:=qty-available;
    ELSIF mode IN ('issue','transfer','invoice') THEN
        qty:=-qty;
    END IF;
    IF (qty>0)<>(unit IS NOT NULL) OR unit<0 THEN
        RAISE EXCEPTION 'Invalid stock cost' USING ERRCODE='23514';
    END IF;
    IF qty>0 THEN
        cost:=qty*unit;
        PERFORM accounting.receive_layer(cid,p.id,loc,p.costing,qty,cost);
    ELSIF qty<0 THEN
        remaining:=-qty;
        FOR layer IN SELECT * FROM accounting.stock_layers WHERE company_id=cid
            AND product_id=p.id AND location_id=loc AND quantity>0 ORDER BY sequence LOOP
            taken:=least(remaining,layer.quantity);
            -- Round the relieved share once. The last issue consumes the entire residual.
            portion:=div(2::numeric*layer.value_minor*taken+layer.quantity,2::numeric*layer.quantity);
            UPDATE accounting.stock_layers SET quantity=quantity-taken,value_minor=value_minor-portion
                WHERE company_id=cid AND product_id=p.id AND location_id=loc AND sequence=layer.sequence;
            IF dest IS NOT NULL THEN
                PERFORM accounting.receive_layer(cid,p.id,dest,p.costing,taken,portion);
            END IF;
            cost:=cost+portion;
            remaining:=remaining-taken;
            EXIT WHEN remaining=0;
        END LOOP;
        IF remaining>0 THEN RAISE EXCEPTION 'Insufficient stock' USING ERRCODE='23514'; END IF;
    END IF;
    IF cost>0 AND dest IS NULL THEN
        counterpart:=coalesce(offset_account,CASE WHEN mode IN ('issue','invoice')
            THEN p.cogs_account ELSE p.variance_account END);
        INSERT INTO accounting.journals(company_id,reference,description,posted_on,period_id,currency,
            kind,submitted_by,status,decided_by,decided_at)
        SELECT cid,'stock-'||mid,mode||' '||p.code||' '||ref,dt,period,currency,
            'inventory',actor,'posted',actor,clock_timestamp() FROM accounting.companies WHERE company_id=cid
        RETURNING id INTO jid;
        INSERT INTO accounting.journal_lines VALUES
            (cid,jid,1,CASE WHEN qty>0 THEN p.stock_account ELSE counterpart END,cost,0),
            (cid,jid,2,CASE WHEN qty>0 THEN counterpart ELSE p.stock_account END,0,cost);
    END IF;
    INSERT INTO accounting.stock_moves(company_id,id,product_id,location_id,destination_id,
        day,reference,kind,request,quantity,value_minor,journal_id,document_journal)
    VALUES(cid,mid,p.id,loc,dest,dt,ref,mode,doc,qty,CASE WHEN qty<0 THEN -cost ELSE cost END,jid,origin);
    RETURN mid;
END $$;
REVOKE ALL ON FUNCTION accounting.apply_stock(uuid,jsonb,uuid,uuid) FROM PUBLIC;

CREATE FUNCTION accounting.move_stock(cid uuid,doc jsonb) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF NOT accounting.permitted(cid,ARRAY['owner','admin','approver']) THEN
        RAISE EXCEPTION 'Stock access denied' USING ERRCODE='42501';
    END IF;
    IF (doc->>'kind' IN ('receipt','issue','transfer','adjustment','count')
        AND doc->>'reference' ~ '^[A-Z0-9_-]{1,48}$'
        AND length(btrim(doc->>'reason')) BETWEEN 1 AND 100) IS NOT TRUE THEN
        RAISE EXCEPTION 'Invalid stock request' USING ERRCODE='23514';
    END IF;
    RETURN accounting.apply_stock(cid,doc,NULL,NULL);
END $$;
REVOKE ALL ON FUNCTION accounting.move_stock(uuid,jsonb) FROM PUBLIC;

-- A document and all its stock legs succeed or roll back together.
CREATE FUNCTION accounting.trade_stock() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    item jsonb;
    idx bigint;
    category text;
    offset_account uuid;
BEGIN
    IF NEW.kind NOT IN ('invoice','quotation','bill','expense','order') THEN RETURN NEW; END IF;
    IF NEW.kind IN ('bill','expense') THEN
        SELECT r.debit INTO STRICT offset_account FROM accounting.journals j
            JOIN accounting.posting_rules r ON r.company_id=j.company_id AND r.version=j.rule_version
            WHERE j.company_id=NEW.company_id AND j.id=NEW.journal_id;
    END IF;
    FOR item,idx IN SELECT value,ordinality FROM jsonb_array_elements(NEW.request->'items')
        WITH ORDINALITY ORDER BY (value->>'product_id')::uuid,ordinality LOOP
        CONTINUE WHEN NOT (item ?| ARRAY['product_id','location_id']);
        SELECT kind INTO category FROM accounting.products
            WHERE company_id=NEW.company_id AND id=(item->>'product_id')::uuid;
        IF NOT FOUND OR (category='service' AND item ? 'location_id')
            OR (category='stock' AND NOT EXISTS (SELECT FROM accounting.locations
                WHERE company_id=NEW.company_id AND id=(item->>'location_id')::uuid)) THEN
            RAISE EXCEPTION 'Invalid trade product or location' USING ERRCODE='23514';
        END IF;
        CONTINUE WHEN category='service' OR NEW.journal_id IS NULL;
        PERFORM accounting.apply_stock(NEW.company_id,jsonb_strip_nulls(jsonb_build_object(
            'reference',TG_TABLE_NAME||':'||NEW.id||':'||idx,'day',NEW.issued,'kind',NEW.kind,
            'product_id',item->>'product_id','location_id',item->>'location_id',
            'quantity',item->'quantity','unit_minor',CASE WHEN NEW.kind<>'invoice' THEN item->'unit_minor' END)),
            NEW.journal_id,offset_account);
    END LOOP;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION accounting.trade_stock() FROM PUBLIC;
CREATE TRIGGER trade_stock AFTER INSERT ON accounting.sales FOR EACH ROW EXECUTE FUNCTION accounting.trade_stock();
CREATE TRIGGER trade_stock AFTER INSERT ON accounting.purchases FOR EACH ROW EXECUTE FUNCTION accounting.trade_stock();
