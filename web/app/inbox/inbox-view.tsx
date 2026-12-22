"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { Badge, Chip, Empty, PageHead } from "@/components/ui";

const KIND: Record<string, string> = {
  belief: "Assumption moved", kill_fact: "Kill fact", verdict: "Source check", gap: "Unpriced read-across", alert: "Alert",
  proposed: "Revision to approve", resolve: "Resolve", house_thesis: "House thesis", comment: "Comment", signal: "Company signal",
};
const CORRECT: Record<string, string> = {
  not_this_assumption: "Not about this assumption", wrong_company: "Wrong company", wrong_link: "This link is wrong",
};

/** One ranked list of what changed that matters to you: your assumptions first, then your positions, then the rest. */
export function InboxView({ initial }: { initial: any }) {
  const { open } = usePeek();
  const [d, setD] = useState(initial);
  const [kind, setKind] = useState<string | null>(null);
  const [menu, setMenu] = useState<string | null>(null);
  const load = useCallback(() => capi("/inbox").then(setD), []);
  useLiveRefresh(["belief.update", "thesis.event", "transmission.updated", "alert.hit", "signal.new"], load, 2000);
  const act = async (it: any, action: string, reason?: string) => {
    const note = action === "correct" ? (window.prompt("Anything to add? (optional)") ?? "") : "";
    await capi("/inbox/actions", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({
      ref: it.ref, kind: it.kind, action, reason, note,
      target: { belief_update_id: it.belief_update_id, claim_id: it.claim_id, link_ref: it.link_ref } }) });
    setMenu(null);
    load();
  };
  const kinds = Array.from(new Set<string>(d.items.map((i: any) => i.kind)));
  const items = d.items.filter((i: any) => !kind || i.kind === kind);
  return (
    <div className="mx-auto max-w-[1100px] space-y-5 px-8 py-7">
      <PageHead eyebrow="Today" title="Inbox"
        subtitle="What changed that matters to you, ranked: your thesis assumptions first, then your positions, then names you watch. Clear each item, or correct it when rejo got it wrong." />
      <div className="flex flex-wrap gap-1"><Chip active={!kind} onClick={() => setKind(null)}>All {d.n}</Chip>
        {kinds.map((k) => <Chip key={k} active={kind === k} onClick={() => setKind(k)}>{KIND[k] ?? k}</Chip>)}</div>
      {!items.length ? <Empty>Nothing waiting. New evidence is checked against your assumptions and your book as it arrives.</Empty> : (
        <ul className="divide-y divide-line border-y border-line">{items.map((it: any) => (
          <li key={it.ref} className="grid grid-cols-[1fr_auto] gap-4 py-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2 text-2xs text-muted"><Badge v={KIND[it.kind] ?? it.kind} tone={it.relevance >= 3 ? "accent" : "neutral"} />
                <span className="num">score {Math.round(it.score)}</span><span>· {fmtDate(it.at)}</span></div>
              <p className="mt-1 text-base font-[550] leading-snug">{it.title}</p>
              <p className="mt-0.5 text-sm text-fg-2">{it.why}</p>
              <div className="mt-1 flex flex-wrap gap-3 text-2xs">
                {it.open && <button onClick={() => open(it.open)} className="font-[600] text-accent-ink hover:underline">
                  {it.open.startsWith("event:") ? "Explain: follow the path →" : "Open the evidence →"}</button>}
                {it.thesis_id && <Link href={`/theses/${it.thesis_id}${it.kind === "proposed" ? "?tab=changes" : it.kind === "kill_fact" ? "?tab=events" : it.kind === "comment" ? "?tab=document" : ""}`}
                  className="text-accent-ink hover:underline">Thesis →</Link>}
              </div>
            </div>
            <div className="relative flex items-start gap-1.5 text-2xs">
              <button onClick={() => act(it, "done")} className="rounded-sm border border-line-2 px-2 py-1 hover:border-fg">Done</button>
              <button onClick={() => act(it, "snooze")} className="rounded-sm border border-line-2 px-2 py-1 hover:border-fg">Snooze 3d</button>
              <button onClick={() => act(it, "dismiss")} className="rounded-sm border border-line-2 px-2 py-1 text-fg-2 hover:border-fg">Dismiss</button>
              {it.corrections?.length > 0 && (<>
                <button onClick={() => setMenu(menu === it.ref ? null : it.ref)} className="rounded-sm border border-line-2 px-2 py-1 text-down hover:border-down">Correct ▾</button>
                {menu === it.ref && (
                  <div className="absolute right-0 top-8 z-20 w-56 border border-line-2 bg-panel p-1 shadow-lg">
                    {it.corrections.map((r: string) => (
                      <button key={r} onClick={() => act(it, "correct", r)} className="block w-full px-2 py-1.5 text-left text-xs hover:bg-hover">{CORRECT[r] ?? r}</button>))}
                  </div>)}
              </>)}
            </div>
          </li>))}</ul>)}
      <p className="text-2xs text-muted">Ranking: relevance (your assumption 3 · your position 2–2.8 · a thesis name 1.5–1.8 · watchlist 1) × size of the change × recency (fades over about a week) × how useful you found that kind before.</p>
    </div>
  );
}
