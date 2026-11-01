import { api } from "@/lib/api-server";
import { DeskView } from "./desk-view";

export default async function EdgePage() {
  return <DeskView initial={await api("/transmission/desk?limit=300")} />;
}
