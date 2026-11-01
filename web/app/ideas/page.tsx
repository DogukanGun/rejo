import { api } from "@/lib/api-server";
import { IdeasView } from "./ideas-view";

export default async function IdeasPage() {
  return <IdeasView initial={await api("/auto/candidates")} />;
}
