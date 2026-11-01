import { S, clean, money, pct } from "@/lib/site";

/** A thesis: probability path drawn from its real belief updates, pillars and kill facts. */
export function ThesisCard() {
  const t = S.thesis;
  const pts = [{ p: t.p_prior }, ...(t.timeline as any[])].map((x) => x.p as number);
  const w = 360, h = 90;
  const lo = Math.min(...pts) - 0.05, hi = Math.max(...pts) + 0.05;
  const xy = pts.map((p, i) => [(i / Math.max(1, pts.length - 1)) * w, h - ((p - lo) / (hi - lo)) * h]);
  return (
    <figure className="border border-line-2 bg-panel" aria-label={`Thesis: ${t.title}`}>
      <div className="flex items-center gap-2 border-b-2 border-b-fg px-4 py-2.5"><span className="kicker">Living thesis</span>
        <span className="text-2xs text-muted">· {t.stance} · horizon {t.horizon}</span>
        <span className="headline num ml-auto text-2xl">{Math.round(t.p * 100)}%</span></div>
      <div className="px-4 pt-3">
        <div className="headline text-[21px] leading-tight">{t.title}</div>
        <svg viewBox={`0 -6 ${w} ${h + 12}`} className="mt-2 h-24 w-full" aria-hidden>
          <polyline points={xy.map((p) => p.join(",")).join(" ")} fill="none" stroke="var(--accent)" strokeWidth="2" />
          {xy.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="3" fill={i === 0 ? "var(--fg)" : "var(--accent)"} />)}
        </svg>
        <div className="text-2xs text-muted">Each step is one new piece of evidence judged against a pillar; the arithmetic is fixed, the evidence is cited.</div>
      </div>
      <div className="mt-2 border-t border-line px-4 py-2.5">
        <div className="kicker quiet mb-1">Pillars</div>
        <ul className="space-y-1 text-xs">{(t.pillars as any[]).slice(0, 3).map((p) => (
          <li key={p.text} className="flex gap-2"><span className="num w-9 shrink-0 font-bold">{Math.round(p.p * 100)}%</span><span className="text-fg-2">{p.text}</span></li>))}</ul>
        {(t.kill_facts as any[]).length > 0 && <>
          <div className="kicker quiet mb-1 mt-2.5">Kill fact</div>
          <p className="text-xs text-fg-2">{t.kill_facts[0].description}</p></>}
      </div>
    </figure>
  );
}

/** Chain-implied revenue vs consensus, with the drivers that make the estimate. */
export function ChannelCard() {
  const c = S.channel;
  const vals = [c.lo, c.hi, c.implied, c.consensus, c.base];
  const min = Math.min(...vals), max = Math.max(...vals), pad = (max - min) * 0.15;
  const x = (v: number) => ((v - (min - pad)) / (max - min + 2 * pad)) * 100;
  return (
    <figure className="border border-line-2 bg-panel" aria-label={`Channel check: ${c.name}`}>
      <div className="flex items-center gap-2 border-b-2 border-b-fg px-4 py-2.5"><span className="kicker">Channel check</span>
        <span className="text-2xs text-muted">· {c.name} · {c.quarter}</span>
        <span className={`num ml-auto text-sm font-bold ${c.gap < 0 ? "text-down" : "text-up"}`}>{pct(c.gap)} vs consensus</span></div>
      <div className="px-4 pt-3">
        <div className="flex flex-wrap gap-x-8 gap-y-1">
          <div><div className="text-2xs text-muted">Chain-implied revenue</div><div className="headline num text-4xl">{money(c.implied)}</div></div>
          <div><div className="text-2xs text-muted">Consensus</div><div className="headline num text-3xl text-fg-2">{money(c.consensus)}</div></div>
        </div>
        <div className="relative mt-5 h-9" aria-hidden>
          <div className="absolute inset-x-0 top-4 h-px bg-line-2" />
          <div className="absolute top-2.5 h-3 bg-accent-soft" style={{ left: `${x(c.lo)}%`, width: `${x(c.hi) - x(c.lo)}%` }} />
          <div className="absolute top-1 h-6 w-[3px] bg-accent" style={{ left: `${x(c.implied)}%` }} />
          <div className="absolute top-1 h-6 w-[2px] bg-fg" style={{ left: `${x(c.consensus)}%` }} />
          <span className="absolute top-7 -translate-x-1/2 text-2xs text-accent-ink" style={{ left: `${x(c.implied)}%` }}>chain</span>
          <span className="absolute top-7 -translate-x-1/2 text-2xs" style={{ left: `${x(c.consensus)}%` }}>consensus</span>
        </div>
      </div>
      <table className="mt-4 w-full text-xs"><tbody>{(c.drivers as any[]).slice(0, 4).map((d) => (
        <tr key={d.label} className="border-t border-line"><td className="px-4 py-1.5">{d.label}</td>
          <td className="num text-right">{pct(d.driver_growth, 0)} YoY</td><td className="num pr-4 text-right text-muted">lag {d.lag}q</td></tr>))}</tbody></table>
      <div className="border-t border-line px-4 py-2 text-2xs text-fg-2">Backtest: closer than the naive forecast in {Math.round((c.backtest.beats_naive ?? 0) * 100)}% of {c.backtest.n} past quarters, measured out of sample.</div>
    </figure>
  );
}

