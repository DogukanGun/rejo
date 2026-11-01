"use client";

import { useState } from "react";

/** One series over time (small multiple): 2px line, >=8px markers, crosshair + tooltip on hover. */
export function LineSmall({ points, label, unit, width = 260, height = 90, fmt, onPick }:
  { points: { as_of: string; value: number; claim_id?: number; text?: string }[]; label: string; unit?: string | null;
    width?: number; height?: number; fmt?: (v: number) => string; onPick?: (claimId: number) => void }) {
  const [hover, setHover] = useState<number | null>(null);
  if (!points.length) return null;
  const t = points.map((p) => new Date(p.as_of).getTime());
  const t0 = Math.min(...t), t1 = Math.max(...t, t0 + 86400000);
  const vs = points.map((p) => p.value);
  let lo = Math.min(...vs), hi = Math.max(...vs);
  if (lo === hi) { lo -= Math.abs(lo) * 0.1 || 1; hi += Math.abs(hi) * 0.1 || 1; }
  const px = 6, py = 8;
  const X = (ti: number) => px + ((ti - t0) / (t1 - t0)) * (width - 2 * px);
  const Y = (v: number) => height - py - ((v - lo) / (hi - lo)) * (height - 2 * py);
  const f = fmt ?? ((v: number) => (Math.abs(v) >= 1000 ? v.toExponential(2) : String(+v.toFixed(3))));
  const d = points.map((p, i) => `${i ? "L" : "M"}${X(t[i]).toFixed(1)},${Y(p.value).toFixed(1)}`).join(" ");
  return (
    <div className="relative">
      <svg width={width} height={height} role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
        <line x1={px} x2={width - px} y1={height - py} y2={height - py} stroke="var(--grid)" />
        <path d={d} fill="none" stroke="var(--s1)" strokeWidth={2} strokeLinejoin="round" />
        {hover !== null && <line x1={X(t[hover])} x2={X(t[hover])} y1={0} y2={height} stroke="var(--line)" />}
        {points.map((p, i) => (
          <g key={i} onMouseEnter={() => setHover(i)} onClick={() => p.claim_id && onPick?.(p.claim_id)} className={p.claim_id ? "cursor-pointer" : ""}>
            <circle cx={X(t[i])} cy={Y(p.value)} r={10} fill="transparent" />
            <circle cx={X(t[i])} cy={Y(p.value)} r={hover === i ? 4.5 : 3} fill="var(--s1)" stroke="var(--panel)" strokeWidth={2} />
          </g>
        ))}
      </svg>
      <div className="num flex justify-between text-[10px] text-muted" style={{ width }}>
        <span>{f(points[points.length - 1].value)}{unit ? ` ${unit}` : ""} latest</span><span>{points.length} readings</span>
      </div>
      {hover !== null && (
        <div className="pointer-events-none absolute left-0 top-0 z-10 max-w-[260px] rounded border border-line bg-panel-2 px-2 py-1 text-2xs">
          <div className="num text-fg">{points[hover].as_of.slice(0, 10)} · {f(points[hover].value)}{unit ? ` ${unit}` : ""}</div>
          {points[hover].text && <div className="line-clamp-3 text-fg-2">{points[hover].text}</div>}
        </div>
      )}
    </div>
  );
}
