"use client";

import { useEffect, useState } from "react";
import { Activity, RefreshCw, Search } from "lucide-react";
import { ControlShell } from "@/components/control-shell";
import { apiJson, PlatformApiError } from "@/lib/platform-api";

type Metric = { day: string; value: number };
type Domain = {
  domain: string; status: string; selector: string;
  spf: string; dkim: string; dmarc: string;
  gmail: { status: string; spam?: Metric; errors?: Metric; iprejects?: Metric };
};
type Report = {
  checked_at: string; domains: Domain[]; ip: string | null; spamcop: string; postmaster: string;
};

function review(row: Domain) {
  return row.status !== "verified" || row.spf !== "Published" || row.dkim !== "Matched" ||
    !["none", "reject", "quarantine"].includes(row.dmarc) ||
    (row.gmail.spam?.value ?? 0) >= 0.001 || (row.gmail.errors?.value ?? 0) > 0 ||
    (row.gmail.iprejects?.value ?? 0) > 0;
}

function Badge({ value }: { value: string }) {
  const good = ["Matched", "Published", "reject", "quarantine", "Not listed", "Connected"].includes(value);
  const tone = good ? "bg-emerald-100 text-emerald-900" :
    ["Unknown", "Inconclusive", "Disconnected", "Unavailable", "none"].includes(value)
      ? "bg-slate-100 text-slate-700" : "bg-amber-100 text-amber-950";
  return <span className={`inline-block rounded-full px-2 py-1 text-xs font-semibold ${tone}`}>
    {value === "none" ? "Monitor only" : value}
  </span>;
}

function Reading({ metric, percent = false }: { metric?: Metric; percent?: boolean }) {
  if (!metric) return <span className="text-slate-500">No data</span>;
  return <><strong className="tabular-nums">{percent
    ? metric.value.toLocaleString(undefined, { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 4 })
    : metric.value.toLocaleString()}</strong><time className="block text-xs text-slate-500">{metric.day}</time></>;
}

function DomainRow({ row }: { row: Domain }) {
  return <article className="grid grid-cols-2 gap-4 rounded-2xl bg-white p-5 shadow-sm sm:grid-cols-3 xl:grid-cols-[2fr_repeat(6,1fr)]">
    <div className="col-span-full min-w-0 xl:col-span-1">
      <h3 className="break-all font-bold">{row.domain}</h3>
      <p className="mt-1 text-xs text-slate-600">{row.status.replaceAll("_", " ")} · Gmail {row.gmail.status}</p>
    </div>
    {(["spf", "dkim", "dmarc"] as const).map(kind => <div key={kind}>
      <p className="mb-1 text-xs font-semibold uppercase text-slate-500">{kind}</p>
      <Badge value={row[kind]} />
      {kind === "dkim" && <p className="mt-1 break-all text-xs text-slate-500">Selector {row.selector}</p>}
    </div>)}
    <div><p className="mb-1 text-xs text-slate-600">Spam rate</p><Reading metric={row.gmail.spam} percent /></div>
    <div><p className="mb-1 text-xs text-slate-600">Delivery errors</p><Reading metric={row.gmail.errors} /></div>
    <div><p className="mb-1 text-xs text-slate-600">Low IP reputation rejects</p><Reading metric={row.gmail.iprejects} /></div>
  </article>;
}

