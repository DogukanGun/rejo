import Link from "next/link";
import { api, lensParam } from "@/lib/api-server";
import { Logo, SECTOR } from "@/components/brand";
import { PageHead } from "@/components/ui";

/** All industries at a glance: yours first, then the rest. */
export default async function IndustriesPage() {
  const [d, lens] = await Promise.all([api("/industries?lens=all"), lensParam()]);
  const mine = new Set((lens ?? "").split(",").filter((t) => t.startsWith("ind:")).map((t) => t.slice(4)));
  const all = d.sectors.flatMap((s: any) => s.industries.map((i: any) => ({ ...i, sector: s.sector })));
  const sorted = [...all.filter((i: any) => mine.has(i.slug)), ...all.filter((i: any) => !mine.has(i.slug))];
  return (
    <div className="mx-auto max-w-[1300px] space-y-6 px-8 py-7">
      <PageHead eyebrow="Industries" title="Every industry, its value chain and what is moving"
        subtitle="Seventeen industries across the eleven GICS sectors. Open one for its value chain, KPI board, channel-check gaps, upcoming prints and theses."
        actions={<Link href="/welcome" className="text-sm font-[600] text-accent-ink hover:underline">Change my coverage →</Link>} />
      <div className="grid gap-x-8 gap-y-7 md:grid-cols-2 xl:grid-cols-3">
        {sorted.map((i: any) => (
          <Link key={i.slug} href={`/industry/${i.slug}`} className="group block border-t-2 border-t-fg pt-2">
            <div className="flex items-center gap-2"><span className="h-2 w-2" style={{ background: SECTOR[i.sector]?.color }} />
              <span className="kicker quiet">{i.sector}</span>{mine.has(i.slug) && <span className="kicker ml-auto">In your coverage</span>}</div>
            <div className="headline mt-1 text-[28px] leading-tight group-hover:underline">{i.name}</div>
            <div className="mt-1 text-xs text-fg-2">{i.stages.join(" → ")}</div>
            <div className="mt-2 flex -space-x-1">{i.top.map((t: any) => <Logo key={t.id} id={t.id} size={26} radius={2} name={t.ticker ?? t.name} />)}</div>
            <div className="num mt-2 text-xs text-muted">{i.companies} companies · ${(i.market_cap / 1e12).toFixed(1)}T · {i.evidence} claims · {i.evidence_7d} strong this week · {i.theses} live theses</div>
          </Link>))}
      </div>
    </div>
  );
}
