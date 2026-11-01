import { api } from "@/lib/api-server";
import { ChannelView } from "./channel-view";

export default async function ChannelPage() {
  return <ChannelView initial={await api("/channel?status=all&limit=600")} />;
}
