"use client";

import { FormEvent, useEffect, useState } from "react";
import { CheckCircle2, Circle, Globe2, Mail, RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/platform-api";

type Org = { tenant_id: string; tenant_name: string };
type Domain = { id: string; ascii_name: string; verification_method: string; verification_record_name: string; verification_value?: string; status: string; dns_mode: string; mail_enabled: boolean };
type Inspection = { ascii_name: string; claim_status: string; platform_nameservers: string[]; current_nameservers: string[]; already_on_platform_nameservers: boolean; lookup_status: string; existing_record_types: string[]; domain_capacity: { allowed: boolean; reason?: string } };
type Progress = { checks: Record<string, boolean>; ready: boolean; published: boolean; nameservers: string[] };
const fields = { ownership: "Ownership", delegation: "Nameservers", mx: "Mail routing", spf: "SPF", dkim: "DKIM", dmarc: "DMARC" };
const input = "w-full min-w-0 rounded-xl border border-[#ccdcd4] bg-[#f6faf7] px-4 py-3 text-base text-[#163c31] focus:outline-emerald-700";
const primary = "inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#104f39] px-4 py-3 text-sm font-bold text-white hover:bg-[#083b2a] disabled:opacity-60";
const link = "font-bold text-[#146247] underline underline-offset-4";
const storage = "imail-setup-domain";

async function request<T>(path: string, body?: object): Promise<T> {
  const response = await apiFetch(path, { cache: "no-store", ...(body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  } : {}) });
  const value = await response.json().catch(() => null);
  if (response.status === 401) throw new Error("Sign in as an organisation administrator to continue.");
  if (!response.ok || !value) throw new Error(typeof value?.detail === "string" ? value.detail : "Unable to complete this step. Check your permissions and try again.");
  return value;
}

export default function Setup() {
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  const [tenant, setTenant] = useState("");
  const [name, setName] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [guest, setGuest] = useState(false);
  useEffect(() => {
    const saved = sessionStorage.getItem(storage) || "";
    setName(saved);
    if (saved) setSubmitted(saved);
    void apiFetch("/auth/me", { cache: "no-store" }).then(async r => {
      if (!r.ok) { setGuest(true); return; }
      const me = await r.json();
      let rows: Org[];
      if (me.is_platform_owner === true) {
        const tenants = await request<{id:string;name:string;status:string}[]>("/tenants");
        rows = tenants.filter(t => t.status === "active").map(t => ({tenant_id:t.id, tenant_name:t.name}));
      } else {
        const memberships = await request<(Org & {status:string;tenant_status:string})[]>("/me/memberships");
        rows = memberships.filter(m => m.status === "active" && m.tenant_status === "active");
      }
      setOrgs(rows);
      if (rows.length === 1) setTenant(rows[0].tenant_id);
    }).catch(() => setGuest(true));
  }, []);
  function start(e: FormEvent) {
    e.preventDefault();
    const value = name.trim().toLowerCase().replace(/\.$/, "");
    sessionStorage.setItem(storage, value);
    setSubmitted(value);
  }
  return <main className="min-h-screen bg-[#eff6f1] px-4 py-6 text-[#16382f] sm:py-14">
    <div className="mx-auto max-w-3xl">
      <header className="mb-6 flex items-center justify-between gap-2">
        <a href="/webmail" className="flex items-center gap-2 text-2xl font-black"><Mail aria-hidden /> iMail</a>
        <a href="/webmail" className={link}>Mailbox sign in</a>
      </header>
      <section className="overflow-hidden rounded-3xl border border-[#dae7df] bg-white shadow-xl shadow-emerald-950/5">
        <div className="bg-[#103e31] p-6 text-white sm:p-9">
          <p className="mb-3 text-xs font-bold uppercase tracking-widest text-[#e6ca73]">Business email</p>
          <h1 className="text-3xl font-bold tracking-tight text-white">Create email accounts</h1>
          <p className="mt-3 break-words text-sm leading-6 text-emerald-50">{submitted ? "Set up email for " + submitted : "Use a domain you own to create addresses such as hello@yourcompany.co.ls."}</p>
        </div>
        <div className="space-y-5 p-5 sm:p-9">
          {!submitted ? <form className="space-y-5" onSubmit={start}>
            <label className="block font-bold">Domain name
              <input className={input + " mt-2"} value={name} onChange={e=>setName(e.target.value)} required maxLength={253} autoCapitalize="none" spellCheck={false} pattern="[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+" title="Enter a domain without https, paths or an email address" placeholder="yourcompany.co.ls" />
            </label>
            <p className="text-sm leading-6">Connect your organisation, verify DNS and create mailboxes. You’ll need access to your domain registrar. Checking a domain won’t change its DNS.</p>
            <button className={primary}><Globe2 size={18}/> Continue</button>
          </form> : <>
            {guest ? <div className="space-y-4">
              <h2 className="text-xl font-bold">Connect an organisation</h2>
              <p>Already manage a company on Ithute? Use your administrator sign-in. For a new organisation, register with an email you can access, verify it and wait for plan approval.</p>
              <a href="/login?from=imail" className={primary}>Sign in as administrator</a>
              <a href="/signup?from=imail" className={link}>Register an organisation</a>
            </div> : !orgs ? <p>Checking your account…</p> : !orgs.length ? <p>No organisation is linked. <a className={link} href="/organizations">Manage organisations</a></p> : <>
              <label className="block font-bold">Organisation
                <select value={tenant} className={input + " mt-2"} onChange={e => setTenant(e.target.value)}>
                  <option value="">Choose an organisation</option>
                  {orgs.map(o=><option key={o.tenant_id} value={o.tenant_id}>{o.tenant_name}</option>)}
                </select>
              </label>
              {tenant && <DomainSetup key={tenant+submitted} tenant={tenant} name={submitted}/>}
            </>}
            <button type="button" className={link} onClick={()=>{sessionStorage.removeItem(storage);setSubmitted("");}}>Use another domain</button>
          </>}
        </div>
      </section>
    </div>
  </main>;
}

