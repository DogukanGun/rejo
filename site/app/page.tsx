import Link from "next/link";
import { APP, DESCRIPTION, PRODUCTS, S, SITE, jsonLd, n } from "@/lib/site";
import { RequestForm } from "@/components/RequestForm";
import { Ripple } from "@/components/visuals/Ripple";
import { TransmissionCard } from "@/components/visuals/Transmission";
import { BookXray } from "@/components/visuals/Book";
import { SupplyWeb } from "@/components/visuals/Supply";
import { ChannelCard } from "@/components/visuals/Research";
import { Story } from "@/components/motion/Story";
import { Rotator } from "@/components/motion/Rotator";
import { Tape } from "@/components/visuals/Tape";
import { Receipt } from "@/components/visuals/Receipt";
import { ThesisGrid } from "@/components/visuals/ThesisGrid";
import { DemoVideo, type Demo } from "@/components/DemoVideo";
import { PlayDemoButton } from "@/components/PlayDemoButton";

const c = S.coverage;

const DEMO: Demo = {
  preview: "/demo/rejo-tour-preview.mp4", full: "/demo/rejo-tour.mp4", poster: "/demo/rejo-tour-poster.jpg", captions: "/demo/rejo-tour.en.vtt",
  title: "The rejo tour", duration: "0:52",
};

const STEPS = [
  { kicker: "Transmission Desk", title: <>One print. <em>Every name</em> it reaches.</>,
    text: "Earnings, guidance or a supplier problem, followed to every listed company it touches, with the move each should make and what hasn't moved yet.",
    href: "/product/transmission-desk/", cta: "See the Transmission Desk", visual: <TransmissionCard rows={4} /> },
  { kicker: "Deep supply webs", title: <>Every supplier, <em>small to big.</em></>,
    text: `Hershey alone: ${n(S.supply.HSY.total)} suppliers and customers, private ones included, each with the page it came from.`,
    href: "/product/supply-chain/", cta: "Explore supply webs", visual: <div className="mx-auto max-w-[520px]"><SupplyWeb ticker="HSY" labels={10} /></div> },
  { kicker: "Book X-ray", title: <>What your book <em>really</em> leans on.</>,
    text: "Paste your longs and shorts. See the foundry, customer or country they quietly share, and shock any of them.",
    href: "/product/book-xray/", cta: "Try the Book X-ray", visual: <BookXray rows={5} /> },
  { kicker: "Channel checks", title: <>The real bar, <em>before</em> the print.</>,
    text: "Next quarter estimated from what suppliers, customers and peers already reported, set against consensus.",
    href: "/product/channel-checks/", cta: "See channel checks", visual: <ChannelCard /> },
];

function Word({ i, children }: { i: number; children: React.ReactNode }) {
  return <span className="rise inline-block" style={{ ["--i" as any]: i }}>{children}</span>;
}

