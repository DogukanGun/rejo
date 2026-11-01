import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { withLens } from "@/lib/api";

/** The API on the private network (never exposed publicly). */
export const API_INTERNAL = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

/** Server-component fetch: scoped to the workspace lens, acting as the signed-in user. No cache: the data is live. */
export async function api<T = any>(path: string): Promise<T> {
  const jar = await cookies();
  const lens = jar.get("rejo_lens")?.value;
  const session = jar.get("rejo_session")?.value;
  const r = await fetch(`${API_INTERNAL}${withLens(path, lens ? decodeURIComponent(lens) : undefined)}`, {
    cache: "no-store", headers: session ? { "x-rejo-session": session } : {},
  });
  if (r.status === 401) redirect("/login");
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

export async function lensParam(): Promise<string | null> {
  const v = (await cookies()).get("rejo_lens")?.value;
  return v ? decodeURIComponent(v) : null;
}
