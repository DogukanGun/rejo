import Link from "next/link";
import { APP } from "@/lib/site";
import { Mark } from "@/components/Mark";

const NAV: [string, string][] = [["/how-it-works/", "How it works"], ["/product/transmission-desk/", "Product"], ["/industries/", "Industries"], ["/insights/", "Insights"], ["/security/", "Security"]];

export function Header() {
  return (
    <header className="sticky top-0 z-40 border-b border-line-2 bg-bg/90 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-[1240px] items-center gap-8 px-5 md:px-8">
        <Link href="/" className="flex items-center gap-2" aria-label="rejo home"><Mark /><span className="headline text-[28px] leading-none">rejo</span></Link>
        <nav className="hidden items-center gap-6 text-[15px] text-fg-2 md:flex" aria-label="Main">
          {NAV.map(([h, l]) => <Link key={h} href={h} className="hover:text-fg">{l}</Link>)}
        </nav>
        <div className="ml-auto flex items-center gap-4">
          <a href={APP} className="hidden text-[15px] text-fg-2 hover:text-fg sm:inline">Sign in</a>
          <Link href="/#request" className="rounded-sm bg-accent px-4 py-2 text-[15px] font-semibold text-white hover:bg-[var(--accent-hover)]">Request access</Link>
          <details className="relative md:hidden">
            <summary className="list-none cursor-pointer px-1 text-xl" aria-label="Menu">☰</summary>
            <div className="absolute right-0 mt-3 w-48 border border-line-2 bg-panel p-3 shadow-lg">
              {NAV.map(([h, l]) => <Link key={h} href={h} className="block py-1.5">{l}</Link>)}
              <a href={APP} className="block py-1.5">Sign in</a>
            </div>
          </details>
        </div>
      </div>
    </header>
  );
}
