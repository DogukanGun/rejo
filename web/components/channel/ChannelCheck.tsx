"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { capi, fmtDate, pct } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Logo } from "@/components/brand";
import { Button, Empty, Loader } from "@/components/ui";

export function money(v?: number | null): string {
  if (v == null) return "—";
  const a = Math.abs(v);
  return a >= 1e12 ? `${(v / 1e12).toFixed(2)}T` : a >= 1e9 ? `${(v / 1e9).toFixed(2)}B` : a >= 1e6 ? `${(v / 1e6).toFixed(0)}M` : v.toFixed(0);
}

/** Range bar: our interval, our point, consensus. */
export function GapBar({ lo, hi, implied, consensus, base }: { lo: number; hi: number; implied: number; consensus?: number | null; base?: number | null }) {
  const pts = [lo, hi, implied, consensus ?? implied, base ?? implied];
  const min = Math.min(...pts), max = Math.max(...pts);
  const pad = (max - min) * 0.12 || 1;
  const x = (v: number) => ((v - (min - pad)) / (max - min + 2 * pad)) * 100;
  return (
    <div className="relative mt-6 h-10 select-none">
      <div className="absolute inset-x-0 top-4 h-px bg-line-2" />
      <div className="absolute top-2.5 h-3 bg-accent-soft" style={{ left: `${x(lo)}%`, width: `${x(hi) - x(lo)}%` }} title="our range" />
      <div className="absolute top-1 h-6 w-[3px] bg-accent" style={{ left: `calc(${x(implied)}% - 1px)` }} />
      <span className="absolute -top-5 -translate-x-1/2 whitespace-nowrap text-2xs font-[700] text-accent-ink" style={{ left: `${x(implied)}%` }}>chain {money(implied)}</span>
      {consensus != null && <>
        <div className="absolute top-1 h-6 w-[2px] bg-fg" style={{ left: `calc(${x(consensus)}% - 1px)` }} />
        <span className="absolute top-7 -translate-x-1/2 whitespace-nowrap text-2xs font-[600] text-fg" style={{ left: `${x(consensus)}%` }}>consensus {money(consensus)}</span></>}
      {base != null && <>
        <div className="absolute top-3 h-2 w-px bg-muted" style={{ left: `${x(base)}%` }} />
        <span className="absolute top-7 -translate-x-1/2 whitespace-nowrap text-2xs text-muted" style={{ left: `${x(base)}%` }}>yr ago {money(base)}</span></>}
    </div>
  );
}

