import { api } from "@/lib/api-server";
import { TruthView } from "./truth-view";

export default async function TruthPage() {
  const [d, q] = await Promise.all([api("/truth/summary"), api("/quality").catch(() => null)]);
  return <TruthView d={d} q={q} />;
}
