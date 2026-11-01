import Link from "next/link";
import { S, clean } from "@/lib/site";

const STANCE: Record<string, string> = { long: "Long", short: "Short", neutral: "Neutral" };

/** Example theses from the desk: stance, probability now vs when written, the evidence path (draws on scroll), the
 *  strongest pillar and the first kill fact. */
export function ThesisGrid() {
  const ts = (S.theses ?? []) as any[];
  return (
    <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {ts.map((t, i) => {
        const path = (t.path as (number | null)[]).filter((x): x is number => x != null);
        const pts = path.length > 1 ? path : [path[0] ?? t.p, t.p];
        const lo = Math.min(...pts) - 0.03, hi = Math.max(...pts) + 0.03, w = 240, h = 56;
        const xy = pts.map((p, k) => `${((k / (pts.length - 1)) * w).toFixed(1)},${(h - ((p - lo) / (hi - lo || 1)) * h).toFixed(1)}`).join(" ");
        const d = t.p - (t.p_prior ?? t.p);
        const top = [...(t.pillars ?? [])].sort((a: any, b: any) => (b.p ?? 0) - (a.p ?? 0))[0];
        const tone = t.stance === "short" ? "text-down border-[color-mix(in_srgb,var(--down)_45%,transparent)]"
          : t.stance === "long" ? "text-up border-[color-mix(in_srgb,var(--up)_45%,transparent)]" : "text-muted border-line-2";
        return (
          <Link key={t.id} href={`/theses/${t.id}/`} className="lift reveal group flex flex-col border border-line-2 bg-panel p-5" style={{ ["--d" as any]: `${i * 70}ms` }}>
            <div className="flex items-center gap-2">
              <span className={`rounded-sm border px-1.5 py-0.5 text-2xs font-bold uppercase tracking-wider ${tone}`}>{STANCE[t.stance] ?? t.stance}</span>
              {t.horizon && <span className="text-2xs text-muted">{t.horizon}</span>}
              <span className="headline num ml-auto text-[34px] leading-none">{Math.round(t.p * 100)}%</span>
              <span className="text-accent-ink opacity-0 transition-opacity group-hover:opacity-100" aria-hidden>→</span>
            </div>
            <h3 className="headline mt-3 text-[22px] leading-tight">{clean(t.title)}</h3>
            <svg viewBox={`-4 -4 ${w + 8} ${h + 8}`} className="mt-3 h-14 w-full" aria-hidden>
              <polyline points={xy} fill="none" stroke="var(--accent)" strokeWidth="2.2" strokeLinejoin="round" pathLength={1} className="spark" />
              <circle cx={w} cy={h - ((t.p - lo) / (hi - lo || 1)) * h} r="3.5" fill="var(--accent)" className="spark-dot" />
            </svg>
            <div className="num text-2xs text-muted">
              {Math.round((t.p_prior ?? t.p) * 100)}% when written → {Math.round(t.p * 100)}% now
              {Math.abs(d) >= 0.005 && <b className={d > 0 ? "text-up" : "text-down"}> ({d > 0 ? "+" : ""}{Math.round(d * 100)} pts)</b>}
              {" · "}{t.updates} updates · {t.claims} cited claims
            </div>
            {top && (
              <p className="mt-3 border-t border-line pt-2 text-[13.5px] text-fg-2"><b className="num mr-1.5 text-fg">{Math.round((top.p ?? 0) * 100)}%</b>{clean(top.text)}</p>)}
            {t.kill && (
              <p className="mt-auto pt-3 text-[13px] text-fg-2"><span className="mr-1.5 text-2xs font-bold uppercase tracking-wider text-down">Kill fact</span>{clean(t.kill)}</p>)}
          </Link>);
      })}
    </div>
  );
}
