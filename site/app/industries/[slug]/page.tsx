import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { S, SITE, crumbs, jsonLd } from "@/lib/site";

export const dynamicParams = false;
export function generateStaticParams() {
  return (S.industries as any[]).map((i) => ({ slug: i.slug }));
}

const find = (slug: string) => (S.industries as any[]).find((i) => i.slug === slug);

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const i = find((await params).slug);
  const desc = `${i.name} research on rejo: the value chain (${i.stages.join(", ")}), ${i.companies} covered companies including ${i.top.slice(0, 4).map((t: any) => t.name).join(", ")}, measured in ${i.kpis.slice(0, 4).join(", ")}.`;
  return { title: `${i.name}: value chain, companies and KPIs`, description: desc, alternates: { canonical: `/industries/${i.slug}/` },
    openGraph: { title: `${i.name} · rejo`, description: desc, url: `${SITE}/industries/${i.slug}/` } };
}

export default async function Industry({ params }: { params: Promise<{ slug: string }> }) {
  const i = find((await params).slug);
  if (!i) notFound();
  const others = (S.industries as any[]).filter((x) => x.sector === i.sector && x.slug !== i.slug);
  return (
    <article className="mx-auto max-w-[1240px] px-5 py-14 md:px-8">
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(crumbs([["Home", "/"], ["Industries", "/industries/"], [i.name, `/industries/${i.slug}/`]]))} />
      <nav className="text-sm text-fg-2" aria-label="Breadcrumb"><Link href="/industries/" className="hover:underline">Industries</Link> / {i.sector}</nav>
      <h1 className="headline mt-3 text-[56px] md:text-[68px]">{i.name}</h1>
      <p className="dek mt-3 max-w-[820px]">{i.blurb || `${i.companies} large-cap companies along a ${i.stages.length}-stage value chain, researched and connected to their suppliers and customers.`} rejo measures this industry in: {i.kpis.join(", ")}.</p>

      <section className="mt-10">
        <h2 className="kicker border-t-2 border-t-fg pt-2 !text-fg">The value chain</h2>
        <div className="mt-3 grid gap-px overflow-x-auto bg-line" style={{ gridTemplateColumns: `repeat(${i.stages.length}, minmax(150px, 1fr))` }}>
          {i.stages.map((st: string, k: number) => (
            <div key={st} className="bg-bg p-3">
              <div className="headline num text-2xl text-muted">{k + 1}</div>
              <h3 className="font-bold">{st}</h3>
              <ul className="mt-2 space-y-1 text-sm text-fg-2">{(i.by_stage[st] ?? []).map((c: string) => <li key={c}>{c}</li>)}
                {!(i.by_stage[st] ?? []).length && <li className="italic text-muted">No covered company at this stage</li>}</ul>
            </div>))}
        </div>
      </section>

      <section className="mt-12 grid gap-10 lg:grid-cols-2">
        <div>
          <h2 className="kicker border-t-2 border-t-fg pt-2 !text-fg">Largest covered companies</h2>
          <table className="mt-2 w-full text-sm"><tbody>{i.top.map((t: any) => (
            <tr key={t.name} className="border-b border-line"><td className="py-1.5 font-semibold">{t.name}</td><td className="mono text-muted">{t.ticker}</td><td className="text-fg-2">{t.stage}</td></tr>))}</tbody></table>
        </div>
        <div>
          <h2 className="kicker border-t-2 border-t-fg pt-2 !text-fg">What rejo does for {i.name.toLowerCase()} investors</h2>
          <ul className="prose-rejo mt-2 !text-[16px]">
            <li>A desk, brief and idea engine scoped to {i.name.toLowerCase()} and organised by its value chain.</li>
            <li>The <Link href="/product/transmission-desk/">Transmission Desk</Link>: every print and supplier event in the industry, followed to the companies it reaches.</li>
            <li><Link href="/product/supply-chain/">Supply webs</Link> for each company, including private suppliers, and the suppliers the industry shares.</li>
            <li><Link href="/product/channel-checks/">Channel checks</Link> against consensus and prep sheets before each print.</li>
            <li>A KPI board in the industry's own measures: {i.kpis.slice(0, 4).join(", ")}.</li>
          </ul>
          <Link href="/#request" className="mt-4 inline-block font-semibold text-accent-ink hover:underline">Request access →</Link>
        </div>
      </section>

      {others.length > 0 && <section className="mt-12 border-t border-line-2 pt-4 text-sm text-fg-2">Also in {i.sector}: {others.map((o, k) => <span key={o.slug}>{k ? ", " : ""}<Link href={`/industries/${o.slug}/`} className="text-accent-ink hover:underline">{o.name}</Link></span>)}</section>}
    </article>
  );
}
