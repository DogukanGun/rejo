"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { heat } from "@/components/charts/mini";
import { Avatar, Button, Empty, PageHead, Panel } from "@/components/ui";

const J = { "content-type": "application/json" };
const DEFAULT_QS = ["Revenue / demand signal", "Margin and pricing", "Capex or capacity plans", "Supply constraint or bottleneck", "Key risk"];
const TIER_RANK: Record<string, number> = { A: 1, B: 0.75, C: 0.45, U: 0.5, X: 0.05 };

export function GridView({ grids, lists, grid, presetWatchlist }: { grids: any[]; lists: any[]; grid: any; presetWatchlist: number | null }) {
  const router = useRouter();
  const { open } = usePeek();
  const [busy, setBusy] = useState<string | null>(null);
  const [shade, setShade] = useState<"score" | "recency">("score");
  const [draft, setDraft] = useState({ name: "", watchlist_id: presetWatchlist ?? lists[0]?.id ?? null, questions: DEFAULT_QS.join("\n") });
  const creating = !grid || presetWatchlist != null;

  const create = async () => {
    if (!draft.watchlist_id) return alert("Create a watchlist first (Watchlists page).");
    const qs = draft.questions.split("\n").map((q) => q.trim()).filter(Boolean).map((q) => ({ q }));
    const wl = lists.find((w) => w.id === Number(draft.watchlist_id));
    const { id } = await capi("/grids", { method: "POST", headers: J, body: JSON.stringify({ name: draft.name || `${wl?.name ?? "Grid"} grid`, watchlist_id: Number(draft.watchlist_id), questions: qs }) });
    setBusy("Filling from evidence…");
    await capi(`/grids/${id}/fill`, { method: "POST" });
    setBusy(null);
    router.push(`/grid?id=${id}`);
  };
  const fill = async (llm: boolean) => {
    setBusy(llm ? "Writing cited answers with Grok…" : "Refreshing from evidence…");
    try { await capi(`/grids/${grid.id}/fill?use_llm=${llm}`, { method: "POST" }); } finally { setBusy(null); router.refresh(); }
  };

  const cellShade = (c: any) => {
    if (!c?.claims?.length) return {};
    if (shade === "recency") {
      const age = (Date.now() - new Date(c.latest).getTime()) / 86400000;
      return heat(Math.max(0, 1 - age / 60) * 0.85);
    }
    return heat(Math.max(0, ((c.score ?? 50) - 45) / 45) * 0.9 * (TIER_RANK[c.best_tier] ?? 0.5) + 0.05);
  };

  return (
    <div className="space-y-5 px-7 py-6">
      <PageHead eyebrow="Research grid" title={grid && !creating ? grid.name : "New grid"}
        subtitle="Rows are entities from a watchlist, columns are questions. Each cell is grounded in the best-scoring claims and cites them; click a cell to open its source."
        actions={grids.length > 0 && (
          <select value={grid?.id ?? ""} onChange={(e) => router.push(e.target.value ? `/grid?id=${e.target.value}` : "/grid?watchlist=" + (lists[0]?.id ?? ""))}
            className="h-[34px] rounded-md border border-line-2 bg-panel px-2 text-sm" aria-label="Grid">
            {grids.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}<option value="">+ New grid</option>
          </select>)} />

      {creating && (
        <Panel title="Set up a grid">
          {lists.length === 0 ? <Empty>Create a watchlist first; its entities become the grid rows.</Empty> : (
            <div className="grid gap-4 md:grid-cols-[260px_1fr]">
              <div className="space-y-3">
                <label className="block text-sm text-fg-2">Name<input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                  className="mt-1 h-[34px] w-full rounded-md border border-line-2 bg-panel px-2" placeholder="e.g. Memory supply chain" /></label>
                <label className="block text-sm text-fg-2">Rows from watchlist<select value={draft.watchlist_id ?? ""} onChange={(e) => setDraft({ ...draft, watchlist_id: Number(e.target.value) })}
                  className="mt-1 h-[34px] w-full rounded-md border border-line-2 bg-panel px-2">{lists.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.entities.length})</option>)}</select></label>
                <Button kind="primary" onClick={create} disabled={!!busy}>{busy ?? "Create and fill"}</Button>
              </div>
              <label className="block text-sm text-fg-2">Columns — one question per line
                <textarea value={draft.questions} onChange={(e) => setDraft({ ...draft, questions: e.target.value })} rows={7}
                  className="mt-1 w-full rounded-md border border-line-2 bg-panel p-2 text-sm" /></label>
            </div>)}
        </Panel>)}

      {grid && !creating && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={() => fill(false)} disabled={!!busy}>Refresh from evidence</Button>
            <Button kind="primary" onClick={() => fill(true)} disabled={!!busy} title="One cheap Grok call per cell with evidence; respects the daily LLM budget">Write cited answers</Button>
            {busy && <span className="text-sm text-muted">{busy}</span>}
            <span className="ml-auto flex items-center gap-2 text-xs text-fg-2">Shade by
              {(["score", "recency"] as const).map((k) => <button key={k} onClick={() => setShade(k)}
                className={`rounded-md border px-2 py-0.5 ${shade === k ? "border-accent text-accent-ink" : "border-line-2"}`}>{k}</button>)}</span>
          </div>
          {grid.rows.length === 0 ? <Panel><Empty>The watchlist behind this grid is empty.</Empty></Panel> : (
            <div className="overflow-auto rounded-lg border border-line-2 bg-panel">
              <table className="w-full border-collapse text-sm">
                <thead><tr className="border-b border-line-2">
                  <th className="sticky left-0 z-10 w-56 bg-panel px-3 py-2.5 text-left kicker">Entity</th>
                  {grid.questions.map((q: any, i: number) => <th key={i} className="min-w-[230px] px-3 py-2.5 text-left kicker">{q.q}</th>)}
                </tr></thead>
                <tbody>{grid.rows.map((r: any) => (
                  <tr key={r.id} className="border-b border-line align-top">
                    <td className="sticky left-0 z-10 bg-panel px-3 py-3"><a href={`/companies/${r.id}`} className="flex items-center gap-2 font-medium hover:underline">
                      <Avatar name={r.ticker ?? r.name} size={24} />{r.name}</a>{r.ticker && <span className="num ml-8 text-2xs text-muted">{r.ticker}</span>}</td>
                    {grid.questions.map((_: any, qi: number) => {
                      const c = grid.cells[`${r.id}:${qi}`];
                      const has = c?.claims?.length > 0;
                      return (
                        <td key={qi} className="p-1">
                          <button disabled={!has} onClick={() => has && open(`claim:${c.claims[0].id}`)}
                            className="block h-full min-h-[84px] w-full rounded-md p-2 text-left disabled:cursor-default" style={cellShade(c)}>
                            {!c ? <span className="text-xs text-muted">Not filled</span> : !has ? <span className="text-xs text-muted">No evidence yet</span> : (<>
                              <span className="line-clamp-3 text-sm leading-snug">{c.answer}</span>
                              <span className="mt-1.5 flex flex-wrap items-center gap-1.5 text-2xs opacity-80">
                                <span className="num">{fmtDate(c.latest)}</span><span>· tier {c.best_tier}</span>
                                <span title={c.sources > 1 ? "Corroborated by more than one source" : "Single source"}>· {c.sources > 1 ? "● confirmed" : "○ single source"}</span>
                                {c.claims.map((x: any) => <span key={x.id} className="receipt !h-4 !text-[10px]">C{x.id}</span>)}
                                {c.answered_by === "llm" && <span>· AI summary</span>}
                              </span></>)}
                          </button>
                        </td>);
                    })}
                  </tr>))}</tbody>
              </table>
            </div>)}
        </>)}
    </div>
  );
}
