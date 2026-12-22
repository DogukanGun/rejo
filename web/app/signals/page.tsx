import { api } from "@/lib/api-server";
import { qs } from "@/lib/api";
import { SignalsView } from "./signals-view";

export default async function SignalsPage({ searchParams }: { searchParams: Promise<{ days?: string; kind?: string; watchlist?: string; sev?: string }> }) {
  const sp = await searchParams;
  const f = { days: sp.days ?? "30", kind: sp.kind ?? "", watchlist: sp.watchlist ?? "", sev: sp.sev ?? "2" };
  const [data, lists] = await Promise.all([
    api(`/signals${qs({ days: f.days, kind: f.kind, watchlist: f.watchlist, min_severity: f.sev })}`), api<any[]>("/watchlists")]);
  return <SignalsView data={data} lists={lists} f={f} />;
}