/** Earnings prep sheet: the real bar and what to listen for. */
export function EarningsCard() {
  const e = S.earnings;
  return (
    <figure className="border border-line-2 bg-panel" aria-label={`Earnings prep: ${e.name}`}>
      <div className="flex items-center gap-2 border-b-2 border-b-fg px-4 py-2.5"><span className="kicker">Earnings prep</span>
        <span className="text-2xs text-muted">· {e.name} · reports {e.report_date}</span></div>
      <div className="px-4 py-3">
        <p className="dek !text-[17px] !text-fg">{clean(e.bar).split(". ").slice(0, 2).join(". ")}.</p>
        <ol className="mt-3 space-y-2">{(e.listen_for as any[]).slice(0, 3).map((l, i) => (
          <li key={i} className="flex gap-2.5 text-xs"><span className="headline num text-xl text-accent-ink">{i + 1}</span>
            <span><b>{clean(l.item)}</b><span className="block text-fg-2">{clean(l.why)}</span></span></li>))}</ol>
      </div>
    </figure>
  );
}

/** A living note headline and the value chain of one industry. */
export function NoteAndLens() {
  const n = S.note;
  const ind = (S.industries as any[]).find((i) => i.slug === "pharma-biotech") ?? S.industries[0];
  return (
    <div className="space-y-5">
      {n?.headline && (
        <figure className="border border-line-2 bg-panel px-4 py-3" aria-label="Living note">
          <div className="kicker">Living note · {n.a} → {n.b}</div>
          <p className="dek mt-1.5 border-l-[3px] border-accent pl-3 !text-[18px] !text-fg">{n.headline}</p>
          <p className="mt-1.5 text-2xs text-muted">Rewritten within the hour when new evidence lands; every sentence carries a receipt; every version is kept.</p>
        </figure>)}
      <figure className="border border-line-2 bg-panel px-4 py-3" aria-label={`${ind.name} value chain`}>
        <div className="kicker">Industry lens · {ind.name}</div>
        <div className="mt-2 grid gap-px overflow-hidden bg-line" style={{ gridTemplateColumns: `repeat(${Math.min(ind.stages.length, 6)}, minmax(0,1fr))` }}>
          {(ind.stages as string[]).slice(0, 6).map((st) => (
            <div key={st} className="bg-panel p-2"><div className="text-2xs font-bold">{st}</div>
              <div className="mt-1 space-y-0.5 text-2xs text-fg-2">{(ind.by_stage[st] ?? []).slice(0, 3).map((c: string) => <div key={c} className="truncate">{c}</div>)}</div></div>))}
        </div>
        <div className="mt-2 text-2xs text-fg-2">Measured in: {ind.kpis.join(", ")}</div>
      </figure>
    </div>
  );
}
