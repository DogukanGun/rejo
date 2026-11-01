import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { S, clean, crumbs, jsonLd } from "@/lib/site";

export const dynamicParams = false;
export function generateStaticParams() {
  return (S.theses as any[]).map((t) => ({ id: String(t.id) }));
}

const get = (id: string) => (S.theses as any[]).find((t) => String(t.id) === id);
const STANCE: Record<string, string> = { long: "Long", short: "Short", neutral: "Neutral" };
const P = (v?: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const t = get((await params).id);
  if (!t) return {};
  return {
    title: `${clean(t.title)} · example thesis`,
    description: `A live ${STANCE[t.stance]?.toLowerCase() ?? ""} thesis on rejo: ${P(t.p)} now, ${t.updates} evidence updates, ${t.pillars.length} pillars and ${t.kill_facts.length} kill facts, every input cited.`,
    alternates: { canonical: `/theses/${t.id}/` },
  };
}

function PathChart({ t }: { t: any }) {
  const pts = [{ p: t.p_prior, day: "written", direction: 0 }, ...(t.timeline as any[])].filter((x) => x.p != null);
  const W = 760, H = 220, pad = 28;
  const lo = Math.max(0, Math.min(...pts.map((x) => x.p)) - 0.05), hi = Math.min(1, Math.max(...pts.map((x) => x.p)) + 0.05);
  const X = (i: number) => pad + (i / Math.max(1, pts.length - 1)) * (W - pad * 2);
  const Y = (p: number) => H - pad - ((p - lo) / (hi - lo || 1)) * (H - pad * 2);
  const ticks = [lo, (lo + hi) / 2, hi];
  return (
    <figure className="reveal border border-line-2 bg-panel p-4">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Probability after each evidence update">
        {ticks.map((v) => <g key={v}><line x1={pad} x2={W - pad} y1={Y(v)} y2={Y(v)} stroke="var(--line)" />
          <text x={W - pad + 4} y={Y(v) + 4} fontSize="11" fill="var(--muted)">{Math.round(v * 100)}%</text></g>)}
        <polyline points={pts.map((x, i) => `${X(i)},${Y(x.p)}`).join(" ")} fill="none" stroke="var(--accent)" strokeWidth="2.5" strokeLinejoin="round" pathLength={1} className="spark" />
        {pts.map((x, i) => <circle key={i} cx={X(i)} cy={Y(x.p)} r={i ? 4.5 : 5.5} fill={i === 0 ? "var(--fg)" : x.direction < 0 ? "var(--down)" : "var(--up)"} />)}
      </svg>
      <figcaption className="mt-1 text-2xs text-muted">Probability when written (black), then after each evidence update: green raised it, red lowered it. Fixed arithmetic; each step cites the claim that moved it.</figcaption>
    </figure>
  );
}

