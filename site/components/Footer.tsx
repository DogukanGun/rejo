import Link from "next/link";
import { APP, PRODUCTS, S } from "@/lib/site";
import { Mark } from "@/components/Mark";

export function Footer() {
  const inds = (S.industries as any[]).slice(0, 8);
  return (
    <footer className="mt-24 border-t-2 border-t-fg bg-panel-2">
      <div className="mx-auto grid max-w-[1240px] gap-10 px-5 py-14 md:grid-cols-[1.3fr_1fr_1fr_1fr] md:px-8">
        <div>
          <div className="flex items-center gap-2"><Mark /><span className="headline text-3xl">rejo</span></div>
          <p className="mt-3 max-w-xs text-sm text-fg-2">The research desk that follows every link: from one company's news to everything it reaches, with a receipt for every number.</p>
          <Link href="/#request" className="mt-4 inline-block text-sm font-semibold text-accent-ink hover:underline">Request access →</Link>
        </div>
        <nav aria-label="Product"><div className="kicker quiet mb-3">Product</div>
          <ul className="space-y-1.5 text-sm">{PRODUCTS.map((p) => <li key={p.slug}><Link href={`/product/${p.slug}/`} className="hover:text-accent-ink">{p.name}</Link></li>)}</ul></nav>
        <nav aria-label="Industries"><div className="kicker quiet mb-3">Industries</div>
          <ul className="space-y-1.5 text-sm">{inds.map((i) => <li key={i.slug}><Link href={`/industries/${i.slug}/`} className="hover:text-accent-ink">{i.name}</Link></li>)}
            <li><Link href="/industries/" className="text-accent-ink">All 17 industries →</Link></li></ul></nav>
        <nav aria-label="Company"><div className="kicker quiet mb-3">Company</div>
          <ul className="space-y-1.5 text-sm">
            <li><Link href="/how-it-works/" className="hover:text-accent-ink">How it works</Link></li>
            <li><Link href="/insights/" className="hover:text-accent-ink">Insights</Link></li>
            <li><Link href="/security/" className="hover:text-accent-ink">Security</Link></li>
            <li><a href={APP} className="hover:text-accent-ink">Sign in</a></li>
            <li><Link href="/impressum/" className="hover:text-accent-ink">Impressum</Link></li>
            <li><Link href="/privacy/" className="hover:text-accent-ink">Privacy</Link></li>
          </ul></nav>
      </div>
      <div className="border-t border-line-2"><div className="mx-auto max-w-[1240px] px-5 py-4 text-xs text-muted md:px-8">© {new Date().getFullYear()} rejo · Research data as of {S.coverage.as_of}. Nothing on this site is investment advice.</div></div>
    </footer>
  );
}
