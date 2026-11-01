import { api } from "@/lib/api-server";
import { CompanyView } from "./company-view";

export default async function CompanyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const e = await api(`/entities/${id}?days=60`);
  const [claims, lists, prices, links, diffs] = await Promise.all([
    api(`/claims?entity=${id}&limit=200&sort=date&lens=all`), api<any[]>("/watchlists"),
    e.ticker ? api(`/prices/${e.ticker}?range=6mo`).catch(() => null) : Promise.resolve(null),
    api(`/entities/${id}/links`).catch(() => null), api<any[]>("/filing-diffs").catch(() => [])]);
  return <CompanyView e={e} claims={claims} lists={lists} prices={prices} links={links} diffs={diffs.filter((d) => e.ticker && d.ticker === e.ticker)} />;
}
