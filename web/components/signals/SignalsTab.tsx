"use client";

import { useCallback, useEffect, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { SignalRow } from "@/components/signals/SignalRow";
import { Badge, Empty, Loader, Panel } from "@/components/ui";

const CODE: Record<string, [string, "positive" | "negative" | "warning"]> = { P: ["bought", "positive"], S: ["sold", "negative"], "144": ["plans to sell", "warning"] };
const money = (v?: number | null) => v == null ? "—" : v >= 1e9 ? `$${(v / 1e9).toFixed(2)}bn` : v >= 1e6 ? `$${(v / 1e6).toFixed(1)}m` : `$${(v / 1e3).toFixed(0)}k`;

/** Insider trades, stakes and executive changes of one company, from its SEC filings. */
export function SignalsTab({ entityId }: { entityId: number }) {
  const [d, setD] = useState<any>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => { capi(`/entities/${entityId}/signals`).then((x) => { setD(x); setFailed(false); }).catch(() => setFailed(true)); }, [entityId]);
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(["signal.new"], load, 2000);
  if (failed && !d) return <Panel><Empty>Signals could not be loaded.</Empty></Panel>;
  if (!d) return <Loader />;
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <div className="space-y-4">
        <Panel title="Signals · 12 months" pad={false}>
          {d.signals.length ? <ul className="divide-y divide-line">{d.signals.map((g: any) => <SignalRow key={g.id} g={g} company={false} />)}</ul>
            : <Empty>No signals in the last 12 months. Only companies that file with the SEC are covered.</Empty>}
        </Panel>
        <Panel title="Open-market trades by insiders" pad={false}>
          {d.trades.length ? (
            <div className="overflow-x-auto"><table className="w-full text-sm">
              <thead><tr className="border-b border-line text-left text-2xs text-muted">
                <th className="px-4 py-2 font-medium">Filed</th><th className="px-2 py-2 font-medium">Who</th><th className="px-2 py-2 font-medium">What</th>
                <th className="px-2 py-2 text-right font-medium">Shares</th><th className="px-4 py-2 text-right font-medium">Value</th></tr></thead>
              <tbody>{d.trades.map((t: any) => (
                <tr key={`${t.accession}-${t.code}`} className="border-b border-line last:border-0">
                  <td className="num whitespace-nowrap px-4 py-1.5"><a href={t.url} target="_blank" rel="noreferrer" className="hover:underline">{fmtDate(t.filed)}</a></td>
                  <td className="px-2 py-1.5">{t.name ?? "—"} <span className="text-muted">{t.role}</span></td>
                  <td className="whitespace-nowrap px-2 py-1.5"><Badge v={CODE[t.code]?.[0]} tone={CODE[t.code]?.[1]} />{t.plan && <span className="ml-1.5 text-2xs text-muted" title="Under a pre-arranged 10b5-1 trading plan">plan</span>}</td>
                  <td className="num px-2 py-1.5 text-right">{Math.round(t.shares).toLocaleString("en-US")}</td>
                  <td className="num px-4 py-1.5 text-right">{money(t.value)}</td>
                </tr>))}</tbody>
            </table></div>) : <Empty>No open-market trades reported.</Empty>}
        </Panel>
      </div>
      <Panel title="Officers & directors" pad={false}>
        {d.officers.length ? <ul className="divide-y divide-line">{d.officers.map((o: any, i: number) => (
          <li key={i} className="px-4 py-2"><div className="text-sm font-medium">{o.name}</div><div className="text-2xs text-muted">{o.role} · last filing {fmtDate(o.last_seen)}</div></li>))}</ul>
          : <Empty>None known from ownership filings.</Empty>}
      </Panel>
    </div>
  );
}
