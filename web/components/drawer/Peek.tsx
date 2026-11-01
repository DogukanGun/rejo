"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ago, capi, fmtDate } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Avatar, Badge, Chip, Loader } from "@/components/ui";
import { ScoreBar } from "@/components/charts/ScoreBar";
import { Sparkline } from "@/components/charts/Sparkline";
import { Verification } from "@/components/drawer/Verification";
import { EventPeek, LinkPeek, PillarPeek } from "@/components/drawer/PathPeek";

/** Source viewer (right panel, expandable to split view).
 *  ?peek=claim:ID | item:ID | entity:ID | source:ID | event:ID (the evidence path) | link:REF | pillar:ID */
export function Peek() {
  const { peek, close, open } = usePeek();
  const [wide, setWide] = useState(false);
  const kind = peek ? peek.split(":")[0] : null;
  const ref = peek ? peek.slice(peek.indexOf(":") + 1) : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && peek) close(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [peek, close]);

  if (!peek || !kind) return null;
  return (
    <aside className={`flex shrink-0 flex-col border-l border-line-2 bg-panel ${wide ? "w-[min(960px,62vw)]" : "w-[520px]"}`}>
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-line px-4">
        <span className="kicker">{kind === "claim" || kind === "item" ? "Source viewer" : kind === "entity" ? "Company / entity"
          : kind === "event" ? "Evidence path" : kind === "link" ? "Relationship" : kind === "pillar" ? "Assumption" : "Source"}</span>
        <span className="flex items-center gap-1">
          {(kind === "claim" || kind === "item") && (
            <button onClick={() => setWide((w) => !w)} className="rounded-md px-2 py-1 text-xs text-fg-2 hover:bg-hover">
              {wide ? "Narrow" : "Split view"}</button>)}
          <button onClick={close} className="rounded-md px-2 py-1 text-xs text-fg-2 hover:bg-hover" aria-label="Close">Esc ✕</button>
        </span>
      </div>
      <div className="min-h-0 flex-1">
        {kind === "claim" && <ClaimSource id={Number(ref)} wide={wide} onOpen={open} />}
        {kind === "item" && <ClaimSource itemId={Number(ref)} wide={wide} onOpen={open} />}
        {kind === "entity" && <EntityPeek id={ref!} />}
        {kind === "source" && <SourcePeek id={ref!} />}
        {kind === "event" && <EventPeek id={Number(ref)} onOpen={open} />}
        {kind === "link" && <LinkPeek id={ref!} onOpen={open} />}
        {kind === "pillar" && <PillarPeek id={Number(ref)} onOpen={open} />}
      </div>
    </aside>
  );
}

