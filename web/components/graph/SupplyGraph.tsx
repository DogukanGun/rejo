"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { API, capi, pct } from "@/lib/api";
import { Logo, SECTOR } from "@/components/brand";
import { Badge, Chip } from "@/components/ui";
import { NoteView } from "@/components/notes/NoteView";
import { EdgePanel, leadLag } from "@/components/graph/EdgePanel";

let fcoseRegistered = false;

function cssVar(v: string): string {
  if (!v.startsWith("var(")) return v;
  return getComputedStyle(document.documentElement).getPropertyValue(v.slice(4, -1)).trim() || "#888";
}

const STAGE_COLORS = ["var(--s4)", "var(--s1)", "var(--s3)", "var(--s7)", "var(--s5)", "var(--s2)", "var(--s6)", "var(--s8)"];
const LAYER: Record<string, [string, string]> = {
  L1: ["Energy & power", "var(--s4)"], L2: ["Semis & hardware", "var(--s1)"],
  L3: ["Cloud & datacenter", "var(--s3)"], L4: ["Models & labs", "var(--s7)"], L5: ["Apps & agents", "var(--s5)"],
};
const COLOR_BY = [["sector", "Sector"], ["stage", "Value-chain stage"], ["ripple", "Read-across (7d)"], ["growth", "Revenue growth"], ["revisions", "EPS revisions (30d)"]] as const;
type ColorBy = (typeof COLOR_BY)[number][0];

/** Diverging green/red for a signed value, scaled by `span`. */
function diverge(v: number | null | undefined, span: number): string {
  if (v == null) return cssVar("var(--line-3)");
  const t = Math.max(-1, Math.min(1, v / span));
  const up = cssVar("var(--up)"), down = cssVar("var(--down)"), mid = cssVar("var(--line-3)");
  return Math.abs(t) < 0.08 ? mid : t > 0 ? mix(mid, up, t) : mix(mid, down, -t);
}
function mix(a: string, b: string, t: number): string {
  const p = (h: string) => { const x = h.replace("#", ""); return [0, 2, 4].map((i) => parseInt(x.slice(i, i + 2), 16)); };
  try {
    const [r1, g1, b1] = p(a), [r2, g2, b2] = p(b);
    const c = (x: number, y: number) => Math.round(x + (y - x) * (0.35 + 0.65 * t)).toString(16).padStart(2, "0");
    return `#${c(r1, r2)}${c(g1, g2)}${c(b1, b2)}`;
  } catch { return b; }
}

/** The supply chain of the companies in scope as a live graph. `focus` (entity id) shows that company's 2-hop
 * neighbourhood; `industry` pins the graph to one industry (and lays it out along that industry's value chain). */
