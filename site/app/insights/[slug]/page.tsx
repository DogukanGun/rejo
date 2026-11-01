import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ARTICLES } from "@/lib/articles";
import { SITE, crumbs, jsonLd } from "@/lib/site";

export const dynamicParams = false;
export function generateStaticParams() {
  return ARTICLES.map((a) => ({ slug: a.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const slug = (await params).slug;
  const art = ARTICLES.find((x) => x.slug === slug)!;
  return { title: art.title, description: art.description, alternates: { canonical: `/insights/${slug}/` },
    openGraph: { type: "article", title: art.title, description: art.description, url: `${SITE}/insights/${slug}/`, publishedTime: art.date } };
}

export default async function ArticlePage({ params }: { params: Promise<{ slug: string }> }) {
  const slug = (await params).slug;
  const a = ARTICLES.find((x) => x.slug === slug);
  if (!a) notFound();
  const ld = { "@context": "https://schema.org", "@type": "Article", headline: a.title, description: a.description, datePublished: a.date,
    dateModified: a.date, author: { "@type": "Organization", name: "rejo" }, publisher: { "@type": "Organization", name: "rejo", logo: { "@type": "ImageObject", url: `${SITE}/icon.svg` } },
    mainEntityOfPage: `${SITE}/insights/${slug}/`, image: `${SITE}/insights/${slug}/opengraph-image` };
  return (
    <article className="mx-auto max-w-[860px] px-5 py-14 md:px-8">
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(ld)} />
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(crumbs([["Home", "/"], ["Insights", "/insights/"], [a.title, `/insights/${slug}/`]]))} />
      <nav className="text-sm text-fg-2" aria-label="Breadcrumb"><Link href="/insights/" className="hover:underline">Insights</Link></nav>
      <div className="kicker mt-6">{a.kicker}</div>
      <h1 className="headline mt-2 text-[44px] md:text-[56px]">{a.title}</h1>
      <p className="dek mt-4">{a.description}</p>
      <p className="mt-3 text-sm text-muted">rejo research · <time dateTime={a.date}>{a.date}</time></p>
      <div className="prose-rejo mt-10 border-t-2 border-t-fg pt-8">{a.body()}</div>
      <aside className="mt-14 border-y-2 border-y-accent py-6">
        <div className="headline text-3xl">See it on your own coverage.</div>
        <p className="mt-2 text-fg-2">rejo is invite-only while we onboard funds one by one.</p>
        <Link href="/#request" className="mt-4 inline-block rounded-sm bg-accent px-5 py-2.5 font-semibold text-white hover:bg-[var(--accent-hover)]">Request access</Link>
      </aside>
    </article>
  );
}