/** The chain-implied estimate for one company: number, range, drivers with their track record, signals, honesty notes. */
export function ChannelCheck({ entityId }: { entityId: number }) {
  const { open } = usePeek();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showDropped, setShowDropped] = useState(false);
  const load = () => capi(`/channel/${entityId}`).then((x) => { setD(x); setErr(null); }).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, [entityId]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async () => { setBusy(true); try { await capi(`/channel/${entityId}/run`, { method: "POST" }); await load(); } finally { setBusy(false); } };
  if (!d && !err) return <Loader />;
  if (!d) return (
    <div className="space-y-3"><Empty>No channel check yet for this company.</Empty>
      <div className="text-center"><Button onClick={run} disabled={busy}>{busy ? "Running…" : "Run a channel check"}</Button></div></div>);
  const c = d.latest;
  const bt = c.backtest ?? {};
  const used = (c.drivers ?? []).filter((x: any) => x.pred_growth != null);
  const dropped = (c.drivers ?? []).filter((x: any) => x.pred_growth == null);

  return (
    <div className="space-y-6">
      <section className="border-t-2 border-t-fg pt-3">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <div className="kicker">Channel check · {c.quarter} · as of {fmtDate(c.as_of)}</div>
          <Button kind="ghost" onClick={run} disabled={busy}>{busy ? "Re-running…" : "Re-run"}</Button>
        </div>
        {c.status !== "ok" ? (
          <p className="dek mt-2">No chain signal. None of this company's suppliers, customers or peers forecast its revenue
            better than simply assuming last quarter's growth continues, so rejo makes no call.</p>
        ) : (<>
          <div className="mt-2 flex flex-wrap items-end gap-x-10 gap-y-3">
            <div><div className="text-xs text-muted">Chain-implied revenue</div><div className="headline num text-[52px] leading-none">{money(c.implied)}</div>
              <div className="num text-sm text-fg-2">{pct(c.implied_growth)} YoY · range {money(c.lo)}–{money(c.hi)}</div></div>
            <div><div className="text-xs text-muted">Consensus <span title="Restated on the same base as ours: consensus growth applied to last year's reported quarter, because data providers and filings often define revenue differently.">ⓘ</span></div><div className="headline num text-[40px] leading-none text-fg-2">{money(c.consensus)}</div>
              <div className="num text-sm text-fg-2">{c.consensus && c.base ? `${pct(c.consensus / c.base - 1)} YoY` : "not available"}</div></div>
            {c.gap != null && <div><div className="text-xs text-muted">Variant gap</div>
              <div className={`headline num text-[40px] leading-none ${c.gap > 0 ? "text-up" : "text-down"}`}>{pct(c.gap)}</div>
              <div className="num text-sm text-fg-2">{c.z != null ? `${c.z > 0 ? "+" : ""}${c.z.toFixed(1)} × backtest error` : ""}{c.z != null && Math.abs(c.z) < 1 ? " · within noise" : ""}</div></div>}
          </div>
          <GapBar lo={c.lo} hi={c.hi} implied={c.implied} consensus={c.consensus} base={c.base} />
          {bt.caution && <p className="mt-7 border-l-[3px] border-[var(--warn)] pl-3 text-sm text-fg-2"><span className="kicker !text-[var(--warn)] mr-1.5">Caution</span>{bt.caution}</p>}
          <p className="mt-6 text-sm text-fg-2">
            Track record of this estimate: across {bt.n ?? 0} past quarters, predicted out of sample, its error was {bt.mae != null ? `${(bt.mae * 100).toFixed(1)}pp` : "—"} of
            growth against {bt.naive_mae != null ? `${(bt.naive_mae * 100).toFixed(1)}pp` : "—"} for the naive forecast, and it was closer in {bt.beats_naive != null ? `${Math.round(bt.beats_naive * 100)}%` : "—"} of quarters.
            {c.nudge ? ` Text signals moved it ${pct(c.nudge)} of growth.` : ""}
          </p></>)}
      </section>

      {used.length > 0 && (
        <section>
          <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">What the chain is saying — drivers used</h3>
          <table className="w-full text-sm">
            <thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
              <th className="py-1.5 font-[600]">Driver</th><th className="font-[600]">Their reading</th><th className="text-right font-[600]">Lag</th>
              <th className="text-right font-[600]">Beta</th><th className="text-right font-[600]">Implies</th><th className="text-right font-[600]">Error vs naive</th></tr></thead>
            <tbody>{used.map((x: any) => (
              <tr key={x.key} className="border-b border-line">
                <td className="py-2"><Link href={`/companies/${x.entity_id}`} className="flex items-center gap-2 hover:text-accent-ink">
                  <Logo id={x.entity_id} size={22} radius={2} name={x.ticker} /><span><span className="font-[600]">{x.ticker}</span> <span className="text-fg-2">{x.metric}</span>
                  <span className="block text-2xs text-muted">{x.relation}{x.note ? ` · ${x.note}` : ""}{x.origin === "proposed" ? " · model-proposed link" : ""}</span></span></Link></td>
                <td className="num">{pct(x.driver_growth)} YoY <span className="text-muted">({x.driver_quarter})</span></td>
                <td className="num text-right">{x.lag}q</td>
                <td className="num text-right">{x.b?.toFixed(2)}</td>
                <td className="num text-right font-[600]">{pct(x.pred_growth)}</td>
                <td className="num text-right">{(x.mae * 100).toFixed(1)} / {(x.naive_mae * 100).toFixed(1)}pp</td>
              </tr>))}</tbody>
          </table>
          <p className="mt-1.5 text-2xs text-muted">Each driver predicts the change in growth from the change in its own growth, fit only on quarters that were public at the time; it is used only if its out-of-sample error is at least 5% below naive.</p>
        </section>)}

      {c.signals?.length > 0 && (
        <section>
          <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Recent chain evidence</h3>
          <ul className="divide-y divide-line">{c.signals.map((s: any) => (
            <li key={s.claim_id} className="flex gap-3 py-2"><span className={`num w-6 font-[700] ${s.direction > 0 ? "text-up" : "text-down"}`}>{s.direction > 0 ? "▲" : "▼"}</span>
              <span className="text-sm">{s.reason} <button onClick={() => open(`claim:${s.claim_id}`)} className="receipt">C{s.claim_id}</button></span></li>))}</ul>
        </section>)}

      {dropped.length > 0 && (
        <section>
          <button onClick={() => setShowDropped((x) => !x)} className="kicker quiet hover:text-fg">{showDropped ? "▾" : "▸"} {dropped.length} drivers tested and not used</button>
          {showDropped && <ul className="mt-1 space-y-0.5 text-sm text-fg-2">{dropped.map((x: any) => (
            <li key={x.key}>{x.label} — {x.why}{x.mae != null ? ` (error ${(x.mae * 100).toFixed(1)} vs naive ${(x.naive_mae * 100).toFixed(1)}pp)` : ""}</li>))}</ul>}
        </section>)}
    </div>
  );
}
