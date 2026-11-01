import type { Metadata } from "next";
import Link from "next/link";
import { S, crumbs, jsonLd, n } from "@/lib/site";
import { FAQ } from "@/lib/faq";
import { CalibrationTable } from "@/components/visuals/Transmission";

export const metadata: Metadata = {
  title: "How it works: from a source to your book",
  description: "How rejo turns filings, news and supplier disclosures into cited claims, a supply graph, calibrated read-across and your book's real dependencies. The method, the five-year evidence and answers to common questions.",
  alternates: { canonical: "/how-it-works/" },
};

const c = S.coverage;
const tr = S.transmission.track_record;

export default function HowItWorks() {
  const faq = { "@context": "https://schema.org", "@type": "FAQPage",
    mainEntity: FAQ.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })) };
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(faq)} />
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(crumbs([["Home", "/"], ["How it works", "/how-it-works/"]]))} />

      <header className="mx-auto max-w-[1240px] px-5 pb-12 pt-14 md:px-8">
        <div className="kicker">How it works</div>
        <h1 className="headline mt-3 max-w-[900px] text-[52px] leading-[1.02] md:text-[72px]">From a source to <em>your book</em>, with a receipt at every step.</h1>
      </header>

      {/* Problem */}
      <section className="bg-ink text-ink-fg">
        <div className="mx-auto grid max-w-[1240px] gap-10 px-5 py-16 md:px-8 lg:grid-cols-[1fr_1.2fr]">
          <h2 className="headline reveal text-[40px] leading-tight md:text-[52px]">Earnings season, 60 names, and the read-across is still done by hand.</h2>
          <div className="grid gap-6 sm:grid-cols-2">
            {[["Second-order effects", "A supplier warns. Which of your names buy from it, sell to its customers, or compete for the same capacity? Today that's a whiteboard and a hunch."],
              ["Hidden concentration", "Sector and factor reports don't show that five of your longs depend on one foundry, or that your short hangs on the same customer as your biggest long."],
              ["Too much to read", "Filings, local-language news, supplier disclosures, trade press. The signal is in there; there's no time to connect it."],
              ["Answers without receipts", "AI summaries that can't show where a number came from aren't usable when capital is on the line."]].map(([h, t], i) => (
              <div key={h} className="reveal border-t border-[color-mix(in_srgb,var(--ink-fg)_25%,transparent)] pt-3" style={{ ["--d" as any]: `${i * 90}ms` }}>
                <h3 className="text-[17px] font-bold">{h}</h3><p className="mt-1 text-[15px] opacity-75">{t}</p></div>))}
          </div>
        </div>
      </section>

      {/* Five steps */}
      <section className="mx-auto max-w-[1240px] px-5 py-16 md:px-8">
        <div className="kicker">The pipeline</div>
        <h2 className="headline mt-2 text-[44px]">Five steps.</h2>
        <ol className="mt-8 grid gap-6 md:grid-cols-5">
          {[["Sources", `${n(c.sources)} filings, news, regulators and supplier disclosures, in each company's own language.`],
            ["Claims", "Each document becomes checkable claims with the verbatim quote, scored for source quality and corroboration."],
            ["Graph", `${n(c.companies)} companies connected to ${n(c.suppliers_known)} suppliers and customers, each link with its receipt.`],
            ["Events", "Prints, guidance, distress and unusual moves are propagated along the graph with calibrated pass-through."],
            ["Your book", "Everything filtered to your coverage and positions: gaps, concentrations, prep sheets and theses."]].map(([h, t], i) => (
            <li key={h} className="reveal border-t-2 border-t-fg pt-3" style={{ ["--d" as any]: `${i * 90}ms` }}>
              <div className="headline num text-3xl text-accent-ink">{i + 1}</div>
              <h3 className="mt-1 font-bold">{h}</h3><p className="mt-1 text-[15px] text-fg-2">{t}</p></li>))}
        </ol>
      </section>

      {/* Receipts & honesty */}
      <section id="receipts" className="border-y-2 border-y-fg bg-panel-2">
        <div className="mx-auto grid max-w-[1240px] gap-12 px-5 py-16 md:px-8 lg:grid-cols-[1fr_1.1fr]">
          <div className="reveal">
            <div className="kicker">Every number has a receipt</div>
            <h2 className="headline mt-2 text-[44px] md:text-[52px]">We publish our own <em>null results</em>.</h2>
            <div className="mt-4 space-y-3 text-[17px] leading-relaxed text-fg-2">
              <p>How much of a company's move reaches its linked companies is measured, not assumed: {n(S.transmission.pairs)} event-company pairs over five years, with the last year held out.</p>
              <p>Competitors move with the reporting company the same day, and that holds out of sample. The slower catch-up that academic studies found decades ago does not reliably survive in today's large caps: of {n(tr.n)} large historical gaps, {Math.round(tr.hit_rate * 100)}% closed. So rejo doesn't sell you drift. It shows you the whole map at once, and lets each link type earn a drift call through its live track record.</p>
            </div>
            <Link href="/insights/how-fast-is-read-across-priced/" className="mt-5 inline-block font-semibold text-accent-ink hover:underline">Read the five-year study →</Link>
          </div>
          <div className="reveal" style={{ ["--d" as any]: "120ms" }}><CalibrationTable /><p className="mt-2 text-2xs text-muted">Share of the reporting company's two-day move (vs its sector) that reaches each kind of linked company. Grey rows are not used.</p></div>
        </div>
      </section>

      {/* Who */}
      <section className="mx-auto max-w-[1240px] px-5 py-16 md:px-8">
        <div className="kicker">Who it's for</div>
        <div className="mt-4 grid gap-8 md:grid-cols-3">
          {[["Long/short PMs", "Know within minutes which of your longs and shorts an event reaches, which haven't moved, and whether your hedge really hedges."],
            ["Long-only portfolio managers", "See the supplier and customer concentrations behind your positions, and prepare every print with the bar already set."],
            ["Analysts", "Stop mapping read-across by hand. Start from cited evidence, living notes and supply webs, and spend the time on judgment."]].map(([h, t], i) => (
            <div key={h} className="reveal border-t-2 border-t-fg pt-3" style={{ ["--d" as any]: `${i * 90}ms` }}><h3 className="headline text-3xl">{h}</h3><p className="mt-2 text-fg-2">{t}</p></div>))}
        </div>
      </section>

      {/* Coverage */}
      <section className="mx-auto max-w-[1240px] border-t border-line-2 px-5 py-16 md:px-8">
        <div className="grid gap-10 lg:grid-cols-[1fr_2fr]">
          <div><div className="kicker">Coverage</div><h2 className="headline mt-2 text-[44px]">Every sector. Seventeen industries.</h2>
            <p className="mt-3 text-fg-2">Large caps across the S&amp;P 500 and the largest international listings, organised by value chain.</p></div>
          <ul className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3">
            {(S.industries as any[]).map((i) => (
              <li key={i.slug}><Link href={`/industries/${i.slug}/`} className="flex items-baseline justify-between border-b border-line py-1.5 hover:text-accent-ink">
                <span className="text-[15px]">{i.name}</span><span className="num text-xs text-muted">{i.companies}</span></Link></li>))}
          </ul>
        </div>
      </section>

      {/* FAQ */}
      <section id="faq" className="mx-auto max-w-[1240px] border-t border-line-2 px-5 py-16 md:px-8">
        <div className="grid gap-10 lg:grid-cols-[1fr_2fr]">
          <div><div className="kicker">Questions</div><h2 className="headline mt-2 text-[44px]">Asked by investors.</h2></div>
          <div className="divide-y divide-line border-y border-line">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group py-4">
                <summary className="flex cursor-pointer list-none items-start justify-between gap-4 text-[18px] font-semibold">{q}<span className="text-accent-ink transition-transform group-open:rotate-45">+</span></summary>
                <p className="mt-2 text-[16px] leading-relaxed text-fg-2">{a}</p>
              </details>))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-[1240px] px-5 md:px-8">
        <Link href="/#request" className="shine block rounded-sm bg-accent px-8 py-10 text-white">
          <span className="headline block text-[40px] leading-tight">See it on your own book.</span>
          <span className="mt-1 block text-[17px] opacity-90">Request access →</span></Link>
      </section>
    </>
  );
}
