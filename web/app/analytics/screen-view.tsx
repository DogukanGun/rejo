"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { capi, pct } from "@/lib/api";
import { Logo, Spark } from "@/components/brand";
import { money } from "@/components/quant/Financials";
import { Chip, PageHead, Panel } from "@/components/ui";

type Col = { key: string; label: string; fmt: (v: any) => string; good?: 1 | -1; tip?: string };
const P = (v: any) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);
const PP = (v: any) => (v == null ? "—" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}pp`);
const X = (v: any) => (v == null ? "—" : `${v.toFixed(1)}x`);
const Z = (v: any) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}`);

const GROUPS: Record<string, Col[]> = {
  Factors: [
    { key: "f_growth", label: "Growth", fmt: Z, good: 1, tip: "z-score of YoY revenue growth and its acceleration" },
    { key: "f_quality", label: "Quality", fmt: Z, good: 1, tip: "z-score of gross margin, its YoY change, operating margin" },
    { key: "f_expectations", label: "Expectations", fmt: Z, good: 1, tip: "z-score of EPS revisions (30/90d) and last surprise" },
    { key: "f_value", label: "Value", fmt: Z, good: 1, tip: "inverse z-score of forward P/E and EV/sales" },
  ],
  Fundamentals: [
    { key: "revenue_growth", label: "Rev growth YoY", fmt: (v) => pct(v), good: 1 },
    { key: "growth_accel", label: "Accel", fmt: PP, good: 1, tip: "change in YoY growth vs prior quarter" },
    { key: "gross_margin", label: "Gross mgn", fmt: P, good: 1 },
    { key: "gm_change_yoy", label: "GM Δ YoY", fmt: PP, good: 1 },
    { key: "operating_margin", label: "Op mgn", fmt: P, good: 1 },
    { key: "capex_intensity", label: "Capex/rev", fmt: P },
    { key: "fcf_margin", label: "FCF mgn", fmt: P, good: 1 },
  ],
  Expectations: [
    { key: "cons_growth_q", label: "Cons. growth (Q)", fmt: (v) => pct(v), good: 1 },
    { key: "eps_rev_30d", label: "EPS rev 30d", fmt: (v) => pct(v), good: 1 },
    { key: "eps_rev_90d", label: "EPS rev 90d", fmt: (v) => pct(v), good: 1 },
    { key: "last_surprise", label: "Last surprise", fmt: (v) => pct(v), good: 1 },
    { key: "target_upside", label: "Target upside", fmt: (v) => pct(v), good: 1 },
  ],
  Valuation: [
    { key: "pe_forward", label: "Fwd P/E", fmt: X, good: -1 },
    { key: "ev_sales", label: "EV/sales", fmt: X, good: -1 },
    { key: "market_cap", label: "Mkt cap", fmt: (v) => money(v) },
    { key: "from_52w_high", label: "vs 52w high", fmt: (v) => pct(v) },
    { key: "next_earnings", label: "Earnings", fmt: (v) => v ?? "—" },
  ],
};

function heat(v: number | null, lo: number, hi: number, good?: 1 | -1): React.CSSProperties {
  if (v == null || good == null || hi === lo) return {};
  const t = ((v - lo) / (hi - lo)) * 2 - 1;  // -1..1
  const s = Math.max(-1, Math.min(1, t * good));
  const c = s >= 0 ? "var(--up)" : "var(--down)";
  return { background: `color-mix(in srgb, ${c} ${Math.round(Math.abs(s) * 26)}%, transparent)` };
}

