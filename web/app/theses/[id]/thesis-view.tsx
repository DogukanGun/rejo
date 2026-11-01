"use client";

import { Logo } from "@/components/brand";
import { UpcomingPrints } from "@/components/earnings/UpcomingPrints";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";
import { fmtDate } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { CausalChain, Cited, ConvictionRing } from "@/components/charts/mini";
import { Badge, Delta, Panel, Tabs } from "@/components/ui";
import { ReviseButton } from "@/components/actions";
import { EvidenceGraph } from "@/components/graph/EvidenceGraph";
import { BeliefView } from "@/components/beliefs/BeliefView";
import { EventReview, ThesisChanges, ThesisMeta } from "@/components/beliefs/ThesisWorkflow";
import dynamic from "next/dynamic";

// The editor (Tiptap + Yjs) loads only when the Document tab is opened.
const ThesisEditor = dynamic(() => import("@/components/doc/ThesisEditor").then((m) => m.ThesisEditor), { ssr: false });

function killState(f: any, events: any[]) {
  if (f.status === "triggered") return "triggered";
  if (events.some((e) => e.falsifier_id === f.id && !e.reviewed)) return "approaching";
  return f.status === "retired" ? "retired" : "holding";
}

function KillFact({ f, events, onOpen }: { f: any; events: any[]; onOpen?: (claimId: number) => void }) {
  const st = killState(f, events);
  const hits = events.filter((e) => e.falsifier_id === f.id && e.claim);
  return (
    <div className={`rounded-lg border p-3 ${st === "triggered" ? "border-[color-mix(in_srgb,var(--down)_45%,transparent)] bg-[var(--down-wash)]" : "border-line-2 bg-panel"}`}>
      <div className="mb-1 flex flex-wrap items-center gap-2"><Badge v={st} /><Badge v={f.effect} />
        {f.metric && <span className="num text-xs text-muted">{f.metric} {f.comparator ?? ""} {f.threshold ?? ""}</span>}
        {f.entities?.length > 0 && <span className="ml-auto text-xs text-muted">watching {f.entities.join(", ")}</span>}</div>
      <p className="text-base">{f.description}</p>
      {onOpen && (hits.length > 0 ? (
        <ul className="mt-2 space-y-1 border-t border-line pt-2">{hits.map((e) => (
          <li key={e.id}><button onClick={() => onOpen(e.claim.id)} className="text-left text-sm hover:underline">
            <span className="receipt">C{e.claim.id}</span> {e.claim.text} <span className="num text-muted">· {fmtDate(e.claim.as_of)}</span></button></li>))}</ul>
      ) : <p className="mt-1.5 text-xs text-muted">No claim has matched this yet. Every new claim on {f.entities?.length ? f.entities.join(", ") : "these companies"} is checked against it.</p>)}
    </div>);
}

