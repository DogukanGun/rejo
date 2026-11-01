import type { Metadata, Viewport } from "next";
import { Inter, Instrument_Serif, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import { Motion } from "@/components/motion/Motion";
import { DESCRIPTION, ORG, SITE, jsonLd } from "@/lib/site";

const sans = Inter({ variable: "--font-inter", subsets: ["latin"], display: "swap" });
const serif = Instrument_Serif({ variable: "--font-serif-display", subsets: ["latin"], weight: "400", style: ["normal", "italic"], display: "swap" });
const mono = JetBrains_Mono({ variable: "--font-jet", subsets: ["latin"], display: "swap" });

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: { default: "rejo: follow every link. Supply-chain read-across and book x-ray for investors", template: "%s · rejo" },
  description: DESCRIPTION,
  applicationName: "rejo",
  keywords: ["supply chain read-across", "investment research", "long/short equity", "hedge fund research tool", "portfolio concentration",
    "supplier risk", "earnings read-through", "channel checks", "investment thesis tracking", "fundamental investing"],
  alternates: { canonical: "/" },
  openGraph: { type: "website", siteName: "rejo", locale: "en_US", url: SITE },
  twitter: { card: "summary_large_image" },
  robots: { index: true, follow: true },
  icons: { icon: "/icon.svg" },
};

export const viewport: Viewport = {
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#f6f1e7" }, { media: "(prefers-color-scheme: dark)", color: "#121212" }],
};

// Cookie-free page-view beacon: path and referrer only, no identifiers. Logged by the web server.
const BEACON = `try{navigator.sendBeacon&&navigator.sendBeacon('/a',JSON.stringify({p:location.pathname,r:document.referrer||''}))}catch(e){}`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${sans.variable} ${serif.variable} ${mono.variable}`}>
      <body className="font-sans">
        <noscript><style>{`.reveal{opacity:1!important;transform:none!important}`}</style></noscript>
        <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(ORG)} />
        <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd({ "@context": "https://schema.org", "@type": "WebSite", name: "rejo", url: SITE })} />
        <a href="#main" className="sr-only focus:not-sr-only">Skip to content</a>
        <Header />
        <main id="main">{children}</main>
        <Footer />
        <Motion />
        <script dangerouslySetInnerHTML={{ __html: BEACON }} />
      </body>
    </html>
  );
}
