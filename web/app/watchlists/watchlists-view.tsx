"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { ago, capi, fmtDate, qs } from "@/lib/api";
import { useLiveRefresh } from "@/components/live/LiveProvider";
import { usePeek } from "@/components/shell/Shell";
import { Avatar, Badge, Button, Empty, PageHead, Panel, Tabs } from "@/components/ui";

const J = { "content-type": "application/json" };

export function WatchlistsView({ tab: tab0, lists: l0, searches: s0, alerts: a0 }: { tab: string; lists: any[]; searches: any[]; alerts: any[] }) {
  const [tab, setTab] = useState(tab0);
  const [lists, setLists] = useState(l0);
  const [searches, setSearches] = useState(s0);
  const [alerts, setAlerts] = useState(a0);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[]>([]);
  const [target, setTarget] = useState<number | null>(l0[0]?.id ?? null);
  const router = useRouter();
  const pathname = usePathname();
  const { open } = usePeek();

  const reload = useCallback(async () => {
    const [l, s, a] = await Promise.all([capi("/watchlists"), capi("/searches"), capi("/alerts")]);
    setLists(l); setSearches(s); setAlerts(a);
  }, []);
  useLiveRefresh(["alert.hit"], reload, 500);
  const go = (k: string) => { setTab(k); router.replace(`${pathname}?tab=${k}`); };

  const search = async (v: string) => { setQ(v); setHits(v.length >= 2 ? (await capi(`/search?q=${encodeURIComponent(v)}`)).entities : []); };
  const create = async () => {
    const name = prompt("Watchlist name");
    if (!name) return;
    const { id } = await capi("/watchlists", { method: "POST", headers: J, body: JSON.stringify({ name }) });
    setTarget(id); reload();
  };
  const add = async (eid: number) => { if (!target) return; await capi(`/watchlists/${target}/entities/${eid}`, { method: "POST" }); setQ(""); setHits([]); reload(); };
  const remove = async (wid: number, eid: number) => { await capi(`/watchlists/${wid}/entities/${eid}`, { method: "DELETE" }); reload(); };
  const toggleAlert = async (s: any) => {
    await capi(`/searches/${s.id}`, { method: "PATCH", headers: J, body: JSON.stringify({ name: s.name, params: s.params, alert: !s.alert }) }); reload();
  };
  const delSearch = async (id: number) => { await capi(`/searches/${id}`, { method: "DELETE" }); reload(); };
  const markAll = async () => { await capi("/alerts/read", { method: "POST", headers: J, body: JSON.stringify({}) }); reload(); };
  const unread = alerts.filter((a) => !a.read).length;

  return (
    <div className="mx-auto max-w-[1300px] space-y-5 px-7 py-6">
      <PageHead eyebrow="Monitoring" title="Watchlists & alerts"
        subtitle="Watchlists scope the Desk, Evidence and Grid. Saved searches marked as alerts are checked against every new claim as it is extracted."
        actions={<Button kind="primary" onClick={create}>New watchlist</Button>} />
      <Tabs active={tab} onChange={go} tabs={[["lists", <>Watchlists <span className="num text-muted">{lists.length}</span></>],
        ["searches", <>Saved searches <span className="num text-muted">{searches.length}</span></>],
        ["alerts", <>Alerts {unread > 0 && <span className="num text-down">{unread}</span>}</>]]} />

      {tab === "lists" && (
        <>
          {lists.length > 0 && (
            <div className="relative flex items-center gap-2">
              <select value={target ?? ""} onChange={(e) => setTarget(Number(e.target.value))} aria-label="Watchlist to add to"
                className="h-[34px] rounded-md border border-line-2 bg-panel px-2 text-sm">
                {lists.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
              <input data-filter value={q} onChange={(e) => search(e.target.value)} placeholder="Add a company, technology or market…"
                className="h-[34px] w-96 rounded-md border border-line-2 bg-panel px-3 text-sm placeholder:text-muted" />
              {hits.length > 0 && (
                <ul className="absolute left-[180px] top-10 z-20 w-96 rounded-lg border border-line-2 bg-panel p-1">
                  {hits.map((h) => <li key={h.id}><button onClick={() => add(h.id)} className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-hover">
                    <Avatar name={h.ticker ?? h.name} size={20} />{h.name}<span className="ml-auto text-2xs text-muted">{h.kind} · {h.n}</span></button></li>)}
                </ul>)}
            </div>)}
          {lists.length === 0 ? <Panel><Empty>No watchlists yet. Create one, then add companies to scope the Desk and build a Grid.</Empty></Panel> : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{lists.map((w) => (
              <Panel key={w.id} title={w.name} right={<span className="flex items-center gap-3 text-xs">
                <Link href={`/?watchlist=${w.id}`} className="text-accent-ink hover:underline">Desk</Link>
                <Link href={`/grid?watchlist=${w.id}`} className="text-accent-ink hover:underline">Grid</Link></span>} pad={false}>
                {w.entities.length === 0 ? <p className="p-4 text-sm text-muted">Empty.</p> : (
                  <ul className="divide-y divide-line">{w.entities.map((e: any) => (
                    <li key={e.id} className="flex items-center gap-2 px-4 py-2">
                      <Avatar name={e.ticker ?? e.name} size={24} />
                      <Link href={`/companies/${e.id}`} className="flex-1 truncate text-base hover:underline">{e.name}</Link>
                      {e.ticker && <span className="num text-2xs text-muted">{e.ticker}</span>}
                      <button onClick={() => remove(w.id, e.id)} className="text-xs text-muted hover:text-down" aria-label={`Remove ${e.name}`}>✕</button>
                    </li>))}</ul>)}
              </Panel>))}</div>)}
        </>)}

      {tab === "searches" && (
        <Panel title="Saved searches" pad={false} right={<Link href="/evidence" className="text-sm text-accent-ink hover:underline">Create from Evidence →</Link>}>
          {searches.length === 0 ? <Empty>No saved searches. Filter the Evidence explorer and press “Save search”.</Empty> : (
            <ul className="divide-y divide-line">{searches.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5">
                <Link href={`/evidence${qs(s.params)}`} className="font-medium hover:underline">{s.name}</Link>
                <span className="truncate text-xs text-muted">{Object.entries(s.params).map(([k, v]) => `${k}: ${v}`).join(" · ") || "all claims"}</span>
                <span className="ml-auto flex items-center gap-2">
                  {s.unread > 0 && <Badge v={`${s.unread} unread`} tone="negative" />}
                  <button onClick={() => toggleAlert(s)} className={`h-7 rounded-full border px-3 text-xs ${s.alert ? "border-accent bg-accent-soft text-accent-ink" : "border-line-2 text-fg-2"}`}>
                    {s.alert ? "Alert on" : "Alert off"}</button>
                  <button onClick={() => delSearch(s.id)} className="text-xs text-muted hover:text-down">Delete</button>
                </span>
              </li>))}</ul>)}
        </Panel>)}

      {tab === "alerts" && (
        <Panel title="Alerts inbox" pad={false} right={unread > 0 && <button onClick={markAll} className="text-sm text-accent-ink hover:underline">Mark all read</button>}>
          {alerts.length === 0 ? <Empty>No alerts yet. Turn on “Alert” for a saved search; matches arrive here and as a toast.</Empty> : (
            <ul className="divide-y divide-line">{alerts.map((a) => (
              <li key={a.id} className={`flex items-start gap-3 px-4 py-2.5 ${a.read ? "opacity-60" : ""}`}>
                {!a.read && <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-accent" />}
                <button onClick={() => { open(`claim:${a.claim.id}`); capi("/alerts/read", { method: "POST", headers: J, body: JSON.stringify({ ids: [a.id] }) }).then(reload); }}
                  className="min-w-0 flex-1 text-left">
                  <div className="mb-0.5 flex flex-wrap items-center gap-2 text-xs text-muted"><span className="font-medium text-accent-ink">{a.search}</span>
                    <Badge v={a.claim.decision} /><span>{a.claim.source.name}</span><span className="num">{fmtDate(a.claim.as_of)}</span><span className="ml-auto">{ago(a.created_at)} ago</span></div>
                  <div className="text-base hover:underline">{a.claim.text}</div>
                </button>
              </li>))}</ul>)}
        </Panel>)}
    </div>
  );
}
