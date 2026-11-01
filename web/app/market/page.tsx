import { api } from "@/lib/api-server";
import { MarketMap } from "./market-map";

export default async function MarketPage() {
  const [rows, sectors] = await Promise.all([api<any[]>("/universe"), api<any[]>("/sectors")]);
  return <MarketMap rows={rows} sectors={sectors} />;
}
