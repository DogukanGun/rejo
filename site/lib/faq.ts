import { S } from "@/lib/site";

const c = S.coverage;
const tr = S.transmission.track_record;

export const FAQ: [string, string][] = [
  ["What is rejo?",
    `rejo is a research desk for fundamental and long/short equity investors. It reads filings, company news in each company's own language, trade press, regulators and supplier disclosures across ${c.companies} large-cap companies, turns them into cited claims, and connects every company to its suppliers, customers and competitors. When something happens at one company, rejo shows every listed name it reaches, how much each should move, and what hasn't moved yet.`],
  ["How is this different from a supply-chain screen in a terminal?",
    "Terminal supply-chain data is a lookup: you open a company and read its relationships. rejo turns the same idea into a trigger. An event propagates along the links (including through private and foreign suppliers, up to three steps away) to every name it reaches, with an expected move calibrated on five years of earnings prints, the move so far, whether estimates have caught up, and the receipt behind each link."],
  ["Where does the data come from?",
    `About ${c.sources.toLocaleString()} sources: SEC filings and XBRL financials, company news in local languages, trade press, regulators, central banks, prediction markets, and supplier disclosures that companies publish themselves (palm-oil mill lists, packaging traceability data, supplier lists). Market data covers ${c.price_years} years of daily prices and ${c.earnings_prints.toLocaleString()} earnings prints.`],
  ["What does 'every number has a receipt' mean?",
    "Every claim keeps the verbatim quote and the link it came from. Supplier relationships are only marked verified when rejo opened the cited page itself and found the supplier named next to the company. Theses may only cite claims they were given, and numbers in notes must match their source. Where rejo could not open a page, it says so."],
  ["Does rejo predict prices?",
    `No. rejo measures how news travels between linked companies. Our own five-year test shows that for large caps most read-across is priced within two days, and that the later catch-up is not reliable (of ${tr.n.toLocaleString()} large historical gaps, ${Math.round(tr.hit_rate * 100)}% closed). We publish that result and only make a drift call for a link type once its live track record earns it. The value is seeing the whole map immediately, not a black-box signal.`],
  ["Can I use my own portfolio?",
    "Yes. Book X-ray takes your longs and shorts (pasted or uploaded as CSV) and shows what they really depend on: hidden concentrations on one supplier or customer, longs and shorts that hang on the same company, supplier geography, and what a shock anywhere does to your P&L. Your book is private to your account."],
  ["Which industries are covered?",
    `All eleven GICS sectors, organised into ${c.industries} industries, each with its own value chain and KPIs: from semis and AI infrastructure to pharma and biotech, oil and gas, banks, insurance, retail and consumer brands, autos, aerospace and defense, utilities, real estate and more.`],
  ["Who is rejo for?",
    "Portfolio managers and analysts at long-only asset managers and long/short hedge funds who cover 30 to 80 names, need to know what an event means for their book within minutes, and want to see the evidence before they act."],
  ["How do I get access?",
    "rejo is invite-only while we onboard funds one by one. Request access with your work email; we review every request personally and send a sign-in link once approved."],
];
