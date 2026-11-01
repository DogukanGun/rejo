"use client";

import Link from "next/link";
import { fmtDate, pct } from "@/lib/api";
import { Logo } from "@/components/brand";
import { Badge } from "@/components/ui";
import { PathChain } from "@/components/transmission/PathChain";

const P = (v?: number | null, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`);
const CLASS: Record<string, string> = {
  peer: "competitor", customer: "customer", supplier: "supplier", shares_customer: "sells to the same customers",
  shares_supplier: "buys from the same suppliers", "supplier.supplier": "supplier's supplier", "customer.customer": "customer's customer",
  peer2: "two steps", far: "three steps",
};

/** Expected vs realised bar: how far the linked name has gone toward what the link implies. */
export function GapBar({ expected, realized }: { expected?: number | null; realized?: number | null }) {
  const vals = [expected ?? 0, realized ?? 0, 0];
  const span = Math.max(0.004, ...vals.map(Math.abs)) * 1.25;
  const x = (v: number) => 50 + (v / span) * 50;
  return (
    <div className="relative h-6 w-full">
      <div className="absolute inset-x-0 top-3 h-px bg-line-2" />
      <div className="absolute top-1.5 h-3 w-px bg-line-3" style={{ left: "50%" }} />
      {expected != null && <div className="absolute top-2 h-2 bg-accent-soft" style={{ left: `${Math.min(x(0), x(expected))}%`, width: `${Math.abs(x(expected) - x(0))}%` }} />}
      {expected != null && <div className="absolute top-0.5 h-5 w-[3px] bg-accent" style={{ left: `calc(${x(expected)}% - 1px)` }} title={`expected ${P(expected, 2)}`} />}
      {realized != null && <div className="absolute top-1 h-4 w-[3px] bg-fg" style={{ left: `calc(${x(realized)}% - 1px)` }} title={`so far ${P(realized, 2)}`} />}
    </div>
  );
}

/** One linked company: what the event should do to it, what it has done, the gap, timing, path and hedge. */
export function ImpactRow({ it, scenario = false }: { it: any; scenario?: boolean }) {
  const days = it.next_report ? Math.round((new Date(it.next_report).getTime() - Date.now()) / 86400000) : null;
  return (
    <div className="border-b border-line py-3">
      <div className="grid grid-cols-[minmax(0,1.3fr)_minmax(140px,1fr)_auto] items-center gap-4">
        <div className="flex min-w-0 items-center gap-2">
          <Logo id={it.target_id} size={26} radius={2} name={it.target_ticker} />
          <div className="min-w-0">
            <Link href={`/companies/${it.target_id}?tab=transmission`} className="font-[650] hover:underline">{it.target_name}</Link>
            <span className="mono ml-1.5 text-2xs text-muted">{it.target_ticker}</span>
            {it.in_book && <Badge v={`in book · ${it.in_book}`} tone="accent" />}
            <div className="text-2xs text-fg-2">{CLASS[it.link_class] ?? it.link_class} · exposure {it.exposure.toFixed(2)} · {it.hops} hop{it.hops > 1 ? "s" : ""}</div>
          </div>
        </div>
        {scenario ? (
          <div className="num text-sm"><span className="text-up">beat → {P(it.expected, 2)}</span> · <span className="text-down">miss → {P(-it.expected, 2)}</span></div>
        ) : (
          <div>
            <GapBar expected={it.expected} realized={it.realized} />
            <div className="num flex justify-between text-2xs text-fg-2"><span>link implies {P(it.expected, 2)}</span><span>so far {P(it.realized, 2)}</span></div>
          </div>)}
        <div className="flex flex-col items-end gap-1 text-2xs">
          {!scenario && it.gap != null && <span className={`num text-sm font-[700] ${it.gap > 0 ? "text-up" : "text-down"}`}>gap {P(it.gap, 2)}</span>}
          {it.consensus_rev != null && <span className={Math.abs(it.consensus_rev) < 0.002 ? "font-[600] text-[var(--warn)]" : "text-fg-2"}>
            {Math.abs(it.consensus_rev) < 0.002 ? "estimates haven't moved" : `estimates ${P(it.consensus_rev)}`}</span>}
          {days != null && days >= 0 && days <= 60 && <span className="text-fg-2">reports {fmtDate(it.next_report)} · in {days}d</span>}
        </div>
      </div>
      <div className="mt-2 grid gap-3 md:grid-cols-[minmax(0,1fr)_auto]">
        <div className="space-y-1">{(it.paths ?? []).slice(0, 2).map((p: any, i: number) => <PathChain key={i} path={p} />)}</div>
        {it.hedge && (
          <div className="text-2xs text-fg-2 md:max-w-[260px] md:text-right">
            <span className="kicker quiet mr-1">Hedge</span>vs <Link href={`/companies/${it.hedge.entity_id}`} className="font-[600] text-fg hover:underline">{it.hedge.ticker}</Link> at {it.hedge.ratio}× · {it.hedge.why}
          </div>)}
      </div>
    </div>
  );
}
