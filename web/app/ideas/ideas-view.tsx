"use client";

import Link from "next/link";
import { useState } from "react";
import { ago, capi } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { Badge, Button, Chip, Empty, PageHead, Panel, Stat } from "@/components/ui";
import { SubNav, THESES_NAV } from "@/components/SubNav";

const STATE_TONE: Record<string, any> = { ready: "accent", built: "positive", covered: "neutral", watching: "neutral",
  skipped: "warning", dismissed: "negative" };
const GATE_LABEL: Record<string, string> = { strength: "Strong claims", sources: "Sources", independence: "Top-source share", trusted: "Verified / primary" };

function Gate({ name, g }: { name: string; g: [number, number, boolean] }) {
  const [have, need, ok] = g;
  const frac = name === "independence" ? (have <= need ? 1 : need / have) : Math.min(1, need ? have / need : 1);
  return (
    <div className="min-w-0">
      <div className="flex items-center justify-between text-2xs text-muted"><span>{GATE_LABEL[name]}</span>
        <span className={`num ${ok ? "text-up" : ""}`}>{name === "independence" ? `${Math.round(have * 100)}% ≤ ${Math.round(need * 100)}%` : `${have}/${need}`}</span></div>
      <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-panel-3"><span className={`block h-full ${ok ? "bg-[var(--good)]" : "bg-accent"}`} style={{ width: `${frac * 100}%` }} /></div>
    </div>
  );
}

export function IdeasView({ initial }: { initial: any }) {
  const [d, setD] = useState(initial);
  const [filter, setFilter] = useState("");
  const load = () => capi("/auto/candidates").then(setD);
  useLiveRefresh(["thesis.auto"], load, 500);
  const runNow = async () => {
    await capi("/auto/run", { method: "POST" });
    await load();
    const poll = setInterval(async () => { const x = await capi("/auto/candidates"); setD(x); if (!x.running) clearInterval(poll); }, 5000);
  };
  const items = d.items.filter((c: any) => !filter || c.state === filter);
  const count = (st: string) => d.items.filter((c: any) => c.state === st).length;

  return (
    <div className="mx-auto max-w-[1300px] space-y-5 px-7 py-6">
      <SubNav items={THESES_NAV} />
      <PageHead eyebrow="Idea engine" title="rejo writes the thesis when the evidence is there"
        subtitle="Every topic (a company, one of its reported metrics, or read-across reaching it) is gated on hard evidence: enough act/investigate claims, from enough independent sources, with verified or primary records, not already held by a live thesis. When all gates pass, rejo asks one falsifiable question and builds, audits and starts monitoring the thesis."
        actions={<Button kind="primary" onClick={runNow} disabled={d.running || !d.enabled}>{d.running ? "Writing…" : "Run now"}</Button>} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Written today" value={<>{d.used.built}<span className="text-muted">/{d.per_day}</span></>} sub={d.enabled ? "daily cap · ~$0.07 each" : "auto-thesis disabled"} />
        <Stat label="Ready now" value={count("ready")} sub="all gates pass" />
        <Stat label="Built" value={count("built")} />
        <Stat label="Watching" value={count("watching")} sub="evidence still accumulating" />
      </div>
      {d.last && (
        <Panel title="Last run">
          <div className="space-y-1 text-sm">
            {d.last.error && <p className="text-down">{d.last.error}</p>}
            {d.last.built?.map((b: any) => <p key={b.thesis_id}>✓ Wrote <Link className="text-accent-ink hover:underline" href={`/theses/${b.thesis_id}?tab=belief`}>{b.title}</Link> <span className="text-muted">({b.topic})</span></p>)}
            {d.last.revised?.map((b: any) => <p key={b.to}>↻ Revised #{b.from} → <Link className="text-accent-ink hover:underline" href={`/theses/${b.to}`}>#{b.to}</Link> <span className="text-muted">{b.why}</span></p>)}
            {d.last.skipped?.map((b: any, i: number) => <p key={i} className="text-muted">– {b.topic}: {b.why}</p>)}
            {d.last.stopped && <p className="text-muted">Stopped: {d.last.stopped}</p>}
          </div>
        </Panel>)}
      <div className="flex flex-wrap gap-1.5">{["", "ready", "built", "covered", "watching", "skipped", "dismissed"].map((st) => (
        <Chip key={st || "all"} active={filter === st} onClick={() => setFilter(st)}>{st || "all"} <span className="num text-muted">{st ? count(st) : d.items.length}</span></Chip>))}</div>
      <Panel pad={false}>
        {items.length === 0 ? <Empty>No topics in this state.</Empty> : (
          <ul className="divide-y divide-line">{items.map((c: any) => (
            <li key={c.id} className="grid gap-3 px-4 py-3 md:grid-cols-[minmax(0,1.3fr)_minmax(0,2fr)_150px] md:items-center">
              <div className="min-w-0">
                <div className="flex items-center gap-2"><Badge v={c.state} tone={STATE_TONE[c.state]} /><Badge v={c.kind} tone="neutral" />
                  <span className="num text-2xs text-muted">score {Math.round(c.score)}</span></div>
                <div className="mt-1 truncate text-base font-medium">{c.entity_ids?.[0] ? <Link href={`/companies/${c.entity_ids[0]}`} className="hover:underline">{c.label}</Link> : c.label}</div>
                <div className="truncate text-xs text-muted" title={c.reason}>{c.reason}{c.stats?.top_source ? ` · top source ${c.stats.top_source}` : ""}</div>
              </div>
              <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 md:grid-cols-4">
                {c.stats?.gates && Object.entries(c.stats.gates).map(([k, g]: any) => <Gate key={k} name={k} g={g} />)}
              </div>
              <div className="text-right text-sm">
                {c.thesis_id ? <Link href={`/theses/${c.thesis_id}?tab=belief`} className="text-accent-ink hover:underline" title={c.thesis_title}>Thesis #{c.thesis_id} →</Link>
                  : c.stats?.covered_by ? <Link href={`/theses/${c.stats.covered_by}`} className="text-muted hover:underline">held by #{c.stats.covered_by}</Link>
                  : <span className="num text-muted">{c.stats?.momentum ? `${c.stats.momentum}× momentum` : ""}</span>}
                <div className="text-2xs text-muted">{c.built_at ? `${ago(c.built_at)} ago` : `checked ${ago(c.updated_at)} ago`}</div>
              </div>
            </li>))}</ul>)}
      </Panel>
    </div>
  );
}
