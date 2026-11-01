"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { fmtDate } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { Avatar, Badge, Chip, Empty, PageHead, Panel, Tabs } from "@/components/ui";
import { CHAIN_NAV, SubNav } from "@/components/SubNav";

function Sign({ s }: { s: number }) {
  return s > 0 ? <span className="font-[650] text-up">▲ positive</span> : s < 0 ? <span className="font-[650] text-down">▼ negative</span> : <span className="text-muted">◆ relevant</span>;
}

export function RipplesView({ rip, diffs, hours }: { rip: any; diffs: any[]; hours: string }) {
  const router = useRouter();
  const { open } = usePeek();
  const [tab, setTab] = useState("readacross");
  const [sel, setSel] = useState<number | null>(rip.groups[0]?.entity_id ?? null);
  useLiveRefresh(["ripple.new"], () => router.refresh(), 2000);
  const g = rip.groups.find((x: any) => x.entity_id === sel);

  return (
    <div className="mx-auto max-w-[1400px] space-y-5 px-7 py-6">
      <SubNav items={CHAIN_NAV} />
      <PageHead eyebrow="Ripple radar" title="Read-across & filing changes"
        subtitle="Public information reaches linked companies' prices with a lag (customer→supplier, competitors, shared coverage). rejo propagates every demand, supply and price fact along the AI-stack supply chain — and diffs filings for language nobody reads." />
      <Tabs active={tab} onChange={setTab} tabs={[["readacross", <>Read-across <span className="num text-muted">{rip.total}</span></>],
        ["filings", <>Filing language <span className="num text-muted">{diffs.length}</span></>]]} />
      {tab === "readacross" && (
        <>
          <div className="flex gap-1.5">{[["24", "24h"], ["168", "7d"], ["720", "30d"]].map(([h, l]) => (
            <Chip key={h} active={hours === h} onClick={() => router.push(`/ripples?hours=${h}`)}>{l}</Chip>))}</div>
          {rip.groups.length === 0 ? <Panel><Empty>No read-across in this window.</Empty></Panel> : (
            <div className="grid gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
              <Panel title="Companies receiving read-across" pad={false}>
                <ul className="divide-y divide-line">{rip.groups.map((x: any) => (
                  <li key={x.entity_id}><button onClick={() => setSel(x.entity_id)}
                    className={`flex w-full items-center gap-2.5 px-4 py-2.5 text-left ${sel === x.entity_id ? "bg-sel" : "hover:bg-hover"}`}>
                    <Avatar name={x.ticker ?? x.name} size={26} />
                    <span className="min-w-0 flex-1"><span className="block truncate text-base font-medium">{x.name}</span>
                      <span className="text-2xs text-muted">{x.n} ripple{x.n > 1 ? "s" : ""}</span></span>
                    <span className={`num text-sm font-[650] ${x.net > 0.05 ? "text-up" : x.net < -0.05 ? "text-down" : "text-muted"}`}>{x.net > 0 ? "+" : ""}{x.net.toFixed(2)}</span>
                  </button></li>))}</ul>
              </Panel>
              {g && (
                <Panel title={<span className="flex items-center gap-2">Read-across into {g.name} <span className="normal-case tracking-normal text-muted">· net {g.net > 0 ? "+" : ""}{g.net.toFixed(2)}</span></span>}
                  right={<Link href={`/companies/${g.entity_id}`} className="text-sm text-accent-ink hover:underline">Company →</Link>} pad={false}>
                  <ul className="divide-y divide-line">{g.items.map((r: any) => (
                    <li key={r.id} className="px-4 py-3">
                      <div className="mb-1 flex flex-wrap items-center gap-2 text-xs">
                        <Sign s={r.sign} /><span className="text-muted">from</span>
                        <Link href={`/companies/${r.from_entity}`} className="font-medium hover:underline">{r.from_name}</Link>
                        <Badge v={r.kind.replace("_of", "")} tone="neutral" /><span className="num text-muted">strength {r.strength}</span>
                        {r.lag_days && r.lag_corr > 0.12 && <span className="text-muted">· prices over ~{r.lag_days}d (corr {r.lag_corr.toFixed(2)})</span>}
                        <span className="ml-auto num text-muted">{fmtDate(r.as_of)}</span>
                      </div>
                      <button onClick={() => open(`claim:${r.claim_id}`)} className="text-left text-base hover:underline">{r.text}</button>
                      <p className="mt-0.5 text-xs text-muted">{r.explanation} · {r.src_name}</p>
                    </li>))}</ul>
                </Panel>)}
            </div>)}
        </>)}
      {tab === "filings" && (
        <div className="space-y-3">
          <p className="text-sm text-fg-2">Risk-factor sections of each company's latest 10-K / 10-Q compared with the previous filing of the same form. Low similarity = the company changed what it is warning about (Cohen, Malloy &amp; Nguyen, “Lazy Prices”).</p>
          {diffs.map((d) => (
            <Panel key={d.id} title={<span className="flex items-center gap-2">{d.ticker} · {d.form} <span className="normal-case tracking-normal text-muted">filed {d.filed} vs {d.prev_filed}</span></span>}
              right={<button onClick={() => open(`item:${d.item_id}`)} className="text-sm text-accent-ink hover:underline">Open all new language →</button>}>
              <div className="mb-3 flex items-center gap-3">
                <span className="num text-xl font-[650]">{Math.round((1 - d.similarity) * 100)}%</span>
                <span className="text-sm text-fg-2">of risk language changed · {d.n_added} new, {d.n_removed} removed sentences</span>
                <span className="ml-auto h-2 w-48 overflow-hidden rounded-full bg-panel-3"><span className="block h-full bg-[var(--warn)]" style={{ width: `${(1 - d.similarity) * 100}%` }} /></span>
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                <div><div className="kicker mb-1.5 !text-up">Added</div>
                  <ul className="space-y-1.5 text-sm">{d.added.slice(0, 5).map((x: string, i: number) => <li key={i} className="border-l-2 border-up pl-2.5">{x}</li>)}</ul></div>
                <div><div className="kicker mb-1.5 !text-down">Removed</div>
                  <ul className="space-y-1.5 text-sm text-fg-2">{d.removed.slice(0, 4).map((x: string, i: number) => <li key={i} className="border-l-2 border-down pl-2.5 line-through decoration-[var(--line-3)]">{x}</li>)}</ul></div>
              </div>
            </Panel>))}
        </div>)}
    </div>
  );
}
