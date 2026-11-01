import { api } from "@/lib/api-server";
import { LiveView } from "./live-view";

export default async function Live() {
  return <LiveView initial={await api<any[]>("/live?limit=200")} />;
}
