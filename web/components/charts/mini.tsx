"use client";

/* Mini charts (inline SVG), 
   adapted to rejo's real data: dated series, optional kill threshold, clickable claim markers. */

import { useRef, useState } from "react";

export type PricePoint = { date: string; close: number; volume?: number };
export type Marker = { date: string; id: number; label: string; tone?: "act" | "investigate" | "event" };

/** Price line with an optional dashed kill/threshold rule, volume band, crosshair readout, claim markers. */
export function PriceLineChart({ points, threshold, thresholdLabel, markers = [], height = 220, width = 900, onMarker, money = true }: {
  points: PricePoint[]; threshold?: number | null; thresholdLabel?: string; markers?: Marker[]; height?: number; width?: number;
  onMarker?: (id: number) => void; money?: boolean;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  if (points.length < 2) return <div className="py-8 text-center text-sm text-muted">No price history.</div>;
  const w = width, h = height, padL = 52, padR = 16, padT = 16, padB = 26;
  const vols = points.map((p) => p.volume ?? 0);
  const hasVol = vols.some((v) => v > 0);
  const inner = h - padT - padB;
  const volH = hasVol ? Math.round(inner * 0.2) : 0;
  const plotH = inner - volH - (hasVol ? 6 : 0);
  const plotW = w - padL - padR;
  const closes = points.map((p) => p.close);
  const lo0 = Math.min(...closes, threshold ?? Infinity), hi0 = Math.max(...closes, threshold ?? -Infinity);
  const padV = (hi0 - lo0) * 0.06 || 1;
  const lo = lo0 - padV, hi = hi0 + padV;
  const x = (i: number) => padL + (i / (points.length - 1)) * plotW;
  const y = (v: number) => padT + plotH - ((v - lo) / (hi - lo)) * plotH;
  const pts = points.map((p, i) => `${x(i).toFixed(1)},${y(p.close).toFixed(1)}`);
  const ticks = [lo + (hi - lo) * 0.1, (lo + hi) / 2, hi - (hi - lo) * 0.1];
  const fmt = (v: number) => (money ? `$${v >= 100 ? v.toFixed(0) : v.toFixed(2)}` : v >= 100 ? v.toFixed(0) : v.toFixed(2));
  const idxOf = new Map(points.map((p, i) => [p.date.slice(0, 10), i]));
  const nearest = (d: string) => {
    if (idxOf.has(d)) return idxOf.get(d)!;
    const t = new Date(d).getTime();
    let best = -1, bd = Infinity;
    points.forEach((p, i) => { const dd = Math.abs(new Date(p.date).getTime() - t); if (dd < bd) { bd = dd; best = i; } });
    return bd < 4 * 86400000 ? best : -1;
  };
  const volMax = Math.max(1, ...vols);
  const track = (cx: number) => {
    const r = svgRef.current?.getBoundingClientRect();
    if (!r) return;
    const vx = ((cx - r.left) / r.width) * w;
    setHover(Math.min(points.length - 1, Math.max(0, Math.round(((vx - padL) / plotW) * (points.length - 1)))));
  };
  const labels = [0, Math.floor(points.length / 3), Math.floor((2 * points.length) / 3), points.length - 1];
  const flip = hover !== null && x(hover) > w - 120;
  return (
    <svg ref={svgRef} viewBox={`0 0 ${w} ${h}`} className="block w-full" role="img" aria-label="Price history"
      onMouseMove={(e) => track(e.clientX)} onMouseLeave={() => setHover(null)}>
      <defs>
        <linearGradient id="mini-price-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.14" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={padL} x2={w - padR} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
          <text x={padL - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--muted)" className="num">{fmt(t)}</text>
        </g>
      ))}
      <path d={`M${padL},${padT + plotH} L${pts.join(" L")} L${w - padR},${padT + plotH} Z`} fill="url(#mini-price-fill)" />
      <polyline points={pts.join(" ")} fill="none" stroke="var(--accent)" strokeWidth="1.9" strokeLinejoin="round" strokeLinecap="round" />
      {hasVol && points.map((p, i) => {
        const bh = Math.max(1, ((p.volume ?? 0) / volMax) * volH);
        return <rect key={i} x={x(i) - Math.max(1, plotW / points.length * 0.3)} width={Math.max(1.5, plotW / points.length * 0.6)}
          y={padT + plotH + 6 + volH - bh} height={bh} fill="var(--line-2)" opacity={hover === i ? 1 : 0.8} />;
      })}
      {threshold != null && (
        <g>
          <line x1={padL} x2={w - padR} y1={y(threshold)} y2={y(threshold)} stroke="var(--down)" strokeDasharray="5 4" strokeWidth="1.2" />
          {thresholdLabel && <text x={w - padR} y={y(threshold) - 6} textAnchor="end" fontSize="11" fill="var(--down)">{thresholdLabel}</text>}
        </g>
      )}
      {markers.map((m) => {
        const i = nearest(m.date);
        if (i < 0) return null;
        const c = m.tone === "event" ? "var(--down)" : m.tone === "act" ? "var(--accent)" : "var(--accent-line)";
        return (
          <g key={m.id} className="cursor-pointer" onClick={() => onMarker?.(m.id)}>
            <title>{`${m.date.slice(0, 10)} · ${m.label}`}</title>
            <line x1={x(i)} x2={x(i)} y1={y(points[i].close) + 5} y2={padT + plotH} stroke={c} strokeOpacity="0.35" />
            <circle cx={x(i)} cy={y(points[i].close)} r="9" fill="transparent" />
            <circle cx={x(i)} cy={y(points[i].close)} r="4" fill="var(--panel)" stroke={c} strokeWidth="2" />
          </g>
        );
      })}
      {hover !== null && (
        <g pointerEvents="none">
          <line x1={x(hover)} x2={x(hover)} y1={padT} y2={padT + plotH + volH} stroke="var(--line-3)" />
          <circle cx={x(hover)} cy={y(points[hover].close)} r="4.5" fill="var(--accent)" stroke="var(--panel)" strokeWidth="2" />
          <g transform={`translate(${flip ? x(hover) - 108 : x(hover) + 10}, ${Math.max(padT + 2, y(points[hover].close) - 30)})`}>
            <rect width="98" height="36" rx="6" fill="var(--panel)" stroke="var(--line-2)" />
            <text x="49" y="15" textAnchor="middle" fontSize="12.5" fontWeight="650" fill="var(--fg)" className="num">{fmt(points[hover].close)}</text>
            <text x="49" y="28" textAnchor="middle" fontSize="10.5" fill="var(--muted)">{points[hover].date.slice(0, 10)}</text>
          </g>
        </g>
      )}
      {labels.map((i, k) => (
        <text key={i} x={x(i)} y={h - 8} fontSize="11" fill="var(--muted)" textAnchor={k === 0 ? "start" : k === labels.length - 1 ? "end" : "middle"}>
          {points[i].date.slice(0, 10)}
        </text>
      ))}
    </svg>
  );
}

