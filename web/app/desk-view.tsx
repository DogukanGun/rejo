"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ago, capi, fmtDate, qs } from "@/lib/api";
import { useLive, useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { ConvictionRing } from "@/components/charts/mini";
import { Badge, Chip, Delta, Empty } from "@/components/ui";
import { Logo } from "@/components/brand";

const CHANNELS: [string, string][] = [["", "All"], ["filings", "Filings & gov"], ["x", "X"], ["papers", "Papers"], ["news", "News & blogs"], ["markets", "Markets"]];

/** The top of the change inbox: what to look at first. */
function InboxTop() {
  const [items, setItems] = useState<any[] | null>(null);
  const { open } = usePeek();
  const load = useCallback(() => { capi("/inbox?limit=5").then((r) => setItems(r.items)).catch(() => setItems([])); }, []);
  useEffect(load, [load]);
  useLiveRefresh(["belief.update", "thesis.event"], load, 3000);
  if (!items?.length) return null;
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between border-t-2 border-t-accent pt-2"><h2 className="kicker !text-fg">Look at first</h2>
        <Link href="/inbox" className="text-2xs text-accent-ink hover:underline">Inbox →</Link></div>
      {items.map((it) => (
        <button key={it.ref} onClick={() => it.open ? open(it.open) : it.thesis_id && (location.href = `/theses/${it.thesis_id}`)}
          className="block w-full border-b border-line py-1.5 text-left text-sm leading-snug hover:bg-hover">{it.title}</button>))}
    </div>
  );
}

function ThesisCard({ t, selected }: { t: any; selected?: boolean }) {
  return (
    <Link href={`/theses/${t.id}`}
      className={`block border-b border-line py-3 hover:bg-hover ${selected ? "bg-sel" : ""}`}>
      <div className="flex items-start gap-3">
        <ConvictionRing value={t.confidence != null ? t.confidence * 100 : null} size={40} />
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-1.5"><Badge v={t.status} />
            {t.open_events > 0 && <Badge v={`${t.open_events} new event${t.open_events > 1 ? "s" : ""}`} tone="negative" />}</div>
          <div className="headline line-clamp-3 text-lg leading-snug">{t.title}</div>
          <div className="mt-1 text-2xs text-muted">#{t.id} · v{t.version} · {t.last_event ? `updated ${ago(t.last_event)} ago` : fmtDate(t.created_at)}</div>
        </div>
      </div>
    </Link>
  );
}

function FeedCard({ c, onOpen }: { c: any; onOpen: () => void }) {
  return (
    <article className="border-b border-line-2 py-5 first:pt-2">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-fg-2">
        {c.entity_ids?.[0] ? <Logo id={c.entity_ids[0]} size={30} name={c.entity_names?.[0]} /> : <Logo id={c.src_id ?? c.source_id ?? c.src_name} kind="source" size={30} name={c.src_name} />}
        <span className="font-medium text-fg">{c.src_name}</span>
        <span className="kicker quiet">{c.channel}</span>
        <span className="text-muted">tier {c.tier} · {ago(c.created_at)} ago</span>
        <span className="ml-auto flex items-center gap-1.5"><Badge v={c.decision} /><span className="num font-[650] text-fg">{c.score}</span></span>
      </div>
      <h3 className="headline text-[25px] leading-[1.15]">{c.text}</h3>
      {c.metric_key && c.value != null && c.metric_key !== "market_prob" && (
        <p className="num mt-1 text-sm text-fg-2">{c.metric_key} = {+Number(c.value).toFixed(3)}{c.unit ? ` ${c.unit}` : ""}</p>)}
      {c.why && (
        <div className={`mt-3 border-l-[3px] pl-3 text-sm leading-relaxed text-fg-2 ${c.band >= 100 ? "border-down" : "border-accent"}`}>
          <span className={`kicker mr-1.5 ${c.band >= 100 ? "!text-down" : ""}`}>Why it matters</span>{c.why}
        </div>)}
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        {c.entity_ids.slice(0, 5).map((eid: number, i: number) => (
          <Link key={eid} href={`/companies/${eid}`} className="inline-flex h-7 items-center gap-1.5 pr-2 text-sm font-[600] hover:text-accent-ink">
            <Logo id={eid} size={22} radius={2} name={c.entity_names[i]} />{c.entity_names[i] || c.entities?.[i] || eid}</Link>))}
        <button onClick={onOpen} className="ml-auto text-sm font-medium text-accent-ink hover:underline">Open source →</button>
      </div>
    </article>
  );
}

