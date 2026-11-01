import { api } from "@/lib/api-server";
import { GridView } from "./grid-view";

export default async function GridPage({ searchParams }: { searchParams: Promise<{ id?: string; watchlist?: string }> }) {
  const sp = await searchParams;
  const [grids, lists] = await Promise.all([api<any[]>("/grids"), api<any[]>("/watchlists")]);
  const id = sp.id ? Number(sp.id) : grids[0]?.id;
  const grid = id ? await api(`/grids/${id}`).catch(() => null) : null;
  return <GridView grids={grids} lists={lists} grid={grid} presetWatchlist={sp.watchlist ? Number(sp.watchlist) : null} />;
}
