"use client";

import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { Badge } from "@/components/ui";

const GATE: Record<string, string> = {
  primary: "Primary record: counts directly.",
  promoted: "Verified against its original source: counts toward theses.",
  staged: "Not yet confirmed by an original source: shown, but does not move theses.",
  blocked: "Contradicted by an original source: does not move theses.",
};

const hms = (s?: number | null) => (s == null ? "" : new Date(s * 1000).toISOString().slice(11, 19));

/** Why a claim may (or may not) move a thesis: verdict, the passages behind it, what is still missing, the search trace. */
export function Verification({ id }: { id: number }) {
  const [v, setV] = useState<any>(null);
  const [trace, setTrace] = useState(false);
  useEffect(() => { capi(`/claims/${id}/verification`).then(setV).catch(() => setV(null)); }, [id]);
  if (!v || (!v.gate && !v.latest)) return null;
  const l = v.latest;
  return (
    <section className="space-y-2">
      <h3 className="kicker">Original-source check</h3>
      <div className="flex flex-wrap items-center gap-2">
        {l ? <Badge v={l.verdict} /> : <span className="text-xs text-muted">{v.queued ? `verification ${v.queued}` : "not checked"}</span>}
        {v.gate && <Badge v={v.gate} />}
        {v.speaker && <span className="text-xs text-fg-2">said by {v.speaker}{v.start_s != null ? ` at ${hms(v.start_s)}` : ""}</span>}
      </div>
      {v.gate && <p className="text-xs text-muted">{GATE[v.gate]}</p>}
      {l?.open_question && <p className="rounded-lg bg-panel-2 px-2.5 py-1.5 text-xs text-fg-2"><span className="font-medium">Open question:</span> {l.open_question}</p>}
      {l?.atoms?.length > 1 && (
        <ul className="space-y-1 text-sm">{l.atoms.map((a: any, i: number) => (
          <li key={i} className="flex gap-2"><Badge v={a.verdict} /><span>{a.text}</span></li>))}</ul>)}
      {l?.evidence?.length > 0 && (
        <ul className="space-y-2">{l.evidence.map((e: any, i: number) => (
          <li key={i} className={`border-l-[3px] pl-2.5 text-sm ${e.relation === "contradicts" ? "border-down" : e.relation === "supports" ? "border-up" : "border-line-2"}`}>
            <p>“{e.quote}”</p>
            <p className="mt-0.5 text-2xs text-muted">{e.relation} · {e.source_kind}{e.grade && e.grade !== "correct" ? ` · ${e.grade} fit` : ""}
              {e.locator?.page ? ` · p. ${e.locator.page}` : ""}{e.published_at ? ` · ${fmtDate(e.published_at)}` : ""}
              {e.url && <> · <a href={e.url} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">source</a></>}</p></li>))}</ul>)}
      {l && (
        <p className="text-2xs text-muted">{l.reused_ids?.length ? `Reused verification #${l.reused_ids[0]} (same scope). ` : ""}
          {l.pages_read} pages read · {l.tool_calls} tool calls · ${Number(l.usd).toFixed(3)} · {fmtDate(l.created_at)} · review {fmtDate(l.review_at)}
          {l.trace?.length > 0 && <> · <button onClick={() => setTrace(!trace)} className="text-accent-ink hover:underline">{trace ? "hide" : "show"} research steps</button></>}</p>)}
      {trace && (
        <ol className="space-y-1 text-2xs text-fg-2">{l.trace.map((t: any, i: number) => (
          <li key={i} className="mono">{t.step}. {t.action}{t.purpose ? ` (${t.purpose})` : ""} {t.query || t.url || ""} → {t.result}</li>))}</ol>)}
    </section>
  );
}
