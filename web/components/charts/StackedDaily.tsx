"use client";

import { useState } from "react";

export type Stack = { key: string; label: string; color: string; values: number[] };

/** Stacked daily bars (one y-axis, 2px gaps, legend always shown for >=2 series, hover readout). */
export function StackedDaily({ stacks, days, height = 140, label, budget }:
  { stacks: Stack[]; days: string[]; height?: number; label: string; budget?: { value: number; label: string } }) {
  const [hover, setHover] = useState<number | null>(null);
  const n = days.length;
  const totals = days.map((_, i) => stacks.reduce((a, s) => a + (s.values[i] || 0), 0));
  const max = Math.max(1e-9, ...totals, budget?.value ?? 0) * 1.08;
  const W = 1000, H = height, pad = 18;
  const bw = W / n;
  const y = (v: number) => H - pad - (v / max) * (H - pad - 4);
  const fmt = (v: number) => (v >= 10 || Number.isInteger(v) ? v.toFixed(0) : v.toFixed(v < 1 ? 3 : 2));
  return (
    <div className="relative">
      <div className="mb-1 flex flex-wrap gap-3 text-2xs text-fg-2">
        {stacks.map((s) => <span key={s.key}><span className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}</span>)}
        {budget && <span><span className="mr-1 inline-block h-px w-3 align-middle" style={{ borderTop: "1px dashed var(--fg-2)" }} />{budget.label}</span>}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ height: H }} role="img" aria-label={label} preserveAspectRatio="none"
        onMouseLeave={() => setHover(null)}>
        {[0.5, 1].map((f) => <line key={f} x1={0} x2={W} y1={y(max * f / 1.08)} y2={y(max * f / 1.08)} stroke="var(--grid)" strokeWidth={1} vectorEffect="non-scaling-stroke" />)}
        {days.map((_, i) => {
          let acc = 0;
          return (
            <g key={i} onMouseEnter={() => setHover(i)}>
              <rect x={i * bw} y={0} width={bw} height={H} fill={hover === i ? "var(--panel-2)" : "transparent"} />
              {stacks.map((s) => {
                const v = s.values[i] || 0;
                if (!v) return null;
                const y0 = y(acc), y1 = y(acc + v);
                acc += v;
                return <rect key={s.key} x={i * bw + bw * 0.15} width={bw * 0.7} y={y1} height={Math.max(0.5, y0 - y1 - 1.5)} fill={s.color} />;
              })}
            </g>
          );
        })}
        {budget && <line x1={0} x2={W} y1={y(budget.value)} y2={y(budget.value)} stroke="var(--fg-2)" strokeDasharray="6 4" vectorEffect="non-scaling-stroke" />}
        <line x1={0} x2={W} y1={H - pad} y2={H - pad} stroke="var(--line)" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="num flex justify-between text-[10px] text-muted"><span>{days[0]}</span><span>{days[n - 1]}</span></div>
      {hover !== null && (
        <div className="num pointer-events-none absolute right-0 top-5 z-10 rounded border border-line bg-panel-2 px-2 py-1 text-2xs">
          <div className="text-fg">{days[hover]} · {fmt(totals[hover])}</div>
          {stacks.filter((s) => s.values[hover]).map((s) => (
            <div key={s.key} className="text-fg-2"><span className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label} {fmt(s.values[hover])}</div>
          ))}
        </div>
      )}
    </div>
  );
}
