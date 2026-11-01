"use client";

import { useEffect, useState } from "react";
import { capi, pct } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Badge, Empty, Loader, Panel, Stat } from "@/components/ui";

const LABEL: Record<string, string> = {
  revenue: "Revenue", revenue_growth: "Revenue growth YoY", revenue_growth_qoq: "Revenue growth QoQ", gross_margin: "Gross margin",
  operating_margin: "Operating margin", net_margin: "Net margin", net_income: "Net income", eps_diluted: "Diluted EPS",
  rnd_intensity: "R&D / revenue", capex: "Capex", capex_intensity: "Capex / revenue", operating_cash_flow: "Operating cash flow",
  fcf: "Free cash flow", fcf_margin: "FCF margin", inventory: "Inventory", deferred_revenue: "Deferred revenue",
  purchase_obligations: "Purchase obligations",
};
const RATIO = new Set(["revenue_growth", "revenue_growth_qoq", "gross_margin", "operating_margin", "net_margin", "rnd_intensity", "capex_intensity", "fcf_margin"]);

export function money(v: number | null | undefined, unit = "USD"): string {
  if (v == null) return "—";
  const cur = unit.split("/")[0];
  const sym = ({ USD: "$", EUR: "€", TWD: "NT$", JPY: "¥", KRW: "₩" } as Record<string, string>)[cur] ?? `${cur} `;
  const a = Math.abs(v);
  const s = a >= 1e12 ? `${(a / 1e12).toFixed(2)}T` : a >= 1e9 ? `${(a / 1e9).toFixed(1)}B` : a >= 1e6 ? `${(a / 1e6).toFixed(0)}M` : a.toFixed(2);
  return `${v < 0 ? "-" : ""}${sym}${s}`;
}
const cell = (m: string, v: number | null | undefined, unit: string) =>
  v == null ? "—" : RATIO.has(m) ? `${(v * 100).toFixed(1)}%` : m === "eps_diluted" ? v.toFixed(2) : money(v, unit);

/** Revenue bars with a YoY growth line on a second axis. */
function RevenueChart({ ends, rev, growth, unit }: { ends: string[]; rev: (number | null)[]; growth: (number | null)[]; unit: string }) {
  const W = 760, H = 210, pl = 54, pr = 46, pt = 12, pb = 26;
  const max = Math.max(...rev.map((x) => x ?? 0), 1);
  const gs = growth.filter((x): x is number => x != null);
  const gmax = Math.max(0.1, ...gs), gmin = Math.min(0, ...gs);
  const bw = (W - pl - pr) / ends.length;
  const y = (v: number) => H - pb - (v / max) * (H - pt - pb);
  const yg = (v: number) => H - pb - ((v - gmin) / (gmax - gmin || 1)) * (H - pt - pb);
  const pts = growth.map((g, i) => (g == null ? null : `${pl + bw * i + bw / 2},${yg(g)}`)).filter(Boolean).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-[210px] w-full" role="img" aria-label="Quarterly revenue and growth">
      {[0, 0.5, 1].map((t) => <g key={t}><line x1={pl} x2={W - pr} y1={y(max * t)} y2={y(max * t)} stroke="var(--line)" />
        <text x={pl - 6} y={y(max * t) + 3} fontSize="9.5" textAnchor="end" fill="var(--muted)">{money(max * t, unit)}</text></g>)}
      {rev.map((v, i) => v != null && <rect key={i} x={pl + bw * i + bw * 0.18} y={y(v)} width={bw * 0.64} height={H - pb - y(v)} rx={3} fill="var(--accent)" opacity={i === rev.length - 1 ? 1 : 0.55}><title>{ends[i]}: {money(v, unit)}</title></rect>)}
      <polyline points={pts} fill="none" stroke="var(--warn)" strokeWidth={2} />
      {growth.map((g, i) => g != null && <circle key={i} cx={pl + bw * i + bw / 2} cy={yg(g)} r={3} fill="var(--warn)"><title>{ends[i]}: {pct(g)} YoY</title></circle>)}
      {[gmin, gmax].map((g) => <text key={g} x={W - pr + 6} y={yg(g) + 3} fontSize="9.5" fill="var(--warn)">{pct(g, 0)}</text>)}
      {ends.map((e, i) => (i % Math.ceil(ends.length / 8) === 0 || i === ends.length - 1) &&
        <text key={e} x={pl + bw * i + bw / 2} y={H - 8} fontSize="9.5" textAnchor="middle" fill="var(--muted)">{e.slice(2, 7)}</text>)}
    </svg>
  );
}

