import type { Metadata } from "next";
import Link from "next/link";
import { ARTICLES } from "@/lib/articles";
import { crumbs, jsonLd } from "@/lib/site";

export const metadata: Metadata = {
  title: "Insights: research on supply chains, read-across and portfolio dependencies",
  description: "Research from rejo's data: how fast supply-chain read-across is priced, hidden supplier concentration in long/short books, and company supply webs mapped with receipts.",
  alternates: { canonical: "/insights/" },
};

export default function Insights() {
  return (
    <div className="mx-auto max-w-[1000px] px-5 py-14 md:px-8">
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(crumbs([["Home", "/"], ["Insights", "/insights/"]]))} />
      <div className="kicker">Insights</div>
      <h1 className="headline mt-2 text-[56px]">Research from the desk.</h1>
      <p className="dek mt-3">What our data says about how news travels between companies, and what investors' books really depend on.</p>
      <ul className="mt-10 divide-y divide-line border-y-2 border-y-fg">
        {ARTICLES.map((a) => (
          <li key={a.slug} className="py-6">
            <div className="kicker quiet">{a.kicker} · {a.date}</div>
            <Link href={`/insights/${a.slug}/`} className="headline mt-1 block text-[32px] leading-tight hover:underline">{a.title}</Link>
            <p className="mt-2 text-fg-2">{a.description}</p>
          </li>))}
      </ul>
    </div>
  );
}