function DomainSetup({tenant,name}: {tenant:string;name:string}) {
  const base = "/tenants/" + tenant;
  const [inspection,setInspection] = useState<Inspection>();
  const [domain,setDomain] = useState<Domain>();
  const [status,setStatus] = useState<Progress>();
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [watch,setWatch] = useState(false);
  const [created,setCreated] = useState<string[]>([]);
  const [publish,setPublish] = useState(false);
  const [staged,setStaged] = useState(false);
  const [tick,setTick] = useState(0);
  const [accepted,setAccepted] = useState(false);
  const path = (d:Domain) => base+"/domains/"+d.id;
  const portal = (d:Domain) => base+"/domain-onboarding/"+d.id+"/imail";
  const problem = (e:unknown) => setError(e instanceof Error ? e.message : "Please try again.");
  async function run(action:()=>Promise<void>) {
    if (busy) return;
    setBusy(true); setError("");
    try { await action(); } catch(e) { problem(e); } finally { setBusy(false); }
  }
  async function inspect() {
    const data = await request<Inspection>(base+"/domain-onboarding/inspect",{name,dns_mode:"platform"});
    if (data.claim_status==="another_organization") throw new Error("This domain is already claimed. Contact support if it belongs to you.");
    if (data.platform_nameservers.length!==2) throw new Error("Managed DNS is not available. Contact support.");
    if (data.claim_status==="this_organization") {
      const list=await request<{items:Domain[]}>(base+"/domains?q="+encodeURIComponent(data.ascii_name)+"&limit=200");
      const current=list.items.find(item=>item.ascii_name===data.ascii_name);
      if (!current || !current.mail_enabled || current.dns_mode!=="platform" || !["pending_verification","verified"].includes(current.status)) throw new Error("Open Domains to check this domain’s status, managed DNS and mail settings.");
      setDomain(current);
      if (current.status==="verified") setWatch(true);
    } else {
      if (data.already_on_platform_nameservers) throw new Error("This domain already points to Ithute. Contact support to confirm its ownership before claiming it.");
      if (["timeout","resolver_error"].includes(data.lookup_status)) throw new Error("Public DNS did not answer. Try again before continuing.");
      if (!data.domain_capacity.allowed) throw new Error(data.domain_capacity.reason || "Your plan has no domain capacity.");
    }
    setInspection(data);
  }
  async function prepare() {
    if (!inspection || !accepted) return;
    let current=domain;
    if (!current) {
      current=await request<Domain>(base+"/domains",{name:inspection.ascii_name,dns_mode:"platform",mail_enabled:true});
      setDomain(current);
    }
    if (current.status!=="verified") {
      await request(path(current)+"/dns/zone",{});
      setStaged(true);
    }
    setPublish(true); setWatch(true); setTick(n=>n+1);
  }

  useEffect(()=>{
    if (!watch || !domain) return;
    let stopped=false;
    let timer:number;
    const current=domain;
    async function check() {
      try {
        if (current.status!=="verified") {
          const result=await request<{verified:boolean}>(path(current)+"/verify",{});
          if (stopped) return;
          if (result.verified) { setDomain({...current,status:"verified"}); return; }
        } else {
          if (publish) {
            await request(path(current)+"/dns/mail/reconcile",{});
            if (stopped) return;
            setPublish(false);
            return;
          }
          const progress=await request<Progress>(portal(current));
          if (stopped) return;
          setStatus(progress);
          setError("");
          if (progress.ready || !progress.published) { setWatch(false); return; }
        }
        if (!stopped) setError("");
      } catch(e) {
        if (stopped) return;
        problem(e);
        if (current.status==="verified" && publish) { setWatch(false); return; }
      }
      if (!stopped) timer=window.setTimeout(check,current.status==="verified"?60000:190000);
    }
    void check();
    return ()=>{stopped=true;window.clearTimeout(timer);};
  },[domain,watch,publish,tick,tenant]);

  function mailbox(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!domain || !status?.ready) return;
    const form=e.currentTarget;
    const values=new FormData(form);
    void run(async()=>{
      if (values.get("password")!==values.get("confirm")) throw new Error("The passwords do not match.");
      const row=await request<{address:string}>(portal(domain),{domain_id:domain.id,local_part:values.get("local"),password:values.get("password"),quota_bytes:Number(values.get("quota"))*1024**2});
      form.reset();
      setCreated(old=>[row.address,...old]);
      sessionStorage.removeItem(storage);
    });
  }

  return <div className="space-y-5 break-words">
    {!inspection && <button className={primary} disabled={busy} onClick={()=>void run(inspect)}>{busy?"Checking…":"Check domain"}</button>}
    {inspection && !status?.ready && <>
      <h2 className="text-xl font-bold">Connect Ithute DNS</h2>
      {inspection.current_nameservers.length>0 && <p className="text-sm">Nameservers at last lookup: {inspection.current_nameservers.join(", ")}</p>}
      {(!watch && !status?.published) && <div className="space-y-4">
        <p className="text-sm leading-6">This prepares an Ithute DNS zone. After ownership verification, iMail will publish MX, SPF, DKIM and DMARC, replacing any existing mail policies in that zone. Your registrar controls delegation.</p>
        {!!inspection.existing_record_types.length && <p className="rounded-xl bg-amber-50 p-4 text-sm">Existing records found ({inspection.existing_record_types.join(", ")}). Back up your current DNS. Copy website and other required records before switching nameservers to avoid an outage.</p>}
        <label className="flex items-start gap-3 text-sm"><input type="checkbox" checked={accepted} onChange={e=>setAccepted(e.target.checked)} className="mt-1 h-4 w-4 shrink-0"/> I manage this domain and want Ithute to host its email and publish its mail records.</label>
        <button className={primary} disabled={busy||!accepted} onClick={()=>void run(prepare)}>{busy?"Preparing…":"Prepare DNS and start checks"}</button>
      </div>}
      {domain && domain.status!=="verified" && domain.verification_method==="txt" && <div className="space-y-2 rounded-xl bg-amber-50 p-4 text-sm">
        <b>Prove ownership with your current DNS provider</b>
        <p>Keep your existing nameservers for now. Add a TXT record at the following name.</p>
        <code className="block break-all">{domain.verification_record_name}</code>
        {domain.verification_value ? <code className="block select-all break-all">{domain.verification_value}</code> :
          <button className={link} disabled={busy} onClick={()=>void run(async()=>{
            const next=await request<{verification_value:string}>(path(domain)+"/challenge",{});
            setDomain({...domain,verification_value:next.verification_value});
          })}>Replace the previous TXT challenge</button>}
      </div>}
      {domain && (staged || status?.published) && (domain.status==="verified" || domain.verification_method==="nameserver") && <div className="space-y-2 rounded-xl bg-[#f3f8f4] p-4 text-sm">
        <b>Ithute nameservers</b>
        {(status?.nameservers || inspection.platform_nameservers).map(ns=><code className="block select-all" key={ns}>{ns}</code>)}
        {!status?.checks.delegation && <p>First <a className={link} href="/dns" target="_blank" rel="noreferrer" onClick={()=>localStorage.setItem("mailbox_dns_tenant",tenant)}>review and copy required DNS records</a> for {name}. Then set both nameservers at your registrar. Check any existing DNSSEC settings with your provider before switching.</p>}
      </div>}
      {status && <div className="grid gap-2 sm:grid-cols-2">{Object.entries(fields).map(([id,label])=><div key={id} className="flex items-center gap-2 rounded-xl border p-3 text-sm">
        {status.checks[id]?<CheckCircle2 size={17} color="#168155"/>:<Circle size={17} color="#a9771d"/>}
        {label}<span className="ml-auto text-xs">{status.checks[id]?"Verified":"Waiting"}</span>
      </div>)}</div>}
      {watch && <div className="space-y-2 text-sm" role="status">
        <p>Checking automatically while this page is open. DNS timing depends on your provider. Return with the same domain to resume.</p>
        <button className={link+" inline-flex items-center gap-2"} onClick={()=>setTick(n=>n+1)} disabled={publish && domain?.status==="verified"}><RefreshCw size={15}/> Check now</button>
      </div>}
    </>}
    {status?.ready && <div className="space-y-4">
      <p className="flex items-center gap-2 font-bold text-emerald-800"><CheckCircle2 size={19}/> Ownership and mail DNS verified</p>
      {created.length>0 && <div role="status" className="space-y-3 rounded-xl bg-emerald-50 p-4">
        {created.map(address=><p key={address}>Created <b>{address}</b></p>)}
        <a className={primary} href="/webmail">Sign in to iMail</a>
      </div>}
      <form className="space-y-4" onSubmit={mailbox}>
        <h2 className="text-xl font-bold">{created.length?"Create another mailbox":"Create your mailbox"}</h2>
        <label className="block">Email name <span className="font-bold">@{domain?.ascii_name}</span>
          <input className={input} name="local" required maxLength={64} placeholder="hello" autoCapitalize="none" autoComplete="off"/>
        </label>
        <label className="block">Storage in MiB<input className={input} name="quota" type="number" min="100" defaultValue="1024" required/></label>
        <p className="text-sm">Use at least 12 characters with three or more of uppercase, lowercase, numbers and symbols.</p>
        <label className="block">Mailbox password<input type="password" autoComplete="new-password" required minLength={12} className={input} name="password"/></label>
        <label className="block">Confirm password<input type="password" autoComplete="new-password" required minLength={12} className={input} name="confirm"/></label>
        <button disabled={busy} className={primary}>{busy?"Checking DNS and creating…":"Create mailbox"}</button>
      </form>
      <a className={link} href="/mailboxes" onClick={()=>localStorage.setItem("mailbox_dns_tenant",tenant)}>Manage mailboxes</a>
    </div>}
    {error && <div role="alert" className="space-y-2 rounded-xl bg-amber-50 p-4 text-sm">{error} <a className={link} href="/domains">Domains</a> · <a className={link} href="/login?from=imail">Administrator sign-in</a></div>}
  </div>;
}
