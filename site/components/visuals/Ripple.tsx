import { S, pct } from "@/lib/site";

const CLASS: Record<string, string> = {
  customer: "customer", supplier: "supplier", peer: "competitor", shares_customer: "same customers",
  shares_supplier: "same suppliers", "supplier.supplier": "supplier's supplier", "customer.customer": "customer's customer",
};

/** Hero: one real event spreading to the listed names it reached. A pure CSS/SVG loop (no script): the source pulses,
 *  each link draws outward, each name lights up with what the link implies, then the cycle fades and starts again. */
export function Ripple() {
  const t = S.transmission;
  const ev = t.event;
  const imp = (t.impacts as any[]).slice(0, 8);
  const W = 600, c = W / 2, R = 220;
  const nodes = imp.map((i, k) => {
    const a = (k / imp.length) * Math.PI * 2 - Math.PI / 2 + 0.2;
    return { ...i, x: c + Math.cos(a) * R, y: c + Math.sin(a) * R * 0.86, a, d: 0.5 + k * 0.22 };
  });
  return (
    <figure className="relative" aria-label={`${ev.source} fell ${pct(ev.shock)} vs its sector; rejo traced the move to ${imp.length} linked listed names`}>
      <svg viewBox={`0 0 ${W} ${W}`} className="h-auto w-full overflow-visible" role="img">
        <title>{ev.title}</title>
        <defs>
          <radialGradient id="rp-glow"><stop offset="0" stopColor="var(--accent)" stopOpacity=".28" /><stop offset="1" stopColor="var(--accent)" stopOpacity="0" /></radialGradient>
        </defs>
        <circle cx={c} cy={c} r={R * 1.15} fill="url(#rp-glow)" className="rp-breathe" />
        {[0, 1, 2].map((k) => <circle key={k} cx={c} cy={c} r={R * 0.9} fill="none" stroke="var(--accent)" strokeWidth="1.2"
          className="rp-ring" style={{ animationDelay: `${k * 1.1}s` }} />)}
        {nodes.map((n, k) => (
          <g key={`e${k}`}>
            <line x1={c} y1={c} x2={n.x} y2={n.y} stroke="var(--line-3)" strokeWidth="1" opacity=".35" />
            <line x1={c} y1={c} x2={n.x} y2={n.y} stroke="var(--accent)" strokeWidth="2" pathLength={1} className="rp-edge" style={{ animationDelay: `${n.d}s` }} />
          </g>))}
        {nodes.map((n, k) => {
          const right = Math.cos(n.a) >= 0;
          const lx = n.x + (right ? 14 : -14);
          return (
            <g key={`n${k}`} className="rp-node" style={{ animationDelay: `${n.d + 0.45}s` }}>
              <circle cx={n.x} cy={n.y} r="16" fill="var(--accent-soft)" className="rp-halo" />
              <circle cx={n.x} cy={n.y} r="7" fill="var(--panel)" stroke="var(--fg)" strokeWidth="2" />
              <text x={lx} y={n.y - 3} fontSize="15" fontWeight="700" fill="var(--fg)" textAnchor={right ? "start" : "end"} fontFamily="var(--font-jet), monospace">{n.ticker}</text>
              <text x={lx} y={n.y + 14} fontSize="11.5" fill="var(--fg-2)" textAnchor={right ? "start" : "end"}>
                {CLASS[n.link_class] ?? n.link_class} · <tspan fill="var(--accent-ink)" fontWeight="700">{pct(n.expected, 1)}</tspan></text>
            </g>);
        })}
        <circle cx={c} cy={c} r="46" fill="var(--accent)" className="rp-core" />
        <text x={c} y={c - 2} textAnchor="middle" fontSize="20" fontWeight="700" fill="#fff" fontFamily="var(--font-jet), monospace">{ev.source_ticker}</text>
        <text x={c} y={c + 18} textAnchor="middle" fontSize="13" fill="#fff" opacity=".9">{pct(ev.shock)}</text>
      </svg>
      <figcaption className="mx-auto -mt-2 max-w-[440px] text-center text-xs text-muted">
        Real event, {ev.day}: {ev.title}. Each name shows what its link implied.
      </figcaption>
    </figure>
  );
}
