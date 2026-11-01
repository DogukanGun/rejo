import { api } from "@/lib/api-server";
import { InboxView } from "./inbox-view";

export default async function InboxPage() {
  return <InboxView initial={await api("/inbox")} />;
}