function ClaimSource({ id, itemId, wide, onOpen }: { id?: number; itemId?: number; wide: boolean; onOpen: (r: string) => void }) {
  const [claim, setClaim] = useState<any>(null);
  const [item, setItem] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const markRef = useRef<HTMLElement>(null);

  useEffect(() => {
    setClaim(null); setItem(null); setErr(null);
    (async () => {
      try {
        const c = id ? await capi(`/claims/${id}`) : null;
        setClaim(c);
        setItem(await capi(`/items/${c ? c.item.id : itemId}`));
      } catch (e) { setErr(String(e)); }
    })();
  }, [id, itemId]);

  useEffect(() => { markRef.current?.scrollIntoView({ block: "center" }); }, [item]);

  if (err) return <p className="p-4 text-down">{err}</p>;
  if (!item) return <div className="p-4"><Loader /></div>;

  // Render the document with every claim span marked; the selected claim strongly, others faintly.
  const spans = [...item.claims].filter((s: any) => s.start >= 0).sort((a: any, b: any) => a.start - b.start);
  const parts: React.ReactNode[] = [];
  let pos = 0;
  for (const s of spans) {
    if (s.start < pos) continue;
    parts.push(item.text.slice(pos, s.start));
    const active = claim && s.claim_id === claim.id;
    parts.push(
      <mark key={s.claim_id} ref={active ? markRef : undefined} className={`${active ? "quote" : "quote-faint"} cursor-pointer`}
        onClick={() => onOpen(`claim:${s.claim_id}`)} title={s.text}>{item.text.slice(s.start, s.end)}</mark>);
    pos = s.end;
  }
  parts.push(item.text.slice(pos));

  const doc = (
    <article className="min-h-0 overflow-auto px-5 py-4">
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-fg-2">
        <span className="font-medium text-fg">{item.source.name}</span><span>· {item.source.channel}</span>
        <Badge v={`tier ${item.source.tier ?? "U"}`} tone={item.source.tier === "A" ? "positive" : "neutral"} />
        <span className="num text-muted">{fmtDate(item.published_at)}</span>
        <a href={item.url} target="_blank" rel="noreferrer" className="ml-auto text-accent-ink hover:underline">Original ↗</a>
      </div>
      <div className="whitespace-pre-wrap text-base leading-[1.7] text-fg">{parts}</div>
      <p className="mt-4 text-2xs text-muted">{item.claims.length} claim{item.claims.length === 1 ? "" : "s"} extracted from this document. Highlighted spans are verbatim quotes; click one to inspect it.</p>
    </article>
  );

  const card = claim && (
    <div className="space-y-4 overflow-auto px-5 py-4">
      <div className="flex flex-wrap items-center gap-2"><Badge v={claim.decision} /><span className="num text-sm font-[650]">{claim.score}</span>
        <span className="text-xs text-muted">{claim.evidence_class} · {fmtDate(claim.as_of)}</span>
        {claim.status && <span className="ml-auto"><Badge v={claim.status.replace("_", " ")} tone={claim.status === "verified" ? "positive" : claim.status === "unverified" || claim.status === "contradicted" ? "negative" : "neutral"} /></span>}</div>
      {claim.status_note && <p className={`rounded-lg px-2.5 py-1.5 text-xs ${claim.status === "verified" ? "bg-[var(--up-wash)] text-fg-2" : claim.status === "unverified" || claim.status === "contradicted" ? "bg-[var(--down-wash)] text-fg-2" : "bg-panel-2 text-muted"}`}>
        <span className="font-medium">Receipt:</span> {claim.status_note}</p>}
      <p className="text-md font-medium leading-snug">{claim.text}</p>
      <Verification id={claim.id} />
      {claim.metric_key && claim.value != null && <p className="num text-sm text-fg-2">{claim.metric_key} = {claim.value}{claim.unit ? ` ${claim.unit}` : ""}</p>}
      {claim.entity_ids?.length > 0 && (
        <div className="flex flex-wrap gap-1.5">{claim.entity_ids.map((eid: number, i: number) => (
          <Link key={eid} href={`/companies/${eid}`}><Chip>{claim.entities[i] ?? eid}</Chip></Link>))}</div>)}
      {claim.disagree?.length > 0 && (
        <section className="rounded-lg border border-[color-mix(in_srgb,var(--warn)_50%,transparent)] p-3">
          <h3 className="kicker mb-1.5 !text-[var(--warn)]">Sources disagree</h3>
          <ul className="space-y-2">{claim.disagree.map((x: any) => (
            <li key={x.id}><button onClick={() => onOpen(`claim:${x.id}`)} className="text-left text-sm hover:underline">
              <span className="text-2xs text-muted">{fmtDate(x.as_of)} · {x.source?.name}</span><br />{x.text}</button>
              <p className="text-2xs text-muted">{x.detail}</p></li>))}</ul>
        </section>)}
      <section><h3 className="kicker mb-2">Why this score</h3><ScoreBar parts={claim.score_parts} weights={claim.weights} total={claim.score} /></section>
      {claim.theses?.length > 0 && (
        <section><h3 className="kicker mb-1.5">Cited by</h3>
          {claim.theses.map((t: any) => (
            <Link key={t.id} href={`/theses/${t.id}`} className="flex items-center gap-2 py-1 text-sm hover:underline">
              <Badge v={t.role} /><span className="truncate">{t.title}</span></Link>))}</section>)}
      {claim.corroborating?.length > 0 && (
        <section><h3 className="kicker mb-1.5">Other sources on this</h3>
          <ul className="space-y-2">{claim.corroborating.map((x: any) => (
            <li key={x.id}><button onClick={() => onOpen(`claim:${x.id}`)} className="text-left text-sm hover:underline">
              <span className="text-2xs text-muted">{fmtDate(x.as_of)} · {x.source.name}</span><br />{x.text}</button></li>))}</ul></section>)}
    </div>
  );

  if (!card) return <div className="h-full overflow-auto">{doc}</div>;
  return wide
    ? <div className="grid h-full grid-cols-[1.4fr_1fr] divide-x divide-line">{doc}{card}</div>
    : <div className="flex h-full flex-col"><div className="max-h-[52%] shrink-0 overflow-auto border-b border-line">{card}</div>{doc}</div>;
}

