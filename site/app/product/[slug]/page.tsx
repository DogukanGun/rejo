import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PRODUCTS, S, SITE, crumbs, jsonLd, n } from "@/lib/site";
import { CalibrationTable, TransmissionCard } from "@/components/visuals/Transmission";
import { BookXray } from "@/components/visuals/Book";
import { SupplierRows, SupplyWeb } from "@/components/visuals/Supply";
import { ChannelCard, EarningsCard, ThesisCard } from "@/components/visuals/Research";

export const dynamicParams = false;
export function generateStaticParams() {
  return PRODUCTS.map((p) => ({ slug: p.slug }));
}

const c = S.coverage;

const BODY: Record<string, { title: string; visual: React.ReactNode; sections: [string, React.ReactNode][] }> = {
  "transmission-desk": {
    title: "See what an event reaches, and what hasn't moved yet",
    visual: <TransmissionCard rows={7} />,
    sections: [
      ["The read-across nobody has time to map", <>
        <p>When a supplier warns, a customer raises capex or a competitor misses, the effect doesn't stop at that ticker. It reaches the companies that buy from it, sell to it, share its customers or depend on the same capacity, sometimes two or three steps away and often through private companies no screen shows.</p>
        <p>The Transmission Desk follows every event along those links automatically. Earnings prints, guidance changes, supplier distress (strikes, fires, recalls, outages), large unexplained moves with evidence behind them, and new act-grade evidence that prices haven't reacted to yet.</p></>],
      ["For each linked company", <><ul>
        <li><b>Expected move:</b> the calibrated pass-through for that kind of link, times how strongly the two are connected, times the source's move against its sector.</li>
        <li><b>Moved so far:</b> its own move against its sector over the same days.</li>
        <li><b>The gap:</b> what's left. A name that moved hard the other way is flagged as having its own news, not as a gap.</li>
        <li><b>Estimates:</b> whether consensus has moved since the event.</li>
        <li><b>Timing:</b> its next report date.</li>
        <li><b>The path:</b> the chain of companies with the receipt behind each link, and a hedge suggestion that isolates the read-across from the sector.</li></ul></>],
      ["Before the print, too", <p>For every company reporting in the next ten days, the desk shows who moves on a beat or a miss of its typical size, so you know where your book is exposed before the number is out.</p>],
      ["Measured, not assumed", <><p>The pass-through for each kind of link is measured on {n(c.earnings_prints)} earnings prints over five years, with the most recent year held out. Link types that don't hold out of sample are not used. We publish the full result, including that slower catch-up is not reliable in today's large caps.</p><CalibrationTable /></>],
    ],
  },
  "book-xray": {
    title: "What your long/short book really depends on",
    visual: <BookXray rows={8} />,
    sections: [
      ["Concentration you can't see in a sector report", <p>Five semiconductor longs can look diversified by ticker and still all lean on one foundry. A consumer long and a consumer short can sell to the same retailer. Book X-ray maps every position to its suppliers and customers (including suppliers' suppliers) and adds up the dependencies across the book, long, short and net.</p>],
      ["Longs and shorts on the same driver", <p>When a long and a short hang on the same company, your hedge may be cancelling the exposure you wanted, or doubling one you didn't. Book X-ray lists every shared driver with the positions on each side.</p>],
      ["Supply-base geography", <p>Each position's direct suppliers by country, weighted by position size: the Taiwan, China or Mexico exposure behind your book, separately for longs and shorts.</p>],
      ["Shock anything", <p>Pick any company in the graph and move it ±30%. rejo estimates the move of every position from the calibrated pass-through of its link, shows the P&amp;L by position, and draws the path that carries it. Where a link type has no measurable pass-through, it says so rather than guessing.</p>],
      ["Private by design", <p>Positions are entered by paste or CSV and stored only for your account. They are never shared with other users or used to train anything.</p>],
    ],
  },
  "supply-chain": {
    title: "Deep supply webs: every supplier, small to big, with its receipt",
    visual: <div className="grid gap-6"><SupplyWeb ticker="PEP" /><SupplierRows ticker="PEP" rows={6} /></div>,
    sections: [
      ["Beyond the big listed names", <p>Customer disclosures only cover customers above 10% of revenue, and most supplier databases stop at public companies. rejo researches each company's actual supply base: ingredient and raw-material suppliers, packaging converters, co-manufacturers and co-packers, bottlers, contract manufacturers, equipment vendors, logistics providers, distributors and major customers.</p>],
      ["Where it comes from", <ul>
        <li><b>The annual report:</b> named suppliers, co-manufacturers and customers with their revenue share.</li>
        <li><b>Lists companies publish themselves:</b> palm-oil mills, pulp and paper suppliers, factory and supplier lists, read row by row.</li>
        <li><b>Public import records:</b> who ships what to whom.</li>
        <li><b>Press releases, trade press and contract announcements.</b></li></ul>],
      ["Verified, or clearly not", <p>A relationship is marked verified only when rejo opened the cited page itself and found the supplier named next to the company or a supply term. When a site blocks automated access, the relationship is shown as cited but not opened. Nothing is bypassed and nothing is silently promoted.</p>],
      ["What it's for", <p>Who else depends on Cargill? Which suppliers does an industry share (its single points of failure)? Which second-tier suppliers sit behind your names? Every researched link also feeds the Transmission Desk and Book X-ray.</p>],
    ],
  },
  theses: {
    title: "Living theses: a probability that moves with the evidence",
    visual: <ThesisCard />,
    sections: [
      ["Written from evidence only", <p>Ask a question, or let rejo's idea engine propose one when strong evidence piles up on a topic. The thesis is drafted only from numbered claims it was given; every mechanism step and risk cites them, and an independent audit checks the citations and the reasoning.</p>],
      ["Pillars and kill facts", <p>Each thesis splits into the pillars it depends on and the kill facts that would prove it wrong, with metrics and thresholds where they exist. When a new filing, print or claim crosses a kill fact, the thesis is flagged immediately.</p>],
      ["A probability you can explain", <p>Every new piece of evidence is judged against each pillar; the update itself is fixed arithmetic (log-odds with capped steps, weighted by source quality), so every move in the probability has a line in the ledger that says why.</p>],
      ["A track record", <p>Theses are resolved against what happened and scored, so you can see how calibrated the desk (and you) have been.</p>],
    ],
  },
  "channel-checks": {
    title: "Channel checks and earnings prep: the bar before the print",
    visual: <div className="grid gap-6"><ChannelCard /><EarningsCard /></div>,
    sections: [
      ["Next quarter, from the chain", <p>Customers' capex and revenue, suppliers' sales and peers' prints are turned into an estimate of a company's next-quarter revenue. Each driver is tested walk-forward on past quarters using only what was public at the time, and kept only if it beat simply assuming growth continues. The result is set against consensus as a variant gap with its own error band.</p>],
      ["Honest by construction", <p>Where no supplier, customer or peer beats the naive forecast, rejo says &ldquo;no chain signal&rdquo;. Where consensus implies a step change (a divestiture or acquisition the chain can't see), the gap carries a caution.</p>],
      ["The prep sheet", <p>Three days before a print of a company you follow: consensus and its revisions, the surprise history, the chain's estimate, what linked companies already reported this season, and for each thesis what a beat or a miss does to its probability. A short memo sets the real bar and what to listen for, citing only those inputs.</p>],
      ["The post-mortem", <p>After the print, the actual is scored against consensus and against the chain's bar, and the track record of the method grows quarter by quarter.</p>],
    ],
  },
};

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  const p = PRODUCTS.find((x) => x.slug === slug)!;
  const b = BODY[slug];
  return { title: `${p.name}: ${p.short}`, description: p.desc, alternates: { canonical: `/product/${slug}/` },
    openGraph: { title: `${p.name} · rejo`, description: p.desc, url: `${SITE}/product/${slug}/` }, other: { "x-title": b.title } };
}

export default async function ProductPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const p = PRODUCTS.find((x) => x.slug === slug);
  const b = BODY[slug];
  if (!p || !b) notFound();
  return (
    <article>
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(crumbs([["Home", "/"], ["Product", "/product/transmission-desk/"], [p.name, `/product/${slug}/`]]))} />
      <div className="border-b border-line-2">
        <nav className="mx-auto flex max-w-[1240px] gap-5 overflow-x-auto px-5 py-3 text-sm md:px-8" aria-label="Products">
          {PRODUCTS.map((x) => <Link key={x.slug} href={`/product/${x.slug}/`} className={`whitespace-nowrap ${x.slug === slug ? "font-bold text-fg" : "text-fg-2 hover:text-fg"}`}>{x.name}</Link>)}
        </nav>
      </div>
      <header className="mx-auto grid max-w-[1240px] items-center gap-10 px-5 py-14 md:px-8 lg:grid-cols-2">
        <div>
          <div className="kicker">{p.name}</div>
          <h1 className="headline mt-2 text-[48px] md:text-[60px]">{b.title}</h1>
          <p className="dek mt-4">{p.desc}</p>
          <Link href="/#request" className="mt-7 inline-block rounded-sm bg-accent px-6 py-3 font-semibold text-white hover:bg-[var(--accent-hover)]">Request access</Link>
        </div>
        <div>{b.visual}</div>
      </header>
      <div className="mx-auto max-w-[1240px] px-5 md:px-8">
        {b.sections.map(([h, body]) => (
          <section key={h} className="grid gap-6 border-t border-line-2 py-10 lg:grid-cols-[1fr_2fr]">
            <h2 className="headline text-[32px] leading-tight">{h}</h2>
            <div className="prose-rejo">{body}</div>
          </section>))}
      </div>
    </article>
  );
}
