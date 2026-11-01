"use client";

import { useEffect, useRef } from "react";
import { API } from "@/lib/api";

const CAT_COLORS: Record<string, string> = {
  "Raw materials & ingredients": "var(--s4)", Packaging: "var(--s1)", "Co-manufacturing": "var(--s2)", "Components & parts": "var(--s7)",
  "Equipment & technology": "var(--s5)", "Logistics & distribution": "var(--s3)", "Energy & utilities": "var(--s6)",
  "Services & marketing": "var(--s8)", "Licensing & IP": "var(--muted)", Customers: "var(--fg)", Other: "var(--line-3)",
};
export const catColor = (c?: string | null) => CAT_COLORS[c ?? "Other"] ?? "var(--line-3)";

function css(v: string): string {
  if (!v.startsWith("var(")) return v;
  return getComputedStyle(document.documentElement).getPropertyValue(v.slice(4, -1)).trim() || "#888";
}

/** Radial supply web: the company in the centre, each supply category a sector of the ring, tier-2 suppliers outside,
 * customers on the right. Hollow nodes are private / non-covered companies; dashed edges are cited, not verified. */
export function SupplyWeb({ center, suppliers, customers, tier2, onPick, height = 620 }:
  { center: { id: number; name: string }; suppliers: any[]; customers: any[]; tier2: any[]; onPick: (eid: number) => void; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let cy: any;
    let cancelled = false;
    (async () => {
      const { default: cytoscape } = await import("cytoscape");
      if (cancelled || !ref.current) return;
      const sup = suppliers.filter((s) => s.status !== "unverified");
      const cats = [...new Set(sup.map((s) => s.category ?? "Other"))];
      const els: any[] = [{ data: { id: `c${center.id}`, label: center.name, eid: center.id, kind: "center" }, position: { x: 0, y: 0 } }];
      const seen = new Set<string>([`c${center.id}`]);
      // Suppliers on the left 3/4 of the circle, grouped by category; customers on the right quarter.
      const arc = (i: number, n: number, a0: number, a1: number) => a0 + ((i + 0.5) / Math.max(n, 1)) * (a1 - a0);
      const byCat: Record<string, any[]> = {};
      for (const s of sup) (byCat[s.category ?? "Other"] ??= []).push(s);
      const total = sup.length || 1;
      let a = Math.PI * 0.3;
      const span = Math.PI * 1.4;
      const R1 = Math.max(260, Math.min(520, 120 + sup.length * 2.2));
      for (const c of cats) {
        const list = byCat[c];
        const w = (list.length / total) * span;
        list.forEach((s, i) => {
          const ang = arc(i, list.length, a, a + w);
          const r = R1 + (i % 3) * 46;
          const id = `s${s.entity_id}`;
          if (seen.has(id)) return;
          seen.add(id);
          els.push({ data: { id, label: s.name, eid: s.entity_id, color: css(catColor(c)), hollow: !s.in_universe, kind: "s",
                             size: s.importance === "sole" ? 30 : s.importance === "major" ? 24 : 15 },
                     position: { x: -Math.cos(ang) * r, y: Math.sin(ang) * r } });
          els.push({ data: { id: `e${s.id}`, source: id, target: `c${center.id}`, color: css(catColor(c)), cited: s.status === "cited" } });
        });
        a += w;
      }
      customers.slice(0, 40).forEach((c, i) => {
        const ang = arc(i, Math.min(customers.length, 40), -Math.PI * 0.35, Math.PI * 0.35);
        const id = `s${c.entity_id}`;
        if (seen.has(id)) return;
        seen.add(id);
        els.push({ data: { id, label: c.name, eid: c.entity_id, color: css("var(--fg)"), hollow: !c.in_universe, kind: "cust", size: 20 },
                   position: { x: Math.cos(ang) * R1 * 0.8, y: Math.sin(ang) * R1 * 0.8 } });
        els.push({ data: { id: `k${c.id}`, source: `c${center.id}`, target: id, color: css("var(--fg-2)"), cited: c.status === "cited" } });
      });
      // Tier 2: around their tier-1 supplier, further out.
      const t2by: Record<number, any[]> = {};
      for (const t of tier2) (t2by[t.via_id] ??= []).push(t);
      for (const [via, list] of Object.entries(t2by)) {
        const parent = els.find((x) => x.data.id === `s${via}`);
        if (!parent) continue;
        const { x: px, y: py } = parent.position;
        const base = Math.atan2(py, px);
        list.slice(0, 12).forEach((t, i) => {
          const id = `s${t.entity_id}`;
          const ang = base + (i - (Math.min(list.length, 12) - 1) / 2) * 0.09;
          const r = Math.hypot(px, py) + 170;
          if (!seen.has(id)) {
            seen.add(id);
            els.push({ data: { id, label: t.name, eid: t.entity_id, color: css("var(--line-3)"), hollow: !t.in_universe, kind: "t2", size: 11 },
                       position: { x: Math.cos(ang) * r, y: Math.sin(ang) * r } });
          }
          els.push({ data: { id: `t${via}-${t.entity_id}`, source: id, target: `s${via}`, color: css("var(--line-2)"), cited: t.status === "cited" } });
        });
      }
      cy = cytoscape({
        container: ref.current, elements: els, layout: { name: "preset", fit: true, padding: 30 } as any,
        wheelSensitivity: 0.3, minZoom: 0.15, maxZoom: 3,
        style: [
          { selector: "node", style: { width: "data(size)", height: "data(size)", "background-color": "data(color)", "border-width": 1.5,
              "border-color": "data(color)", label: "data(label)", "font-size": 8, color: css("var(--fg-2)"), "text-valign": "bottom",
              "text-margin-y": 3, "text-max-width": "90px", "text-wrap": "ellipsis", "min-zoomed-font-size": 7 } as any },
          { selector: "node[?hollow]", style: { "background-color": css("var(--panel)"), "border-width": 2 } as any },
          { selector: "node[kind = 'center']", style: { width: 70, height: 70, "background-color": css("var(--accent)"), "border-color": css("var(--fg)"),
              "border-width": 3, "font-size": 14, "font-weight": 700, color: css("var(--fg)"), "background-image": `${API}/logo/entity/${center.id}`,
              "background-fit": "contain", "background-width": "70%", "background-height": "70%" } as any },
          { selector: "edge", style: { width: 0.8, "line-color": "data(color)", opacity: 0.45, "curve-style": "straight" } as any },
          { selector: "edge[?cited]", style: { "line-style": "dashed", opacity: 0.3 } as any },
          { selector: ".faded", style: { opacity: 0.06 } as any },
          { selector: "node:selected", style: { "border-color": css("var(--accent)"), "border-width": 4 } as any },
        ],
      });
      cy.on("mouseover", "node", (ev: any) => cy.elements().not(ev.target.closedNeighborhood()).addClass("faded"));
      cy.on("mouseout", "node", () => cy.elements().removeClass("faded"));
      cy.on("tap", "node", (ev: any) => { const id = ev.target.data("eid"); if (id && id !== center.id) onPick(id); });
    })();
    return () => { cancelled = true; cy?.destroy(); };
  }, [center.id, center.name, suppliers, customers, tier2]); // eslint-disable-line react-hooks/exhaustive-deps
  return <div ref={ref} style={{ height }} className="w-full border border-line-2 bg-panel" role="img" aria-label={`${center.name} supply web`} />;
}
