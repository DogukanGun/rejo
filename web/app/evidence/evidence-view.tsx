"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useRef, useState } from "react";
import { capi, fmtDate, qs } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { VTable, type Col } from "@/components/table/VTable";
import { Badge, Chip, Empty } from "@/components/ui";

const FACET_ORDER: [string, string][] = [["decision", "Decision"], ["industry", "Industry"], ["stage", "Stage"], ["tier", "Source tier"],
  ["channel", "Channel"], ["evidence_class", "Class"], ["entity", "Entity"], ["metric_key", "Metric"]];

export function EvidenceView({ initial, params }: { initial: any; params: Record<string, string | undefined> }) {
  const [rows, setRows] = useState<any[]>(initial.items);
  const [cursor, setCursor] = useState<string | null>(initial.next_cursor);
  const loading = useRef(false);
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { open: peek } = usePeek();

  const setParam = (k: string, v?: string) => {
    const p = new URLSearchParams(sp.toString());
    if (v) p.set(k, v); else p.delete(k);
    p.delete("peek");
    router.push(`${pathname}?${p.toString()}`);
  };
  const toggle = (k: string, v: string) => {
    const cur = (params[k] ?? "").split(",").filter(Boolean);
    const next = cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v];
    setParam(k, k === "metric_key" ? (cur.includes(v) ? "" : v) : next.join(","));
  };
  const more = useCallback(() => {
    if (!cursor || loading.current) return;
    loading.current = true;
    capi(`/claims${qs({ ...params, cursor, limit: 100, facets: false })}`)
      .then((d) => { setRows((r) => [...r, ...d.items]); setCursor(d.next_cursor); })
      .finally(() => { loading.current = false; });
  }, [cursor, params]);

  const sort = params.sort ?? "date";
  const cols: Col<any>[] = [
    { key: "d", header: "Date", width: 84, sortKey: "date", cell: (c) => <span className="num text-muted">{fmtDate(c.as_of)}</span> },
    { key: "dec", header: "Decision", width: 100, cell: (c) => <Badge v={c.decision} /> },
    { key: "s", header: "Score", width: 56, align: "right", sortKey: "score", cell: (c) => <span className="num">{c.score ?? "—"}</span> },
    { key: "co", header: "Corr", width: 44, align: "right", cell: (c) => <span className="num text-muted">{c.corroboration || ""}</span> },
    { key: "t", header: "Claim", width: "minmax(280px,3fr)", cell: (c) => <span title={c.text}>{c.text}</span> },
    { key: "m", header: "Value", width: 110, align: "right", cell: (c) => c.value != null && c.metric_key !== "market_prob"
      ? <span className="num text-fg-2" title={c.metric_key}>{+Number(c.value).toFixed(3)}{c.unit ? ` ${c.unit}` : ""}</span>
      : c.metric_key === "market_prob" ? <span className="num text-fg-2">{(c.value * 100).toFixed(0)}% mkt</span> : null },
    { key: "e", header: "Entities", width: "minmax(120px,1fr)", cell: (c) => <span className="text-fg-2">{c.entities.join(", ")}</span> },
    { key: "src", header: "Source", width: "minmax(120px,1fr)", cell: (c) => <span className="text-fg-2">{c.source.name}</span> },
    { key: "tier", header: "T", width: 28, cell: (c) => <span className="num text-muted">{c.source.tier ?? "U"}</span> },
  ];

  const active = Object.entries(params).filter(([k, v]) => v && k !== "sort");
  return (
    <div className="flex h-full">
      <aside className="w-56 shrink-0 overflow-auto border-r border-line p-2">
        <input data-filter defaultValue={params.q} placeholder="Full-text search  ( / )"
          onKeyDown={(e) => { if (e.key === "Enter") setParam("q", (e.target as HTMLInputElement).value); }}
          className="mb-2 h-7 w-full rounded border border-line bg-panel px-2 placeholder:text-muted" />
        <div className="mb-2 grid grid-cols-2 gap-1">
          <input type="date" defaultValue={params.date_from} onChange={(e) => setParam("date_from", e.target.value)}
            className="h-7 rounded border border-line bg-panel px-1 text-2xs" aria-label="From date" />
          <input type="date" defaultValue={params.date_to} onChange={(e) => setParam("date_to", e.target.value)}
            className="h-7 rounded border border-line bg-panel px-1 text-2xs" aria-label="To date" />
        </div>
        {FACET_ORDER.map(([k, label]) => {
          const vals = initial.facets?.[k] ?? [];
          if (!vals.length) return null;
          const sel = (params[k] ?? "").split(",");
          return (
            <div key={k} className="mb-3">
              <div className="mb-0.5 text-[10px] uppercase tracking-wide text-muted">{label}</div>
              {vals.slice(0, k === "entity" || k === "metric_key" ? 12 : 25).map((f: any) => {
                const on = sel.includes(String(f.value));
                return (
                  <button key={String(f.value)} onClick={() => toggle(k, String(f.value))}
                    className={`flex h-6 w-full items-center justify-between rounded px-1.5 text-left text-xs ${on ? "bg-sel text-fg" : "text-fg-2 hover:bg-panel-2"}`}>
                    <span className="truncate">{f.label ?? f.value}</span><span className="num text-2xs text-muted">{f.n}</span>
                  </button>
                );
              })}
            </div>
          );
        })}
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-9 shrink-0 items-center gap-2 border-b border-line px-3">
          <span className="num text-fg">{initial.total?.toLocaleString() ?? rows.length}</span><span className="text-muted">claims</span>
          {active.map(([k, v]) => <Chip key={k} active onClick={() => setParam(k, "")}>{k}: {v} ×</Chip>)}
          {active.length > 0 && <button className="text-2xs text-muted hover:text-fg" onClick={() => router.push(pathname)}>clear</button>}
          <button onClick={async () => {
            const name = prompt("Name this search", active.map(([k, v]) => `${k}: ${v}`).join(", ") || "All claims");
            if (!name) return;
            const alert = confirm("Alert me when new claims match this search?");
            await capi("/searches", { method: "POST", headers: { "content-type": "application/json" },
              body: JSON.stringify({ name, params: Object.fromEntries(active), alert }) });
            router.push("/watchlists?tab=searches");
          }} className="ml-auto h-7 rounded-md border border-line-2 bg-panel px-2.5 text-sm font-medium hover:border-line-3">Save search / alert</button>
        </div>
        <div className="min-h-0 flex-1">
          <VTable rows={rows} cols={cols} rowKey={(c) => c.id} sort={sort} onSort={(k) => setParam("sort", k)}
            onPeek={(c) => peek(`claim:${c.id}`)} onOpen={(c) => peek(`claim:${c.id}`)} onEndReached={more}
            empty={<Empty>No claims match these filters.</Empty>} />
        </div>
      </div>
    </div>
  );
}
