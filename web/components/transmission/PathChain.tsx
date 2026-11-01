"use client";

import Link from "next/link";
import { useState } from "react";
import { Logo } from "@/components/brand";
import { LinkQuality } from "@/components/supply/LinkQuality";

const ROLE: Record<string, string> = { supplier: "buys from", customer: "sells to", peer: "competes with", partner: "partners with" };

/** A transmission path as a chain of companies; each hop shows the relationship and opens its receipt. */
export function PathChain({ path, compact = false }: { path: any; compact?: boolean }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!path?.hops?.length) return null;
  const first = path.hops[0];
  return (
    <div className="text-xs">
      <div className="flex flex-wrap items-center gap-1">
        <Node id={first.from} name={first.from_name} listed />
        {path.hops.map((h: any, i: number) => (
          <span key={i} className="flex items-center gap-1">
            <button onClick={() => setOpen(open === i ? null : i)} title="Show the receipt for this link"
              className={`border-b border-dotted px-0.5 text-2xs ${h.origin === "proposed" || h.receipt?.disclosure === "inferred" ? "border-line-3 text-muted" : "border-accent-line text-accent-ink"} hover:text-fg`}>
              {ROLE[h.role] ?? h.role} →</button>
            <Node id={h.to} name={h.to_name} listed={h.listed} />
          </span>))}
        {path.relay && !compact && <span className="ml-1 text-2xs text-muted">via a private supplier</span>}
      </div>
      {open != null && (() => {
        const h = path.hops[open];
        const r = h.receipt ?? {};
        return (
          <div className="mt-1.5 border-l-[3px] border-accent pl-2 text-2xs text-fg-2">
            <span className="font-[600] text-fg">{h.from_name} {ROLE[h.role] ?? h.role} {h.to_name}</span>
            {r.what && <span> · {r.what}</span>} · link strength {h.weight} · {h.origin === "proposed" ? "model-proposed" : h.origin}
            {h.specific === true && " · specialised input"}{h.specific === false && " · commodity input"}
            <span className="mt-0.5 block"><LinkQuality disclosure={r.disclosure} status={r.status} sourceKind={r.source_kind}
              sourceDate={r.source_date} lastVerified={r.last_verified} /></span>
            {r.quote && <span className="block italic">“{r.quote}”</span>}
            {r.note && !r.quote && <span className="block">{r.note}</span>}
            {r.url && <a href={r.url} target="_blank" rel="noreferrer" className="block break-all text-accent-ink hover:underline">{r.url}</a>}
          </div>);
      })()}
    </div>
  );
}

function Node({ id, name, listed }: { id: number; name: string; listed: boolean }) {
  return (
    <Link href={`/companies/${id}?tab=transmission`} className="inline-flex items-center gap-1 font-[600] hover:text-accent-ink">
      {listed ? <Logo id={id} size={16} radius={2} name={name} /> : <span className="inline-block h-3.5 w-3.5 rounded-sm border border-line-3" />}
      <span className={listed ? "" : "font-normal italic text-fg-2"}>{name}</span>
    </Link>
  );
}
