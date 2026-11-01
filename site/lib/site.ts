import snapshot from "@/data/snapshot.json";

export const SITE = "https://investrejo.com";
export const APP = process.env.NEXT_PUBLIC_APP_URL ?? "https://app.investrejo.com";
export const NAME = "rejo";
export const TAGLINE = "Follow every link.";
export const DESCRIPTION =
  "rejo is the research desk for fundamental and long/short investors: when something happens at one company, see every supplier, customer and competitor it reaches, how much each should move, what hasn't moved yet, and what your book really depends on. Every number with its receipt.";

export const S = snapshot as any;

export const pct = (v?: number | null, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`);
export const n = (v?: number | null) => (v == null ? "—" : Number(v).toLocaleString("en-US"));
export const money = (v?: number | null) => {
  if (v == null) return "—";
  const a = Math.abs(v);
  return a >= 1e12 ? `$${(v / 1e12).toFixed(2)}T` : a >= 1e9 ? `$${(v / 1e9).toFixed(2)}B` : `$${(v / 1e6).toFixed(0)}M`;
};
/** Strip internal input references like [D3] or [D1-D4] from model-written text. */
export const clean = (t?: string | null) => (t ?? "").replace(/\s*\[D\d+(?:[-–,\s]*D?\d+)*\]/g, "").replace(/\s{2,}/g, " ").trim();

export const PRODUCTS = [
  { slug: "transmission-desk", name: "Transmission Desk", short: "What hasn't moved yet",
    desc: "Every print, guidance change or supplier event, followed along supplier, customer and competitor links to every listed name it reaches: expected move, what has moved, the gap, and whether estimates have caught up." },
  { slug: "book-xray", name: "Book X-ray", short: "What your book really depends on",
    desc: "Your longs and shorts seen through the supply graph: hidden concentrations on one foundry or customer, longs and shorts that hang on the same company, supplier geography, and a shock simulator." },
  { slug: "supply-chain", name: "Deep supply webs", short: "Every supplier, with receipts",
    desc: "Researched supplier and customer webs for every company, private and foreign suppliers included, each relationship verified against the page it came from." },
  { slug: "theses", name: "Living theses", short: "A probability that moves with evidence",
    desc: "Investment theses written from cited evidence, with pillars, kill facts that fire on new data, and a probability that updates as each new fact arrives." },
  { slug: "channel-checks", name: "Channel checks & earnings prep", short: "The bar before the print",
    desc: "Next quarter estimated from suppliers, customers and peers, set against consensus, with a prep sheet three days before each print and a post-mortem after." },
] as const;

export function jsonLd(obj: object) {
  return { __html: JSON.stringify(obj).replace(/</g, "\\u003c") };
}

export const ORG = {
  "@context": "https://schema.org", "@type": "Organization", name: "rejo", url: SITE, logo: `${SITE}/icon.svg`,
  description: DESCRIPTION, sameAs: [],
};

export function crumbs(items: [string, string][]) {
  return { "@context": "https://schema.org", "@type": "BreadcrumbList",
    itemListElement: items.map(([name, path], i) => ({ "@type": "ListItem", position: i + 1, name, item: `${SITE}${path}` })) };
}
