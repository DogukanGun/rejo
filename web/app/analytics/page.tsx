import { api } from "@/lib/api-server";
import { ScreenView } from "./screen-view";

export default async function AnalyticsPage() {
  return <ScreenView rows={await api<any[]>("/screen")} />;
}
