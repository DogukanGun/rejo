"use client";

import { useEffect, useState } from "react";
import { ago, capi, qs } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { Logo, SECTOR } from "@/components/brand";
import { NoteView } from "@/components/notes/NoteView";
import { Badge, Chip, Empty, PageHead, Panel, Stat } from "@/components/ui";

export function KnowledgeView({ initial }: { initial: any }) {
  const [d, setD] = useState(initial);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [basis, setBasis] = useState("");
  const [sector, setSector] = useState("");
  const [open, setOpen] = useState<number | null>(initial.items[0]?.id ?? null);
  const load = () => capi(`/notes${qs({ q: q || undefined, kind: kind || undefined, basis: basis || undefined, sector: sector || undefined, limit: 120 })}`).then(setD);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [q, kind, basis, sector]); // eslint-disable-line react-hooks/exhaustive-deps
  useLiveRefresh(["note.updated"], load, 2000);
  const st = d.status;
  const byKind = (k: string) => st.kinds.find((x: any) => x.kind === k) ?? { total: 0, written: 0, dirty: 0, evidence: 0 };

  return (
    <div className="mx-auto max-w-[1600px] space-y-4 px-7 py-6">
      <PageHead eyebrow="Knowledge" title="Living notes on every company and connection"
        subtitle="An agent keeps a Markdown note for each company and each company-to-company link, rewriting it (at most hourly) when new evidence arrives. Every sentence carries its receipts. These notes are the context rejo injects when it writes theses, ideas and read-across." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Company notes" value={<>{byKind("entity").written}<span className="text-muted">/{byKind("entity").total}</span></>} sub={`${byKind("entity").dirty} waiting for an update`} />
        <Stat label="Connection notes" value={<>{byKind("edge").written}<span className="text-muted">/{byKind("edge").total}</span></>} sub={`${byKind("edge").evidence} backed by shared evidence`} />
        <Stat label="Notes spend today" value={`$${st.usd_today.toFixed(2)}`} sub={`budget $${st.budget.toFixed(0)}/day`} />
        <Stat label="Freshness" value="≤ 1 hour" sub="after new evidence touches a note" />
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search notes: company, topic, number…" data-filter
          className="h-9 w-72 rounded-lg border border-line-2 bg-panel px-3 text-sm" />
        {[["", "All"], ["entity", "Companies"], ["edge", "Connections"]].map(([k, l]) => <Chip key={k} active={kind === k} onClick={() => setKind(k)}>{l}</Chip>)}
        <span className="mx-1 h-4 w-px bg-line-2" />
        {[["", "Any basis"], ["evidence", "Evidence-backed"], ["structural", "Structural"]].map(([k, l]) => <Chip key={k} active={basis === k} onClick={() => setBasis(k)}>{l}</Chip>)}
        <select value={sector} onChange={(e) => setSector(e.target.value)} aria-label="Sector" className="h-8 rounded-md border border-line-2 bg-panel px-2 text-sm">
          <option value="">All sectors</option>{Object.keys(SECTOR).map((k) => <option key={k}>{k}</option>)}</select>
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
        <Panel title="Recently rewritten" pad={false}>
          {d.items.length === 0 ? <Empty>No notes match.</Empty> : (
            <ul className="max-h-[calc(100vh-330px)] divide-y divide-line overflow-auto">{d.items.map((n: any) => (
              <li key={n.id}><button onClick={() => setOpen(n.id)} className={`flex w-full gap-3 px-4 py-3 text-left ${open === n.id ? "bg-sel" : "hover:bg-hover"}`}>
                {n.kind === "entity" ? <Logo id={n.entity_id} size={30} name={n.title} />
                  : <span className="relative h-[30px] w-[42px] shrink-0"><span className="absolute left-0 top-0"><Logo id={n.src_id} size={24} radius={12} /></span>
                      <span className="absolute bottom-0 right-0"><Logo id={n.dst_id} size={24} radius={12} /></span></span>}
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5"><span className="truncate text-base font-[650]">{n.title}</span>
                    {n.kind === "edge" && <Badge v={n.link_kind.replace("_of", "")} tone="neutral" />}
                    {n.basis === "structural" && <Badge v="structural" tone="neutral" />}</span>
                  <span className="line-clamp-2 text-sm text-fg-2">{n.headline}</span>
                  {n.changed?.lines?.length > 0 && <span className="mt-0.5 block truncate text-2xs text-[var(--warn)]">New: {n.changed.lines[0]}</span>}
                </span>
                <span className="shrink-0 text-right text-2xs text-muted">v{n.version}<br />{ago(n.last_built_at)}</span>
              </button></li>))}</ul>)}
        </Panel>
        <div className="card max-h-[calc(100vh-300px)] overflow-auto p-5">{open ? <NoteView url={`/notes/${open}`} /> : <Empty>Pick a note.</Empty>}</div>
      </div>
    </div>
  );
}