export default async function ThesisPage({ params }: { params: Promise<{ id: string }> }) {
  const t = get((await params).id);
  if (!t) notFound();
  const d = t.p - (t.p_prior ?? t.p);
  const others = (S.theses as any[]).filter((x) => x.id !== t.id);
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(crumbs([["Home", "/"], ["Theses", "/theses/"], [clean(t.title), `/theses/${t.id}/`]]))} />
      <article className="mx-auto max-w-[1240px] px-5 pb-10 pt-12 md:px-8">
        <nav className="text-sm text-muted"><Link href="/theses/" className="hover:text-fg">← All example theses</Link></nav>
        <div className="mt-6 grid gap-10 lg:grid-cols-[1.5fr_1fr]">
          <header>
            <div className="kicker">Living thesis · {STANCE[t.stance] ?? t.stance}{t.horizon ? ` · horizon ${t.horizon}` : ""}</div>
            <h1 className="headline mt-3 text-[40px] leading-[1.04] md:text-[56px]">{clean(t.title)}</h1>
            {t.question && <p className="dek mt-4">{clean(t.question)}</p>}
          </header>
          <aside className="border-t-2 border-t-fg pt-4 lg:mt-8">
            <div className="kicker quiet">Probability now</div>
            <div className="headline num text-[88px] leading-none">{P(t.p)}</div>
            <div className="num mt-2 text-sm text-fg-2">{P(t.p_prior)} when written
              {Math.abs(d) >= 0.005 && <b className={d > 0 ? "text-up" : "text-down"}> · {d > 0 ? "+" : ""}{Math.round(d * 100)} pts since</b>}</div>
            <div className="mt-3 text-sm text-muted">{t.updates} evidence updates · {t.claims} cited claims · {t.kill_facts.length} kill facts</div>
          </aside>
        </div>

        <div className="mt-10"><PathChart t={t} /></div>

        <div className="mt-12 grid gap-12 lg:grid-cols-2">
          <section>
            <h2 className="kicker">Pillars</h2>
            <p className="mt-1 text-sm text-muted">What has to be true. Each is updated on its own evidence.</p>
            <ul className="mt-3 divide-y divide-line border-y border-line">
              {(t.pillars as any[]).map((p, i) => (
                <li key={i} className="reveal grid grid-cols-[64px_1fr] gap-3 py-3" style={{ ["--d" as any]: `${i * 60}ms` }}>
                  <div><div className="headline num text-2xl">{P(p.p)}</div>
                    {p.p_prior != null && Math.abs(p.p - p.p_prior) >= 0.005 && <div className="num text-2xs text-muted">from {P(p.p_prior)}</div>}</div>
                  <div className="text-[15px] text-fg-2">{clean(p.text)}
                    <div className="mt-1.5 h-1.5 w-full bg-panel-3"><div className="h-full bg-accent" style={{ width: `${Math.round((p.p ?? 0) * 100)}%` }} /></div></div>
                </li>))}
            </ul>
          </section>
          <section>
            <h2 className="kicker !text-down">Kill facts</h2>
            <p className="mt-1 text-sm text-muted">Stated in advance. If one fires on a filing or a print, the thesis is flagged.</p>
            <ul className="mt-3 space-y-2">
              {(t.kill_facts as any[]).map((k, i) => (
                <li key={i} className="reveal flex gap-3 border-l-[3px] border-down bg-panel px-3 py-2 text-[15px]" style={{ ["--d" as any]: `${i * 60}ms` }}>
                  <span className="flex-1">{clean(k.description)}</span>
                  <span className="text-2xs font-bold uppercase tracking-wider text-muted">{k.status}</span>
                </li>))}
            </ul>
          </section>
        </div>

        {(t.timeline as any[]).length > 0 && (
          <section className="mt-12">
            <h2 className="kicker">Evidence updates</h2>
            <p className="mt-1 text-sm text-muted">Every revision, in order, with the claim that caused it.</p>
            <ol className="mt-3 border-t-2 border-t-fg">
              {(t.timeline as any[]).map((u, i) => (
                <li key={i} className="reveal grid grid-cols-[92px_28px_1fr_64px] items-baseline gap-3 border-b border-line py-2.5 text-[14.5px]" style={{ ["--d" as any]: `${Math.min(i, 8) * 40}ms` }}>
                  <span className="num text-xs text-muted">{u.day}</span>
                  <span className={u.direction < 0 ? "text-down" : "text-up"}>{u.direction < 0 ? "▼" : "▲"}</span>
                  <span>{clean(u.evidence)}{u.source && <span className="ml-1.5 text-xs text-muted">· {u.source}</span>}</span>
                  <span className="num text-right font-semibold">{P(u.p)}</span>
                </li>))}
            </ol>
          </section>)}

        {(t.evidence as any[]).length > 0 && (
          <section className="mt-12">
            <h2 className="kicker">Strongest cited claims</h2>
            <ul className="mt-3 grid gap-3 md:grid-cols-2">
              {(t.evidence as any[]).map((e, i) => (
                <li key={i} className="reveal border border-line-2 bg-panel p-3 text-[14px]" style={{ ["--d" as any]: `${(i % 4) * 50}ms` }}>
                  <p>{clean(e.text)}</p><p className="mt-1.5 text-2xs text-muted">{e.source}{e.as_of ? ` · ${e.as_of}` : ""}</p>
                </li>))}
            </ul>
          </section>)}

        <p className="mt-10 text-xs text-muted">Snapshot as of {S.coverage.as_of}. Drafted by rejo from cited evidence; shown as an example of the product. Not investment advice.</p>

        <section className="mt-12 border-t border-line-2 pt-8">
          <div className="kicker quiet">More example theses</div>
          <ul className="mt-3 grid gap-3 md:grid-cols-3">
            {others.map((o) => (
              <li key={o.id}><Link href={`/theses/${o.id}/`} className="lift block border border-line-2 bg-panel p-4">
                <span className="text-2xs font-bold uppercase tracking-wider text-muted">{STANCE[o.stance]} · {P(o.p)}</span>
                <span className="headline mt-1 block text-[19px] leading-tight">{clean(o.title)}</span></Link></li>))}
          </ul>
          <Link href="/#request" className="shine mt-8 inline-block rounded-sm bg-accent px-6 py-3 font-semibold text-white">Request access →</Link>
        </section>
      </article>
    </>
  );
}