export default function Home() {
  const app = {
    "@context": "https://schema.org", "@type": "SoftwareApplication", name: "rejo", applicationCategory: "FinanceApplication",
    operatingSystem: "Web", url: SITE, description: DESCRIPTION, offers: { "@type": "Offer", price: "0", priceCurrency: "USD", availability: "https://schema.org/PreOrder", description: "Invite-only access" },
  };
  const strip = (S.industries as any[]).flatMap((i) => [{ slug: i.slug, label: i.name, strong: true },
    ...Object.values(i.by_stage ?? {}).flat().slice(0, 3).map((x: any) => ({ slug: i.slug, label: String(x), strong: false }))]);
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(app)} />
      <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd({
        "@context": "https://schema.org", "@type": "VideoObject", name: "The rejo tour",
        description: "A tour of rejo in real screens: an earnings print followed to every name it reaches, Book X-ray, supplier webs with receipts, living theses with kill facts, the idea engine, living notes, channel checks, earnings prep, the morning brief and the research desk.",
        thumbnailUrl: `${SITE}${DEMO.poster}`, contentUrl: `${SITE}${DEMO.full}`, uploadDate: "2026-10-23T12:00:00+02:00", duration: "PT52S",
        sameAs: "https://youtu.be/r7CV-5rpgnk" })} />

      {/* Hero */}
      <section className="relative overflow-hidden">
        <div className="dots pointer-events-none absolute inset-0" aria-hidden />
        <div className="relative mx-auto grid max-w-[1240px] items-center gap-8 px-5 pb-10 pt-12 md:px-8 lg:min-h-[calc(100vh-64px)] lg:grid-cols-[1fr_1.05fr] lg:pb-16 lg:pt-6">
          <div>
            <div className="kicker rise" style={{ ["--i" as any]: 0 }}>For fundamental &amp; long/short investors</div>
            <h1 className="headline mt-4 text-[68px] leading-[0.95] md:text-[104px]">
              <Word i={1}>Follow</Word> <Word i={2}>every</Word> <Word i={3}><em>link.</em></Word></h1>
            <p className="dek rise mt-6 max-w-[520px] !text-[23px]" style={{ ["--i" as any]: 5 }}>
              When one company moves, see every{" "}
              <Rotator words={["supplier", "customer", "competitor"]} />{" "}
              it reaches, and what <em className="text-accent-ink">hasn&apos;t moved yet</em>.</p>
            <div className="rise mt-9 flex flex-wrap items-center gap-5" style={{ ["--i" as any]: 7 }}>
              <Link href="#request" className="shine group rounded-sm bg-accent px-7 py-3.5 text-[16px] font-semibold text-white transition-colors hover:bg-[var(--accent-hover)]">
                Request access <span className="inline-block transition-transform group-hover:translate-x-1">→</span></Link>
              <PlayDemoButton className="group inline-flex cursor-pointer items-center gap-2 text-[16px] font-semibold text-fg underline decoration-line-3 underline-offset-[6px] hover:decoration-fg">
                <span className="grid h-7 w-7 place-items-center rounded-full border border-fg no-underline transition-transform group-hover:scale-110" aria-hidden>▶</span>Watch the demo</PlayDemoButton>
            </div>
            <a href={APP} className="rise mt-6 block w-fit text-sm text-muted hover:text-fg" style={{ ["--i" as any]: 8 }}>Already invited? Sign in →</a>
          </div>
          <div className="rise" style={{ ["--i" as any]: 3 }}><Ripple /></div>
        </div>
      </section>

      {/* Moving strip: industries and the companies in them */}
      <section className="marquee-wrap overflow-hidden border-y border-line-2 bg-panel py-4" aria-label="Industries covered">
        <div className="marquee">
          {[0, 1].map((k) => (
            <ul key={k} className="flex shrink-0 items-center" aria-hidden={k === 1}>
              {strip.map((s, i) => (
                <li key={i} className="flex items-center">
                  <Link href={`/industries/${s.slug}/`} tabIndex={k === 1 ? -1 : undefined}
                    className={`whitespace-nowrap px-4 hover:text-accent-ink ${s.strong ? "headline text-[22px] text-fg" : "text-[14px] text-muted"}`}>{s.label}</Link>
                  {s.strong ? null : <span className="text-line-3">·</span>}
                </li>))}
            </ul>))}
        </div>
      </section>

      {/* Demo */}
      <section id="demo" className="scroll-mt-16 mx-auto grid max-w-[1240px] items-center gap-10 px-5 py-20 md:px-8 lg:grid-cols-[1fr_1.6fr] lg:gap-14">
        <div className="reveal">
          <div className="kicker">See it in action</div>
          <h2 className="headline mt-2 text-[44px] leading-[1.02] md:text-[56px]">Real screens. <em>Real events.</em></h2>
          <p className="mt-4 max-w-[420px] text-[18px] leading-relaxed text-fg-2">Transmission, Book X-ray, supply webs, living theses, the idea engine, notes, channel checks, prep sheets and the morning brief, filmed in the product. Nothing mocked up.</p>
          <a href="https://youtu.be/r7CV-5rpgnk" target="_blank" rel="noopener noreferrer" className="mt-4 inline-block text-sm font-[600] text-accent-ink hover:underline">Also on YouTube ↗</a>
        </div>
        <div className="reveal" style={{ ["--d" as any]: "120ms" }}><DemoVideo demo={DEMO} /></div>
      </section>

      {/* Scroll story */}
      <section id="story" className="scroll-mt-16 pt-10">
        <div className="mx-auto max-w-[1240px] px-5 md:px-8">
          <h2 className="headline reveal max-w-[760px] text-[44px] leading-[1.02] md:text-[60px]">Four questions you ask every day, <em>answered before you ask.</em></h2>
        </div>
        <Story steps={STEPS} />
      </section>

      {/* Example theses */}
      <section id="theses" className="scroll-mt-16 border-y border-line-2 bg-panel-2">
        <div className="mx-auto max-w-[1240px] px-5 py-20 md:px-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="reveal">
              <div className="kicker">Live theses</div>
              <h2 className="headline mt-2 max-w-[760px] text-[44px] leading-[1.02] md:text-[56px]">Priors that <em>update themselves.</em></h2>
              <p className="mt-4 max-w-[640px] text-[17px] leading-relaxed text-fg-2">Real theses from the desk, longs and shorts, drafted from cited evidence. Each probability is revised on every new data point, pillar by pillar, and each carries explicit kill facts. As of {S.coverage.as_of}; not investment advice.</p>
            </div>
            <Link href="/theses/" className="reveal font-semibold text-accent-ink hover:underline">All example theses →</Link>
          </div>
          <div className="mt-10"><ThesisGrid /></div>
        </div>
      </section>

      {/* Before / after */}
      <section className="mx-auto max-w-[1240px] px-5 py-24 md:px-8">
        <div className="kicker reveal">The morning after a big print</div>
        <h2 className="headline reveal mt-2 max-w-[820px] text-[44px] leading-[1.02] md:text-[60px]">From a whiteboard and a hunch to <em>the whole map</em>, at 7am.</h2>
        <div className="mt-12 grid gap-6 lg:grid-cols-2">
          <div className="reveal border border-line-2 bg-panel-2 p-7">
            <div className="kicker quiet">Without rejo</div>
            <ol className="mt-5 space-y-4">
              {[["07:00", "Read the print, the call notes, the sell-side flash."],
                ["08:30", "Whiteboard who buys from them, who sells to them, who competes."],
                ["10:00", "Guess which of your 60 names care, and by how much."],
                ["12:30", "Find out the hedge leaned on the same supplier."]].map(([t, x], i) => (
                <li key={t} className="flex gap-4 text-[17px]"><span className="mono w-12 shrink-0 pt-0.5 text-sm text-muted">{t}</span>
                  <span className="strike text-fg-2" style={{ ["--d" as any]: `${i * 260}ms` }}>{x}</span></li>))}
            </ol>
          </div>
          <div className="reveal border-2 border-fg bg-panel p-7 shadow-[0_30px_60px_-40px_rgba(40,25,10,.5)]" style={{ ["--d" as any]: "180ms" }}>
            <div className="kicker">With rejo</div>
            <ol className="mt-5 space-y-4">
              {[["07:00", "Every listed name the print reaches, ranked by how much should move."],
                ["07:02", "What has already moved, and the gaps still open, with the path behind each."],
                ["07:05", "Your book: which longs and shorts it touches, and whether the hedge holds."],
                ["07:10", "Coffee. Then judgment, which is the part only you can do."]].map(([t, x], i) => (
                <li key={t} className="reveal flex gap-4 text-[17px]" style={{ ["--d" as any]: `${600 + i * 200}ms` }}>
                  <span className="mono w-12 shrink-0 pt-0.5 text-sm font-bold text-accent-ink">{t}</span><span>{x}</span></li>))}
            </ol>
          </div>
        </div>
      </section>

      {/* Numbers */}
      <section className="bg-ink text-ink-fg">
        <div className="mx-auto grid max-w-[1240px] items-center gap-12 px-5 pt-20 md:px-8 lg:grid-cols-[1fr_1.15fr]">
          <div className="reveal">
            <div className="kicker !text-accent-line">Always on</div>
            <h2 className="headline mt-2 text-[44px] leading-[1.02] md:text-[60px]">While you read this, the desk is <em className="!text-[var(--accent-line)]">watching.</em></h2>
            <p className="mt-5 max-w-[460px] text-[18px] leading-relaxed opacity-75">Every print, guidance change and supplier event is followed through the graph within minutes, and every linked name is marked: priced, its own news, or a gap still open.</p>
          </div>
          <div className="reveal" style={{ ["--d" as any]: "150ms" }}><Tape /></div>
        </div>
        <div className="mx-auto grid max-w-[1240px] grid-cols-2 gap-8 px-5 py-16 md:grid-cols-4 md:px-8">
          {[[c.companies, "companies covered"], [c.suppliers_known, "suppliers & customers mapped"], [c.earnings_prints, "earnings prints measured"], [c.claims, "cited claims"]].map(([v, l], i) => (
            <div key={l as string} className="reveal border-t border-[color-mix(in_srgb,var(--ink-fg)_25%,transparent)] pt-4" style={{ ["--d" as any]: `${i * 100}ms` }}>
              <div className="headline num text-[52px] leading-none md:text-[68px]" data-count={v as number}>{n(v as number)}</div>
              <div className="mt-2 text-sm opacity-70">{l}</div>
            </div>))}
        </div>
      </section>

      {/* Receipts */}
      <section className="relative overflow-hidden border-b border-line-2">
        <div className="dots pointer-events-none absolute inset-0 opacity-70" aria-hidden />
        <div className="relative mx-auto grid max-w-[1240px] items-center gap-12 px-5 py-24 md:px-8 lg:grid-cols-[1fr_1.1fr]">
          <div className="reveal">
            <div className="kicker">Every number has a receipt</div>
            <h2 className="headline mt-2 text-[44px] leading-[1.02] md:text-[60px]">Click anything. <em>Get the source.</em></h2>
            <p className="mt-5 max-w-[460px] text-[18px] leading-relaxed text-fg-2">Every link, figure and sentence in rejo points to the filing, page or list it came from. If we couldn&apos;t open it ourselves, it says so. No black boxes when capital is on the line.</p>
            <Link href="/security/" className="group mt-6 inline-flex items-center gap-2 font-semibold text-accent-ink">How we handle data <span className="transition-transform group-hover:translate-x-1">→</span></Link>
          </div>
          <div className="reveal" style={{ ["--d" as any]: "150ms" }}><Receipt /></div>
        </div>
      </section>

      {/* Products */}
      <section className="mx-auto max-w-[1240px] px-5 py-20 md:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h2 className="headline reveal text-[44px] leading-tight md:text-[56px]">One desk. <em>Five tools.</em></h2>
          <Link href="/how-it-works/" className="reveal font-semibold text-accent-ink hover:underline">How it all fits together →</Link>
        </div>
        <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {PRODUCTS.map((p, i) => (
            <Link key={p.slug} href={`/product/${p.slug}/`} className="lift reveal group flex flex-col border border-line-2 bg-panel p-6" style={{ ["--d" as any]: `${i * 80}ms` }}>
              <span className="headline num text-xl text-accent-ink">{String(i + 1).padStart(2, "0")}</span>
              <span className="headline mt-6 text-[30px] leading-tight">{p.name}</span>
              <span className="mt-2 text-fg-2">{p.short}.</span>
              <span className="mt-auto pt-8 text-sm font-semibold text-accent-ink">Learn more <span className="inline-block transition-transform group-hover:translate-x-1">→</span></span>
            </Link>))}
          <Link href="/how-it-works/#receipts" className="lift reveal group flex flex-col border border-fg bg-fg p-6 text-bg" style={{ ["--d" as any]: "400ms" }}>
            <span className="kicker !text-accent-line">Our evidence</span>
            <span className="headline mt-6 text-[30px] leading-tight">We publish our own null results.</span>
            <span className="mt-2 opacity-75">Every pass-through measured on five years of prints, the last held out.</span>
            <span className="mt-auto pt-8 text-sm font-semibold">See the study <span className="inline-block transition-transform group-hover:translate-x-1">→</span></span>
          </Link>
        </div>
      </section>

      {/* Giant line */}
      <section className="overflow-hidden py-10" aria-hidden>
        <div className="marquee-x">
          {[0, 1].map((k) => (
            <div key={k} className="outline-text headline flex shrink-0 items-center whitespace-nowrap pr-16 text-[110px] leading-none md:text-[180px]">
              Follow every <em className="mx-6">link.</em> Follow every <em className="mx-6">link.</em></div>))}
        </div>
      </section>

      {/* Request */}
      <section id="request" className="scroll-mt-16 border-t-2 border-t-fg bg-panel-2">
        <div className="mx-auto grid max-w-[1240px] gap-10 px-5 py-20 md:px-8 lg:grid-cols-[1fr_1.2fr]">
          <div className="reveal"><div className="kicker">Invite-only</div><h2 className="headline mt-2 text-[52px] leading-none md:text-[64px]">See it on <em>your</em> book.</h2>
            <p className="dek mt-4">We&apos;re onboarding funds one by one. Tell us who you are and we&apos;ll send a sign-in link once approved.</p>
            <p className="mt-4 text-sm text-muted">Questions first? Read <Link href="/how-it-works/#faq" className="font-semibold text-accent-ink hover:underline">the FAQ</Link>.</p></div>
          <div className="reveal" style={{ ["--d" as any]: "120ms" }}><RequestForm /></div>
        </div>
      </section>
    </>
  );
}
