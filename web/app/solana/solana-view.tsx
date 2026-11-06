"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { API, ago, call, capi } from "@/lib/api";
import { Logo } from "@/components/brand";
import { Badge, Button, Chip, Empty, PageHead, Panel, Tabs } from "@/components/ui";

const INPUT = "h-8 rounded-sm border border-line bg-panel px-2 text-sm";
const KIND_COLOR: Record<string, string> = {
  chain: "#111827", stablecoin: "#2563eb", lst: "#16a34a", oracle: "#d97706", bridge: "#7c3aed", staking: "#059669", dex: "#0891b2",
  lending: "#dc2626", perps: "#db2777", depin: "#65a30d", meme: "#a16207", wrapped: "#6b7280", token: "#6b7280",
  yield: "#0d9488", rwa: "#4f46e5", protocol: "#64748b", app: "#a16207",
};
const LOGO_V = "2";   // bump to make browsers drop logo placeholders they cached before the real logos were fetched
const CHAINS: [string, string][] = [["solana", "Solana"], ["ethereum", "Ethereum"], ["all", "All chains"]];

/** Start a thesis build and wait for it (the builder runs as a background job). */
async function writeThesis(body: { node_id?: string; question?: string }): Promise<number> {
  const { job } = await call("/chain/theses", "POST", body);
  for (let i = 0; i < 120; i++) {
    await new Promise((r) => setTimeout(r, 3000));
    const j = await capi(`/jobs/${job}`);
    if (j.status === "done") return j.thesis_id;
    if (j.status === "error") throw new Error(j.error);
  }
  throw new Error("The thesis is still being written; check the Theses tab in a minute.");
}
const FINAL = ["SUCCESS", "REFUNDED", "FAILED", "cancelled"];
const usd = (v?: number | null) => v == null ? "—" : v >= 1e9 ? `$${(v / 1e9).toFixed(2)}bn` : v >= 1e6 ? `$${(v / 1e6).toFixed(0)}m` : `$${v.toLocaleString(undefined, { maximumFractionDigits: v < 1 ? 4 : 2 })}`;

/** Phantom (or any wallet exposing the same provider API) in the browser. rejo never sees a key. */
function provider(): any {
  const w = window as any;
  return w.phantom?.solana ?? (w.solana?.isPhantom ? w.solana : null);
}

function useWallet() {
  const [addr, setAddr] = useState<string | null>(null);
  useEffect(() => {
    const p = provider();
    p?.connect?.({ onlyIfTrusted: true }).then((r: any) => setAddr(r.publicKey.toString())).catch(() => {});
  }, []);
  const connect = async () => {
    const p = provider();
    if (!p) { window.open("https://phantom.app/", "_blank"); return; }
    const r = await p.connect();
    setAddr(r.publicKey.toString());
  };
  return { addr, connect };
}

function Graph({ nodes, edges, onPick, onPickEdge, sel }: { nodes: any[]; edges: any[]; onPick: (id: string) => void; onPickEdge: (id: number) => void; sel: string | null }) {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<any>(null);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const { default: cytoscape } = await import("cytoscape");
      const { default: fcose } = await import("cytoscape-fcose");
      cytoscape.use(fcose);
      if (cancelled || !ref.current) return;
      const deg: Record<string, number> = {};
      edges.forEach((e) => { deg[e.dst] = (deg[e.dst] ?? 0) + 1; deg[e.src] = (deg[e.src] ?? 0) + 1; });
      const cy = cytoscape({
        container: ref.current,
        elements: [
          ...nodes.filter((n) => deg[n.id]).map((n) => ({ data: { id: n.id, label: n.symbol && n.symbol !== n.name ? `${n.name} · ${n.symbol}` : n.name,
            color: KIND_COLOR[n.kind] ?? "#6b7280", size: 22 + Math.min(deg[n.id] ?? 0, 12) * 3, tradable: n.tradable ? 1 : 0,
            ...(n.entity_id ? { logo: `${API}/logo/entity/${n.entity_id}?v=${LOGO_V}` } : {}) } })),
          ...edges.map((e) => ({ data: { id: `e${e.id}`, source: e.src, target: e.dst, kind: e.kind, w: e.exposure_usd ? Math.min(2 + Math.log10(e.exposure_usd / 1e6 + 1) * 2, 8) : 2 } })),
        ],
        style: [
          { selector: "node", style: { "background-color": "data(color)", width: "data(size)", height: "data(size)", label: "data(label)",
            "font-size": 10, color: "#374151", "text-valign": "bottom", "text-margin-y": 4 } },
          { selector: "node[logo]", style: { "background-image": "data(logo)", "background-fit": "cover", "background-clip": "node",
            "background-color": "#ffffff", "border-width": 2, "border-color": "data(color)" } },
          { selector: "node[tradable = 1]", style: { "border-width": 3, "border-color": "#f59e0b" } },
          { selector: "node:selected", style: { "border-width": 4, "border-color": "#ef4444" } },
          { selector: "edge", style: { width: "data(w)", "line-color": "#cbd5e1", "target-arrow-color": "#94a3b8", "target-arrow-shape": "triangle",
            "curve-style": "bezier", "arrow-scale": 0.8 } },
          { selector: "edge:active", style: { "overlay-opacity": 0.15, "overlay-color": "#ef4444", "overlay-padding": 6 } },
          { selector: "edge.picked", style: { "line-color": "#ef4444", "target-arrow-color": "#ef4444", width: 5, "z-index": 10 } },
          { selector: "edge[kind = 'oracle']", style: { "line-color": "#fbbf24", "target-arrow-color": "#d97706" } },
          { selector: "edge[kind = 'collateral']", style: { "line-color": "#fca5a5", "target-arrow-color": "#dc2626" } },
          { selector: "edge[kind = 'built_on']", style: { "line-style": "dotted", opacity: 0.5 } },
        ],
        layout: { name: "fcose", animate: false, nodeRepulsion: 9000, idealEdgeLength: 110 } as any,
      });
      cy.on("tap", "node", (ev: any) => { cy.edges().removeClass("picked"); onPick(ev.target.id()); });
      cy.on("tap", "edge", (ev: any) => { cy.edges().removeClass("picked"); ev.target.addClass("picked"); onPickEdge(Number(ev.target.id().slice(1))); });
      cy.on("mouseover", "edge", () => { if (ref.current) ref.current.style.cursor = "pointer"; });
      cy.on("mouseout", "edge", () => { if (ref.current) ref.current.style.cursor = ""; });
      cyRef.current = cy;
      (window as any).__rejoCy = cy;   // lets the scripted demo recording find a node or line on screen
    })();
    return () => { cancelled = true; cyRef.current?.destroy(); };
  }, [nodes, edges, onPick, onPickEdge]);
  useEffect(() => { const cy = cyRef.current; if (cy && sel) { cy.$(":selected").unselect(); cy.$id(sel).select(); } }, [sel]);
  return <div ref={ref} className="h-[560px] w-full" />;
}

