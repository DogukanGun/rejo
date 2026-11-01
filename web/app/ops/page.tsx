import { api } from "@/lib/api-server";
import { qs } from "@/lib/api";
import { OpsView } from "./ops-view";

export default async function Ops({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const sp = await searchParams;
  const tab = sp.tab ?? "sources";
  const [sources, spend, streams] = await Promise.all([
    api(`/ops/sources${qs({ channel: sp.channel, status: sp.status, stale: sp.stale, q: sp.q })}`),
    api(`/ops/spend?days=30`), api(`/ops/streams`)]);
  return <OpsView tab={tab} sources={sources} spend={spend} streams={streams} params={sp} />;
}
