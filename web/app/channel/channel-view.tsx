"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { fmtDate, pct } from "@/lib/api";
import { Logo, SECTOR, SectorChip } from "@/components/brand";
import { money } from "@/components/channel/ChannelCheck";
import { Chip, Empty, PageHead } from "@/components/ui";

const isGap = (r: any) => r.status === "ok" && r.z != null && Math.abs(r.z) >= 1.5 && (r.backtest?.beats_naive ?? 0) >= 0.6;

/** Every company's chain-implied quarter against consensus, biggest disagreements first. */
export function ChannelView({ initial }: { initial: any }) {
  const [only, setOnly] = useState<"gaps" | "ok" | "all">("ok");
  const [sector, setSector] = useState("");
  const rows = useMemo(() => (initial.items as any[]).filter((r) =>
    (only === "all" || (only === "ok" ? r.status === "ok" : isGap(r)))
    && (!sector || r.sector === sector)), [initial, only, sector]);
  const tr = initial.track_record ?? {};
  const c = initial.counts ?? {};
  const lead = rows.filter((r) => isGap(r) && !r.backtest?.caution).slice(0, 3);

  return (
    <div className="mx-auto max-w-[1400px] space-y-6 px-8 py-7">
      <PageHead eyebrow="Chain · channel checks" title="What the supply chain says about next quarter"
        subtitle="For every company, its customers' capex, its suppliers' sales and its peers' prints are turned into an estimate of next quarter's revenue — each driver kept only if it beat a naive forecast out of sample — and set against Wall Street's number." />

      <div className="grid gap-6 md:grid-cols-4">
        <div className="border-t-2 border-t-fg pt-2"><div className="kicker quiet">Companies with a chain signal</div><div className="headline num text-[40px]">{c.ok ?? 0}</div>
          <div className="text-xs text-muted">{c.no_signal ?? 0} more tested, no driver beat naive</div></div>
        <div className="border-t-2 border-t-fg pt-2"><div className="kicker quiet">Variant gaps</div><div className="headline num text-[40px]">{(initial.items as any[]).filter(isGap).length}</div>
          <div className="text-xs text-muted">chain vs consensus ≥ 1.5× the model's error, and it beat naive in ≥ 60% of past quarters</div></div>
        <div className="border-t-2 border-t-fg pt-2"><div className="kicker quiet">Scored quarters</div><div className="headline num text-[40px]">{tr.n ?? 0}</div>
          <div className="text-xs text-muted">{tr.n ? `mean error ${(tr.mae * 100).toFixed(1)}% of revenue` : "the track record starts as quarters are reported"}</div></div>
        <div className="border-t-2 border-t-fg pt-2"><div className="kicker quiet">Closer than consensus</div><div className="headline num text-[40px]">{tr.closer_than_consensus != null ? `${Math.round(tr.closer_than_consensus * 100)}%` : "—"}</div>
          <div className="text-xs text-muted">of scored quarters</div></div>
      </div>

      {lead.length > 0 && (
        <div className="grid gap-6 border-y-2 border-y-fg py-5 md:grid-cols-3">
          {lead.map((r) => (
            <Link key={r.entity_id} href={`/companies/${r.entity_id}?tab=channel`} className="group">
              <div className="flex items-center gap-2"><Logo id={r.entity_id} size={26} radius={2} name={r.ticker} /><span className="kicker">{r.ticker} · {r.quarter}</span></div>
              <div className="headline mt-1.5 text-2xl leading-tight group-hover:underline">
                The chain implies {r.name} revenue <em>{pct(r.gap)}</em> {r.gap > 0 ? "above" : "below"} consensus</div>
              <div className="num mt-1 text-sm text-fg-2">{money(r.implied)} vs {money(r.consensus)} · {r.z > 0 ? "+" : ""}{r.z.toFixed(1)}× error{r.next_earnings ? ` · reports ${fmtDate(r.next_earnings)}` : ""}</div>
            </Link>))}
        </div>)}

      <div className="flex flex-wrap items-center gap-2">
        <Chip active={only === "gaps"} onClick={() => setOnly("gaps")}>Variant gaps</Chip>
        <Chip active={only === "ok"} onClick={() => setOnly("ok")}>All with a signal</Chip>
        <Chip active={only === "all"} onClick={() => setOnly("all")}>Everything tested</Chip>
        <select value={sector} onChange={(e) => setSector(e.target.value)} className="ml-2 h-7 rounded-sm border border-line-2 bg-panel px-2 text-sm" aria-label="Sector">
          <option value="">All sectors</option>{Object.keys(SECTOR).map((k) => <option key={k}>{k}</option>)}</select>
        <span className="ml-auto text-xs text-muted">{rows.length} companies</span>
      </div>

      {rows.length === 0 ? <Empty>No channel checks match.</Empty> : (
        <table className="w-full text-sm">
          <thead><tr className="border-b-2 border-b-fg text-left text-2xs uppercase tracking-[.08em] text-muted">
            <th className="py-2 font-[600]">Company</th><th className="font-[600]">Quarter</th><th className="text-right font-[600]">Chain-implied</th>
            <th className="text-right font-[600]">Consensus</th><th className="text-right font-[600]">Gap</th><th className="text-right font-[600]">z</th>
            <th className="text-right font-[600]">Drivers</th><th className="text-right font-[600]">Beat naive</th><th className="text-right font-[600]">Reports</th></tr></thead>
          <tbody>{rows.map((r) => {
            const used = (r.drivers ?? []).filter((d: any) => d.pred_growth != null);
            return (
              <tr key={r.entity_id} className="border-b border-line hover:bg-hover">
                <td className="py-2"><Link href={`/companies/${r.entity_id}?tab=channel`} className="flex items-center gap-2.5">
                  <Logo id={r.entity_id} size={26} radius={2} name={r.ticker} />
                  <span><span className="font-[600]">{r.name}</span> <span className="mono text-muted">{r.ticker}</span>
                    <span className="block"><SectorChip sector={r.sector} href={false} /></span></span></Link></td>
                <td className="num">{r.quarter}</td>
                <td className="num text-right font-[600]">{r.status === "ok" ? money(r.implied) : <span className="font-normal text-muted">no signal</span>}</td>
                <td className="num text-right">{money(r.consensus)}</td>
                <td className={`num text-right font-[600] ${r.gap > 0 ? "text-up" : r.gap < 0 ? "text-down" : ""}`}>{r.gap != null ? pct(r.gap) : "—"}</td>
                <td className={`num text-right ${isGap(r) ? "font-[700] text-accent-ink" : "text-muted"}`}>{r.z != null ? r.z.toFixed(1) : "—"}{r.backtest?.caution && <span title={r.backtest.caution} className="ml-1 text-[var(--warn)]">⚠</span>}</td>
                <td className="text-right text-xs text-fg-2">{used.slice(0, 3).map((d: any) => d.ticker).join(", ")}{used.length > 3 ? ` +${used.length - 3}` : ""}</td>
                <td className="num text-right">{r.backtest?.beats_naive != null ? `${Math.round(r.backtest.beats_naive * 100)}%` : "—"}</td>
                <td className="num text-right text-fg-2">{r.next_earnings ? fmtDate(r.next_earnings) : "—"}</td>
              </tr>);
          })}</tbody>
        </table>)}
    </div>
  );
}
