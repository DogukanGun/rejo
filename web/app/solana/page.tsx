import { api } from "@/lib/api-server";
import { SolanaView } from "./solana-view";

export default async function SolanaPage() {
  const [cfg, map, strategies, intents, theses] = await Promise.all([
    api("/chain/config"), api("/chain/map"), api<any[]>("/chain/strategies"), api<any[]>("/chain/intents"), api<any[]>("/chain/theses")]);
  return <SolanaView cfg={cfg} map={map} strategies={strategies} intents={intents} theses={theses} />;
}
