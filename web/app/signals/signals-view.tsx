"use client";

import { useRouter } from "next/navigation";
import { qs } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { SignalRow } from "@/components/signals/SignalRow";
import { Chip, Empty, PageHead, Panel } from "@/components/ui";

type Filter = { days: string; kind: string; watchlist: string; sev: string };

export function SignalsView({ data, lists, f }: { data: any; lists: any[]; f: Filter }) {
  const router = useRouter();
  useLiveRefresh(["signal.new"], () => router.refresh(), 2000);
  const go = (p: Partial<Filter>) => router.push(`/signals${qs({ ...f, ...p })}`);
  return (
    <div className="mx-auto max-w-[1100px] space-y-5 px-7 py-6">
      <PageHead eyebrow="Markets" title="Company signals"
        subtitle="Insider trades, stakes, executive and auditor changes, read from SEC filings within hours. Dates are filing dates. Pay-related transactions and pre-arranged plans are left out." />
      <div className="flex flex-wrap items-center gap-1.5">
        {[["7", "7d"], ["30", "30d"], ["90", "90d"], ["365", "1y"]].map(([v, l]) => <Chip key={v} active={f.days === v} onClick={() => go({ days: v })}>{l}</Chip>)}
        <span className="mx-1 h-4 w-px bg-line-2" />
        {[["3", "Strong"], ["2", "Notable+"], ["1", "All"]].map(([v, l]) => <Chip key={v} active={f.sev === v} onClick={() => go({ sev: v })}>{l}</Chip>)}
        {lists.length > 0 && <><span className="mx-1 h-4 w-px bg-line-2" />
          <Chip active={!f.watchlist} onClick={() => go({ watchlist: "" })}>All companies</Chip>
          {lists.map((w) => <Chip key={w.id} active={f.watchlist === String(w.id)} onClick={() => go({ watchlist: String(w.id) })}>{w.name}</Chip>)}</>}
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Chip active={!f.kind} onClick={() => go({ kind: "" })}>Every kind <span className="num">{data.total}</span></Chip>
        {data.kinds.filter((k: any) => k.n > 0 || k.kind === f.kind).map((k: any) => (
          <Chip key={k.kind} active={f.kind === k.kind} onClick={() => go({ kind: k.kind })}>{k.label} <span className="num">{k.n}</span></Chip>))}
      </div>
      <Panel pad={false}>
        {data.items.length ? <ul className="divide-y divide-line">{data.items.map((g: any) => <SignalRow key={g.id} g={g} />)}</ul>
          : <Empty>No signals for this filter.</Empty>}
      </Panel>
    </div>
  );
}
