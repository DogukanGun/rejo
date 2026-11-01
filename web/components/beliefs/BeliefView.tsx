"use client";

import { useEffect, useMemo, useState } from "react";
import { API, capi, fmtDate, pct } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { Badge, Button, Empty, Loader, Panel } from "@/components/ui";
import { ThesisNumbers } from "@/components/quant/ThesisNumbers";

const P = (v?: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

function PLine({ points, idx, onPick }: { points: any[]; idx: number; onPick: (i: number) => void }) {
  const W = 720, H = 150, pad = 26;
  const t0 = new Date(points[0].at).getTime(), t1 = Math.max(new Date(points.at(-1).at).getTime(), t0 + 86400000);
  const x = (a: string) => pad + ((new Date(a).getTime() - t0) / (t1 - t0)) * (W - 2 * pad);
  const y = (p: number) => H - pad - p * (H - 2 * pad);
  const d = points.map((pt, i) => `${i ? "L" : "M"}${x(pt.at).toFixed(1)},${y(pt.p ?? 0.5).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-[150px] w-full" role="img" aria-label="Thesis probability over time">
      {[0, 0.25, 0.5, 0.75, 1].map((g) => (
        <g key={g}><line x1={pad} x2={W - pad} y1={y(g)} y2={y(g)} stroke="var(--line)" strokeDasharray={g === 0.5 ? "3 3" : undefined} />
          <text x={2} y={y(g) + 3} fontSize="9" fill="var(--muted)">{g * 100}%</text></g>))}
      <path d={d} fill="none" stroke="var(--accent)" strokeWidth={2} />
      {points.map((pt, i) => (
        <circle key={i} cx={x(pt.at)} cy={y(pt.p ?? 0.5)} r={i === idx ? 5 : 3} onClick={() => onPick(i)} className="cursor-pointer"
          fill={pt.update ? (pt.update.direction > 0 ? "var(--up)" : pt.update.direction < 0 ? "var(--down)" : "var(--muted)") : "var(--accent)"}
          stroke={i === idx ? "var(--fg)" : "none"} />))}
    </svg>
  );
}

export function BeliefView({ thesisId, tickers, editable = false }: { thesisId: number; tickers: string[]; editable?: boolean }) {
  const { open } = usePeek();
  const [b, setB] = useState<any>(null);
  const [idx, setIdx] = useState(0);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => capi(`/theses/${thesisId}/beliefs`).then((x) => { setB(x); setIdx(x.points.length - 1); });
  useEffect(() => { load().catch((e) => setMsg(String(e))); }, [thesisId]);
  useLiveRefresh(["belief.update"], () => { load(); }, 1500);
  const pt = b?.points[idx];
  const moved = useMemo(() => (b ? b.points.slice(1, idx + 1).filter((p: any) => p.update).reverse() : []), [b, idx]);

  if (!b) return msg ? <p className="text-down">{msg}</p> : <Loader />;

  async function post(path: string, body: any) {
    setBusy(true); setMsg(null);
    try {
      const r = await capi(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      await load(); return r;
    } catch (e) { setMsg(String(e)); } finally { setBusy(false); }
  }
  async function ensure() { setBusy(true); try { await capi(`/theses/${thesisId}/pillars/ensure`, { method: "POST" }); await load(); } finally { setBusy(false); } }

  return (
    <div className="max-w-[1000px] space-y-5">
      {b.drift.length > 0 && (
        <div className="space-y-2">{b.drift.map((f: any, i: number) => (
          <div key={i} className={`rounded-lg border p-3 text-base ${f.severity === "high" ? "border-[color-mix(in_srgb,var(--down)_45%,transparent)] bg-[var(--down-wash)]" : "border-line-2 bg-panel"}`}>
            <Badge v={f.kind.replace(/_/g, " ")} tone={f.severity === "high" ? "negative" : "warning"} /> <span className="ml-1">{f.text}</span></div>))}</div>)}

      <Panel title="Probability the thesis is right" right={<span className="text-xs text-muted">horizon {b.horizon ?? "—"}</span>}>
        <div className="mb-2 flex flex-wrap items-end gap-6">
          <div><div className="kicker">{idx === b.points.length - 1 ? "Now" : `As of ${fmtDate(pt.at)}`}</div>
            <div className="num text-3xl font-[650] leading-none">{P(pt.p)}</div></div>
          <div className="text-sm text-fg-2">prior <span className="num font-[650] text-fg">{P(b.p_prior)}</span>
            {pt.p != null && b.p_prior != null && <> · moved <span className={`num font-[650] ${pt.p > b.p_prior ? "text-up" : pt.p < b.p_prior ? "text-down" : ""}`}>{pct(pt.p - b.p_prior, 0).replace("%", " pts")}</span></>}
            <span className="ml-2 text-muted">{b.points.length - 1} update{b.points.length === 2 ? "" : "s"}</span></div>
        </div>
        <PLine points={b.points} idx={idx} onPick={setIdx} />
        {b.points.length > 1 && (
          <label className="mt-2 flex items-center gap-3 text-xs text-muted">Time machine
            <input type="range" min={0} max={b.points.length - 1} value={idx} onChange={(e) => setIdx(Number(e.target.value))} className="flex-1 accent-[var(--accent)]" />
            <span className="num w-20 text-right">{fmtDate(pt.at)}</span></label>)}
      </Panel>

      <Panel title="Pillars — every one must hold" right={b.pillars.length === 0 ? <Button onClick={ensure} disabled={busy}>Derive pillars</Button> : undefined}>
        {b.pillars.length === 0 ? <Empty>No pillars on this version yet.</Empty> : (
          <ul className="space-y-3">{b.pillars.map((pl: any) => {
            const now = pt.pillars[pl.id] ?? pl.p;
            return (
              <li key={pl.id}>
                <div className="flex items-start gap-3"><span className="num mt-0.5 w-10 shrink-0 text-md font-[650]">{P(now)}</span>
                  <div className="min-w-0 flex-1"><p className="text-base">{pl.text}</p>
                    <div className="relative mt-1.5 h-1.5 rounded-full bg-panel-3">
                      <span className="absolute inset-y-0 left-0 rounded-full bg-accent" style={{ width: `${now * 100}%` }} />
                      <span className="absolute -top-1 h-3.5 w-[2px] bg-fg-2" style={{ left: `${pl.p_prior * 100}%` }} title={`prior ${P(pl.p_prior)}`} /></div>
                    <div className="mt-1 text-2xs text-muted">prior {P(pl.p_prior)}{pl.metric_key && <> · <span className="num">{pl.metric_key}</span></>}</div></div></div>
              </li>);
          })}</ul>)}
      </Panel>

      <ThesisNumbers thesisId={thesisId} />

      <Panel title={`What moved it${idx < b.points.length - 1 ? ` (up to ${fmtDate(pt.at)})` : ""}`} pad={false}>
        {moved.length === 0 ? <Empty>No evidence has moved this belief yet. New claims are judged against each pillar as they arrive.</Empty> : (
          <ul className="divide-y divide-line">{moved.map((p: any) => {
            const u = p.update;
            return (
              <li key={u.id} className="px-4 py-2.5">
                <div className="flex items-center gap-2 text-xs"><span className={`num font-[650] ${u.p_after > u.p_before ? "text-up" : "text-down"}`}>{P(u.p_before)} → {P(u.p_after)}</span>
                  <Badge v={u.source} tone="neutral" />{u.claim?.status && <Badge v={u.claim.status} />}<span className="ml-auto num text-muted">{fmtDate(p.at)}</span></div>
                {u.claim && <button onClick={() => open(`claim:${u.claim.id}`)} className="mt-1 text-left text-base hover:underline">{u.claim.text}</button>}
                <p className="text-xs text-muted">{u.rationale}{u.claim?.source ? ` · ${u.claim.source}` : ""}</p>
                <span className="mt-0.5 flex gap-3 text-2xs">
                  {u.pillar_id && <button onClick={() => open(`pillar:${u.pillar_id}`)} className="text-accent-ink hover:underline">assumption →</button>}
                  {editable && u.pillar_id && (u.source === "evidence" || u.source === "reverify") && (
                    <button onClick={async () => {
                      const note = window.prompt("Why does this evidence not bear on this assumption?");
                      if (note === null) return;
                      await post(`/beliefs/updates/${u.id}/dispute`, { note }).catch((e) => setMsg(String(e)));
                      load();
                    }} className="text-down hover:underline">not about this assumption</button>)}
                </span>
              </li>);
          })}</ul>)}
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Decision log">
          <form className="mb-3 grid grid-cols-[auto_1fr_auto_auto] gap-2 text-sm" onSubmit={async (e) => {
            e.preventDefault(); const f = new FormData(e.currentTarget);
            await post(`/theses/${thesisId}/decisions`, { action: f.get("action"), ticker: f.get("ticker") || null, side: f.get("side"),
              size_pct: f.get("size") ? Number(f.get("size")) : null, note: String(f.get("note") ?? "") });
            e.currentTarget?.reset();
          }}>
            <select name="action" className="h-8 rounded-md border border-line-2 bg-panel px-1.5">{["open", "add", "trim", "close", "pass"].map((a) => <option key={a}>{a}</option>)}</select>
            <select name="ticker" className="h-8 rounded-md border border-line-2 bg-panel px-1.5"><option value="">(no ticker)</option>{tickers.map((t) => <option key={t}>{t}</option>)}</select>
            <select name="side" className="h-8 rounded-md border border-line-2 bg-panel px-1.5"><option>long</option><option>short</option></select>
            <input name="size" type="number" step="0.1" placeholder="size %" className="h-8 w-20 rounded-md border border-line-2 bg-panel px-2" />
            <input name="note" placeholder="Why now? (recorded with today's probability)" className="col-span-3 h-8 rounded-md border border-line-2 bg-panel px-2" />
            <button disabled={busy} className="h-8 rounded-md bg-accent px-3 text-white disabled:opacity-50">Record</button>
          </form>
          {b.decisions.length === 0 ? <p className="text-sm text-muted">No decisions yet. Each one records the price and the belief at that moment, so trims and closes get a sell counterfactual.</p> : (
            <table className="w-full text-sm"><thead><tr className="text-left text-muted"><th className="py-1">Date</th><th>Action</th><th>Ticker</th><th className="text-right">p</th><th className="text-right">Price</th><th className="text-right">Result</th></tr></thead>
              <tbody>{b.decisions.map((d: any) => (
                <tr key={d.id} className="border-t border-line" title={d.note}>
                  <td className="num py-1.5">{fmtDate(d.created_at)}</td><td>{d.action} {d.side === "short" ? "(short)" : ""}</td><td>{d.ticker ?? "—"}</td>
                  <td className="num text-right">{P(d.p_at)}</td><td className="num text-right">{d.price?.toFixed(2) ?? "—"}</td>
                  <td className="num text-right">{d.pnl_since != null ? <span className={d.pnl_since >= 0 ? "text-up" : "text-down"}>{pct(d.pnl_since)} since</span>
                    : d.sell_counterfactual != null ? <span className={d.sell_counterfactual >= 0 ? "text-up" : "text-down"} title="Positive = selling avoided a loss; negative = you sold a winner">{d.sell_counterfactual >= 0 ? "sale saved " : "sold winner "}{pct(Math.abs(d.sell_counterfactual))}</span> : "—"}</td>
                </tr>))}</tbody></table>)}
        </Panel>

        <Panel title="Resolve & memo">
          <p className="mb-3 text-sm text-fg-2">When the horizon arrives (or the question is settled), score the call. rejo computes the Brier score, reconstructs which pillars and evidence were early, and writes a post-mortem into the calibration record.</p>
          <form className="flex flex-wrap gap-2 text-sm" onSubmit={async (e) => {
            e.preventDefault(); const f = new FormData(e.currentTarget);
            const r = await post(`/theses/${thesisId}/resolve`, { outcome: f.get("outcome"), note: String(f.get("note") ?? "") });
            if (r) setMsg(`Resolved ${r.outcome}. Brier ${r.brier_initial ?? "—"}. ${r.lessons?.lesson ?? ""}`);
          }}>
            <select name="outcome" className="h-8 rounded-md border border-line-2 bg-panel px-1.5"><option>right</option><option>wrong</option><option>partial</option></select>
            <input name="note" placeholder="What happened?" className="h-8 min-w-0 flex-1 rounded-md border border-line-2 bg-panel px-2" />
            <button disabled={busy} className="h-8 rounded-md border border-line-2 px-3 hover:bg-hover disabled:opacity-50">Resolve</button>
          </form>
          <a href={`/theses/${thesisId}/memo`} target="_blank" rel="noreferrer"
            className="mt-4 inline-flex h-8 items-center rounded-md bg-accent px-3 text-sm text-white">Export IC memo ↗</a>
          <span className="ml-2 text-2xs text-muted">Print-ready PDF with receipts and an audit appendix</span>
        </Panel>
      </div>
      {msg && <p className="text-sm text-fg-2">{msg}</p>}
    </div>
  );
}
