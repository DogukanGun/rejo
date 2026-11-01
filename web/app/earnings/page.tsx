import { api } from "@/lib/api-server";
import { EarningsView } from "./earnings-view";

export default async function EarningsPage() {
  return <EarningsView initial={await api("/earnings?days=42")} />;
}
