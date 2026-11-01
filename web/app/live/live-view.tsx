"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { ago, capi } from "@/lib/api";
import { useLive, useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { VTable, type Col } from "@/components/table/VTable";
import { Badge, Chip } from "@/components/ui";

export function LiveView({ initial }: { initial: any[] }) {
  const [items, setItems] = useState(initial);
  const [channel, setChannel] = useState("");
  const [kinds, setKinds] = useState<string[]>(["item.new", "claim.new", "thesis.event", "source.health"]);
  const { events, flashedSources } = useLive();
  const { open: peek } = usePeek();
  const refresh = useCallback(() => capi("/live?limit=200").then(setItems).catch(() => {}), []);
  useLiveRefresh(["item.new", "claim.new"], refresh, 1200);

  const channels = Array.from(new Set(initial.map((i) => i.source.channel))).sort();
  const rows = channel ? items.filter((i) => i.source.channel === channel) : items;
  const cols: Col<any>[] = [
    { key: "t", header: "Fetched", width: 64, cell: (i) => <span className="num text-muted">{ago(i.fetched_at)}</span> },
    { key: "c", header: "Channel", width: 110, cell: (i) => <span className="text-muted">{i.source.channel}</span> },
    { key: "s", header: "Source", width: 180, cell: (i) => <span className="text-fg-2">{i.source.name}</span> },
    { key: "title", header: "Item", width: "minmax(300px,1fr)", cell: (i) => <a href={i.url} target="_blank" rel="noreferrer" className="hover:underline" onClick={(e) => e.stopPropagation()}>{i.title}</a> },
    { key: "x", header: "Extract", width: 90, cell: (i) => <Badge v={i.extract_status === "done" ? "ok" : i.extract_status} /> },
  ];
  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex shrink-0 flex-wrap items-center gap-1 border-b border-line px-3 py-1.5">
          <Chip active={!channel} onClick={() => setChannel("")}>all</Chip>
          {channels.map((c) => <Chip key={c} active={channel === c} onClick={() => setChannel(c)}>{c}</Chip>)}
        </div>
        <div className="min-h-0 flex-1">
          <VTable rows={rows} cols={cols} rowKey={(i) => i.id} onPeek={(i) => peek(`source:${i.source.id}`)}
            flash={(i) => flashedSources.has(i.source.id)} />
        </div>
      </div>
      <aside className="flex w-80 shrink-0 flex-col border-l border-line">
        <div className="flex shrink-0 flex-wrap gap-1 border-b border-line p-2">
          {["item.new", "claim.new", "thesis.event", "source.health"].map((k) => (
            <Chip key={k} active={kinds.includes(k)} onClick={() => setKinds((ks) => ks.includes(k) ? ks.filter((x) => x !== k) : [...ks, k])}>{k}</Chip>))}
        </div>
        <ul className="min-h-0 flex-1 space-y-1 overflow-auto p-2 text-xs">
          {events.filter((e) => kinds.includes(e.kind)).length === 0 && <li className="text-muted">Waiting for events…</li>}
          {events.filter((e) => kinds.includes(e.kind)).map((e, i) => (
            <li key={i} className="rounded border border-line bg-panel px-2 py-1">
              <div className="flex items-center gap-2"><span className="font-mono text-2xs">{e.kind}</span>
                {e.effect && <Badge v={e.effect} />}<span className="num ml-auto text-[10px] text-muted">{new Date(e.at).toLocaleTimeString()}</span></div>
              <div className="text-fg-2">
                {e.kind === "item.new" && <>{e.item_ids?.length} new · {e.source_id}</>}
                {e.kind === "claim.new" && <>{e.claim_ids?.length} claims · {e.act} act-grade</>}
                {e.kind === "thesis.event" && <Link className="text-accent hover:underline" href={`/theses/${e.thesis_id}?tab=events`}>thesis #{e.thesis_id} · {e.match} · claim #{e.claim_id}</Link>}
                {e.kind === "source.health" && <>{e.source_id}: {e.status}</>}
              </div>
            </li>))}
        </ul>
      </aside>
    </div>
  );
}
