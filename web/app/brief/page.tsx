import { api } from "@/lib/api-server";
import { BriefView } from "./brief-view";

export default async function BriefPage() {
  return <BriefView initial={await api("/brief/latest")} />;
}