function EdgeSide({ n, m, label, cfg, onNode }: any) {
  const fmt = (k: string, v: number) => (k.includes("change") ? `${v.toFixed(1)}%` : usd(v));
  return (
    <div className="min-w-0 flex-1 rounded-sm border border-line p-2.5">
      <div className="kicker">{label}</div>
      <button onClick={() => onNode(n.id)} className="mt-1 flex items-center gap-2 text-left text-sm font-[650] hover:underline">
        {n.entity_id && <Logo v={LOGO_V} id={n.entity_id} size={22} name={n.name} />}{n.name}</button>
      <div className="mt-1.5 space-y-0.5">{Object.entries(m).map(([k, v]: any) => (
        <div key={k} className="flex justify-between gap-2 text-xs"><span className="text-muted">{k === "supply" ? `supply (via ${v.via})` : cfg.metrics[k] ?? k}</span>
          <a href={v.source} target="_blank" rel="noreferrer" className="num font-[600] hover:underline">{fmt(k, v.value)}</a></div>))}</div>
    </div>
  );
}

function EdgePanel({ d, cfg, busy, onClose, onNode, onThesis }: any) {
  const e = d.edge;
  return (
    <Panel title={<span className="flex items-center gap-2">Connection <Badge v={e.kind.replace("_", " ")} tone="accent" /></span>}
      right={<Button kind="ghost" onClick={onClose}>✕</Button>}>
      <div className="flex items-stretch gap-2">
        <EdgeSide n={d.src} m={d.src_metrics} label="Depends" cfg={cfg} onNode={onNode} />
        <div className="flex flex-col items-center justify-center px-1 text-center text-2xs text-muted"><span className="text-lg">→</span>{e.kind.replace("_", " ")}</div>
        <EdgeSide n={d.dst} m={d.dst_metrics} label="On" cfg={cfg} onNode={onNode} />
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <div className="rounded-sm bg-panel p-2"><div className="kicker">Exposure</div><div className="num text-base font-[650]">{e.exposure_usd ? usd(e.exposure_usd) : "—"}</div></div>
        <div className="rounded-sm bg-panel p-2"><div className="kicker">Share of {d.dst.symbol ?? d.dst.name}</div><div className="num text-base font-[650]">{d.share_of_dst != null ? `${(d.share_of_dst * 100).toFixed(1)}%` : "—"}</div></div>
        <div className="rounded-sm bg-panel p-2"><div className="kicker">Read-across</div><div className="num text-base font-[650]">{Math.round(d.weight * 100)}%</div></div>
      </div>
      <p className="mt-3 text-sm">{d.meaning}</p>
      <p className="mt-2 text-xs text-fg-2">Evidence: “{e.quote}” <a href={e.source_url} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">source</a>
        {e.verified ? <Badge v="verified" tone="positive" /> : <span className="text-muted"> · defined</span>}</p>
      {d.also.length > 0 && <p className="mt-1 text-xs text-muted">Also: {d.also.map((x: any) => `${x.kind.replace("_", " ")}${x.exposure_usd ? ` (${usd(x.exposure_usd)})` : ""}`).join(", ")}</p>}
      <div className="mt-3"><Button kind="primary" disabled={busy === "ethesis"} onClick={onThesis}>{busy === "ethesis" ? "Writing…" : "Write thesis on this link"}</Button></div>
    </Panel>
  );
}

function Edge({ e, names, from }: { e: any; names: Record<string, string>; from?: boolean }) {
  return (
    <li className="px-4 py-2.5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">{names[from ? e.src : e.dst] ?? (from ? e.src : e.dst)}</span>
        <Badge v={e.kind.replace("_", " ")} tone="neutral" />
        {e.exposure_usd ? <span className="num text-xs font-[650]">{usd(e.exposure_usd)}</span> : null}
        {!e.verified && <span className="text-2xs text-muted">defined</span>}
      </div>
      <p className="mt-0.5 text-xs text-fg-2">“{e.quote}” <a href={e.source_url} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">source</a></p>
    </li>
  );
}

