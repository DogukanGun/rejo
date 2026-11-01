import { api } from "@/lib/api-server";
import { WatchlistsView } from "./watchlists-view";

export default async function Watchlists({ searchParams }: { searchParams: Promise<{ tab?: string }> }) {
  const sp = await searchParams;
  const [lists, searches, alerts] = await Promise.all([api<any[]>("/watchlists"), api<any[]>("/searches"), api<any[]>("/alerts")]);
  return <WatchlistsView tab={sp.tab ?? "lists"} lists={lists} searches={searches} alerts={alerts} />;
}
