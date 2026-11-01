import { S } from "@/lib/site";

const COLORS: Record<string, string> = {
  "Raw materials & ingredients": "var(--s4)", Packaging: "var(--s1)", "Co-manufacturing": "var(--s2)", "Components & parts": "var(--s7)",
  "Equipment & technology": "var(--s5)", "Logistics & distribution": "var(--s3)", "Energy & utilities": "var(--s6)",
  "Services & marketing": "var(--s8)", "Licensing & IP": "var(--muted)", Customers: "var(--fg)", Other: "var(--line-3)",
};

/** Radial supply web: the company in the centre, its researched suppliers around it by category (static SVG). */
export function SupplyWeb({ ticker = "HSY", size = 520, labels = 14 }: { ticker?: "PEP" | "HSY"; size?: number; labels?: number }) {
  const w = S.supply[ticker];
  const sup = (w.suppliers as any[]);
  const cats = [...new Set(sup.map((s) => s.category ?? "Other"))];
  const ordered = cats.flatMap((c) => sup.filter((s) => (s.category ?? "Other") === c));
  const c = size / 2, R = size * 0.36;
  const pts = ordered.map((s, i) => {
    const a = (i / ordered.length) * Math.PI * 2 - Math.PI / 2;
    const r = R + (i % 3) * size * 0.035;
    return { ...s, x: c + Math.cos(a) * r, y: c + Math.sin(a) * r, a };
  });
  const labelled = new Set(pts.filter((p) => p.listed || p.importance === "major").slice(0, labels).map((p) => p.name));
  return (
    <figure aria-label={`${w.name} supply web: ${w.total} researched suppliers`}>
      <svg viewBox={`0 0 ${size} ${size}`} className="h-auto w-full" role="img">
        <title>{`${w.name}: ${w.total} suppliers and customers researched, ${w.verified} verified`}</title>
        {pts.map((p, i) => <line key={`l${i}`} className="sw-line" style={{ ["--i" as any]: i }} x1={c} y1={c} x2={p.x} y2={p.y} stroke={COLORS[p.category] ?? "var(--line-3)"} strokeWidth=".8"
          opacity={p.status === "verified" ? .45 : .2} strokeDasharray={p.status === "verified" ? undefined : "3 3"} />)}
        {pts.map((p, i) => (
          <g key={`n${i}`} className="sw-node" style={{ ["--i" as any]: i }}>
            <circle cx={p.x} cy={p.y} r={p.importance === "major" || p.importance === "sole" ? 6 : 4}
              fill={p.listed ? COLORS[p.category] ?? "var(--line-3)" : "var(--panel)"} stroke={COLORS[p.category] ?? "var(--line-3)"} strokeWidth="1.6" />
            {labelled.has(p.name) && (
              <text x={p.x + Math.cos(p.a) * 10} y={p.y + Math.sin(p.a) * 10 + 3} fontSize="10" fill="var(--fg-2)"
                textAnchor={Math.cos(p.a) > 0.2 ? "start" : Math.cos(p.a) < -0.2 ? "end" : "middle"}>{p.name.length > 22 ? p.name.slice(0, 21) + "…" : p.name}</text>)}
          </g>))}
        <circle cx={c} cy={c} r={size * 0.075} fill="var(--accent)" />
        <text x={c} y={c + 6} textAnchor="middle" fontSize="18" fill="#fff" fontFamily="var(--font-serif-display), Georgia, serif">{w.ticker}</text>
      </svg>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-2xs text-fg-2">
        {(w.categories as any[]).slice(0, 6).map((k) => <span key={k.category}><span className="mr-1 inline-block h-2 w-2" style={{ background: COLORS[k.category] }} />{k.category} {k.n}</span>)}
        <span className="text-muted">· hollow = private · dashed = cited, not opened</span>
      </figcaption>
    </figure>
  );
}

/** A few supplier rows with their receipts. */
export function SupplierRows({ ticker = "HSY", rows = 6 }: { ticker?: "PEP" | "HSY"; rows?: number }) {
  const w = S.supply[ticker];
  return (
    <table className="w-full text-sm">
      <thead><tr className="border-b-2 border-b-fg text-left text-2xs uppercase tracking-[.08em] text-muted">
        <th className="py-1.5 font-semibold">Supplier</th><th className="font-semibold">What</th><th className="font-semibold">Receipt</th></tr></thead>
      <tbody>{(w.suppliers as any[]).filter((s) => s.receipt).slice(0, rows).map((s) => (
        <tr key={s.name} className="border-b border-line align-top">
          <td className="py-1.5 font-semibold">{s.name}<span className="block text-2xs font-normal text-muted">{s.country ?? ""}{s.listed ? "" : " · private"}</span></td>
          <td className="pr-3 text-fg-2">{s.what}</td>
          <td><a href={s.receipt} rel="nofollow noopener" target="_blank" className="receipt">{s.kind === "supplier_list" ? "own list" : s.kind === "filing" ? "10-K" : "source"}</a></td>
        </tr>))}</tbody>
    </table>
  );
}