function MarginChart({ ends, series }: { ends: string[]; series: [string, string, (number | null)[]][] }) {
  const W = 760, H = 150, pl = 40, pr = 12, pt = 10, pb = 22;
  const all = series.flatMap(([, , v]) => v.filter((x): x is number => x != null));
  const lo = Math.min(0, ...all), hi = Math.max(0.1, ...all);
  const x = (i: number) => pl + (i / Math.max(1, ends.length - 1)) * (W - pl - pr);
  const y = (v: number) => H - pb - ((v - lo) / (hi - lo || 1)) * (H - pt - pb);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-[150px] w-full" role="img" aria-label="Margins">
      {[lo, (lo + hi) / 2, hi].map((t) => <g key={t}><line x1={pl} x2={W - pr} y1={y(t)} y2={y(t)} stroke="var(--line)" />
        <text x={pl - 5} y={y(t) + 3} fontSize="9.5" textAnchor="end" fill="var(--muted)">{(t * 100).toFixed(0)}%</text></g>)}
      {series.map(([k, c, v]) => <polyline key={k} fill="none" stroke={c} strokeWidth={2}
        points={v.map((p, i) => (p == null ? null : `${x(i)},${y(p)}`)).filter(Boolean).join(" ")} />)}
    </svg>
  );
}