function AutoInbox({ items, onDone }: { items: any[]; onDone: () => void }) {
  const act = async (id: number, what: "keep" | "dismiss") => { await capi(`/theses/${id}/${what}`, { method: "POST" }); onDone(); };
  return (
    <section className="border-t-2 border-t-fg pt-3">
      <div className="mb-2 flex items-center gap-2"><span className="kicker">New from rejo</span>
        <span className="text-2xs text-muted">written by itself when the evidence piled up</span>
        <Link href="/ideas" className="ml-auto text-sm font-medium text-accent-ink hover:underline">Idea engine →</Link></div>
      <ul className="divide-y divide-line">{items.map((t) => (
        <li key={t.id} className="flex items-start gap-3 py-2.5">
          <span className="headline num mt-0.5 w-12 shrink-0 text-2xl">{t.p != null ? `${Math.round(t.p * 100)}%` : "—"}</span>
          <div className="min-w-0 flex-1">
            <Link href={`/theses/${t.id}?tab=belief`} className="headline block text-xl leading-snug hover:underline">{t.title}</Link>
            <p className="text-sm text-fg-2">{t.auto?.revision_of ? `Revision of #${t.auto.revision_of}: ` : ""}{t.auto?.why_now}</p>
            {t.auto?.stats && <p className="num text-2xs text-muted">{t.auto.stats.strong} strong claims · {t.auto.stats.sources} sources · {t.auto.stats.trusted} verified/primary</p>}
          </div>
          <span className="flex shrink-0 gap-1.5">
            <button onClick={() => act(t.id, "keep")} className="h-7 rounded-md border border-line-2 px-2.5 text-sm hover:bg-hover">Keep</button>
            <button onClick={() => act(t.id, "dismiss")} className="h-7 rounded-md border border-line-2 px-2.5 text-sm text-fg-2 hover:bg-hover">Dismiss</button>
          </span>
        </li>))}</ul>
    </section>
  );
}

function BriefCard({ b, onOpen }: { b: any; onOpen: (ref: string) => void }) {
  return (
    <section className="border-y-2 border-y-accent py-4">
      <div className="mb-1 flex items-center gap-2"><span className="kicker !text-accent-ink">What changed your mind</span>
        <span className="text-2xs text-muted">{ago(b.created_at)} ago · {b.budget_min}-min budget</span>
        <Link href="/brief" className="ml-auto text-sm font-medium text-accent-ink hover:underline">Full brief →</Link></div>
      <p className="mb-2 text-sm text-fg-2">{b.summary}</p>
      <ol className="space-y-2">{b.items.slice(0, 3).map((x: any) => (
        <li key={x.id} className="flex gap-2.5"><span className="num w-4 text-muted">{x.rank}</span>
          <button onClick={() => { if (!x.ref) return; const [k, id] = x.ref.split(":"); if (k === "thesis") window.location.href = `/theses/${id}?tab=belief`; else onOpen(x.ref); }} className="min-w-0 text-left">
            <span className="headline block text-xl leading-snug hover:underline">{x.headline}</span>
            <span className="block text-sm text-fg-2">{x.why}</span></button></li>))}</ol>
    </section>
  );
}

