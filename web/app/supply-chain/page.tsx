import { SupplyGraph } from "@/components/graph/SupplyGraph";
import { SupplyOverview } from "@/components/graph/SupplyOverview";
import { PageHead } from "@/components/ui";
import { CHAIN_NAV, SubNav } from "@/components/SubNav";

/** Overview (sector matrix + a company to start from) by default; a company's map with ?focus=; the full network,
 *  for exploring, with ?all=1. */
export default async function SupplyChainPage({ searchParams }: { searchParams: Promise<{ focus?: string; select?: string; all?: string }> }) {
  const sp = await searchParams;
  const focus = sp.focus ? Number(sp.focus) : undefined;
  const select = sp.select ? Number(sp.select) : undefined;   // the map opens unselected; ?select= lights one company
  const all = sp.all === "1";
  return (
    <div className="mx-auto max-w-[1600px] space-y-4 px-7 py-6">
      <SubNav items={CHAIN_NAV} />
      <PageHead eyebrow="Supply chain" title={focus ? "Supply map" : all ? "The full network" : "Who supplies whom"}
        subtitle={focus ? "Suppliers on the left, customers on the right, one more step out on each side; competitors and partners below. Each column shows its strongest links with a source; click any line for its receipts."
          : all ? "Every company in your coverage and every link between them. Dense by nature: search a company or click one to light up its neighbourhood."
          : "Start from a company to see its suppliers and customers, or read across sectors in the matrix."} />
      {(focus || all) && <a href="/supply-chain" className="text-sm text-accent-ink hover:underline">← Overview</a>}
      {focus || all ? <SupplyGraph focus={focus} select={select} height={focus ? 760 : 720} /> : <SupplyOverview />}
    </div>
  );
}