export default function Deliverability() {
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  useEffect(() => {
    const controller = new AbortController();
    setReport(undefined);
    setError("");
    apiJson<Report>("/imail/deliverability", { signal: controller.signal, ttlMs: 0, force: true })
      .then(data => { if (!controller.signal.aborted) setReport(data); })
      .catch(reason => {
        if (controller.signal.aborted) return;
        setError(reason instanceof PlatformApiError && [401, 403].includes(reason.status)
          ? "Sign in with a platform owner account to view hosted domains."
          : "Unable to load deliverability data. Try refreshing.");
      });
    return () => controller.abort();
  }, [version]);

  const rows = report?.domains ?? [];
  const flagged = rows.filter(review);
  const missing = rows.filter(row => !row.gmail.spam || !row.gmail.errors || !row.gmail.iprejects);
  const visible = (filter === "review" ? flagged : filter === "missing" ? missing : rows)
    .filter(row => row.domain.toLowerCase().includes(search.toLowerCase().trim()));
  const loading = !report && !error;
  return <ControlShell title="Email deliverability" subtitle="iMail · Platform owner">
    <main className="space-y-5 text-sm text-slate-900">
      <section className="rounded-3xl bg-[#103d35] p-5 text-white sm:p-7">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div><h1 className="flex items-center gap-2 text-xl font-bold"><Activity /> Deliverability health</h1>
            <p role="status" className="mt-2 text-emerald-100">{report ? "Checked " + new Date(report.checked_at).toLocaleString() : loading ? "Checking DNS and sender signals…" : "Report unavailable"}</p>
          </div>
          <button disabled={loading} onClick={() => setVersion(v => v + 1)} className="flex items-center gap-2 rounded-full bg-emerald-100 px-4 py-2 font-bold text-emerald-950 disabled:opacity-60">
            <RefreshCw size={16} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
        </div>
        {report && <div className="mt-6 flex flex-wrap gap-x-10 gap-y-4">
          <div>Hosted domains<strong className="block text-3xl">{rows.length}</strong></div>
          <div>Needs review<strong className="block text-3xl">{flagged.length}</strong></div>
          <div>Shared IP reputation · SpamCop<p className="mt-1">{report.ip} <Badge value={report.spamcop} /></p></div>
          <div>Google Postmaster<p className="mt-1"><Badge value={report.postmaster} /></p></div>
        </div>}
      </section>
      {error && <p role="alert" className="rounded-xl bg-white p-5">{error} <a href="/login" className="underline">Platform sign-in</a></p>}
      {report && <>
        <section className="space-y-2 rounded-2xl bg-white p-5 leading-relaxed">
          <p><strong>DNS</strong> shows SPF publication, the active DKIM key match and the domain’s own DMARC policy. These checks cannot confirm message authentication. Unmanaged means no active iMail key is available for comparison.</p>
          <p><strong>IP reputation</strong> shows one shared blocklist signal. Gmail’s low IP reputation rejections are a subset of delivery errors for each domain and can include other sending IPs.</p>
          <p><strong>Gmail</strong> shows the latest reported day per metric over the previous 14 days. No data means unknown. Review includes DNS issues, inactive domains, spam rates ≥ 0.1% or any reported errors.</p>
          {report.postmaster !== "Connected" && <p className="font-semibold text-amber-900">Configure read-only Postmaster API access on the server to load Gmail metrics.</p>}
          <a className="inline-block font-bold text-emerald-800 underline" href="https://postmaster.google.com/" target="_blank" rel="noreferrer">Open Google Postmaster Tools ↗</a>
        </section>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex min-w-0 flex-1 items-center gap-2 rounded-xl bg-white p-3"><Search size={17} />
            <input aria-label="Search domains" placeholder="Search domains" className="min-w-0 flex-1" value={search} onChange={e => setSearch(e.target.value)} />
          </label>
          <select aria-label="Filter domains" value={filter} onChange={e => setFilter(e.target.value)} className="rounded-xl bg-white p-3">
            <option value="all">All domains ({rows.length})</option>
            <option value="review">Needs review ({flagged.length})</option>
            <option value="missing">Missing Gmail data ({missing.length})</option>
          </select>
        </div>
        <div className="space-y-3">
          {visible.map(row => <DomainRow row={row} key={row.domain} />)}
          {!visible.length && <p className="rounded-xl bg-white p-5">{rows.length ? "No domains match your filters." : "No mail-enabled domains found."}</p>}
        </div>
      </>}
    </main>
  </ControlShell>;
}