export function SolanaView({ cfg, map, strategies, intents, theses }: { cfg: any; map: any; strategies: any[]; intents: any[]; theses: any[] }) {
  const router = useRouter();
  const wallet = useWallet();
  const [tab, setTab] = useState("map");
  const [sel, setSel] = useState<string | null>("pyth");
  const [detail, setDetail] = useState<any>(null);
  const [reach, setReach] = useState<any>(null);
  const [edgeId, setEdgeId] = useState<number | null>(null);
  const [edge, setEdge] = useState<any>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const names = useMemo(() => Object.fromEntries(map.nodes.map((n: any) => [n.id, n.name])), [map.nodes]);
  const entityOf = useMemo(() => Object.fromEntries(map.nodes.map((n: any) => [n.id, n.entity_id])), [map.nodes]);
  const entityBySymbol = useMemo(() => Object.fromEntries(map.nodes.filter((n: any) => n.tradable).map((n: any) => [n.symbol, n.entity_id])), [map.nodes]);
  const tradable = map.nodes.filter((n: any) => n.tradable && n.id !== "usdc");
  const [chain, setChain] = useState("solana");
  const view = useMemo(() => {
    if (chain === "all") return { nodes: map.nodes, edges: map.edges };
    const keep = new Set(map.nodes.filter((n: any) => n.chain === chain || (n.chain === "multi" && map.edges.some((e: any) =>
      (e.src === n.id || e.dst === n.id))) || n.id === (chain === "solana" ? "sol" : chain)).map((n: any) => n.id));
    const edges = map.edges.filter((e: any) => keep.has(e.src) && keep.has(e.dst) &&
      [e.src, e.dst].some((x) => map.nodes.find((n: any) => n.id === x)?.chain === chain || x === (chain === "solana" ? "sol" : chain)));
    const used = new Set(edges.flatMap((e: any) => [e.src, e.dst]));
    return { nodes: map.nodes.filter((n: any) => used.has(n.id)), edges };
  }, [chain, map]);

  useEffect(() => {
    if (!sel) return;
    capi(`/chain/nodes/${sel}`).then(setDetail).catch(() => setDetail(null));
    capi(`/chain/readacross/${sel}`).then(setReach).catch(() => setReach(null));
  }, [sel]);

  useEffect(() => {
    if (edgeId == null) return;
    capi(`/chain/edges/${edgeId}`).then(setEdge).catch(() => setEdge(null));
  }, [edgeId]);
  const pickNode = useCallback((id: string) => { setEdgeId(null); setEdge(null); setSel(id); }, []);

  // Intents still in flight: poll Aurora's status until they settle.
  useEffect(() => {
    const live = (i: any) => ["KNOWN_DEPOSIT_TX", "PENDING_DEPOSIT", "PROCESSING", "INCOMPLETE_DEPOSIT"].includes(i.status)
      || (i.status === "awaiting_deposit" && i.pay_how === "address");
    if (!intents.some(live)) return;
    const t = setInterval(async () => {
      for (const i of intents.filter(live)) await call(`/chain/intents/${i.id}/refresh`).catch(() => {});
      router.refresh();
    }, 6000);
    return () => clearInterval(t);
  }, [intents, router]);

  const act = async (key: string, fn: () => Promise<any>, ok?: string) => {
    setBusy(key); setMsg(null);
    try { await fn(); if (ok) setMsg(ok); router.refresh(); } catch (e: any) { setMsg(e.message ?? String(e)); } finally { setBusy(null); }
  };

  /** Approve -> live quote (deposit address) -> the paying chain's wallet signs and sends -> tell Aurora.
   * Solana: rejo builds the unsigned transfer, Phantom signs. EVM: MetaMask sends ETH or an ERC-20 transfer. Bitcoin /
   * Tron: rejo shows the address and QR; the status poll notices the deposit. */
  const signFlow = async (it: any) => {
    const p = provider();
    const sol = wallet.addr ?? (p ? (await p.connect()).publicKey.toString() : null);
    if (!sol) throw new Error("Connect a Solana wallet: it receives the asset.");
    let refund = it.refund_to;
    if (it.pay_how === "evm" && !refund) refund = await evmAccount();
    if (it.status === "proposed") it = await call(`/chain/intents/${it.id}/approve`, "POST", { wallet: sol, refund_to: refund });
    if (it.pay_how === "solana") {
      const { tx } = await capi(`/chain/intents/${it.id}/tx`);
      const res = await p.request({ method: "signAndSendTransaction", params: { message: tx } });
      await call(`/chain/intents/${it.id}/deposit`, "POST", { tx: res.signature });
    } else if (it.pay_how === "evm") {
      const hash = await evmPay(it);
      await call(`/chain/intents/${it.id}/deposit`, "POST", { tx: hash });
    }
  };
  const done = (it: any) => it.pay_how === "address" ? "Send the deposit to the address below; rejo watches for it." : "Deposit sent; Aurora is filling the intent. Watch the timeline below.";
  const approveAndSign = (it: any) => act(`sign${it.id}`, () => signFlow(it), done(it));
  /** One step from the form (or a thesis) to the wallet: propose, live quote, sign. */
  const buyNow = (body: any) => act("buynow", async () => {
    const it = await call("/chain/intents", "POST", body);
    await signFlow(it);
  }, body.refund_test ? "Refund test sent: the swap can't fill at 0.01% slippage, so Aurora refunds the deposit to the paying address. Watch the timeline." : "Deposit sent; Aurora is filling the intent. Watch the timeline below.");
  const [preset, setPreset] = useState<string | null>(null);

  return (
    <div className="mx-auto max-w-[1400px] space-y-5 px-7 py-6">
      <PageHead eyebrow="Blockchain · Aurora Intents" title="From research to an intent"
        subtitle="A sourced dependency map of the largest chains, protocols and stablecoins, read-across when one of them breaks, theses with on-chain kill facts, rules, and execution through Aurora Intents. rejo prepares the quote; your wallet signs; rejo never holds keys or funds."
        actions={<>
          {wallet.addr ? <span className="num rounded-sm border border-line px-2 py-1 text-xs">{wallet.addr.slice(0, 4)}…{wallet.addr.slice(-4)}</span>
            : <Button kind="primary" onClick={wallet.connect}>Connect Phantom</Button>}
          <Button onClick={() => act("refresh", () => call("/chain/refresh"), "Map refresh started")} disabled={busy === "refresh"}>Refresh map</Button>
          <Button onClick={() => act("publish", () => call("/chain/publish"), "Publishing today's on-chain readings; kill facts are checked against them")} disabled={busy === "publish"}>Publish metrics</Button>
        </>} />
      <div className="flex flex-wrap gap-2 text-xs">
        <Badge v={cfg.aurora_ready ? "Aurora connected" : "Aurora key missing"} tone={cfg.aurora_ready ? "positive" : "warning"} />
        <Badge v={cfg.trading_enabled ? "trading on" : "kill switch on"} tone={cfg.trading_enabled ? "positive" : "negative"} />
        <span className="text-muted">Limits: {usd(cfg.max_trade_usd)} a trade · {usd(cfg.max_day_usd)} a day · used today {usd(cfg.spent_today_usd)} · slippage {cfg.slippage_bps / 100}%</span>
        {cfg.refresh?.running && <span className="text-muted">· refreshing map…</span>}
      </div>
      {msg && <p className="rounded-sm border border-line bg-panel px-3 py-2 text-sm">{msg}</p>}
      <Tabs active={tab} onChange={setTab} tabs={[["map", <>Map <span className="num text-muted">{map.edges.length}</span></>],
        ["theses", <>Theses <span className="num text-muted">{theses.length}</span></>],
        ["strategies", <>Strategies <span className="num text-muted">{strategies.length}</span></>],
        ["trades", <>Intents <span className="num text-muted">{intents.length}</span></>]]} />

      {tab === "map" && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_420px]">
          <Panel title={<span className="flex items-center gap-2">Dependency map {CHAINS.map(([k, l]) => <Chip key={k} active={chain === k} onClick={() => setChain(k)}>{l}</Chip>)}</span>}
            right={<span className="text-2xs text-muted">arrow = depends on · gold ring = tradable via Aurora · thick = $ exposure</span>} pad={false}>
            {view.edges.length ? <Graph nodes={view.nodes} edges={view.edges} onPick={pickNode} onPickEdge={setEdgeId} sel={sel} /> : <Empty>No map yet: press Refresh map.</Empty>}
          </Panel>
          <div className="space-y-4">
            {edge && edgeId != null && <EdgePanel d={edge} cfg={cfg} busy={busy} onClose={() => { setEdgeId(null); setEdge(null); }}
              onNode={pickNode} onThesis={() => act("ethesis", async () => {
                const id = await writeThesis({ question: edge.question });
                router.push(`/theses/${id}`);
              }, "Writing a thesis on this connection (1–2 minutes)…")} />}
            {!edge && detail && (
              <Panel title={<span className="flex items-center gap-2">{detail.node.entity_id && <Logo v={LOGO_V} id={detail.node.entity_id} size={22} name={detail.node.name} />}{detail.node.name} {detail.node.symbol && <span className="normal-case tracking-normal text-muted">· {detail.node.symbol}</span>}</span>}
                right={<span className="flex gap-1">
                  {detail.node.entity_id && <Button kind="ghost" disabled={busy === "thesis"} onClick={() => act("thesis", async () => {
                    const id = await writeThesis({ node_id: detail.node.id });
                    router.push(`/theses/${id}`);
                  }, "Writing a thesis from the evidence (1–2 minutes)…")}>{busy === "thesis" ? "Writing…" : "Write thesis"}</Button>}
                  {detail.node.tradable && <Button kind="ghost" onClick={() => setTab("trades")}>Trade →</Button>}</span>} pad={false}>
                <div className="grid grid-cols-2 gap-2 px-4 py-3 text-sm">
                  {Object.entries(detail.metrics).map(([k, v]: any) => (
                    <div key={k}><div className="text-2xs uppercase tracking-wide text-muted">{cfg.metrics[k]}</div>
                      <a href={v.source} target="_blank" rel="noreferrer" className="num font-[600] hover:underline">
                        {k.includes("change") || k.startsWith("vs_") ? `${v.value.toFixed(1)}%` : usd(v.value)}</a></div>))}
                </div>
                {detail.depends_on.length > 0 && <><div className="kicker px-4 pt-2">Depends on</div>
                  <ul className="divide-y divide-line">{detail.depends_on.map((e: any) => <Edge key={e.id} e={e} names={names} />)}</ul></>}
              </Panel>
            )}
            {!edge && reach && (
              <Panel title={`If ${names[reach.node] ?? reach.node} breaks…`} pad={false}>
                {reach.reached.length === 0 ? <Empty>Nothing in the map depends on it.</Empty> : (
                  <ul className="divide-y divide-line">{reach.reached.map((r: any) => (
                    <li key={r.id} className="px-4 py-2.5">
                      <div className="flex items-center gap-2 text-sm">
                        {entityOf[r.id] && <Logo v={LOGO_V} id={entityOf[r.id]} size={20} name={r.name} />}
                        <button onClick={() => setSel(r.id)} className="font-medium hover:underline">{r.name}</button>
                        <span className="num text-xs text-muted">strength {r.strength} · {r.hops} hop{r.hops > 1 ? "s" : ""}</span>
                        {r.tradable && <Badge v="tradable" tone="accent" />}
                      </div>
                      <p className="mt-0.5 text-xs text-fg-2">{r.path.map((h: any, i: number) => (
                        <span key={i}>{i > 0 && " → "}{names[h.src]} <i>{h.kind}</i> {names[h.dst]}{h.exposure_usd ? ` (${usd(h.exposure_usd)})` : ""} <a href={h.source_url} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">src</a></span>))}</p>
                    </li>))}</ul>)}
              </Panel>
            )}
          </div>
        </div>
      )}

      {tab === "theses" && <Theses theses={theses} act={act} busy={busy} onAct={(node: string) => { setPreset(node); setTab("trades"); }} />}

      {tab === "strategies" && <Strategies cfg={cfg} strategies={strategies} tradable={tradable} nodes={map.nodes} wallet={wallet.addr} act={act} busy={busy} theses={theses} />}

      {tab === "trades" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2 rounded-sm border border-line bg-panel px-3 py-2 text-xs">
            <Badge v="live on mainnet" tone="negative" />
            <span>Intents run on <b>Aurora&apos;s live 1Click API with real funds</b>. Anything marked <Badge v="dry run" tone="neutral" /> is a real Aurora price check where nothing moves. Your wallet signs every deposit; rejo never holds keys or funds.</span>
          </div>
          <ManualTrade key={preset ?? "default"} preset={preset} tradable={tradable} wallet={wallet.addr} busy={busy} max={cfg.max_trade_usd} onBuy={buyNow} />
          <Panel title="Intents" pad={false}>
            {intents.length === 0 ? <Empty>No intents yet. Strategies propose them; you approve and sign.</Empty> : (
              <ul className="divide-y divide-line">{intents.map((it) => (
                <li key={it.id} className="px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <Badge v={it.side} tone={it.side === "buy" ? "positive" : "negative"} />
                    {entityBySymbol[it.side === "buy" ? it.destination : it.origin] && <Logo v={LOGO_V} id={entityBySymbol[it.side === "buy" ? it.destination : it.origin]} size={20} name={it.destination} />}
                    <span className="font-medium">{it.origin} <span className="text-muted">on {it.origin_chain_name}</span> → {it.destination} <span className="text-muted">on Solana</span></span>
                    <span className="num">{usd(it.amount_usd)}</span>
                    {it.confidential && <Badge v="Confidential Intents" tone="accent" />}
                    {it.refund_test && <Badge v="refund test" tone="warning" />}
                    <Badge v={it.live ? "live" : "dry run"} tone={it.live ? "negative" : "neutral"} />
                    <Badge v={it.status} tone={it.status === "SUCCESS" ? "positive" : ["FAILED", "REFUNDED"].includes(it.status) ? "negative" : "neutral"} />
                    <span className="ml-auto text-xs text-muted">{ago(it.created_at)}</span>
                  </div>
                  <p className="mt-1 text-xs text-fg-2">{it.reason}</p>
                  <p className="num mt-1 text-xs text-muted">
                    {it.quote.amountInFormatted && <>Quote: {it.quote.amountInFormatted} {it.origin} → ~{it.quote.amountOutFormatted} {it.destination}{it.quote.timeEstimate ? ` in ~${it.quote.timeEstimate}s` : ""}. </>}
                    {it.fills.out && <>Filled: {it.fills.out} {it.destination} ({usd(Number(it.fills.out_usd))}). </>}
                    {it.fills.refund_reason && <>Refund: {it.fills.refund_reason}. </>}
                    {it.error && <span className="text-down">{it.error}</span>}
                  </p>
                  <Timeline it={it} />
                  {["REFUNDED", "FAILED"].includes(it.status) && (
                    <div className="mt-2 rounded-sm border border-down bg-panel p-3 text-sm">
                      <div className="font-[650] text-down">{it.status === "REFUNDED" ? "Refunded: your funds are back" : "Failed"}</div>
                      <p className="mt-1">{it.refund.amount ? <><b className="num">{it.refund.amount} {it.origin}</b> returned to </> : "Funds return to "}
                        <span className="num">{(it.refund.to ?? "").slice(0, 8)}…{(it.refund.to ?? "").slice(-6)}</span> on {it.origin_chain_name}.
                        {it.refund.reason ? <> Reason: {it.refund.reason}.</> : <> The swap couldn&apos;t be filled within its limits, so Aurora returned the deposit.</>}</p>
                      <p className="mt-1 text-xs text-muted">Nothing was delivered on Solana and nothing is lost except network fees.</p>
                    </div>)}
                  {it.status === "INCOMPLETE_DEPOSIT" && (
                    <div className="mt-2 rounded-sm border border-[var(--warn)] bg-panel p-3 text-sm">
                      <div className="font-[650]">Deposit below the quoted amount</div>
                      <p className="mt-1">Received {it.refund.deposited ?? "less"} of {it.quote.amountInFormatted} {it.origin}. Send the difference to the same address, or Aurora refunds it to {it.refund.to?.slice(0, 8)}… after {String(it.quote.deadline ?? "the deadline").slice(0, 16).replace("T", " ")}.</p>
                    </div>)}
                  {it.status === "awaiting_deposit" && it.pay_how === "address" && (
                    <div className="mt-2 flex flex-wrap items-center gap-4 rounded-sm border border-line bg-panel p-3">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={`${API}/chain/intents/${it.id}/qr.svg`} alt="Deposit QR code" width={132} height={132} />
                      <div className="text-sm">
                        <div className="kicker">Send exactly</div>
                        <div className="num text-lg font-[650]">{it.quote.amountInFormatted} {it.origin}</div>
                        <div className="kicker mt-2">to this {it.origin_chain_name} address</div>
                        <button className="num break-all text-left text-xs hover:underline" onClick={() => navigator.clipboard.writeText(it.deposit_address)}>{it.deposit_address} ⧉</button>
                        <p className="mt-1 text-2xs text-muted">Refunds go to {it.refund_to}. rejo watches the address and updates this intent.</p>
                      </div>
                    </div>)}
                  {(it.status === "proposed" || (it.status === "awaiting_deposit" && it.pay_how !== "address")) && (
                    <div className="mt-2 flex gap-2">
                      <Button kind="primary" onClick={() => approveAndSign(it)} disabled={!cfg.aurora_ready || busy === `sign${it.id}`}>
                        {it.status !== "proposed" ? "Sign deposit" : it.pay_how === "evm" ? "Approve & pay in MetaMask (live)" : it.pay_how === "address" ? `Approve & get the ${it.origin_chain_name} address (live)` : "Approve & sign in Phantom (live)"}</Button>
                      <Button kind="ghost" onClick={() => act(`c${it.id}`, () => call(`/chain/intents/${it.id}/cancel`))}>Cancel</Button>
                    </div>)}
                </li>))}</ul>)}
          </Panel>
        </div>
      )}
    </div>
  );
}

