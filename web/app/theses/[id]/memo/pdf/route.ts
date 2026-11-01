import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { API_INTERNAL } from "@/lib/api-server";

/** Direct PDF download of the IC memo: headless Chromium opens the memo page as the signed-in user and prints it, so
 *  the file is identical to "Print → Save as PDF" (letterhead, page numbers, watermark, audit appendix).
 *  One render at a time and the browser is closed after each, to keep the server's memory flat. */
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

let queue: Promise<unknown> = Promise.resolve();

function serial<T>(job: () => Promise<T>): Promise<T> {
  const run = queue.then(job, job);
  queue = run.catch(() => undefined);
  return run;
}

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "thesis";

export async function GET(_req: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) return NextResponse.json({ detail: "not found" }, { status: 404 });
  const jar = await cookies();
  const session = jar.get("rejo_session")?.value;
  const lens = jar.get("rejo_lens")?.value;
  // The thesis must be visible to this user before anything is rendered.
  const t = await fetch(`${API_INTERNAL}/theses/${id}`, { cache: "no-store", headers: session ? { "x-rejo-session": session } : {} });
  if (t.status === 401) return NextResponse.json({ detail: "sign in required" }, { status: 401 });
  if (!t.ok) return NextResponse.json({ detail: "not found" }, { status: 404 });
  const thesis = await t.json();
  const port = process.env.PORT ?? "3000";
  const origin = `http://127.0.0.1:${port}`;
  try {
    const pdf = await serial(async () => {
      const { chromium } = await import("playwright-core");
      const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
        args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--font-render-hinting=none"],
      });
      try {
        const ctx = await browser.newContext();
        await ctx.addCookies([
          ...(session ? [{ name: "rejo_session", value: session, domain: "127.0.0.1", path: "/", httpOnly: true }] : []),
          ...(lens ? [{ name: "rejo_lens", value: lens, domain: "127.0.0.1", path: "/" }] : []),
        ]);
        const page = await ctx.newPage();
        const res = await page.goto(`${origin}/theses/${id}/memo`, { waitUntil: "load", timeout: 30000 });
        if (!res || !res.ok()) throw new Error(`memo page: HTTP ${res?.status()}`);
        await page.waitForSelector("article.memo", { timeout: 30000 });   // the memo streams in after the shell
        await page.evaluate(() => document.fonts.ready);
        await page.emulateMedia({ media: "print" });
        return await page.pdf({ preferCSSPageSize: true, printBackground: true });
      } finally {
        await browser.close();
      }
    });
    const name = `rejo-${slug(thesis.title)}-v${thesis.version}.pdf`;
    return new NextResponse(new Uint8Array(pdf), {
      headers: { "content-type": "application/pdf", "content-disposition": `attachment; filename="${name}"`, "cache-control": "no-store" },
    });
  } catch (e) {
    console.error("memo pdf", e);
    return NextResponse.json({ detail: "the PDF could not be rendered; use Print instead" }, { status: 503 });
  }
}
