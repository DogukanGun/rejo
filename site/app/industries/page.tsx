import type { Metadata } from "next";
import Link from "next/link";
import { S, crumbs, jsonLd } from "@/lib/site";

export const metadata: Metadata = {
  title: "Industries: 17 value chains across every GICS sector",
  description: "rejo covers every GICS sector in 17 industries, each with its own value chain and KPIs: semis and AI infrastructure, pharma and biotech, oil and gas, banks, insurance, retail, autos, aerospace and defense, utilities and more.",
  alternates: { canonical: "/industries/" },
};

export default function Industries() {
  const bySector: Record<string, any[]> = {};
  for (const i of S.industries as any[]) (bySector[i.sector] ??= []).push(i);
  return (
    <div className="mx-auto max-w-[1240px] px-5 py-14 md:px-8">
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(crumbs([["Home", "/"], ["Industries", "/industries/"]]))} />
      <div className="kicker">Coverage</div>
      <h1 className="headline mt-2 text-[56px]">Seventeen industries, each in its own language.</h1>
      <p className="dek mt-3 max-w-[760px]">Choose the industries you cover and the whole desk is scoped to them: the brief, the idea engine, channel checks, earnings and the supply graph, organised by each industry's value chain and measured in its KPIs.</p>
      {Object.entries(bySector).map(([sector, list]) => (
        <section key={sector} className="mt-12">
          <h2 className="kicker quiet border-b-2 border-b-fg pb-2">{sector}</h2>
          <div className="mt-4 grid gap-8 md:grid-cols-2 xl:grid-cols-3">
            {list.map((i) => (
              <Link key={i.slug} href={`/industries/${i.slug}/`} className="group block">
                <h3 className="headline text-[30px] leading-tight group-hover:underline">{i.name}</h3>
                <p className="mt-1 text-sm text-fg-2">{i.stages.join(" → ")}</p>
                <p className="mt-1 text-xs text-muted">{i.companies} companies · {i.top.slice(0, 4).map((t: any) => t.name).join(", ")}</p>
              </Link>))}
          </div>
        </section>))}
    </div>
  );
}
