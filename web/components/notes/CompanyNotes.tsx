"use client";

import { useEffect, useState } from "react";
import { capi } from "@/lib/api";
import { Logo } from "@/components/brand";
import { Badge, Panel } from "@/components/ui";
import { NoteView } from "@/components/notes/NoteView";

const KIND: Record<string, string> = { supplier_of: "supplies", competitor_of: "competes with", partner_of: "partners with" };

/** The company's living note, and its connection notes beside it. */
export function CompanyNotes({ entityId }: { entityId: number }) {
  const [edges, setEdges] = useState<any[]>([]);
  const [url, setUrl] = useState(`/notes/entity/${entityId}`);
  useEffect(() => { capi(`/notes/entity/${entityId}`).then((n) => setEdges(n.edges ?? [])).catch(() => setEdges([])); setUrl(`/notes/entity/${entityId}`); }, [entityId]);
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <div className="card p-5"><NoteView url={url} /></div>
      <Panel title={`Connection notes (${edges.length})`} pad={false}>
        <button onClick={() => setUrl(`/notes/entity/${entityId}`)} className="w-full border-b border-line px-4 py-2 text-left text-sm font-medium text-accent-ink hover:bg-hover">← Company note</button>
        <ul className="max-h-[720px] divide-y divide-line overflow-auto">{edges.map((e) => {
          const other = e.src_id === entityId ? { id: e.dst_id, name: e.b_name } : { id: e.src_id, name: e.a_name };
          const on = url.endsWith(`a=${e.src_id}&b=${e.dst_id}&kind=${e.link_kind}`);
          return (
            <li key={e.id}><button onClick={() => setUrl(`/notes/edge?a=${e.src_id}&b=${e.dst_id}&kind=${e.link_kind}`)}
              className={`flex w-full gap-2.5 px-4 py-2.5 text-left ${on ? "bg-sel" : "hover:bg-hover"}`}>
              <Logo id={other.id} size={26} name={other.name} />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-sm font-[600]">
                  <span className="truncate">{e.src_id === entityId ? `${KIND[e.link_kind] ?? e.link_kind} ${other.name}` : `${other.name} ${KIND[e.link_kind] ?? e.link_kind} it`}</span>
                  {e.basis === "evidence" && <Badge v="evidence" tone="positive" />}</span>
                <span className="line-clamp-2 text-xs text-fg-2">{e.headline ?? (e.version ? "" : "queued for writing")}</span>
              </span></button></li>);
        })}</ul>
      </Panel>
    </div>
  );
}
