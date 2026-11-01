"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { capi, fmtDate, pct } from "@/lib/api";
import { Logo } from "@/components/brand";

/** Strip of the next prints for the companies a thesis depends on. */
export function UpcomingPrints({ thesisId }: { thesisId: number }) {
  const [rows, setRows] = useState<any[]>([]);
  useEffect(() => { capi(`/theses/${thesisId}/prints`).then((d) => setRows(d.items)).catch(() => {}); }, [thesisId]);
  if (!rows.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-y border-line-2 py-2.5">
      <span className="kicker">Upcoming prints</span>
      {rows.map((r) => (
        <Link key={r.entity_id} href={`/companies/${r.entity_id}?tab=earnings`} className="flex items-center gap-2 text-sm hover:text-accent-ink">
          <Logo id={r.entity_id} size={20} radius={2} name={r.ticker} />
          <span className="font-[600]">{r.ticker}</span><span className="num text-fg-2">{fmtDate(r.report_date)}</span>
          {r.status === "ok" && r.gap != null && <span className={`num text-xs ${r.gap > 0 ? "text-up" : "text-down"}`}>chain {pct(r.gap)}</span>}
        </Link>))}
    </div>
  );
}
