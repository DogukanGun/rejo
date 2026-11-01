"use client";

import { useState } from "react";

type Map = { holdings: { id: number; name: string; ticker: string; weight: number | null }[];
  suppliers: { id: number; name: string; shared: boolean }[]; links: { supplier: number; holding: number; what: string; url: string | null }[] };

/** Their holdings (right) and the sourced suppliers behind them (left). Shared suppliers, the ones several holdings
 * depend on, are highlighted; hovering a name lights up its links. */
export function HoldingsMap({ m, onTouch }: { m: Map; onTouch?: () => void }) {
  const [on, setOn] = useState<string | null>(null);
  const row = 30, top = 22, W = 780, xs = 290, xh = W - 230;
  const H = top * 2 + row * (Math.max(m.suppliers.length, m.holdings.length) - 1);
  const span = H - top * 2;   // both columns spread evenly over the same height
  const y = (i: number, n: number) => (n <= 1 ? top + span / 2 : top + (i * span) / (n - 1));
  const yS = (i: number) => y(i, m.suppliers.length), yH = (i: number) => y(i, m.holdings.length);
  const si = new Map(m.suppliers.map((s, i) => [s.id, i])), hi = new Map(m.holdings.map((h, i) => [h.id, i]));
  const lit = (l: Map["links"][number]) => !on || on === `s${l.supplier}` || on === `h${l.holding}`;
  const touch = (k: string | null) => { setOn(k); if (k) onTouch?.(); };
  const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  return (
    <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full min-w-[620px]" role="img" aria-label="Your holdings and their suppliers" onMouseLeave={() => setOn(null)}>
      {m.links.map((l, i) => {
        const a = si.get(l.supplier), b = hi.get(l.holding);
        if (a == null || b == null) return null;
        const y1 = yS(a), y2 = yH(b), shared = m.suppliers[a].shared;
        return (
          <path key={i} d={`M ${xs + 8} ${y1} C ${(xs + xh) / 2} ${y1}, ${(xs + xh) / 2} ${y2}, ${xh - 8} ${y2}`} fill="none"
            stroke={shared ? "var(--accent)" : "var(--line-3)"} strokeWidth={lit(l) && on ? 2.2 : shared ? 1.6 : 1}
            opacity={lit(l) ? (shared ? 0.85 : 0.6) : 0.08}>
            <title>{`${m.suppliers[a].name} → ${m.holdings[b].name}${l.what ? `: ${l.what}` : ""}${l.url ? `\n${l.url}` : ""}`}</title>
          </path>);
      })}
      {m.suppliers.map((s, i) => (
        <g key={s.id} onMouseEnter={() => touch(`s${s.id}`)} onClick={() => touch(`s${s.id}`)} className="cursor-pointer">
          <circle cx={xs} cy={yS(i)} r={s.shared ? 6 : 4.5} fill={s.shared ? "var(--accent)" : "var(--panel)"} stroke={s.shared ? "var(--accent)" : "var(--line-3)"} strokeWidth={1.5} />
          <text x={xs - 12} y={yS(i) + 4} textAnchor="end" fontSize={13} fontWeight={s.shared ? 650 : 400}
            fill={!on || on === `s${s.id}` ? "var(--fg)" : "var(--muted)"}>{cut(s.name, 28)}</text>
        </g>))}
      {m.holdings.map((h, i) => (
        <g key={h.id} onMouseEnter={() => touch(`h${h.id}`)} onClick={() => touch(`h${h.id}`)} className="cursor-pointer">
          <circle cx={xh} cy={yH(i)} r={6} fill="var(--fg)" />
          <text x={xh + 12} y={yH(i) + 4} fontSize={13} fontWeight={650} fill={!on || on === `h${h.id}` ? "var(--fg)" : "var(--muted)"}>
            {cut(h.name, 22)}<tspan fontWeight={400} fill="var(--muted)">{h.weight ? `  ${h.weight}%` : ""}</tspan></text>
        </g>))}
    </svg>
    </div>
  );
}
