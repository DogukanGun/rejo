import { api } from "@/lib/api-server";
import { KnowledgeView } from "./knowledge-view";

export default async function KnowledgePage() {
  return <KnowledgeView initial={await api("/notes?limit=80")} />;
}
