import { api } from "@/lib/api-server";
import { qs } from "@/lib/api";
import { EvidenceView } from "./evidence-view";

const KEYS = ["decision", "industry", "stage", "tier", "channel", "evidence_class", "entity", "metric_key", "q", "date_from", "date_to", "sort"];

export default async function Evidence({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const sp = await searchParams;
  const params = Object.fromEntries(KEYS.map((k) => [k, sp[k]]));
  const data = await api(`/claims${qs({ ...params, limit: 100 })}`);
  return <EvidenceView key={JSON.stringify(params)} initial={data} params={params} />;
}