function ManualTrade({ tradable, wallet, busy, max, onBuy, preset }: any) {
  const [f, setF] = useState<any>({ node_id: preset ?? tradable[0]?.id ?? "sol", side: "buy", amount_usd: 5, confidential: false, pay_with: "", refund_to: "" });
  const [opts, setOpts] = useState<any[]>([]);
  const [cmp, setCmp] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { capi("/chain/pay-options").then(setOpts).catch(() => setOpts([])); }, []);
  const pay = opts.find((o) => o.asset === f.pay_with) ?? opts[0];
  const node = tradable.find((n: any) => n.id === f.node_id);
  const needRefund = f.side === "buy" && pay && pay.chain !== "sol";
  const ready = wallet && !(needRefund && !f.refund_to);
  const body = (extra: any = {}) => ({ ...f, wallet, pay_with: f.side === "buy" ? pay?.asset : null, refund_to: needRefund ? f.refund_to : null, ...extra });
  const compare = async () => {
    setErr(null); setCmp(null);
    try { setCmp(await call("/chain/compare", "POST", body())); } catch (e: any) { setErr(e.message); }
  };
  const verb = f.side === "buy" ? `Buy ${node?.symbol ?? ""} · pay $${f.amount_usd} in ${pay ? `${pay.symbol} on ${pay.chain_name}` : "…"}` : `Sell $${f.amount_usd} of ${node?.symbol ?? ""}`;
  return (
    <Panel title={preset ? `New intent · from your thesis` : "New intent"}>
      <div className="flex flex-wrap items-end gap-2 text-sm">
        <select className={INPUT} value={f.side} onChange={(e) => setF({ ...f, side: e.target.value })}><option value="buy">Buy</option><option value="sell">Sell (to USDC)</option></select>
        <select className={INPUT} value={f.node_id} onChange={(e) => setF({ ...f, node_id: e.target.value })}>
          {tradable.map((n: any) => <option key={n.id} value={n.id}>{n.name} ({n.symbol})</option>)}</select>
        <label className="flex items-center gap-1">$<input type="number" min={1} max={max} step={1} className={`${INPUT} w-20`} value={f.amount_usd}
          onChange={(e) => setF({ ...f, amount_usd: Number(e.target.value) })} /></label>
        {f.side === "buy" && <label className="flex items-center gap-1.5">pay with
          <select className={INPUT} value={pay?.asset ?? ""} onChange={(e) => setF({ ...f, pay_with: e.target.value, refund_to: "" })}>
            {opts.map((o) => <option key={o.asset} value={o.asset}>{o.symbol} on {o.chain_name}</option>)}</select></label>}
        {needRefund && (pay.how === "evm"
          ? <Button onClick={async () => { try { setF({ ...f, refund_to: await evmAccount() }); } catch (e: any) { setErr(e.message); } }}>
              {f.refund_to ? `MetaMask ${f.refund_to.slice(0, 6)}…${f.refund_to.slice(-4)}` : "Connect MetaMask"}</Button>
          : <input className={`${INPUT} w-72`} placeholder={`Your ${pay.chain_name} address (refunds)`} value={f.refund_to} onChange={(e) => setF({ ...f, refund_to: e.target.value.trim() })} />)}
        <label className="flex items-center gap-1.5 text-xs" title="Aurora Confidential Intents: the origin wallet and routing path go through a private NEAR shard; only the delivery on Solana is public">
          <input type="checkbox" checked={f.confidential} onChange={(e) => setF({ ...f, confidential: e.target.checked })} /> Confidential Intents</label>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button kind="primary" disabled={busy === "buynow" || !ready} onClick={() => onBuy(body())}>{busy === "buynow" ? "Waiting for your wallet…" : `${verb} · sign`}</Button>
        <Button onClick={compare} disabled={!ready}>Compare public vs Confidential Intents <span className="ml-1 text-2xs text-muted">(dry run)</span></Button>
        <Button kind="ghost" disabled={busy === "buynow" || !ready || f.side !== "buy"} onClick={() => onBuy(body({ refund_test: true }))}
          title="A real intent with 0.01% slippage: the market moves more than that before it fills, so Aurora refunds your deposit to the paying address">Test a refund (live)</Button>
      </div>
      {!wallet && <p className="mt-2 text-xs text-muted">Connect Phantom first: your Solana wallet receives what you buy, whichever chain you pay from.</p>}
      {err && <p className="mt-2 text-xs text-down">{err}</p>}
      {cmp && (
        <div className="mt-3">
          <div className="mb-1.5 flex items-center gap-2 text-2xs text-muted"><Badge v="dry run" tone="neutral" /> Live Aurora prices for this exact intent. Nothing moves until you sign.</div>
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
          {(["public", "confidential"] as const).map((k) => (
            <div key={k} className={`rounded-sm border p-3 ${k === "confidential" ? "border-accent" : "border-line"}`}>
              <div className="kicker">{k === "public" ? "Public intent" : "Aurora Confidential Intents"}</div>
              <div className="num mt-1 text-lg font-[650]">{cmp[k].amountOutFormatted} <span className="text-sm font-normal text-muted">≈ {usd(Number(cmp[k].amountOutUsd))}</span></div>
              <div className="text-xs text-muted">pay {cmp[k].amountInFormatted} ({cmp.pay}) · ~{cmp[k].timeEstimate}s</div>
              <div className="mt-1 text-2xs text-fg-2">{k === "public" ? "Your wallet and the route are visible on-chain before the fill." : "Your origin wallet and the routing path go through a private NEAR shard; only the delivery on Solana is public. Nobody can trade ahead of it."}</div>
            </div>))}
          <div className="flex flex-col justify-center rounded-sm bg-panel px-3 text-center">
            <div className="kicker">Cost of privacy</div>
            <div className="num text-xl font-[650]">{cmp.cost_bps != null ? `${(cmp.cost_bps / 100).toFixed(2)}%` : "—"}</div>
            <div className="num text-xs text-muted">{usd(cmp.cost_usd)}</div>
          </div>
          </div>
        </div>)}
    </Panel>
  );
}

