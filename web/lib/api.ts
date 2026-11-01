/** Browser calls go same-origin to /api (Next rewrites them to the internal API), so the session cookie travels and
 * the API itself is never exposed. */
export const API = "/api";

/** Append the workspace lens (industries in scope) unless the path sets its own. */
export function withLens(path: string, lens?: string | null): string {
  if (!lens || /[?&]lens=/.test(path)) return path;
  return `${path}${path.includes("?") ? "&" : "?"}lens=${encodeURIComponent(lens)}`;
}

/** The lens cookie in the browser (null on the server or before onboarding). */
export function clientLens(): string | null {
  if (typeof document === "undefined") return null;
  const m = document.cookie.match(/(?:^|; )rejo_lens=([^;]*)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export function setClientLens(param: string) {
  document.cookie = `rejo_lens=${encodeURIComponent(param)}; path=/; max-age=${60 * 60 * 24 * 365}; samesite=lax`;
}

/** Client-side fetch, scoped to the lens. */
export async function capi<T = any>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${withLens(path, clientLens())}`, { credentials: "same-origin", ...init });
  if (r.status === 401 && typeof window !== "undefined" && !location.pathname.startsWith("/login")) {
    location.href = `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
  }
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

/** POST/PUT/PATCH/DELETE to the API; throws the API's own message (e.g. "a company needs at least one admin"). */
export async function call<T = any>(path: string, method = "POST", body?: unknown): Promise<T> {
  const r = await fetch(`${API}${path}`, { method, credentials: "same-origin",
    headers: body !== undefined ? { "content-type": "application/json" } : undefined, body: body !== undefined ? JSON.stringify(body) : undefined });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `HTTP ${r.status}`);
  return d;
}

export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "" && v !== false) p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

export function fmtDate(s?: string | null): string {
  if (!s) return "—";
  return String(s).slice(0, 10);
}

export function ago(s?: string | null): string {
  if (!s) return "never";
  const m = (Date.now() - new Date(s).getTime()) / 60000;
  if (m < 1) return "now";
  if (m < 60) return `${Math.round(m)}m`;
  if (m < 1440) return `${Math.round(m / 60)}h`;
  return `${Math.round(m / 1440)}d`;
}

export function pct(v?: number | null, digits = 1): string {
  if (v === null || v === undefined) return "—";
  return `${v > 0 ? "+" : ""}${(v * 100).toFixed(digits)}%`;
}

export function usd(v?: number | null): string {
  if (v === null || v === undefined) return "—";
  return v < 1 ? `$${v.toFixed(3)}` : `$${v.toFixed(2)}`;
}
