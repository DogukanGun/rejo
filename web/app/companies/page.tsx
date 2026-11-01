import { api } from "@/lib/api-server";
import { qs } from "@/lib/api";
import { CompaniesView } from "./companies-view";

export default async function Companies({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const sp = await searchParams;
  const params = { window: sp.window ?? "7", kind: sp.kind === "all" ? undefined : sp.kind ?? "company", layer: sp.layer, min_sources: sp.min_sources ?? "2", with_theses: sp.with_theses };
  const [radar, lists] = await Promise.all([api(`/radar${qs(params)}`), api<any[]>("/watchlists")]);
  return <CompaniesView initial={radar} params={params} lists={lists} />;
}
