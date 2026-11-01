"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { capi } from "@/lib/api";
import { Logo, SECTOR } from "@/components/brand";
import { Chip, Loader } from "@/components/ui";

/** The readable way into the supply graph: which sectors supply which (a matrix, not thousands of lines), and a
 *  company to start from. Picking one opens its map: suppliers on the left, customers on the right. */
export function SupplyOverview() {
  const router = useRouter();
  const [g, setG] = useState<any>(null);
  const [q, setQ] = useState("");
  const [cell, setCell] = useState<[string, string] | null>(null);
  const [priv, setPriv] = useState(false);
  useEffect(() => { capi(`/supply-chain?peers=false&proposed=false&private=${priv}`).then(setG).catch(() => setG({ nodes: [], edges: [] })); }, [priv]);

  const d = useMemo(() => {
    if (!g) return null;
    const byId = new Map<string, any>(g.nodes.map((n: any) => [n.id, n]));
    const supply = (g.edges as any[]).filter((e) => e.kind === "supplier_of" && byId.has(e.source) && byId.has(e.target));
    const deg = new Map<string, { sup: number; cus: number }>();
    for (const e of supply) {
      const a = deg.get(e.source) ?? { sup: 0, cus: 0 }; a.cus++; deg.set(e.source, a);   // source supplies target: target is its customer
      const b = deg.get(e.target) ?? { sup: 0, cus: 0 }; b.sup++; deg.set(e.target, b);
    }
    const sectors = Object.keys(SECTOR).filter((s) => supply.some((e) => byId.get(e.source)?.sector === s || byId.get(e.target)?.sector === s));
    const m: Record<string, Record<string, any[]>> = {};
    for (const e of supply) {
      const a = byId.get(e.source)?.sector || "Other", b = byId.get(e.target)?.sector || "Other";
      ((m[a] ??= {})[b] ??= []).push(e);
    }
    const max = Math.max(1, ...Object.values(m).flatMap((r) => Object.values(r).map((x) => x.length)));
    const ranked = [...deg.entries()].map(([id, x]) => ({ n: byId.get(id), ...x, total: x.sup + x.cus }))
      .filter((x) => x.n && !x.n.outside && !x.n.private).sort((a, b) => b.total - a.total);
    const mine = ranked.filter((x) => x.n.in_thesis || x.n.watched).slice(0, 16);
    return { byId, supply, deg, sectors: sectors.length ? sectors : ["Other"], m, max, hubs: ranked.slice(0, 24), mine };
  }, [g]);

  const go = (n: any) => router.push(`/supply-chain?focus=${n.entity_id}`);
  if (!d) return <Loader />;
  const hits = q.trim().length >= 2 ? (g.nodes as any[]).filter((n) => `${n.name} ${n.ticker ?? ""}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => (d.deg.get(b.id)?.sup ?? 0) + (d.deg.get(b.id)?.cus ?? 0) - (d.deg.get(a.id)?.sup ?? 0) - (d.deg.get(a.id)?.cus ?? 0)).slice(0, 8) : [];
  const cellEdges = cell ? (d.m[cell[0]]?.[cell[1]] ?? []).slice().sort((a, b) => (b.weight ?? 0) - (a.weight ?? 0)) : [];
  const short = (s: string) => SECTOR[s]?.short ?? s;

  const Pill = ({ x }: { x: any }) => (
    <button onClick={() => go(x.n)} className="flex items-center gap-1.5 rounded-sm border border-line-2 bg-panel px-2 py-1 text-xs hover:border-fg">
      <Logo id={x.n.entity_id} size={16} radius={2} name={x.n.label} /><span className="font-[600]">{x.n.ticker || x.n.name}</span>
      <span className="text-muted">{x.sup}↓ {x.cus}↑</span></button>);

  return (
    <div className="grid gap-8 xl:grid-cols-[360px_minmax(0,1fr)]">
      <div className="space-y-6">
        <section>
          <h3 className="kicker mb-1.5">Start from a company</h3>
          <div className="relative">
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or ticker, e.g. NVDA, Hershey…"
              onKeyDown={(e) => { if (e.key === "Enter" && hits[0]) go(hits[0]); }}
              className="h-10 w-full rounded-sm border border-line-2 bg-panel px-3 text-base" />
            {hits.length > 0 && (
              <div className="absolute left-0 right-0 top-11 z-20 border border-line-2 bg-panel p-1 shadow-lg">
                {hits.map((n) => (
                  <button key={n.id} onClick={() => go(n)} className="flex w-full items-center gap-2 px-2 py-1.5 text-left text-sm hover:bg-hover">
                    <Logo id={n.entity_id} size={18} radius={2} name={n.label} /><span className="font-[600]">{n.name}</span>
                    <span className="text-muted">{n.ticker}</span>
                    <span className="ml-auto text-2xs text-muted">{d.deg.get(n.id)?.sup ?? 0} suppliers · {d.deg.get(n.id)?.cus ?? 0} customers</span></button>))}
              </div>)}
          </div>
          <p className="mt-1 text-2xs text-muted">Opens the company's map: who supplies it, whom it supplies, and one step further each way.</p>
        </section>
        {d.mine.length > 0 && (
          <section><h3 className="kicker mb-1.5">In your theses and watchlists</h3>
            <div className="flex flex-wrap gap-1.5">{d.mine.map((x) => <Pill key={x.n.id} x={x} />)}</div></section>)}
        <section><h3 className="kicker mb-1.5">Most connected</h3>
          <div className="flex flex-wrap gap-1.5">{d.hubs.map((x) => <Pill key={x.n.id} x={x} />)}</div>
          <p className="mt-1 text-2xs text-muted">↓ suppliers · ↑ customers known with a source.</p></section>
        <section className="text-sm text-fg-2">
          <Chip active={priv} onClick={() => setPriv((p) => !p)}>Include private suppliers</Chip>
          <p className="mt-2">{d.supply.length.toLocaleString()} supplier links between {d.deg.size.toLocaleString()} companies.{" "}
            <Link href="/supply-chain?all=1" className="text-accent-ink hover:underline">Explore the full network →</Link></p>
        </section>
      </div>

      <section className="min-w-0">
        <h3 className="kicker mb-1">Who supplies whom, by sector</h3>
        <p className="mb-3 text-xs text-fg-2">Rows supply columns. Darker = more supplier links. Click a cell for the companies behind it.</p>
        <div className="overflow-x-auto">
          <table className="border-separate border-spacing-[3px] text-2xs">
            <thead><tr><th className="text-right text-muted">supplier ↓ · customer →</th>
              {d.sectors.map((c) => <th key={c} className="h-24 w-10 align-bottom"><span className="inline-block origin-bottom-left translate-x-4 -rotate-45 whitespace-nowrap font-[600]">{short(c)}</span></th>)}</tr></thead>
            <tbody>{d.sectors.map((r) => (
              <tr key={r}><th className="whitespace-nowrap pr-2 text-right font-[600]">{short(r)}</th>
                {d.sectors.map((c) => {
                  const n = d.m[r]?.[c]?.length ?? 0;
                  const on = cell && cell[0] === r && cell[1] === c;
                  return (
                    <td key={c} onClick={() => n && setCell(on ? null : [r, c])} title={`${short(r)} → ${short(c)}: ${n} links`}
                      className={`num h-10 w-10 text-center ${n ? "cursor-pointer" : ""} ${on ? "outline outline-2 outline-[var(--accent)]" : ""}`}
                      style={{ background: n ? `color-mix(in srgb, var(--accent) ${Math.round(12 + 78 * Math.sqrt(n / d.max))}%, var(--panel))` : "var(--panel-2)",
                               color: n / d.max > 0.35 ? "#fff" : undefined }}>{n || ""}</td>);
                })}</tr>))}</tbody>
          </table>
        </div>
        {cell && (
          <div className="mt-4 border-t-2 border-t-fg pt-2">
            <div className="kicker mb-1.5">{short(cell[0])} supplying {short(cell[1])} · {cellEdges.length} links</div>
            <ul className="grid gap-x-6 gap-y-1 text-sm md:grid-cols-2">{cellEdges.slice(0, 40).map((e) => {
              const a = d.byId.get(e.source), b = d.byId.get(e.target);
              return (
                <li key={e.id} className="flex items-center gap-1.5">
                  <button onClick={() => go(a)} className="font-[600] hover:text-accent-ink">{a.ticker || a.name}</button>
                  <span className="text-muted">→</span>
                  <button onClick={() => go(b)} className="font-[600] hover:text-accent-ink">{b.ticker || b.name}</button>
                  {e.note && <span className="truncate text-2xs text-muted">{e.note}</span>}</li>);
            })}</ul>
            {cellEdges.length > 40 && <p className="mt-1 text-2xs text-muted">+{cellEdges.length - 40} more</p>}
          </div>)}
      </section>
    </div>
  );
}
