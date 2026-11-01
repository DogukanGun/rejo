"use client";

import { useState } from "react";

/** Daily counts as thin bars (one series, blue); days with act-grade claims get the act step.
 *  Hover readout is a native SVG <title> per bar: it is never clipped by the 28px table rows it lives in. */
export function Sparkline({ values, highlight, width = 120, height = 22, label, days }:
  { values: number[]; highlight?: number[]; width?: number; height?: number; label: string; days?: string[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...values);
  const n = values.length;
  const bw = width / n;
  return (
    <svg width={width} height={height} role="img" aria-label={label} onMouseLeave={() => setHover(null)} className="block">
      {values.map((v, i) => {
        const h = v ? Math.max(2, (v / max) * (height - 2)) : 0;
        const when = days?.[i] ?? `${n - 1 - i}d ago`;
        return (
          <g key={i} onMouseEnter={() => setHover(i)}>
            <title>{`${when}: ${v} claim${v === 1 ? "" : "s"}${highlight?.[i] ? ` (${highlight[i]} act)` : ""}`}</title>
            <rect x={i * bw} y={0} width={bw} height={height} fill="transparent" />
            {v > 0 && <rect x={i * bw + 0.5} y={height - h} width={Math.max(1, bw - 1)} height={h} rx={1}
              fill={highlight && highlight[i] ? "var(--d-act)" : "var(--d-mon)"} opacity={hover === null || hover === i ? 1 : 0.55} />}
          </g>
        );
      })}
      <line x1={0} x2={width} y1={height - 0.5} y2={height - 0.5} stroke="var(--grid)" />
    </svg>
  );
}
