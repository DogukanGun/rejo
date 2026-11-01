import { api } from "@/lib/api-server";
import { RipplesView } from "./ripples-view";

export default async function RipplesPage({ searchParams }: { searchParams: Promise<{ hours?: string }> }) {
  const sp = await searchParams;
  const [rip, diffs] = await Promise.all([api(`/ripples?hours=${sp.hours ?? "168"}`), api<any[]>("/filing-diffs")]);
  return <RipplesView rip={rip} diffs={diffs} hours={sp.hours ?? "168"} />;
}
