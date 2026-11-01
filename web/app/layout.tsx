import type { Metadata } from "next";
import { Inter, Instrument_Serif, JetBrains_Mono } from "next/font/google";
import { cookies } from "next/headers";
import { Suspense } from "react";
import "./globals.css";
import { LiveProvider } from "@/components/live/LiveProvider";
import { Shell } from "@/components/shell/Shell";

const sans = Inter({ variable: "--font-inter", subsets: ["latin"] });
const serif = Instrument_Serif({ variable: "--font-serif-display", subsets: ["latin"], weight: "400", style: ["normal", "italic"] });
const mono = JetBrains_Mono({ variable: "--font-jet", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "rejo — research desk",
  description: "From frontier signal to audited investment thesis, monitored against the facts that would kill it.",
};

// Runs before paint so the stored theme never flashes.
const THEME_SCRIPT = `try{var t=localStorage.getItem("rejo:theme");if(t==="dark"||t==="light")document.documentElement.dataset.theme=t}catch(e){}`;

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  // Keyed by the coverage lens: changing it re-renders the server data and remounts the page's client state in place.
  const lens = (await cookies()).get("rejo_lens")?.value ?? "none";
  return (
    <html lang="en" className={`${sans.variable} ${serif.variable} ${mono.variable}`} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
      <body className="font-sans">
        <LiveProvider>
          <Suspense>
            <Shell><div key={lens} className="contents">{children}</div></Shell>
          </Suspense>
        </LiveProvider>
      </body>
    </html>
  );
}
