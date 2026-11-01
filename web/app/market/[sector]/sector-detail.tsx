"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Chg, CompanyTag, Logo, Spark } from "@/components/brand";
import { Badge, Panel } from "@/components/ui";

export function SectorDetail({ sector, rows, claims, theses }: { sector: string; rows: any[]; claims: any[]; theses: any[] }) {
  const { open } = usePeek();
  const [sort, setSort] = useState<[string, number]>(["market_cap", -1]);
  const [spark, setSpark] = useState<Record<string, number[]>>({});
  const ids = useMemo(() => new Set(rows.map((r) => r.id)), [rows]);
  useEffect(() => {
    const tks = rows.slice(0, 120).map((r) => r.ticker).join(",");
    if (tks) capi(`/spark?tickers=${encodeURIComponent(tks)}&days=90`).then(setSpark).catch(() => {});
  }, [rows]);
  const list = [...rows].sort((a, b) => { const x = a[sort[0]], y = b[sort[0]]; if (x == null) return 1; if (y == null) return -1; return (x < y ? -1 : 1) * sort[1]; });
  const movers = [...rows].filter((r) => r.d1 != null).sort((a, b) => Math.abs(b.d1) - Math.abs(a.d1)).slice(0, 6);
  const sectorTheses = theses.filter((t) => t.status !== "failed" && t.status !== "killed" && (t.entity_ids ?? []).some((e: number) => ids.has(e)));
  const th = (k: string, l: string) => (
    <th className="cursor-pointer px-2 py-2 text-right font-medium hover:text-fg" onClick={() => setSort(([kk, d]) => [k, kk === k ? -d : -1])}>{l}{sort[0] === k ? (sort[1] < 0 ? " ↓" : " ↑") : ""}</th>);

  return (
    <div className="mx-auto max-w-[1800px] space-y-4 px-7 pb-8">
      <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">{movers.map((r) => (
        <Link key={r.id} href={`/companies/${r.id}`} className="card card-hover flex items-center gap-2.5 p-3">
          <Logo id={r.id} size={34} name={r.name} />
          <span className="min-w-0 flex-1"><span className="block truncate text-base font-[650]">{r.ticker}</span>
            <span className="block truncate text-2xs text-muted">{r.name}</span></span>
          <Chg v={r.d1} className="text-base" />
        </Link>))}</div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Panel title={`${rows.length} companies`} pad={false}>
          <div className="max-h-[640px] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-panel"><tr className="border-b border-line text-muted">
                <th className="px-3 py-2 text-left font-medium">Company</th><th className="px-2 py-2 text-left font-medium">3 months</th>
                {th("d1", "1D")}{th("m1", "1M")}{th("ytd", "YTD")}{th("revenue_growth", "Rev growth")}{th("evidence", "Signals 7d")}{th("market_cap", "Mkt cap")}
              </tr></thead>
              <tbody>{list.map((r) => (
                <tr key={r.id} className="border-b border-line last:border-0 hover:bg-hover">
                  <td className="max-w-[260px] px-3 py-1.5"><CompanyTag id={r.id} name={r.name} ticker={r.ticker} /></td>
                  <td className="px-2"><Spark values={spark[r.ticker]} /></td>
                  <td className="px-2 text-right"><Chg v={r.d1} /></td><td className="px-2 text-right"><Chg v={r.m1} /></td>
                  <td className="px-2 text-right"><Chg v={r.ytd} digits={0} /></td>
                  <td className="px-2 text-right"><Chg v={r.revenue_growth} digits={0} /></td>
                  <td className="num px-2 text-right">{r.evidence || "—"}</td>
                  <td className="num px-2 text-right text-fg-2">{r.market_cap ? (r.market_cap >= 1e12 ? `${(r.market_cap / 1e12).toFixed(2)}T` : `${(r.market_cap / 1e9).toFixed(0)}B`) : "—"}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </Panel>
        <div className="space-y-4">
          <Panel title="Live theses in this sector" pad={false}>
            {sectorTheses.length === 0 ? <p className="px-4 py-3 text-sm text-muted">None yet. The idea engine writes one once a company here has enough independent evidence.</p> : (
              <ul className="divide-y divide-line">{sectorTheses.slice(0, 8).map((t) => (
                <li key={t.id}><Link href={`/theses/${t.id}?tab=belief`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-hover">
                  <span className="num w-10 text-md font-[650]">{t.p != null ? `${Math.round(t.p * 100)}%` : "—"}</span>
                  <span className="min-w-0 flex-1 truncate text-sm">{t.title}</span><Badge v={t.status} /></Link></li>))}</ul>)}
          </Panel>
          <Panel title="Latest signals" pad={false}>
            {claims.length === 0 ? <p className="px-4 py-3 text-sm text-muted">No act/investigate evidence yet for this sector.</p> : (
              <ul className="max-h-[440px] divide-y divide-line overflow-auto">{claims.map((c) => (
                <li key={c.id}><button onClick={() => open(`claim:${c.id}`)} className="flex w-full gap-2.5 px-4 py-2.5 text-left hover:bg-hover">
                  {c.entity_ids?.[0] ? <Logo id={c.entity_ids[0]} size={24} name={c.entities?.[0]} /> : <Logo id={c.source.id} kind="source" size={24} name={c.source.name} />}
                  <span className="min-w-0"><span className="block text-sm leading-snug">{c.text}</span>
                    <span className="text-2xs text-muted">{c.source.name} · {fmtDate(c.as_of)}</span></span>
                </button></li>))}</ul>)}
          </Panel>
        </div>
      </div>
    </div>
  );
}
