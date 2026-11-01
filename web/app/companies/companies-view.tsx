"use client";

import Link from "next/link";
import { Logo } from "@/components/brand";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";
import { capi, fmtDate, qs } from "@/lib/api";
import { useLive, useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { VTable, type Col } from "@/components/table/VTable";
import { Sparkline } from "@/components/charts/Sparkline";
import { Avatar, Chip, Delta, Empty, PageHead } from "@/components/ui";
import { MARKET_NAV, SubNav } from "@/components/SubNav";

export function CompaniesView({ initial, params, lists }: { initial: any; params: Record<string, string | undefined>; lists: any[] }) {
  const [data, setData] = useState(initial);
  const router = useRouter();
  const sp = useSearchParams();
  const { open } = usePeek();
  const { flashedEntities } = useLive();
  const set = (k: string, v?: string) => { const p = new URLSearchParams(sp.toString()); if (v) p.set(k, v); else p.delete(k); router.push(`/companies?${p.toString()}`); };
  const refresh = useCallback(() => { capi(`/radar${qs(params)}`).then(setData).catch(() => {}); }, [params]);
  useLiveRefresh(["claim.new"], refresh, 3000);
  const watched = new Set(lists.flatMap((w) => w.entities.map((e: any) => e.id)));
  const days = Array.from({ length: 30 }, (_, i) => new Date(Date.now() - (29 - i) * 86400000).toISOString().slice(0, 10));

  const cols: Col<any>[] = [
    { key: "name", header: "Company", width: "minmax(200px,1.3fr)", cell: (r) => (
      <span className="flex items-center gap-2"><Logo id={r.id} size={22} radius={2} name={r.ticker ?? r.name} />
        <Link href={`/companies/${r.id}`} onClick={(e) => e.stopPropagation()} className="truncate font-medium hover:underline">{r.name}</Link>
        {r.ticker && <span className="num text-2xs text-muted">{r.ticker}</span>}
        {watched.has(r.id) && <span className="text-accent-ink" title="On a watchlist">★</span>}</span>) },
    { key: "stage", header: "Stage", width: 150, cell: (r) => <span className="truncate text-xs text-fg-2" title={r.industry ?? ""}>{r.stage ?? "—"}</span> },
    { key: "px", header: "30D", width: 82, align: "right", cell: (r) => <Delta v={r.price_30d} /> },
    { key: "spark", header: "Evidence · 30d", width: 136, cell: (r) => <Sparkline values={r.spark} highlight={r.spark_act} days={days} label={`${r.name} daily claims`} /> },
    { key: "n", header: `Claims ${data.window}d`, width: 84, align: "right", cell: (r) => <span className="num">{r.n}</span> },
    { key: "act", header: "Act/Inv", width: 70, align: "right", cell: (r) => <span className="num">{r.n_act}<span className="text-muted">/{r.n_inv}</span></span> },
    { key: "src", header: "Sources", width: 64, align: "right", cell: (r) => <span className="num">{r.n_sources}</span> },
    { key: "vel", header: "Δ base", width: 64, align: "right", cell: (r) => r.velocity == null ? <span className="text-2xs text-muted">new</span> : <span className="num">×{r.velocity}</span> },
    { key: "theses", header: "Theses", width: 62, align: "right", cell: (r) => r.theses.length ? <span className="num">{r.theses.length}{r.theses.some((t: any) => t.open_events) && <span className="ml-1 text-down">●</span>}</span> : <span className="text-muted">—</span> },
    { key: "latest", header: "Latest signal", width: "minmax(220px,2fr)", cell: (r) => r.latest
      ? <span className="text-fg-2" title={r.latest.text}><span className="num mr-1.5 text-muted">{fmtDate(r.latest.as_of).slice(5)}</span>{r.latest.text}</span> : <span className="text-muted">—</span> },
  ];

  return (
    <div className="flex h-full flex-col">
      <div className="shrink-0 space-y-3 border-b border-line px-7 pb-3 pt-6">
        <SubNav items={MARKET_NAV} />
        <PageHead eyebrow="Coverage" title="Companies & movers"
          subtitle="Ranked by evidence momentum: claim volume, act-grade share, change versus the 28-day baseline, and source breadth." />
        <div className="flex flex-wrap items-center gap-1.5">
          {[["1", "1D"], ["7", "7D"], ["30", "30D"]].map(([w, l]) => <Chip key={w} active={params.window === w} onClick={() => set("window", w)}>{l}</Chip>)}
          <span className="mx-1 h-5 w-px bg-line-2" />
          {[["company", "Companies"], ["technology", "Technologies"], ["product", "Products"], ["market", "Markets"], ["", "All"]].map(([k, l]) => (
            <Chip key={k || "all"} active={(params.kind ?? "") === k} onClick={() => set("kind", k || "all")}>{l}</Chip>))}
          <span className="mx-1 h-5 w-px bg-line-2" />
          <Chip active={!!params.with_theses} onClick={() => set("with_theses", params.with_theses ? "" : "true")}>With theses</Chip>
          <span className="num ml-auto text-xs text-muted">{data.items.length} shown</span>
        </div>
      </div>
      <div className="min-h-0 flex-1 bg-panel">
        <VTable rows={data.items} cols={cols} rowKey={(r) => r.id} onPeek={(r) => open(`entity:${r.id}`)} onOpen={(r) => router.push(`/companies/${r.id}`)}
          flash={(r) => flashedEntities.has(r.id)} empty={<Empty>No entities match these filters.</Empty>} />
      </div>
    </div>
  );
}
