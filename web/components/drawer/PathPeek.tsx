"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { Badge, Loader } from "@/components/ui";
import { LinkQuality } from "@/components/supply/LinkQuality";

const pct = (x?: number | null, d = 1) => (x == null ? "—" : `${(x * 100).toFixed(d)}%`);
const ROLE: Record<string, string> = { supplier: "buys from", customer: "sells to", peer: "competes with", partner: "partners with" };

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <li className="relative border-l-2 border-line-2 pb-4 pl-4 last:pb-0">
      <span className="absolute -left-[9px] top-0 grid h-4 w-4 place-items-center rounded-full bg-fg text-[9px] font-bold text-panel">{n}</span>
      <div className="kicker mb-1">{title}</div>{children}
    </li>
  );
}

function OpenBtn({ refStr, onOpen, label = "open excerpt" }: { refStr?: string | null; onOpen: (r: string) => void; label?: string }) {
  if (!refStr) return null;
  return <button onClick={() => onOpen(refStr)} className="text-2xs font-[600] text-accent-ink hover:underline">{label} →</button>;
}

/** Event → excerpt → linked companies (each hop with its receipt) → affected assumptions → your positions. */
export function EventPeek({ id, onOpen }: { id: number; onOpen: (r: string) => void }) {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState(false);
  useEffect(() => { setD(null); capi(`/transmission/events/${id}/path`).then(setD).catch(() => setErr(true)); }, [id]);
  if (err) return <p className="p-4 text-sm text-muted">This event is no longer available.</p>;
  if (!d) return <div className="p-4"><Loader /></div>;
  const ev = d.event;
  return (
    <div className="h-full space-y-4 overflow-y-auto p-4">
      <div>
        <div className="flex items-center gap-2 text-2xs text-muted"><Badge v={ev.kind} />{fmtDate(ev.day)} · {ev.name}</div>
        <p className="mt-1 text-md font-medium leading-snug">{ev.title}</p>
        <p className="mt-1 text-2xs text-muted">{d.coverage.targets} linked companies · {d.coverage.with_receipt_every_hop} with a receipt at every hop ·{" "}
          {d.coverage.touch_assumptions} touch an assumption · {d.coverage.touch_positions} touch your book</p>
      </div>
      <ol>
        <Step n={1} title="What happened">
          {d.excerpt ? (
            <div className="text-sm">
              {d.excerpt.quote ? <p className="italic">“{d.excerpt.quote}”</p> : <p>{d.excerpt.text}</p>}
              <p className="mt-0.5 text-2xs text-muted">{d.excerpt.source}{d.excerpt.as_of ? ` · ${fmtDate(d.excerpt.as_of)}` : ""}
                {d.excerpt.verdict && <> · <Badge v={d.excerpt.verdict} /></>}</p>
              <OpenBtn refStr={d.excerpt.ref} onOpen={onOpen} />
            </div>) : <p className="text-sm text-muted">No excerpt recorded for this event.</p>}
          {(d.source_position || d.source_assumptions.length > 0) && (
            <p className="mt-1 text-2xs text-fg-2">{d.source_position && `You are ${d.source_position.side} ${ev.ticker} (${d.source_position.weight}%). `}
              {d.source_assumptions.length > 0 && `${d.source_assumptions.length} assumption(s) on ${ev.name} itself.`}</p>)}
        </Step>
        <Step n={2} title="Who it reaches, and how">
          {!d.steps.length ? <p className="text-sm text-muted">No linked companies.</p> : (
            <ul className="space-y-3">{d.steps.slice(0, 12).map((st: any) => (
              <li key={st.impact_id} className="border border-line bg-panel-2 p-2.5 text-sm">
                <div className="flex items-baseline gap-2">
                  <Link href={`/companies/${st.entity_id}?tab=transmission`} className="font-[650] hover:text-accent-ink">{st.ticker || st.name}</Link>
                  <span className="text-2xs text-muted">{st.link_class.replace(/_/g, " ")} · expected {pct(st.expected)}{st.gap != null ? ` · unpriced ${pct(st.gap)}` : ""}</span>
                </div>
                <ul className="mt-1 space-y-1">{st.hops.map((h: any, i: number) => (
                  <li key={i} className="text-2xs">
                    <span className="text-fg-2">{h.from_name} {ROLE[h.role] ?? h.role} {h.to_name}</span>{" "}
                    <LinkQuality disclosure={h.receipt?.disclosure} status={h.receipt?.status} lastVerified={h.receipt?.last_verified} compact />{" "}
                    {h.receipt?.quote && <span className="block italic text-fg-2">“{h.receipt.quote}”</span>}
                    <OpenBtn refStr={h.ref} onOpen={onOpen} label="receipts" />
                  </li>))}</ul>
                {(st.assumptions.length > 0 || st.kill_facts.length > 0) && (
                  <div className="mt-2 border-t border-line pt-1.5">
                    <div className="kicker !text-[9px]">3 · Assumptions it bears on</div>
                    {st.assumptions.map((a: any) => (
                      <button key={a.ref} onClick={() => onOpen(a.ref)} className="block text-left text-2xs hover:underline">
                        {a.mine ? "Your" : "House"} thesis “{a.thesis}” · <b>{a.text}</b> ({pct(a.p, 0)})</button>))}
                    {st.kill_facts.map((k: any) => (
                      <Link key={k.falsifier_id} href={`/theses/${k.thesis_id}?tab=events`} className="block text-2xs text-down hover:underline">
                        Kill fact on “{k.thesis}”: {k.text}</Link>))}
                  </div>)}
                {st.position && (
                  <div className={`mt-1.5 text-2xs font-[650] ${st.position.effect === "hurts" ? "text-down" : st.position.effect === "helps" ? "text-up" : "text-fg-2"}`}>
                    4 · You are {st.position.side} {st.ticker} ({st.position.weight}%): this {st.position.effect}
                    {st.position.pnl_bp != null ? ` · ≈ ${st.position.pnl_bp} bp of book if it prices as expected` : ""}</div>)}
              </li>))}</ul>)}
        </Step>
      </ol>
      <p className="text-2xs text-muted">Expected moves use same-day betas calibrated per link class. A relationship graph maps stated dependencies; it does not measure the loss a shock would cause.</p>
    </div>
  );
}