export function ThesisView({ t, prev, tab }: { t: any; prev: any; tab: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { open, peek } = usePeek();
  const [rail, setRail] = useState(sp.get("rail") ?? "evidence");
  const d = t.body?.draft;
  const audit = t.body?.audit;
  const refresh = useCallback(() => router.refresh(), [router]);
  useLiveRefresh(["thesis.event"], refresh, 500);
  const setTab = (k: string) => { const p = new URLSearchParams(sp.toString()); p.set("tab", k); router.replace(`${pathname}?${p.toString()}`); };
  const activeClaim = peek?.startsWith("claim:") ? Number(peek.slice(6)) : null;
  const support = t.claims.filter((c: any) => c.role === "support");
  const counter = t.claims.filter((c: any) => c.role === "counter");
  const searched: any[] = t.searched ?? [];
  const openEvents = t.events.filter((e: any) => !e.reviewed && ["kill_risk", "revise", "strengthen"].includes(e.kind));
  const tiers = t.claims.reduce((m: Record<string, number>, c: any) => { const k = c.source.tier ?? "U"; m[k] = (m[k] ?? 0) + 1; return m; }, {});

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_330px]">
      <div className="min-w-0 overflow-auto">
        <header className="sticky top-0 z-10 border-b border-line bg-[color-mix(in_srgb,var(--bg)_94%,transparent)] px-8 pb-0 pt-4 backdrop-blur">
          <div className="flex flex-wrap items-center gap-2 text-sm text-fg-2">
            <Link href="/theses" className="hover:underline">Theses</Link><span className="text-muted">/</span>
            <span className="num">#{t.id}</span><Badge v={t.status} />{t.stance && <Badge v={t.stance} />}
            <select value={t.id} onChange={(e) => router.push(`/theses/${e.target.value}`)} aria-label="Version"
              className="h-7 rounded-md border border-line-2 bg-panel px-1.5 text-sm">
              {t.versions.map((v: any) => <option key={v.id} value={v.id}>v{v.version} · {fmtDate(v.created_at)}{v.id === t.id ? " (this)" : ""}</option>)}
            </select>
            {t.as_of && <span>evidence cutoff {t.as_of}</span>}
            {t.superseded_by && <Link className="font-medium text-accent-ink" href={`/theses/${t.superseded_by}`}>Superseded by #{t.superseded_by} →</Link>}
            {t.status === "proposed" && <Link className="font-medium text-accent-ink" href={`/theses/${t.id}?tab=changes`}>Waiting for your approval →</Link>}
            <span className="ml-auto">{t.mine && !t.superseded_by && !["failed", "proposed", "rejected"].includes(t.status) && <ReviseButton id={t.id} />}</span>
          </div>
          <div className="mt-3 flex items-start gap-4">
            <ConvictionRing value={t.confidence != null ? t.confidence * 100 : null} size={56} />
            <div className="min-w-0"><h1 className="headline text-[38px]">{t.title}</h1>
              <p className="mt-1 text-sm text-muted">Q: {t.question}</p>
              {(t.author === "rejo-auto" || t.author === "rejo-backfill") && (
                <p className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-fg-2">
                  <Badge v={t.author === "rejo-backfill" ? `blind replay as of ${t.as_of}` : "written by rejo"} tone="accent" />
                  {t.auto?.why_now}
                  {t.auto?.stats && <span className="num text-muted">· {t.auto.stats.strong} strong claims, {t.auto.stats.sources} sources, {t.auto.stats.trusted} verified/primary</span>}
                </p>)}
              {t.provisional && (
                <p className="mt-1 text-sm text-fg-2"><span className="kicker mr-1.5">Provisional score</span>
                  evidence since cutoff moved p {Math.round((t.provisional.p_then ?? 0) * 100)}% → {Math.round((t.provisional.p_now ?? 0) * 100)}%
                  {t.provisional.price_move != null && <> · linked prices {t.provisional.price_move > 0 ? "+" : ""}{(t.provisional.price_move * 100).toFixed(1)}% ({t.provisional.price_hit ? "with" : "against"} the stance)</>}
                  {t.provisional.kill_facts?.length > 0 && <> · {t.provisional.kill_facts.length} kill fact(s) fired</>}</p>)}
            </div>
          </div>
          <ThesisMeta t={t} />
          <div className="mt-3"><UpcomingPrints thesisId={t.id} /></div>
          <div className="mt-3"><Tabs active={tab} onChange={setTab} tabs={[...(t.ours ? [["document", "Document"] as [string, React.ReactNode]] : []), ["case", "Thesis"], ["belief", <>Belief {t.p != null && <span className="num text-muted">{Math.round(t.p * 100)}%</span>}</>],
            ["evidence", <>Evidence <span className="num text-muted">{t.claims.length}</span></>], ["graph", "Graph"],
            ["events", <>Kill facts & events {openEvents.length > 0 && <span className="num text-down">{openEvents.length}</span>}</>],
            ["changes", <>Changes {t.status === "proposed" && <span className="num text-accent-ink">review</span>}</>]]} /></div>
        </header>

        <div className="px-8 py-6">
          {!d && tab !== "document" && <p className="text-muted">{t.body?.error ?? "No draft."}</p>}
          {d && tab === "case" && (
            <div className="reading space-y-7">
              <section>
                <div className="kicker mb-2">Draft thesis</div>
                <p className="text-lg font-medium leading-relaxed text-fg">{t.claim}</p>
              </section>
              {t.tickers?.length > 0 && (
                <section>
                  <div className="kicker mb-2">Read further on · price since thesis</div>
                  <div className="flex flex-wrap gap-2">{t.tickers.map((x: any) => (
                    <Link key={x.ticker} href={`/companies/${x.entity_id}`} className="flex items-center gap-2 rounded-lg border border-line-2 bg-panel px-2.5 py-1.5 hover:border-line-3">
                      <Logo id={x.entity_id} size={22} name={x.name} /><span className="text-sm font-[650]">{x.ticker}</span><Delta v={x.since_thesis} />
                    </Link>))}</div>
                </section>)}
              <section>
                <div className="kicker mb-2">Causal synthesis</div>
                <CausalChain steps={d.mechanism} onStep={(i) => d.mechanism[i].claim_ids[0] && open(`claim:${d.mechanism[i].claim_ids[0]}`)} />
              </section>
              <section>
                <div className="kicker mb-2">Mechanism</div>
                <ol className="list-decimal space-y-3 pl-5">{d.mechanism.map((m: any, i: number) => (
                  <li key={i}><Cited text={m.text} ids={m.claim_ids} onRef={(id) => open(`claim:${id}`)} active={activeClaim} /></li>))}</ol>
              </section>
              <section>
                <div className="kicker mb-2 !text-down">Kill facts — what would prove this wrong</div>
                <div className="space-y-2">{t.falsifiers.map((f: any) => <KillFact key={f.id} f={f} events={t.events} />)}</div>
              </section>
              <section>
                <div className="kicker mb-2">Risks</div>
                <ul className="list-disc space-y-2 pl-5">{d.risks.map((m: any, i: number) => (
                  <li key={i}><Cited text={m.text} ids={m.claim_ids} onRef={(id) => open(`claim:${id}`)} active={activeClaim} /></li>))}</ul>
              </section>
              <section>
                <div className="kicker mb-2">Priced in?</div>
                <p className="text-fg-2">{t.priced_in?.model_view}</p>
                <p className="mt-1 text-sm text-muted">{t.priced_in?.coverage_sources_14d ?? 0} sources covered these entities in the 14 days before the thesis.</p>
              </section>
              <section>
                <div className="kicker mb-2">Gaps — evidence the thesis still needs</div>
                <ul className="list-disc space-y-1 pl-5 text-fg-2">{d.gaps.map((g: string, i: number) => <li key={i}>{g}</li>)}</ul>
              </section>
            </div>
          )}
          {d && tab === "evidence" && (
            <div className="grid gap-4 xl:grid-cols-2">
              {[["Supporting", support], ["Counter-evidence", counter]].map(([label, rows]: any) => (
                <Panel key={label} title={`${label} (${rows.length})`} pad={false} tone={label === "Counter-evidence" ? "rose" : undefined}>
                  <ul className="divide-y divide-line">{rows.map((c: any) => (
                    <li key={c.id}><button onClick={() => open(`claim:${c.id}`)} className="w-full px-4 py-2.5 text-left hover:bg-hover">
                      <div className="mb-1 flex items-center gap-2 text-2xs text-muted"><span className="receipt">C{c.id}</span><Badge v={c.decision} />
                        <span className="num">{fmtDate(c.as_of)} · {c.score}</span><span className="ml-auto truncate">{c.source.name} · {c.source.tier ?? "U"}</span></div>
                      <div className="text-base">{c.text}</div>
                      {c.note && <div className="mt-0.5 text-xs italic text-muted">{c.note}</div>}
                    </button></li>))}</ul>
                </Panel>))}
              {searched.length > 0 && (
                <div className="xl:col-span-2"><Panel title={`Searched, not cited (${searched.length})`} pad={false}>
                  <p className="border-b border-line px-4 py-2 text-xs text-muted">
                    {t.body?.evidence_reconstructed
                      ? "The rest of what this version's search retrieved, rebuilt from its saved search plan at the evidence cutoff (this version recorded only the count)."
                      : "The rest of what the search retrieved for this version. The draft read these and did not cite them."}</p>
                  <ul className="divide-y divide-line">{searched.map((c: any) => (
                    <li key={c.id}><button onClick={() => open(`claim:${c.id}`)} className="w-full px-4 py-2 text-left hover:bg-hover">
                      <div className="mb-0.5 flex items-center gap-2 text-2xs text-muted"><span className="receipt">C{c.id}</span>{c.decision && <Badge v={c.decision} />}
                        <span className="num">{fmtDate(c.as_of)} · {c.score ?? "—"}</span><span className="ml-auto truncate">{c.source.name} · {c.source.tier ?? "U"}</span></div>
                      <div className="text-sm text-fg-2">{c.text}</div>
                    </button></li>))}</ul>
                </Panel></div>)}
            </div>
          )}
          {tab === "belief" && <BeliefView thesisId={t.id} tickers={(t.tickers ?? []).map((x: any) => x.ticker)} editable={!!t.mine} />}
          {d && tab === "graph" && <EvidenceGraph thesisId={t.id} />}
          {tab === "changes" && <ThesisChanges t={t} onOpen={open} />}
          {tab === "document" && t.ours && <ThesisEditor thesisId={t.id} onOpen={open} />}
          {d && tab === "events" && (
            <div className="max-w-[900px] space-y-3">
              <div className="kicker !text-down">Kill facts — what would prove this wrong ({t.falsifiers.length})</div>
              {t.falsifiers.length === 0 && <p className="text-muted">This version has no kill facts.</p>}
              {t.falsifiers.map((f: any) => <KillFact key={f.id} f={f} events={t.events} onOpen={(id) => open(`claim:${id}`)} />)}
              <div className="kicker pt-4">Events</div>
              {t.events.length === 0 && <p className="text-muted">No events yet. Every new claim is checked against the kill facts as it arrives.</p>}
              {t.events.map((e: any) => (
                <div key={e.id} className={`rounded-lg border border-line-2 bg-panel p-3 ${e.reviewed ? "opacity-55" : ""}`}>
                  <div className="flex flex-wrap items-center gap-2 text-xs"><Badge v={e.kind} /><span className="text-muted">{e.match}</span>
                    <span className="num text-muted">{fmtDate(e.created_at)}</span>
                    <span className="ml-auto">{!e.reviewed && e.claim && t.mine && ["kill_risk", "revise", "strengthen"].includes(e.kind) && <EventReview id={e.id} onDone={refresh} />}</span></div>
                  {e.claim && <button onClick={() => open(`claim:${e.claim.id}`)} className="mt-1.5 text-left text-base hover:underline">
                    <span className="receipt">C{e.claim.id}</span> {e.claim.text}</button>}
                  {e.detail && <p className="mt-1 text-sm text-muted">{e.detail}
                    {["created", "revised"].includes(e.kind) && <button onClick={() => setTab("evidence")} className="ml-2 font-medium text-accent-ink hover:underline">See the evidence →</button>}</p>}
                </div>))}
            </div>
          )}
        </div>
      </div>

      <aside className="flex min-h-0 flex-col border-l border-line bg-panel-2">
        <div className="px-4 pt-3"><Tabs active={rail} onChange={setRail} tabs={[["evidence", "Ledger"], ["log", "Change log"], ["audit", "Audit"]]} /></div>
        <div className="min-h-0 flex-1 space-y-4 overflow-auto p-4 text-sm">
          {rail === "evidence" && (<>
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-lg border border-line-2 bg-panel p-2.5"><div className="kicker">Support</div><div className="num text-xl font-[650]">{support.length}</div></div>
              <div className="rounded-lg border border-line-2 bg-panel p-2.5"><div className="kicker !text-down">Counter</div><div className="num text-xl font-[650]">{counter.length}</div></div>
            </div>
            <div><div className="kicker mb-1.5">Sources by tier</div>
              {Object.entries(tiers).sort().map(([k, n]: any) => (
                <div key={k} className="flex items-center gap-2 py-0.5"><span className="num w-6 text-muted">{k}</span>
                  <span className="h-1.5 rounded-sm bg-accent" style={{ width: `${(n / t.claims.length) * 160}px` }} /><span className="num text-muted">{n}</span></div>))}</div>
            <div><div className="kicker mb-1.5">Evidence retrieved</div><p className="text-fg-2">{t.body?.n_evidence ?? "—"} claims searched; {t.claims.length} cited.</p>
              <button onClick={() => setTab("evidence")} className="mt-1 text-sm font-medium text-accent-ink hover:underline">Open the evidence →</button></div>
          </>)}
          {rail === "log" && (
            <ul className="space-y-3">
              {t.events.map((e: any) => (
                <li key={e.id} className="border-l-2 border-line-2 pl-3"><div className="flex items-center gap-1.5"><Badge v={e.kind} /><span className="num text-2xs text-muted">{fmtDate(e.created_at)}</span></div>
                  <p className="mt-1 text-fg-2">{e.claim?.text ?? e.detail}</p></li>))}
              {prev && (
                <li className="border-l-2 border-accent pl-3"><div className="kicker">Since v{prev.version}</div>
                  <p className="mt-1 text-fg-2">Confidence {prev.confidence?.toFixed(2)} → {t.confidence?.toFixed(2)}</p>
                  <p className="mt-1 text-sm text-muted line-clamp-4">Was: {prev.claim}</p></li>)}
            </ul>)}
          {rail === "audit" && (audit ? (<>
            <div className="flex items-center gap-2"><Badge v={audit.verdict === "sound" ? "ok" : audit.verdict === "unsupported" ? "failed" : "needs_review"} />
              {audit.overconfidence && <Badge v="overconfident" tone="warning" />}</div>
            <p className="leading-relaxed">{audit.notes}</p>
            {audit.unsupported_statements.length > 0 && <div><div className="kicker mb-1">Unsupported</div>
              <ul className="list-disc space-y-1 pl-4 text-fg-2">{audit.unsupported_statements.map((u: string, i: number) => <li key={i}>{u}</li>)}</ul></div>}
            {audit.contradicted_by.length > 0 && <div><div className="kicker mb-1">Unaddressed contradictions</div>
              <Cited text="" ids={audit.contradicted_by} onRef={(id) => open(`claim:${id}`)} /></div>}
          </>) : <p className="text-muted">No audit on this version.</p>)}
        </div>
      </aside>
    </div>
  );
}