/** The intent's lifecycle as Aurora reported it: each step with its time since the proposal, hashes and explorer links. */
function Timeline({ it }: { it: any }) {
  const steps = it.timeline ?? [];
  if (!steps.length) return null;
  const t0 = new Date(steps[0].at).getTime();
  const secs = (at: string) => Math.round((new Date(at).getTime() - t0) / 1000);
  const link = (href: string, label: string) => <a key={href} href={href} target="_blank" rel="noreferrer" className="num text-accent-ink hover:underline">{label}</a>;
  return (
    <ol className="mt-2 border-l-2 border-line pl-3">
      {steps.map((st: any, i: number) => (
        <li key={i} className="relative pb-1.5 text-xs">
          <span className={`absolute -left-[17px] top-1 h-2 w-2 rounded-full ${st.step.startsWith("Delivered") ? "bg-up" : st.step.startsWith("Refunded") || st.step === "Failed" ? "bg-down" : "bg-fg-2"}`} />
          <span className="num text-muted">{i === 0 ? new Date(st.at).toLocaleTimeString() : `+${secs(st.at)}s`}</span>{" "}
          <span className="font-[600]">{st.step}</span>{st.note ? <span className="text-fg-2"> · {st.note}</span> : null}{st.pay ? <span className="text-fg-2"> · paying with {st.pay}</span> : null}
          <span className="ml-2 inline-flex flex-wrap gap-2">
            {st.tx && it.deposit_explorer && link(it.deposit_explorer, `deposit ${st.tx.slice(0, 8)}…`)}
            {(st.origin_txs ?? []).map((t: any) => link(t.explorerUrl, `origin ${t.hash.slice(0, 8)}…`))}
            {(st.intents ?? []).map((h: string) => <span key={h} className="num text-muted" title="Aurora intent hash">intent {h.slice(0, 8)}…</span>)}
            {(st.near_txs ?? []).map((h: string) => link(`https://nearblocks.io/txns/${h}`, `settlement ${h.slice(0, 8)}…`))}
            {(st.destination_txs ?? []).map((t: any) => link(t.explorerUrl, `Solana ${t.hash.slice(0, 8)}…`))}
          </span>
        </li>))}
    </ol>
  );
}

