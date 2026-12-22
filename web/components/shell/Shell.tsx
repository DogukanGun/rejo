"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { capi, usd } from "@/lib/api";
import { useLive } from "@/components/live/LiveProvider";
import { CommandPalette } from "@/components/palette/CommandPalette";
import { Peek } from "@/components/drawer/Peek";
import { Kbd } from "@/components/ui";
import { LensSwitcher } from "@/components/lens/LensSwitcher";
import { clientLens } from "@/lib/api";

type NavItem = { href: string; label: string; key: string; badge?: string; also?: string[] };
/** Masthead sections; each has its pages in the second row. */
const SECTIONS: [string, NavItem[]][] = [
  ["Today", [
    { href: "/inbox", label: "Inbox", key: "f", badge: "belief.update" },
    { href: "/brief", label: "Brief", key: "b", badge: "belief.update" },
    { href: "/", label: "Desk", key: "d", badge: "claim.new" },
    { href: "/live", label: "Live wire", key: "l", badge: "item.new" },
    { href: "/industries", label: "Industries", key: "y", also: ["/industry", "/welcome"] },
  ]],
  ["Research", [
    { href: "/theses", label: "Theses", key: "t", badge: "thesis.event" },
    { href: "/ideas", label: "Idea engine", key: "i", badge: "thesis.auto" },
    { href: "/knowledge", label: "Knowledge", key: "k", badge: "note.updated" },
    { href: "/evidence", label: "Evidence", key: "e" },
    { href: "/grid", label: "Grid", key: "g" },
  ]],
  ["Markets", [
    { href: "/market", label: "Market map", key: "m" },
    { href: "/companies", label: "Companies", key: "c", also: ["/entities"] },
    { href: "/signals", label: "Signals", key: "j", badge: "signal.new" },
    { href: "/earnings", label: "Earnings", key: "n" },
    { href: "/analytics", label: "Screener", key: "a" },
    { href: "/watchlists", label: "Watchlists", key: "w", badge: "alert.hit" },
  ]],
  ["Edge", [
    { href: "/edge", label: "Transmission", key: "x", badge: "transmission.updated" },
    { href: "/book", label: "Book X-ray", key: "p" },
  ]],
  ["Chain", [
    { href: "/supply-chain", label: "Supply chain", key: "s" },
    { href: "/channel", label: "Channel checks", key: "h" },
    { href: "/ripples", label: "Read-across", key: "r", badge: "ripple.new" },
    { href: "/solana", label: "Blockchain & intents", key: "z" },
  ]],
  ["Trust", [
    { href: "/truth", label: "Track record", key: "u" },
    { href: "/review", label: "Review queue", key: "v" },
  ]],
  ["System", [{ href: "/ops", label: "Sources & ops", key: "o" }]],
];
const ALL: NavItem[] = SECTIONS.flatMap(([, items]) => items);
const isOn = (n: NavItem, path: string) => n.href === "/" ? path === "/" : [n.href, ...(n.also ?? [])].some((h) => path === h || path.startsWith(h + "/"));

function Icon({ d }: { d: string }) {
  return <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={d} /></svg>;
}

/** rejo mark: a vermilion square stamp with a serif r. */
export function RejoMark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="2" fill="var(--accent)" />
      <text x="16" y="24" textAnchor="middle" fontFamily="var(--font-serif-display), Georgia, serif" fontSize="24" fill="#fff">r</text>
    </svg>
  );
}

