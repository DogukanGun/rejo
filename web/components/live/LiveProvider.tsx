"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { API } from "@/lib/api";

export type LiveEvent = { kind: string; at: string; [k: string]: any };
type Toast = { id: number; text: string; href?: string; tone: string };

type Ctx = {
  status: "connecting" | "live" | "reconnecting";
  events: LiveEvent[];
  unread: Record<string, number>;
  markRead: (kind: string) => void;
  flashedEntities: Set<number>;
  flashedSources: Set<string>;
  toasts: Toast[];
  dismiss: (id: number) => void;
  subscribe: (fn: (e: LiveEvent) => void) => () => void;
};

const LiveCtx = createContext<Ctx | null>(null);
export const useLive = () => useContext(LiveCtx)!;

/** One EventSource for the whole app. Pages subscribe for refreshes; the shell shows counts and toasts. */
export function LiveProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<Ctx["status"]>("connecting");
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [unread, setUnread] = useState<Record<string, number>>({});
  const [flashedEntities, setFE] = useState<Set<number>>(new Set());
  const [flashedSources, setFS] = useState<Set<string>>(new Set());
  const [toasts, setToasts] = useState<Toast[]>([]);
  const subs = useRef(new Set<(e: LiveEvent) => void>());
  const tid = useRef(0);

  useEffect(() => {
    if (location.pathname.startsWith("/v/")) return;   // public personal pages have no live feed
    const es = new EventSource(`${API}/events/stream`);
    es.onopen = () => setStatus("live");
    es.onerror = () => setStatus("reconnecting");
    const on = (m: MessageEvent) => {
      const ev: LiveEvent = JSON.parse(m.data);
      setEvents((l) => [ev, ...l].slice(0, 300));
      setUnread((u) => ({ ...u, [ev.kind]: (u[ev.kind] ?? 0) + 1 }));
      if (ev.kind === "item.new" && ev.source_id) {
        setFS((s) => new Set(s).add(ev.source_id));
        setTimeout(() => setFS((s) => { const n = new Set(s); n.delete(ev.source_id); return n; }), 3000);
      }
      if (ev.kind === "claim.new" && Array.isArray(ev.entity_ids)) {
        setFE((s) => new Set([...s, ...ev.entity_ids]));
        setTimeout(() => setFE(new Set()), 3000);
      }
      if (ev.kind === "thesis.event") {
        const id = ++tid.current;
        setToasts((t) => [...t, { id, tone: ev.effect, href: `/theses/${ev.thesis_id}`,
          text: `Thesis #${ev.thesis_id}: ${String(ev.effect).replace("_", " ")} (${ev.match})` }]);
        setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 12000);
      }
      if (ev.kind === "thesis.auto") {
        const id = ++tid.current;
        setToasts((t) => [...t, { id, tone: "strengthen", href: `/theses/${ev.thesis_id}`,
          text: `rejo ${ev.action === "revised" ? "revised" : "wrote"} a thesis: ${ev.title}` }]);
        setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 15000);
      }
      if (ev.kind === "alert.hit") {
        const id = ++tid.current;
        setToasts((t) => [...t, { id, tone: "alert", href: `/watchlists?tab=alerts`,
          text: `Alert “${ev.search_name}”: ${ev.n} new matching claim${ev.n === 1 ? "" : "s"}` }]);
        setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 10000);
      }
      subs.current.forEach((fn) => fn(ev));
    };
    for (const k of ["item.new", "claim.new", "thesis.event", "source.health", "alert.hit", "belief.update", "ripple.new", "brief.ready", "thesis.auto", "note.updated", "signal.new"]) es.addEventListener(k, on);
    return () => es.close();
  }, []);

  const markRead = useCallback((kind: string) => setUnread((u) => ({ ...u, [kind]: 0 })), []);
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const subscribe = useCallback((fn: (e: LiveEvent) => void) => {
    subs.current.add(fn);
    return () => { subs.current.delete(fn); };
  }, []);

  return (
    <LiveCtx.Provider value={{ status, events, unread, markRead, flashedEntities, flashedSources, toasts, dismiss, subscribe }}>
      {children}
    </LiveCtx.Provider>
  );
}

/** Call `refresh` (debounced) when any of the given event kinds arrive. */
export function useLiveRefresh(kinds: string[], refresh: () => void, delay = 1500) {
  const { subscribe } = useLive();
  const t = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => subscribe((e) => {
    if (!kinds.includes(e.kind)) return;
    if (t.current) clearTimeout(t.current);
    t.current = setTimeout(refresh, delay);
  }), [subscribe, refresh, delay, kinds.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
}