/** A relationship's receipts and quality, with the option to dispute it. */
export function LinkPeek({ id, onOpen }: { id: string; onOpen: (r: string) => void }) {
  const [d, setD] = useState<any>(null);
  const [done, setDone] = useState(false);
  useEffect(() => { setD(null); capi(`/links/${id}`).then(setD).catch(() => setD({ missing: true })); }, [id]);
  if (!d) return <div className="p-4"><Loader /></div>;
  if (d.missing) return <p className="p-4 text-sm text-muted">Link not found.</p>;
  const dispute = async () => {
    const note = window.prompt("Why is this link wrong?") ?? "";
    await capi(`/links/${id}/dispute`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ note }) });
    setDone(true);
  };
  return (
    <div className="h-full space-y-3 overflow-y-auto p-4">
      {d.kind === "supply" ? (<>
        <p className="text-md font-medium">{d.supplier} → {d.buyer}</p>
        <p className="text-2xs text-muted">{d.relation}{d.what ? ` · ${d.what}` : ""}{d.importance && d.importance !== "unknown" ? ` · ${d.importance}` : ""}{d.share ? ` · ${pct(d.share, 0)} share` : ""}</p>
        <LinkQuality disclosure={d.disclosure} status={d.status} sourceDate={d.source_date} lastVerified={d.last_verified} />
        {(d.effective_from || d.effective_to) && <p className="text-2xs text-fg-2">Effective {d.effective_from ? fmtDate(d.effective_from) : "?"} – {d.effective_to ? fmtDate(d.effective_to) : "open"}</p>}
        <h3 className="kicker">Receipts</h3>
        <ul className="space-y-2">{(d.evidence || []).map((e: any, i: number) => (
          <li key={i} className={`border-l-[3px] pl-2.5 text-sm ${e.verified ? "border-up" : "border-line-2"}`}>
            <p className="italic">“{e.quote}”</p>
            <p className="text-2xs text-muted">{(e.disclosure || "").replace("_", " ")} · {e.source_kind?.replace("_", " ")} · {e.verified ? "name found on the page" : e.cited ? "cited by search, page not readable" : "name not found on the page"}
              {e.fetched_at ? ` · ${fmtDate(e.fetched_at)}` : ""} · <a href={e.url} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">source</a></p>
          </li>))}</ul>
      </>) : (<>
        {d.links.map((l: any) => (
          <div key={l.id} className="space-y-1">
            <p className="text-md font-medium">{l.src_name} {l.kind.replace(/_/g, " ")} {l.dst_name}</p>
            <LinkQuality disclosure={l.disclosure} lastVerified={l.last_verified} />
            <p className="text-2xs text-muted">origin {l.origin} · strength {l.weight}{l.note ? ` · ${l.note}` : ""}{l.disputed ? " · disputed" : ""}</p>
          </div>))}
        {d.claims.length > 0 && <><h3 className="kicker">Stated in</h3>
          <ul className="space-y-1">{d.claims.map((c: any) => (
            <li key={c.ref}><button onClick={() => onOpen(c.ref)} className="text-left text-sm hover:underline">“{c.quote}” <span className="text-2xs text-muted">{c.source}</span></button></li>))}</ul></>}
      </>)}
      <div className="border-t border-line pt-2">{done ? <p className="text-xs text-fg-2">Disputed: the link is left out of paths and the X-ray until it is reviewed.</p>
        : <button onClick={dispute} className="text-xs text-down hover:underline">This link is wrong</button>}</div>
    </div>
  );
}