/** Who is signed in; sign out; admin link for admins. Hidden in local single-user mode. */
function UserMenu() {
  const [me, setMe] = useState<any>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { fetch("/api/auth/me").then((r) => r.json()).then(setMe).catch(() => {}); }, []);
  if (!me?.user) return null;
  const out = async () => { await fetch("/api/auth/logout", { method: "POST" }); location.href = "/login"; };
  return (
    <div className="relative">
      <button onClick={() => setOpen((o) => !o)} className="flex h-8 w-8 items-center justify-center rounded-sm border border-line-2 text-xs font-[700] hover:border-fg"
        title={me.user.email} aria-label="Account">{(me.user.name || me.user.email).slice(0, 1).toUpperCase()}</button>
      {open && (
        <div className="absolute right-0 z-50 mt-1 w-56 border border-line-2 bg-panel p-1 text-sm shadow-[var(--shadow-2)]">
          <div className="border-b border-line px-2 py-1.5 text-xs text-muted">{me.user.email}
            {me.org?.name && <span className="block text-fg-2">{me.org.name} · {me.org.role}</span>}</div>
          <Link href="/team" onClick={() => setOpen(false)} className="block px-2 py-1.5 hover:bg-hover">Team</Link>
          {me.user.is_admin && <Link href="/admin" onClick={() => setOpen(false)} className="block px-2 py-1.5 hover:bg-hover">Admin</Link>}
          <button onClick={out} className="block w-full px-2 py-1.5 text-left hover:bg-hover">Sign out</button>
        </div>)}
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [spend, setSpend] = useState<number | null>(null);
  const router = useRouter();
  const pathname = usePathname();
  const { status, unread, markRead, toasts, dismiss, subscribe } = useLive();
  const gPressed = useRef(0);

  const bare = pathname.startsWith("/login") || pathname.startsWith("/v/");   // signed-out pages: no shell, no app calls
  useEffect(() => {  // first run: choose coverage before anything else
    if (!bare && !clientLens() && pathname !== "/welcome") router.replace("/welcome");
  }, [pathname, router, bare]);
  useEffect(() => {
    try {
      setTheme((document.documentElement.dataset.theme as "light" | "dark") || "light");
    } catch {}
  }, []);
  useEffect(() => {
    if (bare) return;
    const load = () => capi("/ops/spend?days=1").then((d) => setSpend(d.days.at(-1)?.total ?? 0)).catch(() => {});
    load();
    return subscribe((e) => { if (e.kind === "claim.new") load(); });
  }, [subscribe, bare]);
  useEffect(() => {
    for (const n of ALL) if (n.badge && isOn(n, pathname)) markRead(n.badge);
  }, [pathname, markRead]);

  const toggleTheme = () => {
    const t = theme === "light" ? "dark" : "light";
    setTheme(t);
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("rejo:theme", t); } catch {}
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest("input, textarea, select, [contenteditable=true]");
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPaletteOpen((o) => !o); return; }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") { const f = document.querySelector<HTMLInputElement>("[data-filter]"); if (f) { e.preventDefault(); f.focus(); } return; }
      if (e.key === "g" && Date.now() - gPressed.current > 800) { gPressed.current = Date.now(); return; }
      if (Date.now() - gPressed.current < 800) {
        const n = ALL.find((x) => x.key === e.key);
        if (n) { e.preventDefault(); router.push(n.href); }
        gPressed.current = 0;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);

  const section = SECTIONS.find(([, items]) => items.some((n) => isOn(n, pathname))) ?? SECTIONS[0];
  const unreadIn = (items: NavItem[]) => items.reduce((t, n) => t + (n.badge ? unread[n.badge] ?? 0 : 0), 0);
  const today = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

  if (bare) return <main className="min-h-screen bg-bg">{children}</main>;

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-bg">
      <header className="shrink-0 border-b border-line-2 bg-bg">
        <div className="flex h-[58px] items-stretch gap-8 px-6">
          <Link href="/" className="flex items-center gap-2.5">
            <RejoMark size={24} />
            <span className="headline text-2xl leading-none">rejo</span>
          </Link>
          <nav className="flex items-stretch gap-6" aria-label="Sections">
            {SECTIONS.map(([name, items]) => {
              const n = unreadIn(items);
              return (
                <Link key={name} href={items[0].href} className={`mast-link ${section[0] === name ? "on" : ""}`}>
                  {name}{n > 0 && <span className="ml-1 mb-2 h-1.5 w-1.5 rounded-full bg-accent" title={`${n} new`} />}
                </Link>);
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-xs text-fg-2">
            <button onClick={() => setPaletteOpen(true)}
              className="flex h-8 w-[260px] items-center gap-2 rounded-sm border border-line-2 bg-panel px-2.5 text-left text-sm text-muted hover:border-line-3">
              <Icon d="M11 4a7 7 0 1 0 0 14 7 7 0 1 0 0-14M20 20l-4-4" />
              <span className="flex-1">Search or jump…</span><Kbd>⌘K</Kbd>
            </button>
            <span className="flex items-center gap-1.5" title={`Event stream: ${status}`}>
              <span className={`h-1.5 w-1.5 rounded-full ${status === "live" ? "bg-up" : "bg-[var(--warn)]"}`} />{status === "live" ? "Live" : "Reconnecting"}
            </span>
            {spend != null && <Link href="/ops?tab=spend" className="num hover:text-fg" title="xAI + twitterapi.io spend today">{usd(spend)} today</Link>}
            <button onClick={toggleTheme} className="rounded-sm p-1 hover:bg-hover" title={theme === "light" ? "Dark mode" : "Light mode"} aria-label="Toggle theme">
              <Icon d={theme === "light" ? "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" : "M12 4v2M12 18v2M4 12h2M18 12h2M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8"} />
            </button>
            <Link href="/theses?new=" className="rounded-sm bg-accent px-3 py-1.5 text-sm font-[600] text-white hover:bg-[var(--accent-hover)]">New thesis</Link>
            <UserMenu />
          </div>
        </div>
        <div className="flex h-10 items-stretch gap-5 border-t border-line px-6">
          <span className="kicker flex items-center">{section[0]}</span>
          {section[1].map((n) => {
            const c = n.badge ? unread[n.badge] ?? 0 : 0;
            return (
              <Link key={n.href} href={n.href} title={`g ${n.key}`}
                className={`relative flex items-center text-sm ${isOn(n, pathname) ? "font-[600] text-fg after:absolute after:inset-x-0 after:-bottom-px after:h-[2px] after:bg-fg" : "text-fg-2 hover:text-fg"}`}>
                {n.label}{c > 0 && <span className="num ml-1.5 rounded-sm bg-accent px-1 text-2xs font-[700] text-white">{c > 99 ? "99+" : c}</span>}
              </Link>);
          })}
          <span className="ml-auto flex items-center gap-3 text-xs text-muted">
            <button onClick={() => router.back()} className="hover:text-fg" aria-label="Back">←</button>
            <button onClick={() => router.forward()} className="hover:text-fg" aria-label="Forward">→</button>
            <span className="headline text-sm italic text-fg-2">{today}</span>
            <span>· Private · 127.0.0.1</span>
          </span>
        </div>
      </header>
      <div className="flex min-h-0 flex-1">
        <main className="min-w-0 flex-1 overflow-auto">{children}</main>
        <Suspense><Peek /></Suspense>
      </div>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <div className="fixed bottom-4 right-4 z-50 flex w-[340px] flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} className="flex items-start gap-2 rounded-sm border border-line-2 bg-panel p-3 text-sm shadow-[var(--shadow-2)]"
            style={{ borderTop: `3px solid ${t.tone === "strengthen" ? "var(--good)" : t.tone === "revise" || t.tone === "alert" ? "var(--warn)" : "var(--critical)"}` }}>
            <Link href={t.href ?? "#"} className="flex-1 hover:underline" onClick={() => dismiss(t.id)}>{t.text}</Link>
            <button className="text-muted hover:text-fg" onClick={() => dismiss(t.id)} aria-label="Dismiss">×</button>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Open the side viewer for a reference (claim:12, entity:3, source:x:handle, item:9) via ?peek=. */
export function usePeek() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  return {
    peek: params.get("peek"),
    open: (ref: string) => {
      const p = new URLSearchParams(params.toString());
      p.set("peek", ref);
      router.replace(`${pathname}?${p.toString()}`, { scroll: false });
    },
    close: () => {
      const p = new URLSearchParams(params.toString());
      p.delete("peek");
      const s = p.toString();
      router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false });
    },
  };
}
