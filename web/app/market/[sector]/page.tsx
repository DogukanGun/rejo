import { api } from "@/lib/api-server";
import { MarketMap } from "../market-map";
import { SectorDetail } from "./sector-detail";

export default async function SectorPage({ params }: { params: Promise<{ sector: string }> }) {
  const sector = decodeURIComponent((await params).sector);
  const [rows, claims, theses] = await Promise.all([
    api<any[]>(`/universe?sector=${encodeURIComponent(sector)}`),
    api(`/claims?sector=${encodeURIComponent(sector)}&decision=act,investigate&sort=date&limit=40&facets=false`),
    api<any[]>("/theses")]);
  return (
    <>
      <MarketMap rows={rows} sectors={[]} only={sector} />
      <SectorDetail sector={sector} rows={rows} claims={claims.items} theses={theses} />
    </>);
}
