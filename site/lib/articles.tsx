import Link from "next/link";
import { S, n } from "@/lib/site";

const cal = (cls: string, w: string) => (S.transmission.calibration as any[]).find((c) => c.link_class === cls && c.window === w);
const P = (v?: number | null, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const T = (c: any) => (c ? (c.beta / c.se).toFixed(1) : "—");
const OT = (c: any) => (c && c.oos_se ? (c.oos_beta / c.oos_se).toFixed(1) : "—");

export type Article = { slug: string; title: string; description: string; date: string; kicker: string; body: () => React.ReactNode };

const tr = S.transmission.track_record;
const pep = S.supply.PEP;
const book = S.book;

export const ARTICLES: Article[] = [
  {
    slug: "how-fast-is-read-across-priced",
    kicker: "Research · five-year event study",
    title: "How fast does supply-chain read-across get priced? Five years of evidence",
    description: `We measured how much of a company's earnings move reaches its suppliers, customers and competitors across ${n(S.transmission.pairs)} event-company pairs. Same-day transmission is real and stable; the slow catch-up the literature is famous for is not reliable in today's large caps.`,
    date: S.coverage.as_of,
    body: () => {
      const peer = cal("peer", "0-1"), cust = cal("customer", "0-1"), sup = cal("supplier", "0-1"), sc = cal("shares_customer", "0-1");
      const peerD = cal("peer", "2-10"), supD = cal("supplier", "2-10"), custD = cal("customer", "11-40");
      return (<>
        <p>One of the best-known results in empirical finance is that news travels slowly along economic links. Cohen and Frazzini (2008) showed that when a company's major customers have a good month, the supplier's stock tends to follow the next month, and a long-short strategy built on that earned more than 150 basis points a month. Barrot and Sauvagnat (2016) showed that shocks to suppliers of specialised inputs spread to their customers. Madsen (2017) found that the catch-up concentrates just before the linked company reports.</p>
        <p>Those results are why read-across matters. But they were measured mostly on samples from the 1980s to the 2000s, heavy in small stocks that few analysts followed. Pinchuk (2023) re-ran customer momentum and found that after 2005 the value-weighted spread fell to about 0.6% a month and lost statistical significance. Ali and Hirshleifer (2020) argue the effects that survive run through links analysts don't share. So we asked a narrower, practical question for investors in large caps today: <b>when a company reports, how much of its move reaches the companies linked to it, and when?</b></p>
        <h2>What we measured</h2>
        <p>We took {n(S.coverage.earnings_prints)} earnings prints from the {n(S.coverage.companies)} large caps rejo covers, over {S.coverage.price_years} years of daily prices. For each print we measured the reporting company's two-day move against its own sector. We then followed its links (suppliers, customers, competitors, and companies two or three steps away through rejo's supply graph, including private suppliers as relays) and measured each linked company's move against its sector over three windows: the same two days, days 2 to 10, and days 11 to 40. Linked companies reporting within three days were excluded so their own news couldn't contaminate the result. The most recent year was held out.</p>
        <h2>Result 1: competitors move with the reporting company, the same day</h2>
        <p>Competitors move about <b>{P(peer?.beta)}</b> of the reporting company's move on the same two days (t = {T(peer)}, {n(peer?.n)} pairs), and the held-out year agrees: {P(peer?.oos_beta)} (t = {OT(peer)}). Customers ({P(cust?.beta)}, t = {T(cust)}), suppliers ({P(sup?.beta)}, t = {T(sup)}) and companies that sell to the same customers ({P(sc?.beta)}, t = {T(sc)}) also move the same days, more weakly.</p>
        <h2>Result 2: the slow catch-up does not reliably survive</h2>
        <p>In the days and weeks after, there is no robust drift. Competitors over days 2 to 10: {P(peerD?.beta)} (t = {T(peerD)}). Customers over days 11 to 40: {P(custD?.beta)} (t = {T(custD)}), and the held-out year has the opposite sign. Suppliers show a drift in the held-out year ({P(supD?.oos_beta)}, t = {OT(supD)}) but none in the four years before ({P(supD?.beta)}, t = {T(supD)}), which looks like a regime (the recent AI capex cycle) rather than a law.</p>
        <p>We also tested the sharper version an investor would trade: if a linked company <i>under-reacted</i> on the event days relative to what its link implied, did it catch up later? Of {n(tr.n)} large historical gaps, <b>{P(tr.hit_rate, 1)}</b> closed, with an average capture of {P(tr.avg_captured, 2)}. That is a coin flip.</p>
        <h2>What it means for investors</h2>
        <ul>
          <li><b>Speed and completeness are the edge, not drift.</b> In large caps the market prices most read-across within two days. The value is knowing, the moment something happens, which of your names it reaches and through which link, especially the second- and third-step ones a sector screen won't show.</li>
          <li><b>Risk, not just return.</b> If competitors reliably move a fifth of the reporting company's move the same day, a book's exposure to a print is measurable before the print. That is what rejo's Book X-ray and its pre-print view use.</li>
          <li><b>Be suspicious of drift claims.</b> Many read-across signals are sold on results from samples where they no longer hold. We will only make a drift call for a link type once its live, out-of-sample track record earns it, and we publish the record.</li>
        </ul>
        <h2>Caveats</h2>
        <p>Links come from today's graph. Applying them to five years of history assumes the relationships existed then; supply relationships are sticky, but this is a known look-ahead. International listings without earnings-date history appear only as linked companies, not as reporters. Moves are measured against a market-cap-weighted index of each company's own sector built from our universe.</p>
        <p><Link href="/product/transmission-desk/">See how the Transmission Desk uses these numbers →</Link></p>
      </>);
    },
  },
  {
    slug: "hidden-supplier-concentration-long-short-books",
    kicker: "Portfolio construction",
    title: "The hidden supplier concentration in long/short books",
    description: "Ten positions that look diversified by ticker can lean on the same three suppliers. Here is what a demo long/short book really depends on once every position is mapped to its suppliers and customers.",
    date: S.coverage.as_of,
    body: () => {
      const top = book.drivers[0], second = book.drivers[1];
      const tw = (book.countries as any[]).find((c) => c.country === "Taiwan");
      return (<>
        <p>Risk reports describe a book by sector, factor and country of listing. None of those show what the businesses depend on. Two semiconductor longs and an equipment long can be three tickers in three sub-industries and still depend on the same foundry; a consumer long and a consumer short can both sell a large share of their volume to the same retailer.</p>
        <p>To make that visible we took a simple demo book of {book.positions.length} positions across semiconductors, consumer staples and autos and mapped each one through rejo's supply graph: its suppliers and customers, plus its suppliers' suppliers at reduced weight.</p>
        <table><thead><tr><th>Position</th><th>Side</th><th>Weight</th></tr></thead>
          <tbody>{(book.positions as any[]).map((p) => <tr key={p.ticker}><td>{p.ticker}</td><td>{p.side}</td><td>{p.weight}%</td></tr>)}</tbody></table>
        <h2>What the book really depends on</h2>
        <p>Adding up the dependencies, <b>{P(top.long, 0)} of the long book leans on {top.name}</b> (through {top.through.join(", ")}), against {P(top.short, 0)} of the shorts. The next driver is {second.name}: {P(second.long, 0)} of longs, {P(second.short, 0)} of shorts.</p>
        <table><thead><tr><th>Driver</th><th>Longs</th><th>Shorts</th><th>Net</th></tr></thead>
          <tbody>{(book.drivers as any[]).slice(0, 6).map((d) => <tr key={d.name}><td>{d.name}</td><td>{P(d.long, 0)}</td><td>{P(d.short, 0)}</td><td>{P(d.net, 0)}</td></tr>)}</tbody></table>
        <p>None of this appears in a sector breakdown. A foundry outage, an export restriction or a capacity shift would hit a large part of the long book at once, and the shorts offset only a small part of it.</p>
        <h2>Shorts that don't hedge what you think</h2>
        <p>The book's shorts were chosen as sector hedges. Mapped through the graph, several of them hang on the same drivers as the longs: {(book.shared as any[]).slice(0, 3).map((s) => `${s.driver} (longs ${s.longs.join(", ")}; shorts ${s.shorts.join(", ")})`).join("; ")}. Whether that offset is wanted depends on the thesis; the point is to see it.</p>
        <h2>Geography behind the positions</h2>
        <p>Weighting each position's direct suppliers by country, {tw ? <>Taiwan accounts for <b>{P(tw.long, 0)}</b> of the long book's supply base against {P(tw.short, 0)} of the shorts</> : "the long book's supply base is concentrated in a few countries"}, a tariff or geopolitical exposure that country-of-listing data doesn't show.</p>
        <h2>From map to P&amp;L</h2>
        <p>Because rejo measures how much a move at one company reaches each kind of linked company (see our <Link href="/insights/how-fast-is-read-across-priced/">five-year study</Link>), a shock to any driver can be translated into an estimated P&amp;L by position, with the path that carries it. That is the Book X-ray's shock simulator.</p>
        <p><Link href="/product/book-xray/">See Book X-ray →</Link></p>
      </>);
    },
  },
  {
    slug: "who-supplies-pepsico",
    kicker: "Supply chain",
    title: `Who supplies PepsiCo? Mapping ${pep.total} suppliers and partners with receipts`,
    description: `PepsiCo's supply base researched from its 10-K, the supplier lists it publishes, import records, press releases and trade press: ${pep.total} suppliers and partners across ${pep.countries_n} countries, and how each one is sourced.`,
    date: S.coverage.as_of,
    body: () => (<>
      <p>Ask a terminal who supplies PepsiCo and you get a short list of listed companies. The real supply base of a global food and beverage company is hundreds of ingredient processors, packaging converters, mills, co-packers, bottlers and logistics firms, most of them private and many outside the United States.</p>
      <p>rejo's research agent mapped it from five kinds of sources: the annual report; the supplier lists PepsiCo publishes itself (palm-oil, fibre and refinery suppliers); public import records; press releases and contract announcements; and trade press. The result: <b>{pep.total} suppliers and partners</b> across {pep.countries_n} countries.</p>
      <h2>What PepsiCo buys</h2>
      <table><thead><tr><th>Category</th><th>Suppliers and partners</th></tr></thead>
        <tbody>{(pep.categories as any[]).map((c) => <tr key={c.category}><td>{c.category}</td><td>{c.n}</td></tr>)}</tbody></table>
      <p>Packaging and raw materials dominate: fibre and corrugated converters, aluminium can and PET suppliers, palm-oil refiners and mills, and ingredient processors. Co-manufacturing (bottlers and co-packers) and licensing relationships (brands PepsiCo distributes or licenses) make up the rest.</p>
      <h2>Where the supply base is</h2>
      <p>Among suppliers with a known country: {(pep.countries as any[]).filter((c) => c.country && c.country !== "unknown").slice(0, 7).map((c) => `${c.country} (${c.n})`).join(", ")}. The palm-oil chain runs largely through Indonesia and Malaysia; fibre and packaging through the US, China, India and Europe.</p>
      <h2>Who buys from PepsiCo</h2>
      <p>The 10-K names Walmart (with Sam's Club) as the largest customer at about 14% of consolidated net revenue. PepsiCo is also the exclusive beverage supplier to restaurant chains under long-term contracts, and distributes partner brands such as Celsius and certain Keurig Dr Pepper brands in some markets.</p>
      <h2>How sure are we?</h2>
      <p>Of the {pep.total} relationships, <b>{pep.verified}</b> are verified: rejo opened the cited page itself and found the supplier named next to PepsiCo or a supply term. Most of the rest are <i>cited</i>: PepsiCo's own supplier lists sit behind a bot filter that refuses automated access, and rejo does not bypass that. Those suppliers were read through a search tool and are shown as cited but not opened, never as verified, and they are not used in calculations.</p>
      <p>That distinction is the point. Every relationship carries its receipt, so an analyst can see why it is there and decide how much weight to give it.</p>
      <h2>Why it matters</h2>
      <ul>
        <li><b>Read-across:</b> a supplier's warning, a mill's grievance case or a packaging price increase reaches PepsiCo and its peers through these links.</li>
        <li><b>Shared suppliers:</b> many of the same processors and converters supply Coca-Cola, Mondelez, Hershey and General Mills, a concentration that matters for anyone long or short the group.</li>
        <li><b>Diligence:</b> sustainability, tariff and sourcing questions start from knowing who the suppliers actually are.</li>
      </ul>
      <p><Link href="/product/supply-chain/">See how rejo builds supply webs →</Link></p>
    </>),
  },
];
