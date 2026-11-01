"use client";

import { useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";
import { Badge, Panel } from "@/components/ui";

const RATIO_HINT = /(margin|growth|share|intensity|revision|upside|surprise|pct|rate)/;
function show(metric: string | null, v: number | null | undefined, unit?: string) {
  if (v == null) return "—";
  if (unit === "ratio" || (metric && RATIO_HINT.test(metric) && Math.abs(v) <= 5)) return `${(v * 100).toFixed(1)}%`;
  const a = Math.abs(v);
  return a >= 1e9 ? `${(v / 1e9).toFixed(1)}B` : a >= 1e6 ? `${(v / 1e6).toFixed(0)}M` : v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

/** Kill facts and pillars against the latest measured number: which are measurable, and how close each is. */
export function ThesisNumbers({ thesisId }: { thesisId: number }) {
  const { open } = usePeek();
  const [d, setD] = useState<any>(null);
  useEffect(() => { capi(`/theses/${thesisId}/numbers`).then(setD).catch(() => {}); }, [thesisId]);
  if (!d) return null;
  const share = d.total ? d.measured / d.total : 0;
  return (
    <Panel title={<span className="flex items-center gap-2">The numbers <span className="normal-case tracking-normal text-muted">· {d.measured} of {d.total} kill facts and pillars have a measured value</span></span>}
      right={<span className={`num text-xs ${share >= 0.5 ? "text-up" : "text-[var(--warn)]"}`}>{Math.round(share * 100)}% measurable</span>} pad={false}>
      <ul className="divide-y divide-line">{d.items.map((i: any) => (
        <li key={`${i.kind}${i.id}`} className="grid grid-cols-[110px_minmax(0,1fr)_150px] items-center gap-3 px-4 py-2.5 text-sm">
          <span className="flex flex-col gap-1">{i.kind === "kill_fact" ? <Badge v={i.would_trigger ? "would trigger" : i.status} tone={i.would_trigger ? "negative" : "neutral"} /> : <Badge v="pillar" tone="accent" />}</span>
          <div className="min-w-0"><p className="truncate" title={i.text}>{i.text}</p>
            <p className="num truncate text-2xs text-muted">{i.metric ?? "no metric: judged from text only"}{i.comparator ? ` ${i.comparator} ${show(i.metric, i.threshold)}` : ""}</p></div>
          <div className="text-right">
            {i.reading ? <button onClick={() => open(`claim:${i.reading.id}`)} className="hover:underline">
              <span className="num text-base font-[650]">{show(i.metric, i.reading.value, i.reading.unit)}</span>
              <span className="block text-2xs text-muted">{fmtDate(i.reading.as_of)}{i.reading.source_id?.startsWith("rejo:sec") ? " · SEC" : ""}</span></button>
              : <span className="text-xs text-muted">not measured yet</span>}
          </div>
        </li>))}</ul>
    </Panel>
  );
}