function EntityPeek({ id }: { id: string }) {
  const [e, setE] = useState<any>(null);
  useEffect(() => { setE(null); capi(`/entities/${id}?days=30`).then(setE).catch(() => {}); }, [id]);
  if (!e) return <div className="p-4"><Loader /></div>;
  return (
    <div className="space-y-4 overflow-auto p-4">
      <div className="flex items-center gap-3"><Avatar name={e.name} size={36} />
        <div><Link href={`/companies/${e.id}`} className="text-md font-[650] hover:underline">{e.name} →</Link>
          <div className="text-xs text-muted">{e.kind}{e.ticker ? ` · ${e.ticker}` : ""} · {e.totals.n} claims · {e.totals.sources} sources</div></div></div>
      <section><h3 className="kicker mb-1.5">Evidence per day, 30d</h3>
        <Sparkline values={e.activity.n} highlight={e.activity.n_act} width={480} height={52} label={`${e.name} claims per day`} /></section>
      {e.theses.length > 0 && <section><h3 className="kicker mb-1.5">Theses</h3>{e.theses.map((t: any) => (
        <Link key={t.id} href={`/theses/${t.id}`} className="block truncate py-0.5 text-sm hover:underline">{t.title}</Link>))}</section>}
      <section><h3 className="kicker mb-1.5">Mentioned with</h3><div className="flex flex-wrap gap-1.5">{e.co_mentions.slice(0, 12).map((c: any) => (
        <Link key={c.id} href={`/companies/${c.id}`}><Chip>{c.name} <span className="num text-muted">{c.shared}</span></Chip></Link>))}</div></section>
    </div>
  );
}

function SourcePeek({ id }: { id: string }) {
  const [s, setS] = useState<any>(null);
  const { open } = usePeek();
  useEffect(() => { setS(null); capi(`/sources/${encodeURIComponent(id)}`).then(setS).catch(() => {}); }, [id]);
  if (!s) return <div className="p-4"><Loader /></div>;
  return (
    <div className="space-y-4 overflow-auto p-4">
      <div><div className="text-md font-[650]">{s.name}</div>
        <div className="text-xs text-muted">{s.channel} · tier {s.tier ?? "U"} · fetched {ago(s.last_fetched_at)} ago</div></div>
      <div className="flex flex-wrap items-center gap-2"><Badge v={s.resolve_status} />{s.auth && <span className="text-xs text-muted">needs {s.auth}</span>}</div>
      {s.resolve_note && <p className="text-sm text-fg-2">{s.resolve_note}</p>}
      <section><h3 className="kicker mb-1.5">Fetch targets</h3>
        <ul className="space-y-0.5 font-mono text-2xs">{(s.params?.targets ?? []).map((t: any, i: number) => (
          <li key={i} className="truncate"><span className="text-accent-ink">{t.method}</span> {t.endpoint}</li>))}</ul></section>
      <section><h3 className="kicker mb-1.5">Recent items</h3>
        <ul className="space-y-1.5">{s.items.slice(0, 20).map((i: any) => (
          <li key={i.id} className="text-sm"><span className="num text-2xs text-muted">{fmtDate(i.published_at)}</span>{" "}
            <button onClick={() => open(`item:${i.id}`)} className="text-left hover:underline">{i.title}</button></li>))}</ul></section>
    </div>
  );
}
