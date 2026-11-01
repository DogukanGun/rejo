"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { capi, pct } from "@/lib/api";
import { Logo } from "@/components/brand";
import { Badge, Button, Chip, Empty, PageHead } from "@/components/ui";
import { ImpactRow } from "@/components/transmission/GapCard";
import { PathChain } from "@/components/transmission/PathChain";
import { LinkQuality } from "@/components/supply/LinkQuality";
import { usePeek } from "@/components/shell/Shell";

function QualityBar({ q }: { q?: any }) {
  if (!q) return null;
  return (
    <span className="inline-flex h-1.5 w-20 overflow-hidden rounded-sm bg-panel-3" title={`verified ${W(q.verified)} · stated, unconfirmed ${W(q.cited)} · inferred ${W(q.inferred)}`}>
      <span className="bg-up" style={{ width: `${(q.verified ?? 0) * 100}%` }} /><span className="bg-line-3" style={{ width: `${(q.cited ?? 0) * 100}%` }} />
      <span className="bg-[var(--warn)]" style={{ width: `${(q.inferred ?? 0) * 100}%` }} /></span>);
}

const W = (v?: number | null) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

/** Book X-ray: the positions seen through the supply graph. */
export function BookView({ initial }: { initial: any }) {
  const [x, setX] = useState(initial);
  const [csv, setCsv] = useState(() => (initial.positions ?? []).map((p: any) => `${p.ticker},${p.weight},${p.side}`).join("\n"));
  const [editing, setEditing] = useState(!initial.positions?.length);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [shockOn, setShockOn] = useState<any>(null);
  const [move, setMove] = useState(-10);
  const [res, setRes] = useState<any>(null);
  const [side, setSide] = useState<"all" | "concentration" | "offset">("all");
  const [strict, setStrict] = useState(false);
  const [openDriver, setOpenDriver] = useState<number | null>(null);
  const [method, setMethod] = useState(false);
  const { open } = usePeek();

  const reload = async (st = strict) => setX(await capi(`/book/xray?lens=all${st ? "&disclosed_only=true" : ""}`));
  const toggleStrict = async () => { const v = !strict; setStrict(v); await reload(v); };
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await capi("/book/positions", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ csv, import_theses: true }) });
      setMsg(`${r.saved} positions saved${r.unknown?.length ? `; unknown tickers: ${r.unknown.join(", ")}` : ""}`);
      await reload(); setEditing(false);
    } finally { setBusy(false); }
  };
  const runShock = async (d: any, mv = move) => {
    setShockOn(d);
    setRes(await capi("/book/shock", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ entity_id: d.entity_id, move: mv / 100 }) }));
  };
  const longs = (x.positions ?? []).filter((p: any) => p.side === "long"), shorts = (x.positions ?? []).filter((p: any) => p.side === "short");
  const gross = x.gross ?? 0;
  const shared = useMemo(() => (x.shared ?? []).filter((s: any) => side === "all" || s.kind === side), [x, side]);
  const top = x.drivers?.[0];

  return (
    <div className="mx-auto max-w-[1400px] px-8 py-7">
      <PageHead eyebrow="Edge · book x-ray" title="What your book really depends on"
        subtitle="Your longs and shorts, seen through every supplier and customer link rejo knows, including private suppliers. Concentrations you cannot see in a sector or factor report, longs and shorts that hang on the same company, and what a shock anywhere does to your P&L."
        actions={<Button onClick={() => setEditing((e) => !e)}>{editing ? "Close editor" : "Edit positions"}</Button>} />

      {editing && (
        <section className="mt-5 border-y-2 border-y-fg py-4">
          <div className="kicker mb-1">Positions · private to your account</div>
          <p className="mb-2 text-xs text-fg-2">One per line: <span className="mono">ticker, weight %, long|short</span>. A negative weight also means short. Positions opened on theses are added automatically.</p>
          <textarea value={csv} onChange={(e) => setCsv(e.target.value)} rows={8} className="mono w-full rounded-sm border border-line-2 bg-panel p-2 text-sm"
            placeholder={"NVDA, 6, long\nINTC, 3, short\nHSY, 3, long"} />
          <div className="mt-2 flex items-center gap-3"><Button kind="primary" onClick={save} disabled={busy}>{busy ? "Saving…" : "Save and x-ray"}</Button>
            {msg && <span className="text-sm text-fg-2">{msg}</span>}</div>
        </section>)}

      {!x.positions?.length ? <Empty>Add your positions to see what the book depends on.</Empty> : (<>
        <section className="mt-5 flex flex-wrap items-center gap-3 border-y border-line py-2 text-xs">
          <Chip active={!strict} onClick={() => strict && toggleStrict()}>All links</Chip>
          <Chip active={strict} onClick={() => !strict && toggleStrict()}>Disclosed and verified links only</Chip>
          {x.quality && <span className="flex items-center gap-2 text-fg-2"><QualityBar q={x.quality} />
            {W(x.quality.verified)} of the dependency weight rests on verified links, {W(x.quality.cited)} on stated but unconfirmed ones, {W(x.quality.inferred)} on inferred ones</span>}
          <span className="ml-auto flex gap-3"><button onClick={() => setMethod((m) => !m)} className="text-accent-ink hover:underline">{method ? "Hide method" : "How this is computed"}</button>
            <a href={`/api/book/xray.csv${strict ? "?disclosed_only=true" : ""}`} className="text-accent-ink hover:underline">Export CSV ↓</a></span>
          {method && <p className="w-full text-2xs leading-relaxed text-fg-2">{x.method}</p>}
        </section>
        <section className="mt-6 grid gap-6 md:grid-cols-4">
          <div className="border-t-2 border-t-fg pt-2"><div className="kicker quiet">Positions</div><div className="headline num text-[38px]">{longs.length} <span className="text-xl text-muted">long</span> · {shorts.length} <span className="text-xl text-muted">short</span></div>
            <div className="text-xs text-muted">gross {gross.toFixed(1)}% · net {(longs.reduce((a: number, p: any) => a + p.weight, 0) - shorts.reduce((a: number, p: any) => a + p.weight, 0)).toFixed(1)}%</div></div>
          {top && <div className="border-t-2 border-t-fg pt-2 md:col-span-2"><div className="kicker quiet">Biggest hidden driver</div>
            <div className="headline mt-1 text-2xl leading-tight">{W(top.long)} of your longs lean on <em>{top.name}</em>{top.short ? `, ${W(top.short)} of shorts` : ""}</div>
            <div className="text-xs text-fg-2">through {top.positions.map((p: any) => p.ticker).join(", ")}</div></div>}
          <div className="border-t-2 border-t-fg pt-2"><div className="kicker quiet">Open gaps on your names</div><div className="headline num text-[38px]">{(x.gaps ?? []).filter((g: any) => g.status === "open").length}</div>
            <div className="text-xs text-muted">{(x.gaps ?? []).filter((g: any) => g.status === "scenario").length} prints coming that move your names</div></div>
        </section>

        <div className="mt-8 grid gap-10 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <section>
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Hidden drivers · what several positions depend on</h3>
            <table className="w-full text-sm">
              <thead><tr className="border-b border-line-2 text-left text-2xs uppercase tracking-[.08em] text-muted">
                <th className="py-1.5 font-[600]">Driver</th><th className="text-right font-[600]">Longs</th><th className="text-right font-[600]">Shorts</th>
                <th className="text-right font-[600]">Net</th><th className="pl-4 font-[600]">Link quality</th><th className="font-[600]">Through</th><th /></tr></thead>
              <tbody>{(x.drivers ?? []).slice(0, 25).flatMap((d: any) => [
                <tr key={d.entity_id} onClick={() => setOpenDriver(openDriver === d.entity_id ? null : d.entity_id)}
                  className="cursor-pointer border-b border-line align-top hover:bg-hover">
                  <td className="py-1.5"><span className="flex items-center gap-2">{d.private ? <span className="inline-block h-5 w-5 rounded-sm border border-line-3" /> : <Logo id={d.entity_id} size={20} radius={2} name={d.ticker} />}
                    <Link href={`/companies/${d.entity_id}?tab=supply`} className="font-[600] hover:underline">{d.name}</Link>{d.private && <span className="text-2xs text-muted">private</span>}</span></td>
                  <td className="num text-right">{W(d.long)}</td><td className="num text-right">{W(d.short)}</td>
                  <td className={`num text-right font-[650] ${d.net > 0 ? "text-up" : d.net < 0 ? "text-down" : ""}`}>{W(d.net)}</td>
                  <td className="pl-4 pt-2"><QualityBar q={d.quality} /></td>
                  <td className="text-2xs text-fg-2">{d.positions.slice(0, 6).map((p: any) => `${p.ticker}${p.side === "short" ? " (S)" : ""}`).join(", ")}</td>
                  <td>{d.ticker && <button onClick={(e) => { e.stopPropagation(); runShock(d); }} className="text-2xs text-accent-ink hover:underline">shock</button>}</td>
                </tr>,
                openDriver === d.entity_id && (
                  <tr key={`${d.entity_id}-x`} className="border-b border-line bg-panel-2"><td colSpan={7} className="px-3 py-2">
                    <ul className="space-y-2">{d.positions.map((p: any, i: number) => (
                      <li key={i} className="text-2xs">
                        <span className="font-[650]">{p.ticker} ({p.side} {p.weight}%)</span> depends {p.dependency} via {p.via.replace(".", "'s ")}:
                        {p.path.map((h: any, j: number) => (
                          <span key={j} className="ml-1 inline-flex flex-wrap items-center gap-1">{j > 0 && "→"} {h.from} → {h.to}
                            <LinkQuality disclosure={h.disclosure} lastVerified={h.last_verified} compact />
                            {h.link && <button onClick={() => open(`link:${h.link}`)} className="text-accent-ink hover:underline">receipts</button>}</span>))}
                      </li>))}</ul></td></tr>)])}</tbody>
            </table>
            <p className="mt-1 text-2xs text-muted">Share of gross book × how much each position depends on the driver (its supplier or customer link strength; suppliers' suppliers count at 60%). Click a driver for the links and their receipts. A relationship graph maps stated dependencies; it does not measure loss under a shock.</p>
            {(x.positions ?? []).some((p: any) => p.theses?.length) && (
              <div className="mt-6"><h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Your positions and the theses behind them</h3>
                <ul className="divide-y divide-line text-sm">{(x.positions ?? []).filter((p: any) => p.theses?.length).map((p: any) => (
                  <li key={p.entity_id} className="py-1.5"><span className="font-[650]">{p.ticker}</span> <span className="text-2xs text-muted">{p.side} {p.weight}%</span>
                    {p.theses.map((t: any) => (
                      <Link key={t.thesis_id} href={`/theses/${t.thesis_id}`} className="ml-2 text-xs text-fg-2 hover:underline">
                        “{t.title}” {Math.round((t.p ?? 0) * 100)}%{t.probability_kind === "assessment" ? " (assessment)" : ""}{t.stance && t.stance !== "neutral" && t.stance !== p.side ? " · stance differs from position" : ""}</Link>))}</li>))}</ul></div>)}
          </section>

          <div className="space-y-8">
            <section>
              <div className="flex items-center gap-2 border-t-2 border-t-fg pt-2"><h3 className="kicker !text-fg">Shared drivers</h3>
                <span className="ml-auto flex gap-1">{([["all", "All"], ["concentration", "Same side"], ["offset", "Long vs short"]] as const).map(([k, l]) =>
                  <Chip key={k} active={side === k} onClick={() => setSide(k)}>{l}</Chip>)}</span></div>
              <ul className="divide-y divide-line">{shared.slice(0, 12).map((s: any, i: number) => (
                <li key={i} className="py-2 text-sm"><Badge v={s.kind === "offset" ? "long vs short" : "same side"} tone={s.kind === "offset" ? "neutral" : "warning"} />{" "}
                  <span className="font-[600]">{s.driver}</span>
                  <span className="block text-xs text-fg-2">{s.note}. Longs: {s.longs.map((p: any) => p.ticker).join(", ") || "—"}; shorts: {s.shorts.map((p: any) => p.ticker).join(", ") || "—"}</span></li>))}</ul>
            </section>
            <section>
              <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Where your suppliers are</h3>
              <ul className="space-y-1">{(x.countries ?? []).slice(0, 10).map((c: any) => (
                <li key={c.country} className="grid grid-cols-[110px_1fr_1fr] items-center gap-2 text-xs">
                  <span className="truncate">{c.country}</span>
                  <span className="flex justify-end"><span className="h-2 bg-up" style={{ width: `${Math.min(100, c.long * 400)}%` }} /></span>
                  <span className="flex"><span className="h-2 bg-down" style={{ width: `${Math.min(100, c.short * 400)}%` }} /></span></li>))}</ul>
              <p className="mt-1 text-2xs text-muted">Each position's direct suppliers by country, weighted by position size. Green: longs, red: shorts.</p>
            </section>
          </div>
        </div>

        <section className="mt-10">
          <div className="flex flex-wrap items-center gap-3 border-b-2 border-b-fg pb-2">
            <h3 className="kicker !text-fg">Shock simulator</h3>
            <span className="text-sm text-fg-2">{shockOn ? `If ${shockOn.name} moves` : "Pick a driver above (\"shock\") to see what it does to the book"}</span>
            {shockOn && <><input type="range" min={-30} max={30} step={1} value={move} onChange={(e) => setMove(+e.target.value)} onMouseUp={() => runShock(shockOn)} onTouchEnd={() => runShock(shockOn)} className="w-48 accent-[var(--accent)]" />
              <span className={`num font-[700] ${move < 0 ? "text-down" : "text-up"}`}>{move > 0 ? "+" : ""}{move}%</span>
              {res && <span className={`num ml-auto text-lg font-[700] ${res.total_pnl < 0 ? "text-down" : "text-up"}`}>book {res.total_pnl >= 0 ? "+" : ""}{(res.total_pnl * 100).toFixed(2)}%</span>}</>}
          </div>
          {res && <table className="w-full text-sm"><tbody>{res.rows.map((r: any) => (
            <tr key={r.id} className="border-b border-line align-top">
              <td className="py-1.5 font-[600]">{r.ticker} <span className="text-2xs font-normal text-muted">{r.side} {r.weight}%</span></td>
              <td className="num text-right">{r.move != null ? pct(r.move, 2) : "—"}</td>
              <td className={`num text-right font-[650] ${r.pnl == null ? "text-muted" : r.pnl < 0 ? "text-down" : "text-up"}`}>{r.pnl != null ? `${r.pnl >= 0 ? "+" : ""}${(r.pnl * 100).toFixed(3)}%` : "—"}</td>
              <td className="pl-4 text-2xs text-fg-2">{r.why}{r.path && <div className="mt-0.5"><PathChain path={r.path} compact /></div>}</td></tr>))}</tbody></table>}
        </section>

        {(x.gaps ?? []).length > 0 && (
          <section className="mt-10">
            <h3 className="kicker mb-1 border-t-2 border-t-fg pt-2 !text-fg">Events reaching your names</h3>
            {(x.gaps ?? []).slice(0, 15).map((g: any) => (
              <div key={g.id}><div className="mt-3 text-xs text-fg-2"><span className="font-[600] text-fg">{g.source_name}</span> · {g.title}</div>
                <ImpactRow it={{ ...g, in_book: (x.positions ?? []).find((p: any) => p.entity_id === g.target_id)?.side }} scenario={g.status === "scenario"} /></div>))}
          </section>)}
      </>)}
    </div>
  );
}