export function ScreenView({ rows }: { rows: any[] }) {
  const [sort, setSort] = useState<[string, number]>(["f_growth", -1]);
  const [only, setOnly] = useState<"all" | "reported">("reported");
  const [spark, setSpark] = useState<Record<string, number[]>>({});
  useEffect(() => {
    const tks = rows.filter((r) => r.revenue_growth != null || only === "all").map((r) => r.ticker).slice(0, 200).join(",");
    if (tks) capi(`/spark?tickers=${encodeURIComponent(tks)}&days=90`).then(setSpark).catch(() => {});
  }, [rows, only]);
  const cols = Object.values(GROUPS).flat();
  const ranges = useMemo(() => Object.fromEntries(cols.map((c) => {
    const xs = rows.map((r) => r[c.key]).filter((v) => typeof v === "number").sort((a, b) => a - b);
    return [c.key, xs.length ? [xs[Math.floor(xs.length * 0.1)], xs[Math.floor(xs.length * 0.9)]] : [0, 0]];
  })), [rows]); // eslint-disable-line react-hooks/exhaustive-deps
  const list = rows.filter((r) => only === "all" || r.revenue_growth != null)
    .sort((a, b) => { const x = a[sort[0]], y = b[sort[0]]; if (x == null) return 1; if (y == null) return -1; return (x < y ? -1 : x > y ? 1 : 0) * sort[1]; });

  return (
    <div className="mx-auto max-w-[1700px] space-y-4 px-7 py-6">
      <PageHead eyebrow="Analytics" title="Your coverage, on the same yardsticks"
        subtitle="Reported quarters from SEC XBRL (primary) and statements, plus what the sell side expects now: consensus growth, estimate revisions, surprises, targets and valuation. Factor scores are z-scores within your coverage, so each company is compared with its own industry's peers. Every number on a company page links to its receipt." />
      <div className="flex gap-1.5"><Chip active={only === "reported"} onClick={() => setOnly("reported")}>With reported quarters</Chip>
        <Chip active={only === "all"} onClick={() => setOnly("all")}>All tickers</Chip></div>
      <Panel pad={false}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1400px] text-sm">
            <thead>
              <tr className="text-2xs uppercase tracking-[.08em] text-muted"><th /><th />{Object.entries(GROUPS).map(([g, cs]) => <th key={g} colSpan={cs.length} className="border-l border-line px-2 pt-2 text-left font-medium">{g}</th>)}</tr>
              <tr className="border-b border-line text-muted">
                <th className="sticky left-0 bg-panel px-3 py-2 text-left font-medium">Company</th>
                <th className="px-2 py-2 text-left font-medium">3M</th>
                {cols.map((c, i) => (
                  <th key={c.key} title={c.tip} className={`cursor-pointer whitespace-nowrap px-2 py-2 text-right font-medium hover:text-fg ${Object.values(GROUPS).some((g) => g[0].key === c.key) && i ? "border-l border-line" : ""}`}
                    onClick={() => setSort(([k, d]) => [c.key, k === c.key ? -d : -1])}>{c.label}{sort[0] === c.key ? (sort[1] < 0 ? " ↓" : " ↑") : ""}</th>))}
              </tr>
            </thead>
            <tbody>{list.map((r) => (
              <tr key={r.ticker} className="border-b border-line last:border-0 hover:bg-hover">
                <td className="sticky left-0 bg-panel px-3 py-1.5"><Link href={`/companies/${r.entity_id}`} className="flex items-center gap-2 hover:underline">
                  <Logo id={r.entity_id} size={24} name={r.name} /><span className="font-[650]">{r.ticker}</span>
                  <span className="max-w-[140px] truncate text-2xs text-muted">{r.name}</span></Link></td>
                <td className="px-2"><Spark values={spark[r.ticker]} width={72} height={22} /></td>
                {cols.map((c) => <td key={c.key} className="num whitespace-nowrap px-2 py-1.5 text-right" style={heat(r[c.key], ranges[c.key][0], ranges[c.key][1], c.good)}>{c.fmt(r[c.key])}</td>)}
              </tr>))}</tbody>
          </table>
        </div>
      </Panel>
      <p className="text-2xs text-muted">Green/red shading is relative to the tracked universe (10th–90th percentile). Market data is tier B; reported numbers are primary records.</p>
    </div>
  );
}