/** ConvictionRing: accent arc on accent-soft track, value in the centre. */
export function ConvictionRing({ value, max = 100, size = 52, label }: { value: number | null | undefined; max?: number; size?: number; label?: string }) {
  const v = value ?? 0;
  const stroke = Math.max(4, size / 10);
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const filled = (Math.min(v, max) / max) * c;
  return (
    <span className="relative inline-flex shrink-0 items-center justify-center" style={{ width: size, height: size }}
      role="img" aria-label={`${label ?? "Confidence"} ${Math.round(v)} of ${max}`}>
      <svg viewBox={`0 0 ${size} ${size}`} width={size} height={size} className="absolute inset-0">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--accent-soft)" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--accent)" strokeWidth={stroke} strokeLinecap="round"
          strokeDasharray={`${filled} ${c - filled}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      <strong className="num relative text-fg" style={{ fontSize: size * 0.3 }}>{value == null ? "—" : Math.round(v)}</strong>
    </span>
  );
}

/** Heatmap tint for a 0..1 value (SensitivityHeatmap ramp). */
export function heat(t: number): { background: string; color: string } {
  const p = Math.round(Math.max(0, Math.min(1, t)) * 100);
  return { background: `color-mix(in srgb, var(--heat-high) ${p}%, var(--heat-low))`, color: p > 55 ? "#fff" : "var(--fg)" };
}

/** dragonflyalpha "causal synthesis": a horizontal chain of steps. */
export function CausalChain({ steps, onStep }: { steps: { text: string; claim_ids?: number[] }[]; onStep?: (i: number) => void }) {
  return (
    <ol className="flex flex-wrap items-stretch gap-y-2">
      {steps.map((s, i) => (
        <li key={i} className="flex items-center">
          <button onClick={() => onStep?.(i)}
            className="max-w-[260px] rounded-lg border border-[var(--accent-line)] bg-accent-soft px-2.5 py-1.5 text-left text-sm leading-snug text-fg hover:border-accent">
            <span className="num mr-1 font-[650] text-accent-ink">{i + 1}</span>{s.text.length > 110 ? s.text.slice(0, 108) + "…" : s.text}
          </button>
          {i < steps.length - 1 && <span className="px-1.5 text-accent-ink" aria-hidden>→</span>}
        </li>
      ))}
    </ol>
  );
}

/** Text with citation chips: claim ids render as clickable [C123] refs (withRefs). */
export function Cited({ text, ids, onRef, active }: { text: string; ids: number[]; onRef: (id: number) => void; active?: number | null }) {
  return (
    <>
      {text}
      {ids.map((id) => (
        <button key={id} type="button" className={`receipt ${active === id ? "active" : ""}`} onClick={() => onRef(id)}
          aria-label={`Open claim ${id}`}>C{id}</button>
      ))}
    </>
  );
}

/** Proximity of a value to a kill threshold, 0 (far) .. 1 (at/through). ProximityScore idea. */
export function proximity(value: number, threshold: number, comparator: string): number {
  if (comparator === "<" || comparator === "<=") return value <= threshold ? 1 : Math.max(0, 1 - (value - threshold) / Math.max(Math.abs(threshold), 1e-9, Math.abs(value)));
  if (comparator === ">" || comparator === ">=") return value >= threshold ? 1 : Math.max(0, 1 - (threshold - value) / Math.max(Math.abs(threshold), 1e-9, Math.abs(value)));
  return 0;
}
