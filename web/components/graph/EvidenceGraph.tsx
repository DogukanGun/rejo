"use client";

import { useEffect, useRef, useState } from "react";
import { capi } from "@/lib/api";
import { usePeek } from "@/components/shell/Shell";

const KIND_STYLE: Record<string, { shape: string; color: string; size: number }> = {
  thesis: { shape: "round-rectangle", color: "var(--fg)", size: 34 },
  step: { shape: "round-rectangle", color: "var(--s7)", size: 22 },
  claim: { shape: "ellipse", color: "var(--s1)", size: 16 },
  entity: { shape: "diamond", color: "var(--s3)", size: 18 },
  source: { shape: "round-tag", color: "var(--muted)", size: 14 },
  falsifier: { shape: "triangle", color: "var(--serious)", size: 20 },
};

let fcoseRegistered = false;

function cssVar(v: string): string {
  if (!v.startsWith("var(")) return v;
  return getComputedStyle(document.documentElement).getPropertyValue(v.slice(4, -1)).trim() || "#888";
}

/** Thesis -> mechanism steps -> claims -> entities/sources; falsifiers -> entities; triggering claims in red. */
export function EvidenceGraph({ thesisId }: { thesisId: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string>("");
  const { open: peek } = usePeek();

  useEffect(() => {
    let cy: any;
    let cancelled = false;
    (async () => {
      const [{ default: cytoscape }, { default: fcose }, g] = await Promise.all([
        import("cytoscape"), import("cytoscape-fcose"), capi(`/theses/${thesisId}/graph`)]);
      if (cancelled || !ref.current) return;
      if (!fcoseRegistered) { cytoscape.use(fcose); fcoseRegistered = true; }  // registering twice throws
      const roleColor: Record<string, string> = { support: cssVar("var(--good)"), counter: cssVar("var(--critical)"), event: cssVar("var(--warn)") };
      cy = cytoscape({
        container: ref.current,
        elements: [
          ...g.nodes.map((n: any) => ({ data: { ...n, label: n.label } })),
          ...g.edges.map((e: any) => ({ data: e })),
        ],
        style: [
          { selector: "node", style: {
            label: "data(label)", "font-size": 9, color: cssVar("var(--fg-2)"), "text-wrap": "ellipsis", "text-max-width": "140px",
            "text-valign": "bottom", "text-margin-y": 3,
            shape: (n: any) => KIND_STYLE[n.data("kind")]?.shape ?? "ellipse",
            "background-color": (n: any) => n.data("kind") === "claim" ? (roleColor[n.data("role")] ?? cssVar("var(--s1)")) : cssVar(KIND_STYLE[n.data("kind")]?.color ?? "var(--muted)"),
            width: (n: any) => n.data("kind") === "claim" ? 10 + ((n.data("score") ?? 50) - 40) / 3 : KIND_STYLE[n.data("kind")]?.size ?? 14,
            height: (n: any) => n.data("kind") === "claim" ? 10 + ((n.data("score") ?? 50) - 40) / 3 : KIND_STYLE[n.data("kind")]?.size ?? 14,
            "border-width": 2, "border-color": cssVar("var(--panel)"),
          } as any },
          { selector: "node[kind = 'thesis']", style: { "font-size": 11, color: cssVar("var(--fg)"), "font-weight": "bold" } as any },
          { selector: "edge", style: { width: 1, "line-color": cssVar("var(--line)"), "curve-style": "bezier",
            "target-arrow-shape": "triangle", "target-arrow-color": cssVar("var(--line)"), "arrow-scale": 0.6 } as any },
          { selector: "edge[kind = 'counters'], edge[kind = 'threatens']", style: { "line-color": cssVar("var(--critical)"), "target-arrow-color": cssVar("var(--critical)"), "line-style": "dashed" } as any },
          { selector: "edge[kind = 'triggers']", style: { width: 2.5, "line-color": cssVar("var(--critical)"), "target-arrow-color": cssVar("var(--critical)") } as any },
          { selector: "edge[kind = 'supports'], edge[kind = 'because']", style: { "line-color": cssVar("var(--good)"), "target-arrow-color": cssVar("var(--good)"), opacity: 0.7 } as any },
          { selector: ".faded", style: { opacity: 0.12 } as any },
        ],
        layout: { name: "fcose", animate: false, nodeRepulsion: 9000, idealEdgeLength: 70, randomize: true } as any,
        wheelSensitivity: 0.3,
      });
      cy.on("tap", "node", (ev: any) => {
        const d = ev.target.data();
        if (d.kind === "claim") peek(`claim:${d.ref}`);
        else if (d.kind === "entity") peek(`entity:${d.ref}`);
        else if (d.kind === "source") peek(`source:${d.ref}`);
        setInfo(d.text ?? d.label);
      });
      cy.on("mouseover", "node", (ev: any) => {
        const nb = ev.target.closedNeighborhood();
        cy.elements().not(nb).addClass("faded");
      });
      cy.on("mouseout", "node", () => cy.elements().removeClass("faded"));
    })().catch((e) => setErr(String(e)));
    return () => { cancelled = true; cy?.destroy(); };
  }, [thesisId]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="relative">
      <div className="mb-2 flex flex-wrap gap-3 text-2xs text-fg-2">
        {[["thesis", "thesis"], ["step", "mechanism step"], ["claim", "claim (green support, red counter, size = score)"],
          ["entity", "entity"], ["source", "source"], ["falsifier", "falsifier"]].map(([k, l]) => (
          <span key={k}><span className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: KIND_STYLE[k].color }} />{l}</span>))}
        <span>dashed red = counters/threatens · thick red = falsifier triggered</span>
      </div>
      {err ? <p className="text-[var(--critical)]">{err}</p> :
        <div ref={ref} className="h-[620px] w-full rounded border border-line bg-bg" role="img" aria-label="Thesis evidence graph" />}
      {info && <p className="mt-2 text-xs text-fg-2">{info}</p>}
    </div>
  );
}