export function Financials({ ticker }: { ticker: string }) {
  const { open } = usePeek();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setD(null); capi(`/quant/${ticker}`).then(setD).catch((e) => setErr(String(e))); }, [ticker]);
  if (err) return <Panel><Empty>No reported financials for {ticker} yet (not an SEC quarterly filer, or not refreshed).</Empty></Panel>;
  if (!d) return <Loader />;
  const row = (m: string) => d.table.find((r: any) => r.metric === m)?.values.map((v: any) => v?.value ?? null) ?? [];
  const last = (m: string) => { const r = row(m); return r.length ? r[r.length - 1] : null; };
  const sn = d.snapshot ?? {};
  const cq = sn.consensus?.["0q"] ?? {}, c1q = sn.consensus?.["+1q"] ?? {}, cy = sn.consensus?.["0y"] ?? {}, c1y = sn.consensus?.["+1y"] ?? {};
  const cur = sn.fin_currency ?? d.unit;
  const recs = sn.recs ?? {};
  const nRecs = Object.values(recs).reduce((a: number, b: any) => a + Number(b), 0) as number;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        <Stat label="Revenue TTM" value={money(d.ttm_revenue, d.unit)} sub={d.source === "sec-xbrl" ? "SEC XBRL · primary" : "reported (market data)"} />
        <Stat label="Growth YoY" value={pct(last("revenue_growth"))} sub={`latest quarter ${d.ends.at(-1)}`} />
        <Stat label="Gross margin" value={last("gross_margin") != null ? `${(last("gross_margin") * 100).toFixed(1)}%` : "—"} />
        <Stat label="Operating margin" value={last("operating_margin") != null ? `${(last("operating_margin") * 100).toFixed(1)}%` : "—"} />
        <Stat label="Forward P/E" value={sn.pe_forward ? `${sn.pe_forward.toFixed(1)}x` : "—"} sub={sn.ev_sales ? `EV/sales ${sn.ev_sales.toFixed(1)}x` : undefined} />
        <Stat label="Target upside" value={pct(sn.target_upside)} sub={sn.n_analysts ? `${sn.n_analysts} analysts` : undefined} />
        <Stat label="Next earnings" value={sn.next_earnings ?? "—"} />
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <Panel title={<span>Revenue by quarter <span className="normal-case tracking-normal text-[var(--warn)]">· YoY growth</span></span>}>
          <RevenueChart ends={d.ends} rev={row("revenue")} growth={row("revenue_growth")} unit={d.unit} />
          <div className="mt-2 flex gap-4 text-2xs text-fg-2">
            {[["Gross", "var(--accent)"], ["Operating", "var(--good)"], ["FCF", "var(--s7)"]].map(([l, c]) => <span key={l}><span className="mr-1 inline-block h-2 w-3 rounded-sm" style={{ background: c }} />{l} margin</span>)}</div>
          <MarginChart ends={d.ends} series={[["gm", "var(--accent)", row("gross_margin")], ["om", "var(--good)", row("operating_margin")], ["fcf", "var(--s7)", row("fcf_margin")]]} />
        </Panel>
        <Panel title="What the market expects">
          {!sn.consensus ? <p className="text-sm text-muted">No consensus data.</p> : (
            <div className="space-y-3 text-sm">
              <table className="w-full"><thead><tr className="text-left text-2xs text-muted"><th className="py-1">Period</th><th className="text-right">Revenue</th><th className="text-right">Growth</th><th className="text-right">EPS</th></tr></thead>
                <tbody>{[["This quarter", cq], ["Next quarter", c1q], ["This year", cy], ["Next year", c1y]].map(([l, c]: any) => (
                  <tr key={l} className="border-t border-line"><td className="py-1.5">{l}</td>
                    <td className="num text-right" title={c.revenue_low ? `${money(c.revenue_low, cur)} – ${money(c.revenue_high, cur)}` : ""}>{money(c.revenue_avg, cur)}</td>
                    <td className="num text-right">{pct(c.revenue_growth)}</td><td className="num text-right">{c.eps_avg?.toFixed(2) ?? "—"}</td></tr>))}</tbody></table>
              <div className="flex flex-wrap gap-4">
                <span>EPS revisions (this year): <b className={`num ${cy.eps_rev_30d > 0 ? "text-up" : cy.eps_rev_30d < 0 ? "text-down" : ""}`}>{pct(cy.eps_rev_30d)}</b> 30d · <b className="num">{pct(cy.eps_rev_90d)}</b> 90d</span>
              </div>
              {sn.target_mean && sn.price && (
                <div><div className="mb-1 text-2xs text-muted">Price {sn.price.toFixed(2)} vs targets (low · mean · high)</div>
                  <div className="relative h-2 rounded-full bg-panel-3">
                    {(() => { const lo = Math.min(sn.target_low, sn.price), hi = Math.max(sn.target_high, sn.price); const x = (v: number) => `${((v - lo) / (hi - lo || 1)) * 100}%`;
                      return <><span className="absolute inset-y-0 rounded-full bg-[var(--accent-soft)]" style={{ left: x(sn.target_low), right: `calc(100% - ${x(sn.target_high)})` }} />
                        <span className="absolute -top-1 h-4 w-[2px] bg-accent" style={{ left: x(sn.target_mean) }} title={`mean ${sn.target_mean}`} />
                        <span className="absolute -top-1.5 h-5 w-[3px] rounded bg-fg" style={{ left: x(sn.price) }} title={`price ${sn.price}`} /></>; })()}
                  </div>
                  <div className="num mt-1 flex justify-between text-2xs text-muted"><span>{sn.target_low}</span><span>mean {sn.target_mean?.toFixed(0)}</span><span>{sn.target_high}</span></div></div>)}
              {nRecs > 0 && (
                <div><div className="mb-1 text-2xs text-muted">Analyst ratings ({nRecs})</div>
                  <div className="flex h-3 overflow-hidden rounded-md">{[["strongBuy", "var(--up)"], ["buy", "color-mix(in srgb, var(--up) 55%, transparent)"], ["hold", "var(--line-3)"], ["sell", "color-mix(in srgb, var(--down) 55%, transparent)"], ["strongSell", "var(--down)"]].map(([k, c]) =>
                    recs[k] ? <span key={k} style={{ width: `${(recs[k] / nRecs) * 100}%`, background: c }} title={`${k}: ${recs[k]}`} /> : null)}</div></div>)}
              {sn.surprises?.length > 0 && (
                <div><div className="mb-1 text-2xs text-muted">EPS surprise history</div>
                  <div className="flex items-end gap-1.5">{sn.surprises.map((x: any) => (
                    <div key={x.quarter} className="text-center"><div className="num text-2xs" style={{ color: x.surprise >= 0 ? "var(--up)" : "var(--down)" }}>{pct(x.surprise)}</div>
                      <div className="num text-[10px] text-muted">{x.quarter.slice(2, 7)}</div></div>))}</div></div>)}
              <p className="text-2xs text-muted">Market data (tier B), not a primary record · {sn.day}</p>
            </div>)}
        </Panel>
      </div>
      <Panel title={<span>Reported quarters <span className="normal-case tracking-normal text-muted">· click a number for its receipt</span></span>} pad={false}
        right={<Badge v={d.source === "sec-xbrl" ? "SEC XBRL · verified" : "market data"} tone={d.source === "sec-xbrl" ? "positive" : "neutral"} />}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-sm">
            <thead><tr className="border-b border-line text-muted"><th className="px-3 py-2 text-left font-medium">Metric</th>
              {d.ends.map((e: string, i: number) => <th key={e} className="num px-2 py-2 text-right font-medium">{e.slice(0, 7)}<div className="text-[10px]">{d.fiscal[i]?.replace("None", "") ?? ""}</div></th>)}</tr></thead>
            <tbody>{d.table.map((r: any) => (
              <tr key={r.metric} className="border-b border-line last:border-0 hover:bg-hover">
                <td className="px-3 py-1.5 text-fg-2">{LABEL[r.metric] ?? r.metric}</td>
                {r.values.map((v: any, i: number) => (
                  <td key={i} className={`num px-2 py-1.5 text-right ${r.metric.includes("growth") && v?.value != null ? (v.value >= 0 ? "text-up" : "text-down") : ""}`}>
                    {v?.claim_id ? <button onClick={() => open(`claim:${v.claim_id}`)} className="hover:underline">{cell(r.metric, v.value, d.unit)}</button> : cell(r.metric, v?.value, d.unit)}
                  </td>))}
              </tr>))}</tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