/** MetaMask (or any injected EVM wallet): the account that pays and receives refunds. */
async function evmAccount(): Promise<string> {
  const eth = (window as any).ethereum;
  if (!eth) { window.open("https://metamask.io/download/", "_blank"); throw new Error("Install MetaMask (or another EVM wallet) to pay from an EVM chain."); }
  const [a] = await eth.request({ method: "eth_requestAccounts" });
  return a;
}

/** Pay the deposit on an EVM chain: native ETH, or an ERC-20 transfer(to, amount). Returns the transaction hash. */
async function evmPay(it: any): Promise<string> {
  const eth = (window as any).ethereum;
  const from = await evmAccount();
  if (it.chain_id) await eth.request({ method: "wallet_switchEthereumChain", params: [{ chainId: it.chain_id }] });
  const amount = BigInt(it.amount);
  const tx = it.origin_contract
    ? { from, to: it.origin_contract, data: "0xa9059cbb" + it.deposit_address.slice(2).toLowerCase().padStart(64, "0") + amount.toString(16).padStart(64, "0") }
    : { from, to: it.deposit_address, value: "0x" + amount.toString(16) };
  return eth.request({ method: "eth_sendTransaction", params: [tx] });
}

function Theses({ theses, act, busy, onAct }: any) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const shown = (f: any) => f.metric && f.comparator && f.threshold != null
    ? `${f.metric} ${f.comparator} ${Math.abs(f.threshold) >= 1e5 ? usd(f.threshold) : f.threshold}` : "qualitative";
  return (
    <div className="space-y-4">
      <Panel title="Write a thesis">
        <div className="flex flex-wrap gap-2">
          <input className={`${INPUT} min-w-[320px] flex-1`} placeholder="e.g. Will Lido keep its share of staked ETH as restaking grows?" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button kind="primary" disabled={!q || busy === "thesisq"} onClick={() => act("thesisq", async () => {
            const id = await writeThesis({ question: q });
            router.push(`/theses/${id}`);
          }, "Writing the thesis (1–2 minutes)…")}>{busy === "thesisq" ? "Writing…" : "Write thesis"}</Button>
        </div>
        <p className="mt-2 text-xs text-muted">Built from cited evidence (on-chain readings and crypto news); kill facts are checked every 6 hours against fresh on-chain numbers.</p>
        <div className="mt-2"><Button disabled={busy === "demo"} onClick={() => act("demo", () => call("/chain/theses/demo"),
          "Writing 5 demo theses one after another (Lido, Aave, JitoSOL/Kamino, USDC vs USDT, Pyth). They appear here over the next ~10 minutes.")}>Write demo theses</Button></div>
      </Panel>
      <Panel title="Theses on blockchain assets" pad={false}>
        {theses.length === 0 ? <Empty>No theses yet. Pick an asset on the map and press Write thesis.</Empty> : (
          <ul className="divide-y divide-line">{theses.map((t: any) => (
            <li key={t.id} className="px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <Link href={`/theses/${t.id}`} className="text-base font-medium hover:underline">{t.title || "Untitled thesis"}</Link>
                <Badge v={t.status.replace("_", " ")} tone={t.status === "active" ? "positive" : t.status === "needs_review" ? "warning" : "neutral"} />
                {t.p != null && <span className="num text-xs text-muted">p {Math.round(t.p * 100)}%</span>}
                {t.open_kill_events > 0 && <Badge v={`${t.open_kill_events} kill-fact hit${t.open_kill_events > 1 ? "s" : ""}`} tone="negative" />}
                {t.asset && <Button kind="ghost" onClick={() => onAct(t.asset)}>Act on it →</Button>}
                <span className="ml-auto text-xs text-muted">{ago(t.created_at)}</span>
              </div>
              <p className="mt-1 line-clamp-2 text-sm text-fg-2">{t.claim}</p>
              <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1">{t.kill_facts.map((f: any, i: number) => (
                <span key={i} className="text-xs"><span>{f.status === "triggered" ? "🔴" : f.status === "retired" ? "⚪" : "🟢"}</span> <span className="text-fg-2">{f.description}</span> <span className="num text-muted">({shown(f)})</span></span>))}</div>
            </li>))}</ul>)}
      </Panel>
    </div>
  );
}

