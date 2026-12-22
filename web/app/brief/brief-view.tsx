"use client";

import Link from "next/link";
import { useState } from "react";
import { ago, capi } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { Badge, Button, Chip, Empty, Loader, PageHead } from "@/components/ui";

const KIND: Record<string, { label: string; tone: "accent" | "positive" | "negative" | "warning" | "neutral" }> = {
  belief: { label: "Belief moved", tone: "accent" }, kill_fact: { label: "Kill fact", tone: "negative" },
  ripple: { label: "Read-across", tone: "accent" }, filing: { label: "Filing changed", tone: "warning" },
  contradiction: { label: "Sources disagree", tone: "warning" }, alert: { label: "Alert", tone: "neutral" },
  earnings: { label: "Earnings", tone: "warning" }, claim: { label: "New evidence", tone: "neutral" },
  signal: { label: "Company signal", tone: "accent" },
};

export function BriefView({ initial }: { initial: any }) {
  const [b, setB] = useState<any>(initial);
  const [budget, setBudget] = useState(initial?.budget_min ?? 10);
  const [busy, setBusy] = useState(false);
  const [fresh, setFresh] = useState(0);
  const { open } = usePeek();
  useLiveRefresh(["belief.update", "thesis.event", "ripple.new"], () => setFresh((n) => n + 1), 500);

  const make = async (mins = budget, hours?: number) => {
    setBusy(true);
    try { setB(await capi(`/brief?budget=${mins}${hours ? `&hours=${hours}` : ""}`, { method: "POST" })); setFresh(0); } finally { setBusy(false); }
  };
  const fb = async (id: number, kind: string) => {
    await capi(`/brief/items/${id}/feedback`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ kind }) });
    setB((x: any) => ({ ...x, items: x.items.map((i: any) => (i.id === id ? { ...i, feedback: kind } : i)) }));
  };
  const openRef = (i: any) => {
    const [k, id] = i.ref.split(":");
    if (k === "thesis") window.location.href = `/theses/${id}?tab=belief`;
    else open(`${k}:${id}`);
    if (!i.feedback) fb(i.id, "read");
  };
  const usedMin = b?.used_sec ? Math.round(b.used_sec / 60) : 0;

  return (
    <div className="mx-auto max-w-[920px] space-y-5 px-7 py-6">
      <PageHead eyebrow="Mind-change brief" title="What changed your mind"
        subtitle="Not everything that happened — only what moved your beliefs, ripples into your coverage, or would prove you wrong. Packed into the minutes you have."
        actions={<>
          {[5, 10, 20].map((m) => <Chip key={m} active={budget === m} onClick={() => setBudget(m)}>{m} min</Chip>)}
          <Button kind="primary" onClick={() => make()} disabled={busy}>{busy ? "Building…" : "New brief"}</Button>
        </>} />
      {fresh > 0 && <div className="rounded-lg border border-[var(--accent-line)] bg-accent-soft px-4 py-2 text-sm">
        {fresh} new belief / read-across event{fresh > 1 ? "s" : ""} since this brief. <button onClick={() => make()} className="font-medium text-accent-ink hover:underline">Refresh</button></div>}
      {busy && <Loader label="Ranking what changed" />}
      {!b?.id ? (
        <div className="rounded-xl border border-line-2 bg-panel"><Empty>No brief yet.
          <div className="mt-3"><Button kind="primary" onClick={() => make(budget, 72)}>Build my first brief (last 72h)</Button></div></Empty></div>
      ) : (
        <>
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-3">
            <p className="text-md font-medium">{b.summary}</p>
            <span className="num text-xs text-muted">built {ago(b.created_at)} ago · ~{usedMin} of {b.budget_min} min · {b.candidates} candidates ranked</span>
          </div>
          {b.items.length === 0 ? <Empty>Nothing material changed. That is a complete answer — go do deep work.</Empty> : (
            <ol className="space-y-3">{b.items.map((i: any) => {
              const k = KIND[i.kind] ?? { label: i.kind, tone: "neutral" as const };
              return (
                <li key={i.id} className={`rounded-xl border bg-panel p-4 ${i.kind === "kill_fact" ? "border-[color-mix(in_srgb,var(--down)_45%,transparent)]" : "border-line-2"} ${i.feedback === "noise" ? "opacity-50" : ""}`}>
                  <div className="mb-1.5 flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span className="num font-[650] text-fg">{i.rank}</span><Badge v={k.label} tone={k.tone} />
                    <span className="num">impact {Math.round(i.impact)}</span><span>· ~{Math.round(i.seconds / 6) / 10} min</span>
                  </div>
                  <button onClick={() => openRef(i)} className="text-left text-md font-[650] leading-snug tracking-[-.015em] hover:underline">{i.headline}</button>
                  <p className="mt-1.5 text-base leading-relaxed text-fg-2">{i.why}</p>
                  <div className="mt-3 flex items-center gap-2 text-xs">
                    <button onClick={() => openRef(i)} className="font-medium text-accent-ink hover:underline">Open →</button>
                    {i.payload?.thesis_id && <Link href={`/theses/${i.payload.thesis_id}`} className="text-accent-ink hover:underline">Thesis #{i.payload.thesis_id}</Link>}
                    <span className="ml-auto flex gap-1">
                      <button onClick={() => fb(i.id, "useful")} className={`rounded-md border px-2 py-0.5 ${i.feedback === "useful" ? "border-up text-up" : "border-line-2 text-fg-2 hover:text-fg"}`}>Useful</button>
                      <button onClick={() => fb(i.id, "noise")} className={`rounded-md border px-2 py-0.5 ${i.feedback === "noise" ? "border-down text-down" : "border-line-2 text-fg-2 hover:text-fg"}`}>Noise</button>
                    </span>
                  </div>
                </li>);
            })}</ol>)}
          <p className="text-center text-xs text-muted">Your “Useful / Noise” feedback re-weights what the next brief ranks first.</p>
        </>)}
    </div>
  );
}
