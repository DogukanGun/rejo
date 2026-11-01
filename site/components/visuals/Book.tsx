import { S } from "@/lib/site";

const W = (v: number) => `${(v * 100).toFixed(0)}%`;

/** Book X-ray on a demo book: what several positions lean on, long vs short, and where the suppliers are. */
export function BookXray({ rows = 6 }: { rows?: number }) {
  const b = S.book;
  const top = b.drivers[0];
  const max = Math.max(...(b.drivers as any[]).map((d) => Math.max(d.long, d.short)));
  return (
    <figure className="border border-line-2 bg-panel" aria-label="Book X-ray on a demo long/short book">
      <div className="flex items-center gap-2 border-b-2 border-b-fg px-4 py-2.5"><span className="kicker">Book x-ray</span>
        <span className="text-2xs text-muted">· demo book · {b.positions.length} positions</span></div>
      <div className="px-4 pt-3">
        <div className="headline text-[21px] leading-tight">{W(top.long)} of the longs lean on <em>{top.name}</em>, {W(top.short)} of the shorts</div>
        <div className="mt-1 text-2xs text-fg-2">through {top.through.join(", ")}</div>
        <div className="mt-2 flex flex-wrap gap-1 text-2xs">{(b.positions as any[]).map((p) => (
          <span key={p.ticker} className={`mono rounded-sm border px-1 ${p.side === "long" ? "border-[color-mix(in_srgb,var(--up)_40%,transparent)] text-up" : "border-[color-mix(in_srgb,var(--down)_40%,transparent)] text-down"}`}>
            {p.side === "long" ? "L" : "S"} {p.ticker} {p.weight}%</span>))}</div>
      </div>
      <table className="mt-2 w-full text-xs">
        <thead><tr className="text-left text-2xs uppercase tracking-[.08em] text-muted"><th className="px-4 py-1 font-semibold">Hidden driver</th>
          <th className="w-[38%] font-semibold">Longs ▬ / shorts ▬</th><th className="pr-4 text-right font-semibold">Net</th></tr></thead>
        <tbody>{(b.drivers as any[]).slice(0, rows).map((d, i) => (
          <tr key={d.name} className="border-t border-line">
            <td className="px-4 py-1.5 font-semibold">{d.name}{d.private && <span className="ml-1 font-normal text-muted">private</span>}</td>
            <td><div className="flex h-3 gap-px"><span className="anim-grow block h-3 bg-up" style={{ width: `${(d.long / max) * 50}%`, animationDelay: `${i * 80}ms` }} />
              <span className="anim-grow block h-3 bg-down" style={{ width: `${(d.short / max) * 50}%`, animationDelay: `${i * 80 + 60}ms` }} /></div></td>
            <td className={`num pr-4 text-right font-bold ${d.net > 0 ? "text-up" : "text-down"}`}>{d.net > 0 ? "+" : ""}{W(d.net)}</td>
          </tr>))}</tbody>
      </table>
      <div className="border-t border-line px-4 py-2.5 text-2xs text-fg-2">
        <span className="kicker quiet mr-2">Supplier geography, longs</span>
        {(b.countries as any[]).slice(0, 5).map((c) => <span key={c.country} className="mr-3">{c.country} <b className="num text-fg">{W(c.long)}</b></span>)}
      </div>
    </figure>
  );
}