function Strategies({ cfg, strategies, tradable, nodes, wallet, act, busy, theses }: any) {
  const blank = { name: "", node_id: tradable[0]?.id ?? "sol", rule: "dip_buy", params: { amount_usd: 10, dip_pct: 8, every_hours: 24 }, kill_facts: [] as any[], thesis: "", thesis_id: null as number | null, confidential: false };
  const [f, setF] = useState<any>(blank);
  const setP = (k: string, v: number) => setF({ ...f, params: { ...f.params, [k]: v } });
  const addKill = () => setF({ ...f, kill_facts: [...f.kill_facts, { metric: "tvl_change_7d", node: "jito", op: "<", value: -20, label: "" }] });
  const setKill = (i: number, k: string, v: any) => setF({ ...f, kill_facts: f.kill_facts.map((x: any, j: number) => j === i ? { ...x, [k]: v } : x) });
  return (
    <div className="grid gap-4 lg:grid-cols-[440px_minmax(0,1fr)]">
      <Panel title="New strategy">
        <div className="space-y-2 text-sm">
          <input className={`${INPUT} w-full`} placeholder="Name, e.g. SOL dip while staking holds" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <div className="flex gap-2">
            <select className={INPUT} value={f.node_id} onChange={(e) => setF({ ...f, node_id: e.target.value })}>{tradable.map((n: any) => <option key={n.id} value={n.id}>{n.symbol}</option>)}</select>
            <select className={`${INPUT} flex-1`} value={f.rule} onChange={(e) => setF({ ...f, rule: e.target.value })}>
              {Object.entries(cfg.rules).map(([k, v]: any) => <option key={k} value={k}>{v}</option>)}</select>
          </div>
          <div className="flex flex-wrap gap-2">
            <label className="flex items-center gap-1">$<input type="number" className={`${INPUT} w-20`} value={f.params.amount_usd} onChange={(e) => setP("amount_usd", +e.target.value)} /></label>
            {f.rule === "dip_buy" && <label className="flex items-center gap-1">dip<input type="number" className={`${INPUT} w-16`} value={f.params.dip_pct} onChange={(e) => setP("dip_pct", +e.target.value)} />%</label>}
            {f.rule === "dca" && <label className="flex items-center gap-1">every<input type="number" className={`${INPUT} w-16`} value={f.params.every_hours} onChange={(e) => setP("every_hours", +e.target.value)} />h</label>}
          </div>
          <select className={`${INPUT} w-full`} value={f.thesis_id ?? ""} onChange={(e) => setF({ ...f, thesis_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">No linked thesis (use a note and kill facts below)</option>
            {theses.map((t: any) => <option key={t.id} value={t.id}>Thesis: {t.title || t.claim.slice(0, 80)}</option>)}</select>
          {f.thesis_id && <p className="text-xs text-muted">The thesis&apos;s kill facts guard this strategy: when one fires on fresh on-chain data, buying pauses (or the exit is proposed for “Exit when the thesis breaks”).</p>}
          {!f.thesis_id && <textarea className={`${INPUT} h-16 w-full py-1`} placeholder="Thesis in one or two sentences" value={f.thesis} onChange={(e) => setF({ ...f, thesis: e.target.value })} />}
          <div className="kicker pt-1">Kill facts {f.rule === "thesis_guard" ? "(sell when one fires)" : "(pause buying when one fires)"}</div>
          {f.kill_facts.map((k: any, i: number) => (
            <div key={i} className="flex flex-wrap gap-1">
              <select className={INPUT} value={k.node} onChange={(e) => setKill(i, "node", e.target.value)}>{nodes.map((n: any) => <option key={n.id} value={n.id}>{n.name}</option>)}</select>
              <select className={INPUT} value={k.metric} onChange={(e) => setKill(i, "metric", e.target.value)}>{Object.entries(cfg.metrics).map(([m, l]: any) => <option key={m} value={m}>{l}</option>)}</select>
              <select className={INPUT} value={k.op} onChange={(e) => setKill(i, "op", e.target.value)}><option>{"<"}</option><option>{">"}</option></select>
              <input type="number" className={`${INPUT} w-24`} value={k.value} onChange={(e) => setKill(i, "value", +e.target.value)} />
            </div>))}
          <Button kind="ghost" onClick={addKill}>+ Kill fact</Button>
          <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={f.confidential} onChange={(e) => setF({ ...f, confidential: e.target.checked })} /> Confidential intents (not public before they fill)</label>
          <Button kind="primary" disabled={!f.name || busy === "newst"} onClick={() => act("newst", async () => {
            await call("/chain/strategies", "POST", { ...f, wallet, kill_facts: f.kill_facts.map((k: any) => ({ ...k, label: k.label || `${k.node} ${cfg.metrics[k.metric]} ${k.op} ${k.value}` })) });
            setF(blank);
          }, "Strategy saved. It proposes intents; you approve every one.")}>Save strategy</Button>
          {!wallet && <p className="text-xs text-muted">Connect Phantom first so proposals carry your address for quotes.</p>}
        </div>
      </Panel>
      <Panel title="Strategies" pad={false}>
        {strategies.length === 0 ? <Empty>No strategies yet.</Empty> : (
          <ul className="divide-y divide-line">{strategies.map((s: any) => (
            <li key={s.id} className="px-4 py-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium">{s.name}</span><Badge v={cfg.rules[s.rule]} tone="neutral" />
                <span className="text-xs text-muted">{s.node_id.toUpperCase()} · ${s.params.amount_usd}</span>
                {!s.active && <Badge v="paused" tone="warning" />}
                <span className="ml-auto flex gap-1">
                  <Chip onClick={() => act(`ev${s.id}`, () => call(`/chain/strategies/${s.id}/evaluate`))}>Evaluate now</Chip>
                  <Chip onClick={() => act(`rm${s.id}`, () => call(`/chain/strategies/${s.id}`, "DELETE"))}>Delete</Chip>
                </span>
              </div>
              {s.thesis_id && <p className="mt-1 text-xs"><Link href={`/theses/${s.thesis_id}`} className="text-accent-ink hover:underline">Linked thesis →</Link></p>}
              {s.thesis && <p className="mt-1 text-xs text-fg-2">{s.thesis}</p>}
              {s.last_check?.reason && <p className="mt-1 text-xs"><b>{s.last_check.action}</b> · {s.last_check.reason} <span className="text-muted">· {ago(s.last_eval_at)}</span>
                {s.last_check.blocked && <span className="text-down"> · blocked: {s.last_check.blocked}</span>}</p>}
              {(s.last_check?.kill_facts ?? []).map((k: any, i: number) => (
                <p key={i} className="text-xs text-muted">{k.fired ? "🔴" : "🟢"} {k.label}{k.thesis ? " · watched by the thesis" : `: now ${k.current == null ? "n/a" : Math.abs(k.current) > 1000 ? usd(k.current) : k.current.toFixed(1)}`} {k.source && <a href={k.source} target="_blank" rel="noreferrer" className="text-accent-ink hover:underline">src</a>}</p>))}
            </li>))}</ul>)}
      </Panel>
    </div>
  );
}