export function DeskView({ initial, lists, params, brief }: { initial: any; lists: any[]; params: Record<string, string | undefined>; brief?: any }) {
  const [d, setD] = useState(initial);
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const { open } = usePeek();
  const { events } = useLive();
  const set = (k: string, v?: string) => { const p = new URLSearchParams(sp.toString()); if (v) p.set(k, v); else p.delete(k); p.delete("peek"); router.push(`${pathname}?${p.toString()}`); };
  const refresh = useCallback(() => { capi(`/desk${qs(params)}`).then(setD).catch(() => {}); }, [params]);
  useLiveRefresh(["claim.new", "thesis.event", "thesis.auto"], refresh, 2500);

  const section = (title: string, list: any[], empty: string) => (
    <div className="space-y-2">
      <div className="flex items-center justify-between border-t-2 border-t-fg pt-2"><h2 className="kicker !text-fg">{title}</h2><span className="num text-2xs text-muted">{list.length}</span></div>
      {list.length === 0 ? <p className="text-sm text-muted">{empty}</p> : <div>{list.map((t) => <ThesisCard key={t.id} t={t} />)}</div>}
    </div>
  );

  return (
    <div className="grid h-full grid-cols-[288px_minmax(0,1fr)_300px]">
      <aside className="space-y-6 overflow-auto border-r border-line-2 p-5">
        <div className="flex items-center justify-between"><h1 className="headline text-2xl">Thesis inbox</h1>
          <Link href="/theses?new=" className="text-sm font-medium text-accent-ink hover:underline">+ New</Link></div>
        <InboxTop />
        {section("New · 72h", d.inbox.new, "No new theses.")}
        {section("Active", d.inbox.active, "No active theses.")}
        {section("Resolved & superseded", d.inbox.resolved, "Nothing resolved yet.")}
      </aside>

      <section className="min-w-0 overflow-auto">
        <div className="sticky top-0 z-10 border-b border-line bg-[color-mix(in_srgb,var(--bg)_94%,transparent)] px-6 pb-3 pt-5 backdrop-blur">
          <div className="kicker accent">Research feed</div>
          <div className="mt-1 flex flex-wrap items-end justify-between gap-3">
            <h2 className="headline text-3xl">What changed</h2>
            <span className="text-sm text-muted">{d.feed_total} act/investigate claims · last {params.hours}h · ranked by thesis impact</span>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            {CHANNELS.map(([k, l]) => <Chip key={k || "all"} active={(params.channel ?? "") === k} onClick={() => set("channel", k)}>{l}</Chip>)}
            <span className="mx-1 h-5 w-px bg-line-2" />
            {["24", "72", "168"].map((h) => <Chip key={h} active={params.hours === h} onClick={() => set("hours", h)}>{h === "168" ? "7d" : `${h}h`}</Chip>)}
            {lists.length > 0 && (
              <select value={params.watchlist ?? ""} onChange={(e) => set("watchlist", e.target.value)} aria-label="Scope to watchlist"
                className="ml-auto h-7 rounded-md border border-line-2 bg-panel px-2 text-sm">
                <option value="">All coverage</option>{lists.map((w) => <option key={w.id} value={w.id}>Watchlist: {w.name}</option>)}
              </select>)}
          </div>
        </div>
        <div className="mx-auto max-w-[820px] space-y-4 px-8 py-6">
          {d.inbox?.auto?.length > 0 && <AutoInbox items={d.inbox.auto} onDone={refresh} />}
          {brief?.items?.length > 0 && <><BriefCard b={brief} onOpen={open} /><div className="kicker pt-2">Everything else</div></>}
          {d.feed.length === 0 ? <Empty>No act/investigate claims in this window. Widen the window or channel.</Empty>
            : d.feed.map((c: any) => <FeedCard key={c.id} c={c} onOpen={() => open(`claim:${c.id}`)} />)}
        </div>
      </section>

      <aside className="space-y-6 overflow-auto border-l border-line-2 p-5">
        <div>
          <h2 className="kicker mb-2 border-t-2 border-t-fg pt-2 !text-fg">Kill facts · proximity</h2>
          {d.kill_facts.length === 0 ? <p className="text-sm text-muted">No live falsifiers.</p> : (
            <ul className="space-y-2">{d.kill_facts.slice(0, 8).map((f: any) => (
              <li key={f.id} className="border-b border-line pb-2.5">
                <div className="mb-1 flex items-center gap-1.5"><Badge v={f.state} />{f.direction && <span className="text-2xs text-muted">{f.direction}</span>}</div>
                <Link href={`/theses/${f.thesis_id}?tab=events`} className="line-clamp-2 text-sm leading-snug hover:underline">{f.description}</Link>
                {f.metric && <div className="num mt-1 text-2xs text-muted">{f.metric} {f.comparator} {f.threshold}{f.reading ? ` · now ${+Number(f.reading.value).toFixed(2)}` : " · no reading yet"}</div>}
              </li>))}</ul>)}
        </div>
        <div>
          <h2 className="kicker mb-2 border-t-2 border-t-fg pt-2 !text-fg">Tracked tickers</h2>
          {d.tickers.length === 0 ? <p className="text-sm text-muted">No public tickers on live theses.</p> : (
            <ul className="divide-y divide-line border-y border-line">{d.tickers.map((t: any) => (
              <li key={t.ticker}><Link href={`/companies/${t.entity_id}`} className="flex items-center gap-2 px-2.5 py-2 hover:bg-hover">
                <Logo id={t.entity_id} size={26} radius={2} name={t.ticker} />
                <span className="min-w-0 flex-1"><span className="block text-sm font-[650]">{t.ticker}</span><span className="block truncate text-2xs text-muted">{t.name}</span></span>
                <span className="text-right"><span className="num block text-sm">{t.last != null ? `$${t.last.toFixed(2)}` : "—"}</span><span className="block text-2xs"><Delta v={t.change_30d} /></span></span>
              </Link></li>))}</ul>)}
        </div>
        <div>
          <h2 className="kicker mb-2 border-t-2 border-t-fg pt-2 !text-fg">Agent activity</h2>
          <ul className="space-y-1.5 text-sm">
            {events.slice(0, 6).map((e, i) => (
              <li key={`l${i}`} className="flex items-start gap-2"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-up" />
                <span className="text-fg-2">{e.kind === "item.new" ? `${e.item_ids?.length} new item(s) · ${e.source_id}` : e.kind === "claim.new" ? `${e.claim_ids?.length} claims extracted` : e.kind === "thesis.event" ? `Thesis #${e.thesis_id}: ${e.effect}` : e.kind === "alert.hit" ? `Alert “${e.search_name}”: ${e.n}` : e.kind}</span>
                <span className="ml-auto shrink-0 text-2xs text-muted">now</span></li>))}
            {d.activity.map((a: any, i: number) => (
              <li key={i} className="flex items-start gap-2"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-line-3" />
                <span className="text-fg-2">{a.kind === "thesis_event" ? `Thesis #${a.ref}: ${a.label}` : a.label}</span>
                <span className="ml-auto shrink-0 text-2xs text-muted">{ago(a.at)}</span></li>))}
          </ul>
        </div>
      </aside>
    </div>
  );
}
