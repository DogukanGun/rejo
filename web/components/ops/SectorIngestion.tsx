"use client";

import { useEffect, useState } from "react";
import { capi, usd } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";

/** Ingestion by sector lane over the last 24 hours, so no industry silently starves. */
export function SectorIngestion() {
  const [d, setD] = useState<any>(null);
  const [r, setR] = useState<any>(null);
  const load = () => { capi("/ops/sectors?lens=all").then(setD).catch(() => {}); capi("/supply/status/all").then(setR).catch(() => {}); };
  useEffect(() => { load(); }, []);
  useLiveRefresh(["item.new", "claim.new", "supply.researched"], load, 5000);
  if (!d) return null;
  return (
    <div className="p-6">
      <div className="flex items-baseline gap-3 border-b-2 border-b-fg pb-1.5">
        <h2 className="headline text-2xl">Ingestion by sector · 24 hours</h2>
        <span className="num ml-auto text-sm text-fg-2">LLM spend today {usd(d.llm_usd_today)} of ${d.llm_budget ?? 15}</span></div>
      <table className="w-full text-sm">
        <thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
          <th className="py-1.5 font-[600]">Lane</th><th className="text-right font-[600]">Fetched</th><th className="text-right font-[600]">Extracted</th>
          <th className="text-right font-[600]">Waiting</th><th className="text-right font-[600]">Claims</th><th className="text-right font-[600]">Act / investigate</th></tr></thead>
        <tbody>{d.lanes.map((r: any) => (
          <tr key={r.lane} className="border-b border-line"><td className="py-1.5 font-[600]">{r.lane}</td>
            <td className="num text-right">{r.fetched}</td><td className="num text-right">{r.extracted}</td>
            <td className="num text-right text-muted">{r.pending}</td><td className="num text-right">{r.claims}</td>
            <td className="num text-right font-[600]">{r.strong}</td></tr>))}</tbody>
      </table>
      {r && (<>
        <div className="mt-8 flex items-baseline gap-3 border-b-2 border-b-fg pb-1.5">
          <h2 className="headline text-2xl">Supply-chain research</h2>
          <span className="num ml-auto text-sm text-fg-2">{usd(r.research_usd_today)} of ${r.research_budget} today</span></div>
        <div className="mt-3 grid grid-cols-2 gap-6 md:grid-cols-4">
          <div><div className="kicker quiet">Companies researched</div><div className="headline num text-3xl">{r.companies_done} <span className="text-lg text-muted">/ {r.companies_total}</span></div>
            <div className="mt-1 h-1.5 bg-panel-3"><div className="h-1.5 bg-accent" style={{ width: `${(r.companies_done / Math.max(1, r.companies_total)) * 100}%` }} /></div></div>
          <div><div className="kicker quiet">Suppliers known</div><div className="headline num text-3xl">{r.suppliers_known}</div></div>
          <div><div className="kicker quiet">Relations</div><div className="num text-sm">{r.relations.verified ?? 0} verified · {r.relations.cited ?? 0} cited · {r.relations.unverified ?? 0} unverified</div></div>
          <div><div className="kicker quiet">Failed (7 days)</div><div className="headline num text-3xl">{r.failed_7d}</div></div>
        </div></>)}
    </div>
  );
}