export function SupplyGraph({ focus, select, industry, height = 680, compact = false }: { focus?: number; select?: number; industry?: string; height?: number; compact?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<any>(null);
  const [tip, setTip] = useState<{ x: number; y: number; type: "node" | "edge"; d: any } | null>(null);
  const [g, setG] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [layout, setLayout] = useState<"flow" | "network">("flow");
  const [colorBy, setColorBy] = useState<ColorBy>(industry ? "stage" : "sector");
  const [peers, setPeers] = useState(false);
  const [proposed, setProposed] = useState(!!industry);
  const [priv, setPriv] = useState(false);
  const [kinds, setKinds] = useState<Record<string, boolean>>({ supplier_of: true, competitor_of: false, partner_of: true, peer: true });
  const [sector, setSector] = useState<string>("");
  const [sel, setSel] = useState<any>(null);
  const [noteUrl, setNoteUrl] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [top, setTop] = useState<number>(50);   // overview: only the most important companies, so the picture stays readable
  const [opts, setOpts] = useState(false);

  useEffect(() => {
    capi(`/supply-chain?peers=${peers}&proposed=${proposed}&private=${priv}${industry ? `&lens=ind:${industry}` : ""}`).then(setG).catch((e) => setErr(String(e)));
  }, [peers, proposed, priv, industry]);

  const view = useMemo(() => {
    if (!g) return null;
    let nodes = g.nodes as any[];
    let edges = (g.edges as any[]).filter((e) => kinds[e.kind] !== false);
    if (sector) {  // a sector and its direct suppliers/customers
      const inSec = new Set(nodes.filter((n) => n.sector === sector).map((n) => n.id));
      edges = edges.filter((e) => inSec.has(e.source) || inSec.has(e.target));
    }
    const center = focus != null ? String(focus) : null;
    if (center) {
      const ego = egoMap(nodes, edges, center, kinds);
      return { nodes: ego.nodes, edges: ego.edges, center, ego: ego.counts };
    }
    const deg = new Map<string, number>();
    for (const e of edges) for (const id of [e.source, e.target]) deg.set(id, (deg.get(id) ?? 0) + 1);
    nodes = nodes.filter((n) => deg.has(n.id));
    const total = nodes.length;
    if (top && nodes.length > top) {  // keep the companies that matter most here: live theses, watchlist, evidence, links
      const score = (n: any) => (n.in_thesis ? 1000 : 0) + (n.watched ? 500 : 0) + (n.private ? -200 : 0) + (n.outside ? -50 : 0)
        + 3 * (n.activity ?? 0) + 2 * Math.min(40, deg.get(n.id) ?? 0);
      const keep = new Set([...nodes].sort((a, b) => score(b) - score(a)).slice(0, top).map((n) => n.id));
      edges = edges.filter((e) => keep.has(e.source) && keep.has(e.target));
      const linked = new Set(edges.flatMap((e) => [e.source, e.target]));
      nodes = nodes.filter((n) => linked.has(n.id));
    }
    return { nodes, edges, center, ego: null as any, total };
  }, [g, kinds, focus, sector, top]);

  useEffect(() => {
    if (!view || !ref.current) return;
    let cy: any;
    let cancelled = false;
    (async () => {
      const [{ default: cytoscape }, { default: fcose }] = await Promise.all([import("cytoscape"), import("cytoscape-fcose")]);
      if (cancelled || !ref.current) return;
      if (!fcoseRegistered) { cytoscape.use(fcose); fcoseRegistered = true; }
      // Flow layout: with one industry in view, columns are its value-chain stages (companies outside it sit at the
      // edges); otherwise columns are supply-chain depth. Rows are ordered by stage, then activity.
      const pos: Record<string, { x: number; y: number }> = {};
      if (view.ego) {  // the company map: fixed columns (tier-2 suppliers ... tier-2 customers), rows by link strength
        for (const n of view.nodes) pos[n.id] = { x: n.col * 300, y: n.row * 72 };
      }
      const byStage = !!g?.stages;
      const col = (n: any) => !byStage ? n.depth : n.outside ? (n.depth > 1 ? g.stages.length : -1) : (n.stage_idx ?? 0);
      const cols: Record<number, any[]> = {};
      for (const n of view.nodes) (cols[col(n)] ??= []).push(n);
      const maxRows = Math.max(...Object.values(cols).map((c) => c.length));
      if (!view.ego) for (const [d, ns] of Object.entries(cols)) {
        ns.sort((a, b) => (a.stage_idx ?? 9) - (b.stage_idx ?? 9) || (a.industry ?? "").localeCompare(b.industry ?? "") || b.activity - a.activity);
        ns.forEach((n, i) => { pos[n.id] = { x: Number(d) * 230, y: (i - (ns.length - 1) / 2) * Math.max(58, 520 / Math.max(maxRows, 1)) }; });
      }
      const fill = (n: any): string => {
        if (colorBy === "sector") return cssVar(SECTOR[n.sector ?? ""]?.color ?? "var(--muted)");
        if (colorBy === "ripple") return diverge(n.ripple_net, 2);
        if (colorBy === "growth") return diverge(n.revenue_growth, 1);
        if (colorBy === "revisions") return diverge(n.eps_rev_30d, 0.05);
        if (colorBy === "stage") return cssVar(n.stage_idx != null ? STAGE_COLORS[n.stage_idx % STAGE_COLORS.length] : "var(--muted)");
        return cssVar(LAYER[n.layer ?? ""]?.[1] ?? "var(--muted)");
      };
      const maxAct = Math.max(1, ...view.nodes.map((n) => n.activity));
      cy = cytoscape({
        container: ref.current,
        elements: [
          ...view.nodes.map((n) => ({ data: { ...n, fill: fill(n), size: 26 + 34 * Math.sqrt(n.activity / maxAct), logo: `${API}/logo/entity/${n.entity_id}` }, position: pos[n.id] })),
          ...view.edges.map((e) => ({ data: { ...e, w: 0.8 + 3.2 * (e.weight ?? 0.5),
            color: e.ripples ? diverge(e.ripple_net, 1.5) : cssVar(e.kind === "supplier_of" ? "var(--line-3)" : "var(--line-2)") } })),
        ],
        style: [
          { selector: "node", style: {
            label: "data(label)", "font-size": 10, "font-weight": 600, color: cssVar("var(--fg)"), "text-valign": "bottom", "text-margin-y": 4,
            "background-color": "#ffffff", "background-image": "data(logo)", "background-fit": "contain", "background-clip": "node",
            "background-width": "68%", "background-height": "68%", "background-image-crossorigin": "anonymous",
            width: "data(size)", height: "data(size)", "border-width": 4, "border-color": "data(fill)",
            "text-background-color": cssVar("var(--panel)"), "text-background-opacity": 0.75, "text-background-padding": "1px",
            "min-zoomed-font-size": 7, "text-max-width": 110, "text-wrap": "ellipsis",   // labels appear once they are legible
          } as any },
          ...(view.ego ? [{ selector: "node", style: { "font-size": 12, "text-max-width": 150, "text-wrap": "ellipsis" } as any },
            { selector: "edge", style: { "curve-style": "unbundled-bezier", "control-point-distances": [0], opacity: 0.7 } as any }] : []),
          { selector: "node[?in_thesis]", style: { "border-style": "double", "border-width": 7 } as any },
          { selector: "node[?watched]", style: { shape: "round-diamond" } as any },
          { selector: "node[?outside]", style: { opacity: 0.45, "border-width": 2 } as any },
          { selector: "node[?private]", style: { width: 14, height: 14, "background-image": "none", "background-color": cssVar("var(--panel)"),
              "border-width": 2, "font-size": 7, "font-weight": 400 } as any },
          { selector: "edge", style: {
            width: "data(w)", "line-color": "data(color)", "curve-style": "bezier", opacity: 0.85,
            "target-arrow-shape": "triangle", "target-arrow-color": "data(color)", "arrow-scale": 0.7,
          } as any },
          { selector: "edge[kind = 'competitor_of']", style: { "line-style": "dashed", "target-arrow-shape": "none", opacity: 0.5 } as any },
          { selector: "edge[kind = 'partner_of']", style: { "line-style": "dotted", "target-arrow-shape": "none" } as any },
          { selector: "edge[kind = 'peer']", style: { width: 0.7, "target-arrow-shape": "none", opacity: 0.25 } as any },
          { selector: "edge[ripples > 0]", style: { opacity: 1, "z-index": 5 } as any },
          { selector: "edge[origin = 'proposed']", style: { "line-style": "dashed", "line-dash-pattern": [4, 4], opacity: 0.45, width: 1 } as any },
          { selector: ".faded", style: { opacity: 0.07 } as any },
          { selector: "edge.focus", style: { opacity: 1, width: "mapData(w, 0.8, 4, 2, 5)", "z-index": 8 } as any },
          { selector: "node.focus", style: { "font-weight": 700 } as any },
          { selector: "node:selected", style: {
            "border-width": 6, "border-color": cssVar("var(--accent)"), "underlay-color": cssVar("var(--accent)"),
            "underlay-opacity": 0.18, "underlay-padding": 10, "underlay-shape": "ellipse", "font-size": 12, "font-weight": 800,
            color: cssVar("var(--accent-ink)"), "z-index": 20 } as any },
          { selector: "edge:selected", style: {
            "line-color": cssVar("var(--accent)"), "target-arrow-color": cssVar("var(--accent)"), width: 5, opacity: 1, "z-index": 20,
            "line-style": "solid" } as any },
          { selector: ".hit", style: { "border-width": 4, "border-color": cssVar("var(--warn)") } as any },
          { selector: `node[id = "${view.center ?? "-"}"]`, style: { "border-width": 6, "border-color": cssVar("var(--fg)") } as any },
          { selector: "node, edge", style: { "overlay-opacity": 0, "transition-property": "opacity, border-width, width", "transition-duration": 180 } as any },
        ],
        layout: layout === "flow" || view.ego ? { name: "preset", fit: true, padding: 40 } as any
          : { name: "fcose", animate: false, nodeRepulsion: 30000, idealEdgeLength: 150, nodeSeparation: 90, randomize: true, padding: 30 } as any,
        wheelSensitivity: 0.3, minZoom: 0.2, maxZoom: 3,
      });
      const name = (id: string) => view.nodes.find((n) => n.id === id);
      // Selection: the clicked element and its neighbourhood stay lit, everything else fades, until background click / Esc.
      const spotlight = (eles: any) => {
        cy.elements().removeClass("faded focus");
        cy.elements().not(eles).addClass("faded");
        eles.addClass("focus");
        cy.animate({ fit: { eles, padding: 70 } }, { duration: 350 });
      };
      const selectNode = (node: any) => {
        cy.elements().unselect();
        node.select();
        spotlight(node.closedNeighborhood());
        setSel({ type: "node", ...node.data() });
      };
      cy.on("tap", "node", (ev: any) => selectNode(ev.target));
      cy.on("tap", "edge", (ev: any) => {
        const e = ev.target, d = e.data();
        cy.elements().unselect();
        e.select();
        spotlight(e.union(e.connectedNodes()));
        setSel({ type: "edge", ...d, from: name(d.source), to: name(d.target) });
      });
      cy.on("tap", (ev: any) => {
        if (ev.target !== cy) return;
        cy.elements().unselect().removeClass("faded focus");
        setSel(null);
      });
      // Hover: a short card; fade to the neighbourhood only when nothing is selected.
      const place = (ev: any, type: "node" | "edge", d: any) => {
        const p = type === "node" ? ev.target.renderedPosition() : ev.target.renderedMidpoint();
        setTip({ x: p.x, y: p.y, type, d });
      };
      cy.on("mouseover", "node", (ev: any) => {
        place(ev, "node", ev.target.data());
        if (cy.$(":selected").empty()) cy.elements().not(ev.target.closedNeighborhood()).addClass("faded");
      });
      cy.on("mouseover", "edge", (ev: any) => { const d = ev.target.data(); place(ev, "edge", { ...d, from: name(d.source), to: name(d.target) }); });
      cy.on("mouseout", "node, edge", () => {
        setTip(null);
        if (cy.$(":selected").empty()) cy.elements().removeClass("faded");
      });
      cy.on("viewport", () => setTip(null));
      if (select != null) {
        const n = cy.getElementById(String(select));
        if (n.nonempty()) setTimeout(() => selectNode(n), 50);
      }
      cyRef.current = cy;
    })().catch((e) => setErr(String(e)));
    return () => { cancelled = true; cy?.destroy(); cyRef.current = null; };
  }, [view, layout, colorBy, select]);

  const clear = () => { cyRef.current?.elements().unselect().removeClass("faded focus"); setSel(null); };
  // The selected company's strongest connections (by shared evidence, then link strength).
  const topLinks = sel?.type === "node" && view ? view.edges.filter((e) => e.source === sel.id || e.target === sel.id)
    .sort((a, b) => (b.evidence ?? 0) - (a.evidence ?? 0) || (b.weight ?? 0) - (a.weight ?? 0)).slice(0, 4)
    .map((e) => ({ e, other: view.nodes.find((n) => n.id === (e.source === sel.id ? e.target : e.source)) })) : [];

  useEffect(() => {  // Esc clears the selection
    const h = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !cyRef.current) return;
      cyRef.current.elements().unselect().removeClass("faded focus");
      setSel(null);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  useEffect(() => {  // search highlight
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("hit");
    const t = q.trim().toLowerCase();
    if (!t) return;
    const hit = cy.nodes().filter((n: any) => n.data("label").toLowerCase().includes(t) || n.data("name").toLowerCase().includes(t));
    hit.addClass("hit");
    if (hit.length) cy.animate({ fit: { eles: hit.closedNeighborhood(), padding: 60 } }, { duration: 300 });
  }, [q, view]);

  // Search matches that the top-N cut left out: offer their own map instead.
  const hidden = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!g || !view || t.length < 2) return [];
    const shown = new Set(view.nodes.map((n: any) => n.id));
    return (g.nodes as any[]).filter((n) => !shown.has(n.id) && `${n.name} ${n.ticker ?? ""}`.toLowerCase().includes(t)).slice(0, 3);
  }, [q, g, view]);

  const legend = colorBy === "sector"
    ? Object.entries(SECTOR).map(([k, v]) => <span key={k}><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full" style={{ background: v.color }} />{v.short}</span>)
    : colorBy === "stage"
    ? (g?.stages ?? ["1st stage", "2nd", "3rd", "4th", "5th", "6th", "7th"]).map((l: string, i: number) => <span key={l}><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full" style={{ background: STAGE_COLORS[i % STAGE_COLORS.length] }} />{l}</span>)
    : [<span key="d"><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-[var(--down)]" />negative</span>,
       <span key="n"><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-[var(--line-3)]" />flat / no data</span>,
       <span key="u"><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-[var(--up)]" />positive</span>];

  return (
    <div className="space-y-2">
      {!compact && (
        <div className="space-y-2 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            {focus == null && <div className="flex gap-1">{(["flow", "network"] as const).map((l) => <Chip key={l} active={layout === l} onClick={() => setLayout(l)}>{l === "flow" ? "Flow (upstream → downstream)" : "Network"}</Chip>)}</div>}
            {focus == null && (<>
              <span className="mx-1 h-4 w-px bg-line-2" />
              <span className="text-muted">Show</span>
              <div className="flex gap-1">{[25, 50, 100, 0].map((n) => <Chip key={n} active={top === n} onClick={() => setTop(n)}>{n ? `Top ${n}` : "All"}</Chip>)}</div>
            </>)}
            <select value={sector} onChange={(e) => setSector(e.target.value)} aria-label="Sector"
              className="h-8 rounded-md border border-line-2 bg-panel px-2 text-sm">
              <option value="">All sectors</option>{Object.keys(SECTOR).map((k) => <option key={k} value={k}>{k}</option>)}</select>
            <Chip active={opts} onClick={() => setOpts((o) => !o)}>Options {opts ? "▴" : "▾"}</Chip>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a company…"
              className="ml-auto h-8 w-48 rounded-md border border-line-2 bg-panel px-2.5" />
          </div>
          {opts && (
            <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-panel-2 px-2.5 py-2">
              <span className="text-muted">Colour</span>
              <div className="flex flex-wrap gap-1">{COLOR_BY.map(([k, l]) => <Chip key={k} active={colorBy === k} onClick={() => setColorBy(k)}>{l}</Chip>)}</div>
              <span className="mx-1 h-4 w-px bg-line-2" />
              <span className="text-muted">Links</span>
              {[["supplier_of", "Supplies"], ["competitor_of", "Competes"], ["partner_of", "Partners"]].map(([k, l]) => (
                <Chip key={k} active={kinds[k]} onClick={() => setKinds((x) => ({ ...x, [k]: !x[k] }))}>{l}</Chip>))}
              <Chip active={peers} onClick={() => setPeers((p) => !p)}>Co-mention peers</Chip>
              <Chip active={proposed} onClick={() => setProposed((p) => !p)}>Model-proposed links</Chip>
              <Chip active={priv} onClick={() => setPriv((p) => !p)}>Private suppliers</Chip>
            </div>)}
          {!view?.ego && view && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-2">
              <span>Showing {view.nodes.length}{(view.total ?? 0) > view.nodes.length ? ` of ${view.total}` : ""} companies · {view.edges.length} links.
                Click a company to light up its links; Esc to clear.</span>
              {hidden.length > 0 && <span>Not in this view: {hidden.map((n: any, i: number) => (
                <span key={n.id}>{i > 0 && ", "}<Link href={`/supply-chain?focus=${n.entity_id}`} className="text-accent-ink hover:underline">{n.name} map →</Link></span>))}</span>}
            </div>)}
        </div>)}
      {view?.ego && (
        <div className="grid grid-cols-5 gap-2 text-center text-2xs uppercase tracking-[.08em] text-muted">
          <span>Suppliers' suppliers{view.ego.s2more ? ` · +${view.ego.s2more} more` : ""}</span>
          <span>Suppliers ({view.ego.s1total}){view.ego.s1more ? ` · top ${view.ego.s1total - view.ego.s1more}` : ""}</span>
          <span className="font-[700] text-fg">This company{view.ego.peers ? ` · ${view.ego.peers} peers/partners below` : ""}</span>
          <span>Customers ({view.ego.c1total}){view.ego.c1more ? ` · top ${view.ego.c1total - view.ego.c1more}` : ""}</span>
          <span>Customers' customers{view.ego.c2more ? ` · +${view.ego.c2more} more` : ""}</span>
        </div>)}
      <div className="relative">
        {err ? <p className="text-[var(--critical)]">{err}</p> : (
          <div ref={ref} style={{ height }} className="w-full rounded-xl border border-line-2 bg-panel" role="img" aria-label="Supply chain graph" />)}
        {tip && <GraphTip tip={tip} />}
        {sel?.type === "edge" && sel.from && sel.to && (
          <EdgePanel a={sel.from.entity_id} b={sel.to.entity_id} kind={sel.kind} onClose={clear}
            onNote={() => setNoteUrl(`/notes/edge?a=${sel.from.entity_id}&b=${sel.to.entity_id}&kind=${sel.kind}`)} />)}
        {sel?.type === "node" && (
          <div className="absolute right-3 top-3 w-[320px] rounded border border-line-2 bg-panel p-4 text-sm shadow-[var(--shadow-2)]">
            <button onClick={clear} className="absolute right-3 top-2.5 text-muted hover:text-fg" aria-label="Close">✕</button>
            {sel.type === "node" ? (<>
              <div className="kicker">Company</div>
              <div className="mt-1 flex items-center gap-2 pr-4"><Logo id={sel.entity_id} size={30} name={sel.label} />
                <span className="headline text-lg leading-tight">{sel.name}</span>{sel.ticker && <span className="mono text-muted">{sel.ticker}</span>}</div>
              {sel.headline && <p className="mt-2 leading-snug text-fg-2">{sel.headline}</p>}
              <div className="mb-2 mt-0.5 flex flex-wrap gap-1.5">{sel.stage && <Badge v={sel.stage} tone="neutral" />}
                {sel.in_thesis && <Badge v="in a live thesis" tone="accent" />}{sel.watched && <Badge v="watchlist" tone="neutral" />}</div>
              <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5">
                <dt className="text-muted">Strong claims 7d</dt><dd className="num text-right">{sel.activity}</dd>
                <dt className="text-muted">Read-across in</dt><dd className={`num text-right ${sel.ripple_net > 0 ? "text-up" : sel.ripple_net < 0 ? "text-down" : ""}`}>{sel.ripples_in} ({sel.ripple_net > 0 ? "+" : ""}{sel.ripple_net})</dd>
                {sel.revenue_growth != null && <><dt className="text-muted">Revenue growth YoY</dt><dd className="num text-right">{pct(sel.revenue_growth)}</dd></>}
                {sel.gross_margin != null && <><dt className="text-muted">Gross margin</dt><dd className="num text-right">{(sel.gross_margin * 100).toFixed(1)}%</dd></>}
                {sel.pe_forward != null && <><dt className="text-muted">Forward P/E</dt><dd className="num text-right">{sel.pe_forward.toFixed(1)}x</dd></>}
                {sel.eps_rev_30d != null && <><dt className="text-muted">EPS revisions 30d</dt><dd className="num text-right">{pct(sel.eps_rev_30d)}</dd></>}
                {sel.target_upside != null && <><dt className="text-muted">Target upside</dt><dd className="num text-right">{pct(sel.target_upside)}</dd></>}
                {sel.next_earnings && <><dt className="text-muted">Next earnings</dt><dd className="num text-right">{sel.next_earnings}</dd></>}
              </dl>
              {topLinks.length > 0 && (
                <div className="mt-3 border-t border-line pt-2">
                  <div className="kicker mb-1">Strongest connections</div>
                  <ul className="space-y-1">{topLinks.map(({ e, other }) => other && (
                    <li key={e.id}><button className="w-full text-left hover:text-accent-ink" onClick={() => {
                      const cy = cyRef.current; const el = cy?.getElementById(e.id); if (el?.nonempty()) el.emit("tap"); }}>
                      <span className="font-[600]">{other.label}</span> <span className="text-muted">{e.kind === "supplier_of" ? (e.source === sel.id ? "customer" : "supplier") : e.kind.replace("_of", "")}</span>
                      {e.headline && <span className="block truncate text-xs text-fg-2">{e.headline}</span>}</button></li>))}</ul>
                </div>)}
              <div className="mt-3 flex gap-3">
                <Link href={`/companies/${sel.entity_id}`} className="font-medium text-accent-ink hover:underline">Company →</Link>
                <button onClick={() => setNoteUrl(`/notes/entity/${sel.entity_id}`)} className="text-fg-2 hover:underline">Note</button>
                {!compact && <Link href={`/supply-chain?focus=${sel.entity_id}`} className="text-fg-2 hover:underline">Focus</Link>}
              </div>
            </>) : null}
          </div>)}
      </div>
      {noteUrl && (
        <div className="fixed inset-y-0 right-0 z-40 flex w-[min(620px,92vw)] flex-col border-l border-line-2 bg-panel shadow-[var(--shadow-2)]">
          <div className="flex h-11 shrink-0 items-center justify-between border-b border-line px-4">
            <span className="kicker">Living note</span>
            <button onClick={() => setNoteUrl(null)} className="rounded-md px-2 py-1 text-xs text-fg-2 hover:bg-hover">Close ✕</button>
          </div>
          <div className="min-h-0 flex-1 overflow-auto p-5"><NoteView url={noteUrl} /></div>
        </div>)}
      <div className="flex flex-wrap gap-4 text-2xs text-fg-2">
        {legend}
        <span>size = evidence volume (7d)</span><span>ring colour = the measure above · double ring = in a live thesis</span><span>◆ = on a watchlist</span>
        <span>arrow = supplies · dashed = competes · coloured edge = read-across this week</span>
      </div>
    </div>
  );
}

/** Hover card: a short reading of a company or a connection, positioned next to the element. */
function GraphTip({ tip }: { tip: { x: number; y: number; type: "node" | "edge"; d: any } }) {
  const { d } = tip;
  const style = { left: Math.max(8, tip.x + 16), top: Math.max(8, tip.y + 14) };
  const verb = d.kind === "supplier_of" ? "supplies" : d.kind === "competitor_of" ? "competes with" : d.kind === "partner_of" ? "partners with" : "trades like";
  return (
    <div style={style} className="pointer-events-none absolute z-30 w-[290px] rounded border border-line-2 bg-panel px-3 py-2.5 text-sm shadow-[var(--shadow-2)]">
      {tip.type === "node" ? (<>
        <div className="flex items-center gap-2"><Logo id={d.entity_id} size={22} name={d.label} />
          <span className="font-[650]">{d.name}</span><span className="mono text-muted">{d.ticker}</span>
          {d.price_chg_30d != null && <span className={`num ml-auto font-[600] ${d.price_chg_30d >= 0 ? "text-up" : "text-down"}`}>{pct(d.price_chg_30d)}<span className="ml-0.5 font-normal text-muted">30d</span></span>}</div>
        {d.sector && <div className="mt-0.5 text-2xs text-muted">{d.sector}</div>}
        {d.headline && <p className="mt-1.5 line-clamp-3 leading-snug text-fg-2">{d.headline}</p>}
        <div className="mt-1.5 text-2xs text-muted">{d.activity} strong claims this week{d.ripples_in ? ` · ${d.ripples_in} read-across in` : ""} · click to select</div>
      </>) : (<>
        <div className="font-[650]">{d.from?.label} <span className="font-normal text-muted">{verb}</span> {d.to?.label}{d.note && <span className="font-normal text-muted"> · {d.note}</span>}</div>
        {d.headline && <p className="mt-1.5 line-clamp-3 leading-snug">{d.headline}</p>}
        {d.depends && <p className="mt-1.5 line-clamp-2 text-xs text-fg-2">{d.depends.replace(/\s*\[C\d+\]/g, "")}</p>}
        <div className="mt-1.5 text-2xs text-muted">
          {d.evidence ? `${d.evidence} claim${d.evidence === 1 ? "" : "s"} name both (90d)` : "no shared evidence yet"}
          {leadLag(d.lag, d.corr, d.corr0, d.from?.label, d.to?.label) && <> · {leadLag(d.lag, d.corr, d.corr0, d.from?.label, d.to?.label)}</>}
          {d.ripples ? ` · ${d.ripples} read-across this week` : ""} · click for details</div>
      </>)}
    </div>
  );
}


/** A company's supply map: tier-2 suppliers | suppliers | the company (peers and partners below it) | customers |
 *  tier-2 customers. Each column keeps its strongest links (link weight, shared evidence, names in a live thesis);
 *  the rest are counted, not drawn, so the picture stays readable for hubs with hundreds of links. */
const CAP1 = 14, CAP2 = 8, CAP_PEERS = 6;

function egoMap(nodes: any[], edges: any[], center: string, kinds: Record<string, boolean>) {
  const byId = new Map<string, any>(nodes.map((n) => [n.id, n]));
  const supply = edges.filter((e) => e.kind === "supplier_of");
  const strength = (e: any, other: string) => (e.weight ?? 0.5) * (1 + Math.min(5, e.evidence ?? 0)) + (byId.get(other)?.in_thesis ? 1 : 0)
    + (e.origin === "proposed" ? -0.5 : 0);
  const pick = (cands: [string, any, number][], exclude: Set<string>, cap: number) => {
    const best = new Map<string, [any, number]>();
    for (const [id, e, sc] of cands) if (!exclude.has(id) && byId.has(id) && sc > (best.get(id)?.[1] ?? -1)) best.set(id, [e, sc]);
    const ranked = [...best.entries()].sort((a, b) => b[1][1] - a[1][1]);
    return { ids: ranked.slice(0, cap).map(([id]) => id), edges: ranked.slice(0, cap).map(([, [e]]) => e), total: ranked.length };
  };
  const used = new Set([center]);
  const s1 = pick(supply.filter((e) => e.target === center).map((e) => [e.source, e, strength(e, e.source)]), used, CAP1);
  s1.ids.forEach((i) => used.add(i));
  const c1 = pick(supply.filter((e) => e.source === center).map((e) => [e.target, e, strength(e, e.target)]), used, CAP1);
  c1.ids.forEach((i) => used.add(i));
  const s1set = new Set(s1.ids), c1set = new Set(c1.ids);
  const s2 = pick(supply.filter((e) => s1set.has(e.target)).map((e) => [e.source, e, strength(e, e.source) * 0.8]), used, CAP2);
  s2.ids.forEach((i) => used.add(i));
  const c2 = pick(supply.filter((e) => c1set.has(e.source)).map((e) => [e.target, e, strength(e, e.target) * 0.8]), used, CAP2);
  c2.ids.forEach((i) => used.add(i));
  const side = edges.filter((e) => e.kind !== "supplier_of" && kinds[e.kind] !== false && (e.source === center || e.target === center));
  const pe = pick(side.map((e) => { const o = e.source === center ? e.target : e.source; return [o, e, strength(e, o)]; }), used, CAP_PEERS);
  // Tier-2 edges: every kept tier-1 node keeps its links to kept tier-2 nodes (not only the strongest one).
  const s2set = new Set(s2.ids), c2set = new Set(c2.ids);
  const t2 = supply.filter((e) => (s2set.has(e.source) && s1set.has(e.target)) || (c1set.has(e.source) && c2set.has(e.target)));
  const col = (ids: string[], c: number, offset = 0) => ids.map((id, i) => ({ ...byId.get(id), col: c, row: i - (ids.length - 1) / 2 + offset }));
  const out = [...col(s2.ids, -2), ...col(s1.ids, -1), ...col([center], 0), ...col(c1.ids, 1), ...col(c2.ids, 2),
               ...pe.ids.map((id, i) => ({ ...byId.get(id), col: (i % 2 ? 0.45 : -0.45), row: 1.6 + Math.floor(i / 2) * 1.1 }))];
  const es = [...s1.edges, ...c1.edges, ...t2, ...pe.edges];
  return { nodes: out.filter((n) => n.id), edges: [...new Map(es.map((e) => [e.id, e])).values()],
    counts: { s1total: s1.total, s1more: Math.max(0, s1.total - CAP1), c1total: c1.total, c1more: Math.max(0, c1.total - CAP1),
              s2more: Math.max(0, s2.total - CAP2), c2more: Math.max(0, c2.total - CAP2), peers: pe.ids.length } };
}
