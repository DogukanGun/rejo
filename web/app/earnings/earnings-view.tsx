"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { pct } from "@/lib/api";
import { Logo, SectorChip } from "@/components/brand";
import { money } from "@/components/channel/ChannelCheck";
import { Badge, Chip, Empty, PageHead } from "@/components/ui";

const day = (d: string) => new Date(d + "T12:00:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });

/** The earnings calendar: who reports when, what consensus expects, what the chain implies, and whether it matters to us. */
export function EarningsView({ initial }: { initial: any }) {
  const [covered, setCovered] = useState(false);
  const rows = useMemo(() => (initial.items as any[]).filter((r) => !covered || r.matters.length > 0), [initial, covered]);
  const byDay = useMemo(() => {
    const m = new Map<string, any[]>();
    for (const r of rows) m.set(r.report_date, [...(m.get(r.report_date) ?? []), r]);
    return [...m.entries()];
  }, [rows]);
  const today = new Date().toISOString().slice(0, 10);

  return (
    <div className="mx-auto max-w-[1200px] space-y-6 px-8 py-7">
      <PageHead eyebrow="Markets · earnings" title="The season ahead"
        subtitle="Every print in the next six weeks. For the companies your theses depend on, rejo writes a prep sheet three days before — the bar, what to listen for, what a beat or miss does to each thesis — and a post-mortem after." />
      <div className="flex items-center gap-2">
        <Chip active={!covered} onClick={() => setCovered(false)}>Whole universe</Chip>
        <Chip active={covered} onClick={() => setCovered(true)}>Only what matters to us</Chip>
        <span className="ml-auto text-xs text-muted">{rows.length} prints</span>
      </div>
      {byDay.length === 0 ? <Empty>No prints in this window.</Empty> : byDay.map(([d, list]) => (
        <section key={d}>
          <h2 className="flex items-baseline gap-3 border-b-2 border-b-fg pb-1.5">
            <span className="headline text-2xl">{day(d)}</span>
            {d === today && <span className="kicker">Today</span>}
            {d < today && <span className="kicker quiet">Reported</span>}
            <span className="ml-auto text-xs text-muted">{list.length}</span></h2>
          <ul className="divide-y divide-line">{list.map((r) => {
            const c = r.consensus ?? {};
            return (
              <li key={r.entity_id}>
                <Link href={`/companies/${r.entity_id}?tab=earnings`} className="grid grid-cols-[minmax(0,2.2fr)_1fr_1fr_1fr_auto] items-center gap-4 py-2.5 hover:bg-hover">
                  <span className="flex min-w-0 items-center gap-2.5"><Logo id={r.entity_id} size={28} radius={2} name={r.ticker} />
                    <span className="min-w-0"><span className="font-[600]">{r.name}</span> <span className="mono text-muted">{r.ticker}</span>
                      <span className="block"><SectorChip sector={r.sector} href={false} /></span></span></span>
                  <span className="num text-sm"><span className="block text-2xs text-muted">Consensus rev</span>{money(c.revenue_avg)} <span className="text-muted">{c.revenue_growth != null ? pct(c.revenue_growth, 0) : ""}</span></span>
                  <span className="num text-sm"><span className="block text-2xs text-muted">Chain-implied</span>
                    {r.implied ? <>{money(r.implied)} <span className={r.gap > 0 ? "text-up" : "text-down"}>{r.gap != null ? pct(r.gap) : ""}</span></> : <span className="text-muted">no signal</span>}</span>
                  <span className="num text-sm"><span className="block text-2xs text-muted">EPS est · 30d rev</span>{c.eps_avg?.toFixed(2) ?? "—"} <span className="text-muted">{pct(c.eps_rev_30d)}</span></span>
                  <span className="flex flex-wrap justify-end gap-1">{r.matters.map((m: string) => <Badge key={m} v={m} tone="accent" />)}
                    {r.prep_stage && <Badge v={r.prep_stage === "post" ? "post-mortem" : "prep ready"} tone="positive" />}</span>
                </Link></li>);
          })}</ul>
        </section>))}
    </div>
  );
}
