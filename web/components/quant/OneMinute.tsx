"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { capi, fmtDate, pct } from "@/lib/api";
import { Badge } from "@/components/ui";

/** The company in one minute: what changed this week, what we believe, what the numbers and the market say. */
export function OneMinute({ e, claims, onOpen }: { e: any; claims: any[]; onOpen: (id: number) => void }) {
  const [q, setQ] = useState<any>(null);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => { if (e.ticker) capi(`/quant/${e.ticker}?quarters=5`).then(setQ).catch(() => setQ(null)); }, [e.ticker]);
  useEffect(() => { capi(`/notes/entity/${e.id}`).then((n) => setNote(n.headline)).catch(() => setNote(null)); }, [e.id]);
  const week = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10);
  const top = claims.filter((c) => (c.decision === "act" || c.decision === "investigate") && String(c.as_of) >= week)
    .sort((a, b) => (b.score ?? 0) - (a.score ?? 0)).slice(0, 3);
  const last = (m: string) => { const r = q?.table?.find((x: any) => x.metric === m)?.values ?? []; return r.length ? r[r.length - 1]?.value : null; };
  const sn = q?.snapshot ?? {};
  const live = (e.theses ?? []).filter((t: any) => !["failed", "killed", "superseded"].includes(t.status));

  return (
    <div className="card flex flex-col p-4">
      <div className="kicker mb-2">In one minute</div>
      {note && <p className="mb-3 rounded-lg border-l-[3px] border-accent bg-accent-soft px-3 py-2 text-base font-medium leading-snug">{note}</p>}
      <div className="mb-3 grid grid-cols-3 gap-2 text-center">
        <div className="rounded-lg bg-panel-2 py-2"><div className="text-2xs text-muted">Revenue YoY</div><div className="num text-md font-[650]">{pct(last("revenue_growth"), 0)}</div></div>
        <div className="rounded-lg bg-panel-2 py-2"><div className="text-2xs text-muted">Gross margin</div><div className="num text-md font-[650]">{last("gross_margin") != null ? `${(last("gross_margin") * 100).toFixed(0)}%` : "—"}</div></div>
        <div className="rounded-lg bg-panel-2 py-2"><div className="text-2xs text-muted">EPS revisions 30d</div><div className={`num text-md font-[650] ${(sn.consensus?.["0y"]?.eps_rev_30d ?? 0) >= 0 ? "text-up" : "text-down"}`}>{pct(sn.consensus?.["0y"]?.eps_rev_30d)}</div></div>
      </div>
      <div className="mb-1 text-2xs font-[600] text-fg-2">This week</div>
      {top.length === 0 ? <p className="mb-2 text-sm text-muted">No act/investigate evidence in the last 7 days.</p> : (
        <ul className="mb-2 space-y-1.5">{top.map((c) => (
          <li key={c.id}><button onClick={() => onOpen(c.id)} className="text-left text-sm leading-snug hover:underline">
            <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle" />{c.text}
            <span className="ml-1 text-2xs text-muted">{c.source.name} · {fmtDate(c.as_of)}</span></button></li>))}</ul>)}
      <div className="mb-1 mt-1 text-2xs font-[600] text-fg-2">What we believe</div>
      {live.length === 0 ? <p className="text-sm text-muted">No live thesis yet.</p> : (
        <ul className="space-y-1">{live.slice(0, 3).map((t: any) => (
          <li key={t.id}><Link href={`/theses/${t.id}?tab=belief`} className="flex items-center gap-2 text-sm hover:underline">
            <Badge v={t.status} /><span className="truncate">{t.title}</span></Link></li>))}</ul>)}
      <div className="mt-auto flex flex-wrap gap-x-4 gap-y-1 border-t border-line pt-2.5 text-xs text-fg-2">
        {sn.next_earnings && <span>Next earnings <b className="num">{sn.next_earnings}</b></span>}
        {sn.pe_forward && <span>Fwd P/E <b className="num">{sn.pe_forward.toFixed(1)}x</b></span>}
        {sn.target_upside != null && <span>Target upside <b className="num">{pct(sn.target_upside, 0)}</b></span>}
      </div>
    </div>
  );
}
