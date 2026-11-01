import { api } from "@/lib/api-server";
import { qs } from "@/lib/api";
import { DeskView } from "./desk-view";

export default async function Desk({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const sp = await searchParams;
  const params = { channel: sp.channel, hours: sp.hours ?? "72", watchlist: sp.watchlist };
  const [desk, lists, brief] = await Promise.all([api(`/desk${qs(params)}`), api<any[]>("/watchlists"), api("/brief/latest").catch(() => null)]);
  return <DeskView initial={desk} lists={lists} params={params} brief={brief} />;
}
