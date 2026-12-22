"use client";

import Link from "next/link";
import { fmtDate } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Badge } from "@/components/ui";

const STRENGTH: Record<number, string> = { 1: "context", 2: "notable", 3: "strong" };

/** One signal: what happened, why it counts, and the filing behind it. */
export function SignalRow({ g, company = true }: { g: any; company?: boolean }) {
  const { open } = usePeek();
  const ref = g.claim_id ? `claim:${g.claim_id}` : g.item_id ? `item:${g.item_id}` : null;
  return (
    <li className="px-4 py-3">
      <div className="mb-1 flex flex-wrap items-center gap-2 text-2xs text-muted">
        <Badge v={g.label} tone={g.severity === 3 ? "accent" : "neutral"} />
        <span>{STRENGTH[g.severity]}</span>
        {company && <Link href={`/companies/${g.entity.id}?tab=signals`} className="font-medium text-fg hover:underline">{g.entity.name}{g.entity.ticker ? ` · ${g.entity.ticker}` : ""}</Link>}
        <span className="num ml-auto">{fmtDate(g.day)}</span>
      </div>
      <p className="text-base font-[550] leading-snug">{g.title}</p>
      {g.detail && <p className="mt-0.5 max-w-[900px] text-sm text-fg-2">{g.detail}</p>}
      <div className="mt-1 flex gap-3 text-2xs">
        {ref && <button onClick={() => open(ref)} className="font-[600] text-accent-ink hover:underline">Open the evidence →</button>}
        <a href={g.url} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">SEC filing ↗</a>
      </div>
    </li>
  );
}