/** An assumption (pillar): its probability and the evidence that moved it, each move disputable on your own thesis. */
export function PillarPeek({ id, onOpen }: { id: number; onOpen: (r: string) => void }) {
  const [d, setD] = useState<any>(null);
  const load = () => capi(`/pillars/${id}`).then(setD).catch(() => setD({ missing: true }));
  useEffect(() => { setD(null); load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="p-4"><Loader /></div>;
  if (d.missing) return <p className="p-4 text-sm text-muted">Assumption not found.</p>;
  const dispute = async (uid: number) => {
    const note = window.prompt("Why does this evidence not bear on this assumption?") ?? "";
    await capi(`/beliefs/updates/${uid}/dispute`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ note }) });
    load();
  };
  return (
    <div className="h-full space-y-3 overflow-y-auto p-4">
      <Link href={`/theses/${d.thesis.id}`} className="text-2xs text-muted hover:underline">{d.thesis.mine ? "Your" : "House"} thesis · {d.thesis.title}</Link>
      <p className="text-md font-medium leading-snug">{d.text}</p>
      <p className="num text-sm">{pct(d.p, 0)} <span className="text-muted">(from {pct(d.p_prior, 0)})</span></p>
      <h3 className="kicker">What moved it</h3>
      {!d.updates.length ? <p className="text-sm text-muted">No evidence has moved this assumption yet.</p> : (
        <ul className="space-y-2">{d.updates.map((u: any) => (
          <li key={u.id} className={`border-l-[3px] pl-2.5 text-sm ${u.direction > 0 ? "border-up" : "border-down"}`}>
            <p>{u.text ?? "—"}</p>
            <p className="text-2xs text-muted">{pct(u.p_before, 0)} → {pct(u.p_after, 0)} · {u.source} · {u.source_name ?? ""} · {fmtDate(u.created_at)}
              {u.verdict && <> · <Badge v={u.verdict} /></>}</p>
            {u.rationale && <p className="text-2xs text-fg-2">{u.rationale}</p>}
            <span className="flex gap-3">{u.claim_id && <OpenBtn refStr={`claim:${u.claim_id}`} onOpen={onOpen} />}
              {d.thesis.mine && (u.source === "evidence" || u.source === "reverify") &&
                <button onClick={() => dispute(u.id)} className="text-2xs text-down hover:underline">not about this assumption</button>}</span>
          </li>))}</ul>)}
    </div>
  );
}
