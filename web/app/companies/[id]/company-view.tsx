"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { capi, fmtDate } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { VTable, type Col } from "@/components/table/VTable";
import { StackedDaily } from "@/components/charts/StackedDaily";
import { LineSmall } from "@/components/charts/LineSmall";
import { PriceLineChart } from "@/components/charts/mini";
import { Avatar, Badge, Button, Chip, Delta, Panel, Stat, Tabs } from "@/components/ui";
import { buildThesis } from "@/components/actions";
import { SupplyGraph } from "@/components/graph/SupplyGraph";
import { Logo, SectorChip } from "@/components/brand";
import { PriceChart } from "@/components/charts/PriceChart";
import { OneMinute } from "@/components/quant/OneMinute";
import { CompanyNotes } from "@/components/notes/CompanyNotes";
import { Financials } from "@/components/quant/Financials";
import { ChannelCheck } from "@/components/channel/ChannelCheck";
import { SupplyTab } from "@/components/supply/SupplyTab";
import { TransmissionTab } from "@/components/transmission/TransmissionTab";
import { EarningsPrep } from "@/components/earnings/EarningsPrep";
import { SignalsTab } from "@/components/signals/SignalsTab";

export function CompanyView({ e: initial, claims: initialClaims, lists, prices, links, diffs }: { e: any; claims: any; lists: any[]; prices: any; links: any; diffs: any[] }) {
  const [e, setE] = useState(initial);
  const [claims, setClaims] = useState(initialClaims);
  const [decision, setDecision] = useState("");
  const sp = useSearchParams();
  const [tab, setTab] = useState(sp.get("tab") ?? "overview");
  const [wl, setWl] = useState<any[]>(lists);
  const [building, setBuilding] = useState(false);
  const [about, setAbout] = useState(false);
  const [buildErr, setBuildErr] = useState<string | null>(null);
  const router = useRouter();
  const { open } = usePeek();

  const load = useCallback((dec = decision) => {
    capi(`/entities/${e.id}?days=60`).then(setE).catch(() => {});
    capi(`/claims?entity=${e.id}&limit=200&sort=date&lens=all${dec ? `&decision=${dec}` : ""}`).then(setClaims).catch(() => {});
  }, [e.id, decision]);
  useLiveRefresh(["claim.new"], load, 3000);

  const onList = (w: any) => w.entities.some((x: any) => x.id === e.id);
  const toggleList = async (w: any) => {
    await capi(`/watchlists/${w.id}/entities/${e.id}`, { method: onList(w) ? "DELETE" : "POST" });
    setWl(await capi("/watchlists"));
  };
  const newList = async () => {
    const name = prompt("New watchlist name");
    if (!name) return;
    await capi("/watchlists", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ name, entity_ids: [e.id] }) });
    setWl(await capi("/watchlists"));
  };

  const markers = useMemo(() => claims.items.filter((c: any) => c.decision === "act" || c.decision === "investigate").slice(0, 60)
    .map((c: any) => ({ date: String(c.as_of), id: c.id, label: c.text, tone: c.decision })), [claims]);
  const days = Array.from({ length: e.days }, (_, i) => new Date(Date.now() - (e.days - 1 - i) * 86400000).toISOString().slice(0, 10));
  const monitorOnly = e.activity.n.map((n: number, i: number) => Math.max(0, n - e.activity.n_act[i] - e.activity.n_inv[i]));

  const cols: Col<any>[] = [
    { key: "d", header: "Date", width: 92, cell: (c) => <span className="num text-muted">{fmtDate(c.as_of)}</span> },
    { key: "dec", header: "Decision", width: 112, cell: (c) => <Badge v={c.decision} /> },
    { key: "s", header: "Score", width: 56, align: "right", cell: (c) => <span className="num">{c.score ?? "—"}</span> },
    { key: "t", header: "Claim", width: "minmax(260px,3fr)", cell: (c) => <span title={c.text}>{c.text}</span> },
    { key: "src", header: "Source", width: "minmax(130px,1fr)", cell: (c) => <span className="text-fg-2">{c.source.name}</span> },
    { key: "tier", header: "Tier", width: 44, cell: (c) => <span className="num text-muted">{c.source.tier ?? "U"}</span> },
  ];

  return (
    <div className="mx-auto max-w-[1500px] space-y-5 px-7 py-6">
      <header className="flex flex-wrap items-start gap-5 border-b-2 border-b-fg pb-5">
        <Logo id={e.id} size={64} name={e.name} radius={3} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="headline text-[46px]">{e.name}</h1>
            {e.ticker && <span className="mono rounded-sm border border-line-2 px-1.5 py-0.5 text-sm font-[600] text-fg-2">{e.ticker}</span>}
            {e.local_name && <span className="text-md text-muted">{e.local_name}</span>}
          </div>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-fg-2">
            <SectorChip sector={e.sector} />{e.sub_industry && <span>{e.sub_industry}</span>}
            {e.country && <span className="text-muted">· {e.country}</span>}
            {e.market_cap && <span className="text-muted">· {e.market_cap >= 1e12 ? `$${(e.market_cap / 1e12).toFixed(2)}T` : `$${(e.market_cap / 1e9).toFixed(0)}B`} market cap</span>}
            {e.employees && <span className="text-muted">· {Number(e.employees).toLocaleString()} employees</span>}
            {e.domain && <a href={`https://${e.domain}`} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">{e.domain} ↗</a>}
          </div>
          {e.summary && <p className={`mt-2 max-w-[900px] text-sm leading-relaxed text-fg-2 ${about ? "" : "line-clamp-2"}`}>{e.summary}
            </p>}
          {e.summary && <button onClick={() => setAbout((x) => !x)} className="text-xs text-accent-ink hover:underline">{about ? "Less" : "More"}</button>}
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 md:w-auto">
          <details className="relative">
            <summary className="list-none"><span className="inline-flex h-[34px] cursor-pointer items-center gap-1.5 rounded-md border border-line-2 bg-panel px-3 text-sm font-medium hover:border-line-3">
              ☆ {wl.some(onList) ? `On ${wl.filter(onList).length} watchlist(s)` : "Add to watchlist"}</span></summary>
            <div className="absolute right-0 z-20 mt-1 w-56 rounded-lg border border-line-2 bg-panel p-1.5 shadow-[var(--shadow-2)]">
              {wl.map((w) => (
                <button key={w.id} onClick={() => toggleList(w)} className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-sm hover:bg-hover">
                  {w.name}<span className="text-accent-ink">{onList(w) ? "✓" : ""}</span></button>))}
              <button onClick={newList} className="w-full rounded-md px-2 py-1.5 text-left text-sm text-accent-ink hover:bg-hover">+ New watchlist</button>
            </div>
          </details>
          <Button kind="primary" disabled={building} onClick={async () => {
            setBuilding(true); setBuildErr(null);
            try { router.push(`/theses/${await buildThesis(`What is the investment case for ${e.name} over the next 12-24 months?`)}`); }
            catch (x) { setBuildErr(String(x)); } finally { setBuilding(false); }
          }}>{building ? "Researching… (1–3 min)" : "Build thesis"}</Button>
          {buildErr && <span className="text-xs text-[var(--critical)]">{buildErr}</span>}
        </div>
      </header>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        {e.ticker ? <div className="card p-4"><PriceChart ticker={e.ticker} markers={markers} onMarker={(id) => open(`claim:${id}`)} /></div>
          : <div className="card p-4 text-sm text-muted">Not a listed company: no price chart.</div>}
        <OneMinute e={e} claims={claims.items} onOpen={(id) => open(`claim:${id}`)} />
      </div>

      <Tabs active={tab} onChange={setTab} tabs={[["overview", "Overview"], ["evidence", <>Evidence <span className="num text-muted">{claims.total ?? ""}</span></>],
        ...(e.ticker ? [["financials", "Financials"], ["channel", "Channel check"], ["earnings", "Earnings"]] as [string, React.ReactNode][] : []), ["signals", "Signals"], ["notes", "Notes"], ["supply", "Suppliers & customers"], ["transmission", "Transmission"], ["chain", <>Supply chain {diffs.length > 0 && <span className="num text-[var(--warn)]">●</span>}</>], ["theses", <>Theses <span className="num text-muted">{e.theses.length}</span></>], ["markets", "Markets"], ["sources", "Sources"]]} />

      {tab === "overview" && (
        <div className="grid gap-4 xl:grid-cols-3">
          <Panel title="Evidence per day · 60 days" className="xl:col-span-2">
            <StackedDaily days={days} label={`${e.name} claims per day by decision`} height={140} stacks={[
              { key: "act", label: "act", color: "var(--d-act)", values: e.activity.n_act },
              { key: "inv", label: "investigate", color: "var(--d-inv)", values: e.activity.n_inv },
              { key: "mon", label: "monitor", color: "var(--d-mon)", values: monitorOnly },
            ]} />
          </Panel>
          <Panel title="Mentioned with">
            <div className="flex flex-wrap gap-1.5">{e.co_mentions.map((c: any) => (
              <Link key={c.id} href={`/companies/${c.id}`}><Chip>{c.name} <span className="num text-muted">{c.shared}</span></Chip></Link>))}</div>
          </Panel>
          {e.metrics.length > 0 && (
            <Panel title="Reported quantities · ≥2 readings" className="xl:col-span-3">
              <div className="grid grid-cols-[repeat(auto-fill,minmax(270px,1fr))] gap-5">{e.metrics.map((m: any) => (
                <div key={m.key}><div className="truncate text-sm font-medium" title={m.key}>{m.key}{m.unit ? <span className="text-muted"> · {m.unit}</span> : ""}</div>
                  <LineSmall points={m.points} label={m.key} unit={m.unit} onPick={(id) => open(`claim:${id}`)} /></div>))}</div>
            </Panel>)}
        </div>)}
      {tab === "evidence" && (
        <Panel title="Claims" pad={false} right={<span className="flex gap-1">{["", "act", "investigate", "monitor"].map((d) => (
          <Chip key={d || "all"} active={decision === d} onClick={() => { setDecision(d); load(d); }}>{d || "all"}</Chip>))}</span>}>
          <div className="h-[560px]"><VTable rows={claims.items} cols={cols} rowKey={(c) => c.id} onPeek={(c) => open(`claim:${c.id}`)} onOpen={(c) => open(`claim:${c.id}`)} /></div>
        </Panel>)}
      {tab === "financials" && e.ticker && <Financials ticker={e.ticker} />}
      {tab === "signals" && <SignalsTab entityId={e.id} />}
      {tab === "notes" && <CompanyNotes entityId={e.id} />}
      {tab === "supply" && <SupplyTab entityId={e.id} name={e.name} />}
      {tab === "transmission" && <TransmissionTab entityId={e.id} name={e.name} />}
      {tab === "channel" && <ChannelCheck entityId={e.id} />}
      {tab === "earnings" && <EarningsPrep entityId={e.id} />}
      {tab === "chain" && (
        <div className="space-y-4">
          <Panel title={<span className="flex items-center gap-2">{e.ticker ?? e.name} in the supply chain <span className="normal-case tracking-normal text-muted">· 2 hops · click a node or edge</span></span>}
            right={<Link href={`/supply-chain?focus=${e.id}`} className="text-sm text-accent-ink hover:underline">Full graph →</Link>}>
            <SupplyGraph focus={e.id} select={e.id} height={520} compact />
          </Panel>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {(["suppliers", "customers", "competitors", "partners"] as const).map((k) => (
              <Panel key={k} title={`${k[0].toUpperCase()}${k.slice(1)} (${links?.[k]?.length ?? 0})`} pad={false}>
                {!links?.[k]?.length ? <p className="px-4 py-3 text-sm text-muted">None mapped.</p> : (
                  <ul className="divide-y divide-line">{links[k].map((x: any) => (
                    <li key={x.id}><Link href={`/companies/${x.id}`} className="flex items-center gap-2 px-4 py-2 hover:bg-hover">
                      <Avatar name={x.ticker ?? x.name} size={22} />
                      <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{x.name}</span>
                        <span className="block truncate text-2xs text-muted">{x.note ?? ""}{x.lag && x.corr0 != null ? ` · same-day corr ${x.corr0.toFixed(2)}` : ""}</span></span>
                      <span className="num text-2xs text-muted">{x.weight?.toFixed(1)}</span></Link></li>))}</ul>)}
              </Panel>))}
          </div>
          <p className="text-sm text-muted">News on any linked company propagates here as read-across. <Link href="/ripples" className="text-accent-ink hover:underline">Open the ripple radar →</Link></p>
          {diffs.map((d) => (
            <Panel key={d.id} title={`Risk-factor changes · ${d.form} filed ${d.filed} vs ${d.prev_filed}`}
              right={<button onClick={() => open(`item:${d.item_id}`)} className="text-sm text-accent-ink hover:underline">Open →</button>}>
              <p className="mb-2 text-sm"><span className="num font-[650]">{Math.round((1 - d.similarity) * 100)}%</span> of risk language changed · {d.n_added} new, {d.n_removed} removed sentences</p>
              <ul className="space-y-1.5 text-sm">{d.added.slice(0, 4).map((x: string, i: number) => <li key={i} className="border-l-2 border-up pl-2.5">{x}</li>)}</ul>
            </Panel>))}
        </div>)}
      {tab === "theses" && (
        <Panel title="Theses citing or watching this entity">
          {e.theses.length === 0 ? <p className="text-muted">None yet. Use “Build thesis”.</p> : e.theses.map((t: any) => (
            <Link key={t.id} href={`/theses/${t.id}`} className="flex items-center gap-2 border-b border-line py-2 last:border-0 hover:underline">
              <Badge v={t.status} /><span className="flex-1 truncate">{t.title}</span>{t.open_events > 0 && <Badge v={`${t.open_events} events`} tone="negative" />}</Link>))}
        </Panel>)}
      {tab === "markets" && (
        <Panel title="Prediction markets">
          {e.markets.length === 0 ? <p className="text-muted">No prediction markets reference this entity.</p> : (
            <div className="grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-5">{e.markets.map((m: any) => (
              <div key={m.title}><a href={m.url} target="_blank" rel="noreferrer" className="block truncate text-sm hover:underline" title={m.title}>{m.title}</a>
                <LineSmall points={m.points} label={m.title} fmt={(v) => `${(v * 100).toFixed(0)}%`} /></div>))}</div>)}
        </Panel>)}
      {tab === "sources" && (
        <Panel title="Where the evidence comes from">
          <div className="space-y-1">{e.source_mix.map((m: any) => (
            <div key={`${m.channel}${m.tier}`} className="flex items-center gap-3 text-sm">
              <span className="w-44 truncate text-fg-2">{m.channel}</span><span className="num w-8 text-muted">{m.tier}</span>
              <span className="h-2 rounded-sm bg-accent" style={{ width: `${(m.n / e.totals.n) * 300}px` }} /><span className="num text-muted">{m.n}</span>
            </div>))}</div>
        </Panel>)}
    </div>
  );
}
