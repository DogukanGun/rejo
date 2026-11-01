"use client";

import { LinkQuality } from "@/components/supply/LinkQuality";
import Link from "next/link";
import { Fragment, useEffect, useMemo, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { Logo } from "@/components/brand";
import { Badge, Button, Chip, Empty, Loader } from "@/components/ui";
import { SupplyWeb, catColor } from "@/components/supply/SupplyWeb";
import { useLiveRefresh } from "@/components/live/LiveProvider";

const STATUS: Record<string, [string, string]> = {
  verified: ["verified", "positive"], cited: ["cited", "neutral"], unverified: ["unverified", "warning"],
};
const KIND: Record<string, string> = { filing: "10-K", supplier_list: "own list", customs: "import records", press: "press release",
  news: "news", sustainability: "ESG report", web: "web" };

/** Suppliers & customers of one company: the researched web, with every receipt. */
export function SupplyTab({ entityId, name }: { entityId: number; name: string }) {
  const [d, setD] = useState<any>(null);
  const [cat, setCat] = useState("");
  const [status, setStatus] = useState("live");
  const [country, setCountry] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => capi(`/supply/${entityId}`).then(setD).catch(() => setD({ suppliers: [], customers: [], tier2: [], shared: [], summary: {}, runs: [] }));
  useEffect(() => { load(); }, [entityId]); // eslint-disable-line react-hooks/exhaustive-deps
  useLiveRefresh(["supply.researched"], load, 1000);

  const rows = useMemo(() => (d?.suppliers ?? []).filter((r: any) =>
    (status === "all" || (status === "live" ? r.status !== "unverified" : r.status === status))
    && (!cat || r.category === cat) && (!country || (r.country ?? "unknown") === country)
    && (!q || `${r.name} ${r.what ?? ""}`.toLowerCase().includes(q.toLowerCase()))), [d, cat, status, country, q]);
  if (!d) return <Loader />;
  const sm = d.summary ?? {};
  const research = async () => { setBusy(true); await capi(`/supply/${entityId}/research`, { method: "POST" }); setTimeout(() => { load(); setBusy(false); }, 4000); };
  const lastRun = d.runs?.[0];

  if (!d.suppliers.length && !d.customers.length) return (
    <div className="space-y-3"><Empty>{d.running || busy ? "Researching this company's suppliers… (2–4 minutes)" : "Not researched yet. rejo is working through all 607 companies."}</Empty>
      <div className="text-center"><Button kind="primary" onClick={research} disabled={busy || d.running}>Research the supply chain now</Button></div></div>);

  return (
    <div className="space-y-7">
      <section className="border-b-2 border-b-fg pb-4">
        <div className="kicker">Suppliers &amp; customers · deep research</div>
        <h2 className="headline mt-1 text-[34px] leading-tight">
          {name}: <em>{sm.suppliers}</em> suppliers across {sm.categories?.length ?? 0} categories in {sm.countries?.filter((c: any) => c[0] !== "unknown").length ?? 0} countries</h2>
        <p className="mt-1 text-md text-fg-2">
          {sm.verified} verified on pages rejo opened itself · {sm.cited} cited by search (page not opened) · {sm.private} private or non-covered companies
          · {sm.customers} named customers · {sm.tier2} second-tier suppliers{sm.sole ? ` · ${sm.sole} sole-source` : ""}.
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-muted">
          {lastRun && <span>Last research {fmtDate(lastRun.finished_at ?? lastRun.started_at)} · ${Number(lastRun.usd).toFixed(2)}</span>}
          <button onClick={research} disabled={busy || d.running} className="text-accent-ink hover:underline">{busy || d.running ? "Researching…" : "Research again"}</button>
        </div>
      </section>

      <div className="grid gap-8 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <section>
          <SupplyWeb center={{ id: entityId, name }} suppliers={d.suppliers} customers={d.customers} tier2={d.tier2}
            onPick={(id) => { window.location.href = `/companies/${id}?tab=supply`; }} />
          <div className="mt-2 flex flex-wrap gap-3 text-2xs text-fg-2">
            {(sm.categories ?? []).map(([c, n]: [string, number]) => <span key={c}><span className="mr-1 inline-block h-2 w-2" style={{ background: catColor(c) }} />{c} {n}</span>)}
            <span>· hollow = private / not covered · dashed = cited, not opened · outer ring = second tier · right = customers</span>
          </div>
        </section>
        <div className="space-y-7">
          <section>
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Where the supply base is</h3>
            <ul className="space-y-1">{(sm.countries ?? []).slice(0, 10).map(([c, n]: [string, number]) => (
              <li key={c}><button onClick={() => setCountry(country === c ? "" : c)} className="flex w-full items-center gap-2 text-sm hover:text-accent-ink">
                <span className="w-32 truncate text-left">{c}</span>
                <span className="h-2 bg-accent" style={{ width: `${(n / Math.max(1, sm.suppliers)) * 100}%`, opacity: country && country !== c ? 0.3 : 1 }} />
                <span className="num text-xs text-muted">{n}</span></button></li>))}</ul>
          </section>
          <section>
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Customers</h3>
            {!d.customers.length ? <p className="text-sm text-muted">No named customers found.</p> : (
              <ul className="divide-y divide-line">{d.customers.slice(0, 12).map((c: any) => (
                <li key={c.id} className="flex items-center gap-2 py-1.5 text-sm">
                  <Logo id={c.entity_id} size={20} radius={2} name={c.name} />
                  <Link href={`/companies/${c.entity_id}?tab=supply`} className="font-[600] hover:underline">{c.name}</Link>
                  <span className="truncate text-fg-2">{c.what}</span>
                  {c.share && <span className="num ml-auto font-[650]">{Math.round(c.share * 100)}%</span>}</li>))}</ul>)}
          </section>
          <section>
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Suppliers shared with other companies</h3>
            {!d.shared.length ? <p className="text-sm text-muted">None found yet; this grows as more companies are researched.</p> : (
              <ul className="divide-y divide-line">{d.shared.slice(0, 10).map((x: any) => (
                <li key={x.entity_id} className="flex items-center gap-2 py-1.5 text-sm">
                  <Link href={`/companies/${x.entity_id}?tab=supply`} className="font-[600] hover:underline">{x.name}</Link>
                  <span className="ml-auto text-xs text-fg-2">also supplies {(x.tickers ?? []).slice(0, 5).join(", ")}</span></li>))}</ul>)}
          </section>
        </div>
      </div>

      <section>
        <div className="flex flex-wrap items-center gap-2 border-b-2 border-b-fg pb-2">
          <h3 className="kicker !text-fg">Every supplier, with receipts</h3>
          <span className="ml-3 flex gap-1">{[["live", "Verified + cited"], ["verified", "Verified only"], ["all", "All"]].map(([k, l]) =>
            <Chip key={k} active={status === k} onClick={() => setStatus(k)}>{l}</Chip>)}</span>
          <select value={cat} onChange={(e) => setCat(e.target.value)} className="h-7 rounded-sm border border-line-2 bg-panel px-2 text-xs" aria-label="Category">
            <option value="">All categories</option>{(sm.categories ?? []).map(([c]: [string]) => <option key={c}>{c}</option>)}</select>
          {country && <Chip active onClick={() => setCountry("")}>{country} ✕</Chip>}
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a supplier…" className="ml-auto h-7 w-52 rounded-sm border border-line-2 bg-panel px-2 text-sm" />
          <span className="num text-xs text-muted">{rows.length}</span>
        </div>
        <table className="w-full text-sm">
          <thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
            <th className="py-1.5 font-[600]">Supplier</th><th className="font-[600]">What</th><th className="font-[600]">Category</th>
            <th className="font-[600]">Country</th><th className="font-[600]">Importance</th><th className="font-[600]">Source</th><th className="font-[600]">Status</th></tr></thead>
          <tbody>{rows.slice(0, 400).map((r: any) => (<Fragment key={r.id}>
            <tr key={r.id} onClick={() => setOpen(open === r.id ? null : r.id)} className="cursor-pointer border-b border-line hover:bg-hover">
              <td className="py-1.5"><span className="flex items-center gap-2">
                {r.in_universe ? <Logo id={r.entity_id} size={20} radius={2} name={r.name} /> : <span className="inline-block h-5 w-5 rounded-sm border border-line-3" />}
                <Link href={`/companies/${r.entity_id}?tab=supply`} onClick={(e) => e.stopPropagation()} className="font-[600] hover:underline">{r.name}</Link>
                {r.ticker && <span className="mono text-2xs text-muted">{r.ticker}</span>}</span></td>
              <td className="max-w-[280px] truncate text-fg-2" title={r.what ?? ""}>{r.what ?? "—"}</td>
              <td><span className="mr-1 inline-block h-2 w-2" style={{ background: catColor(r.category) }} />{r.category}</td>
              <td className="text-fg-2">{r.country ?? "—"}</td>
              <td className="text-fg-2">{r.importance !== "unknown" ? r.importance : "—"}{r.share ? ` · ${Math.round(r.share * 100)}%` : ""}{r.shipments ? ` · ${r.shipments} shipments` : ""}</td>
              <td className="text-xs text-fg-2">{r.sources.map((k: string) => KIND[k] ?? k).join(", ")}</td>
              <td><Badge v={STATUS[r.status]?.[0] ?? r.status} tone={(STATUS[r.status]?.[1] ?? "neutral") as any} /></td>
            </tr>
            {open === r.id && <tr key={`${r.id}x`} className="border-b border-line bg-panel-2"><td colSpan={7} className="px-3 py-2">
              <div className="mb-2"><LinkQuality disclosure={r.disclosure} status={r.status} sourceDate={r.source_date} lastVerified={r.last_verified} />
                {(r.effective_from || r.effective_to) && <span className="ml-2 text-2xs text-fg-2">effective {r.effective_from ?? "?"} – {r.effective_to ?? "open"}</span>}</div>
              <ul className="space-y-1.5">{r.evidence.map((ev: any, i: number) => (
                <li key={i} className="text-sm"><span className="kicker quiet mr-2">{KIND[ev.source_kind] ?? ev.source_kind}</span>
                  {ev.disclosure && <span className="mr-2 text-2xs text-muted">{ev.disclosure === "direct" ? "the buyer's own document" : ev.disclosure === "reverse" ? "the supplier's own document" : "third-party document"}</span>}
                  {ev.verified ? <span className="text-up">verified on the page</span> : ev.cited ? <span className="text-muted">cited by search; rejo could not open the page</span> : <span className="text-[var(--warn)]">name not found on the page</span>}
                  <span className="block text-fg-2">“{ev.quote}”</span>
                  {ev.snippet && ev.verified && <span className="block text-2xs text-muted">on page: {ev.snippet}</span>}
                  <a href={ev.url} target="_blank" rel="noreferrer" className="break-all text-2xs text-accent-ink hover:underline">{ev.url}</a></li>))}</ul>
            </td></tr>}
          </Fragment>))}</tbody>
        </table>
        {rows.length > 400 && <p className="mt-1 text-xs text-muted">Showing 400 of {rows.length}; filter to narrow.</p>}
      </section>

      {d.tier2.length > 0 && (
        <section>
          <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Second tier · suppliers of its suppliers</h3>
          <div className="grid gap-x-8 gap-y-1 md:grid-cols-2 xl:grid-cols-3">{d.tier2.slice(0, 90).map((t: any, i: number) => (
            <div key={i} className="truncate text-sm"><span className="text-fg-2">{t.via_name} ←</span>{" "}
              <Link href={`/companies/${t.entity_id}?tab=supply`} className="font-[600] hover:underline">{t.name}</Link>
              {t.what && <span className="text-muted"> · {t.what}</span>}</div>))}</div>
        </section>)}
    </div>
  );
}
