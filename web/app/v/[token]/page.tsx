"use client";

import { use, useEffect, useRef, useState } from "react";
import { HoldingsMap } from "@/components/outreach/HoldingsMap";

/** A prospect's personal page (public, no sign-in): the tour video and the hook we found in their holdings.
 * Interest is measured here only (views, plays, how far they watched, the CTA), without cookies. */
const HOOK: Record<string, [string, string]> = {
  shared_supplier: ["One supplier, several of your holdings", "Ein Lieferant, mehrere Ihrer Positionen"],
  read_across: ["An open read-across on your book", "Ein offener Read-across in Ihrem Portfolio"],
  deep_map: ["The supply chain behind one of your holdings", "Die Lieferkette hinter einer Ihrer Positionen"],
  sector: ["Supply chains behind your holdings, with receipts", "Lieferketten hinter Ihren Positionen, mit Belegen"],
};

const FEATURES: [string, string, string][] = [
  ["feat-sources.jpg", "Every link with its source", "Suppliers, customers and partners of each company, mapped from filings, supplier lists, import records and press, each with the document it came from."],
  ["feat-readacross.jpg", "Read-across before it's priced", "When news hits one company, rejo follows the links to who else it reaches, how much it should move them, and whether prices have caught up."],
  ["feat-thesis.jpg", "Theses with their kill facts", "Write a thesis and name the facts that would kill it. rejo watches new evidence against them and tells you when one fires."],
];
const FEATURES_DE: [string, string, string][] = [
  ["feat-sources.jpg", "Jede Verbindung mit Quelle", "Lieferanten, Kunden und Partner jedes Unternehmens, aus Filings, Lieferantenlisten, Importdaten und Presse, jeweils mit dem Dokument, aus dem sie stammen."],
  ["feat-readacross.jpg", "Read-across, bevor er eingepreist ist", "Trifft eine Nachricht ein Unternehmen, folgt rejo den Verbindungen: wen es noch trifft, wie stark, und ob die Kurse schon reagiert haben."],
  ["feat-thesis.jpg", "Thesen mit ihren Kill-Facts", "Schreiben Sie eine These und die Fakten, die sie widerlegen würden. rejo prüft neue Belege dagegen und meldet, wenn einer eintritt."],
];

/** "Anything else?": a question, a holding to look at, a better time; forwarded to the sales inbox. */
function Note({ token, de, onSent }: { token: string; de: boolean; onSent: () => void }) {
  const [text, setText] = useState("");
  const [mail, setMail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [err, setErr] = useState("");
  const send = async () => {
    setState("sending");
    const r = await fetch(`/api/outreach/p/${token}/note`, { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ text, email: mail || null }) }).catch(() => null);
    if (r?.ok) { setState("sent"); onSent(); return; }
    const d = await r?.json().catch(() => ({}));
    setErr(typeof d?.detail === "string" ? d.detail : (de ? "Das hat nicht geklappt, bitte antworten Sie per E-Mail." : "That didn't work; please reply to the email instead."));
    setState("error");
  };
  if (state === "sent") return <p className="mt-6 text-sm text-fg-2">{de ? "Danke, ist angekommen. Ich melde mich." : "Thanks, got it. I'll get back to you."}</p>;
  return (
    <div className="mt-6 max-w-[640px]">
      <label className="text-sm font-[600]">{de ? "Noch etwas? (optional)" : "Anything else? (optional)"}</label>
      <p className="text-xs text-muted">{de ? "Eine Frage, eine Position, die wir uns ansehen sollen, oder ein besserer Zeitpunkt."
        : "A question, a holding you'd like us to look at, or a better time."}</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={4} maxLength={2000}
        className="mt-2 w-full rounded-sm border border-line-2 bg-panel px-3 py-2 text-[15px]" />
      <div className="mt-2 flex flex-wrap gap-2">
        <input value={mail} onChange={(e) => setMail(e.target.value)} type="email" placeholder={de ? "Ihre E-Mail für die Antwort (optional)" : "Your email for a reply (optional)"}
          className="h-10 min-w-[260px] flex-1 rounded-sm border border-line-2 bg-panel px-3 text-sm" />
        <button onClick={send} disabled={text.trim().length < 2 || state === "sending"}
          className="h-10 rounded-sm border border-fg px-4 text-sm font-[600] hover:bg-fg hover:text-bg disabled:opacity-50">
          {state === "sending" ? "…" : de ? "Senden" : "Send"}</button>
      </div>
      {state === "error" && <p className="mt-1 text-xs text-down">{err}</p>}
    </div>
  );
}

export default function PersonalPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const [p, setP] = useState<any>(null);
  const [missing, setMissing] = useState(false);
  const [map, setMap] = useState<any>(null);
  const seen = useRef(new Set<string>());
  const preview = typeof window !== "undefined" && new URLSearchParams(location.search).has("preview");

  const track = (kind: string, meta: Record<string, string> = {}) => {
    if (preview || seen.current.has(kind)) return;
    seen.current.add(kind);
    const body = JSON.stringify({ kind, meta });
    const url = `/api/outreach/p/${token}/event`;
    if (!navigator.sendBeacon?.(url, new Blob([body], { type: "application/json" })))
      fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body, keepalive: true }).catch(() => {});
  };

  useEffect(() => {
    fetch(`/api/outreach/p/${token}`).then((r) => (r.ok ? r.json() : Promise.reject())).then((d) => { setP(d); })
      .catch(() => setMissing(true));
    fetch(`/api/outreach/p/${token}/map`).then((r) => (r.ok ? r.json() : null)).then(setMap).catch(() => {});
  }, [token]);
  useEffect(() => {
    // A view counts only once a person interacts (scroll, pointer, key, touch) with the page visible: mail-security
    // scanners load pages to check links but never interact, and they must not look like a reader.
    if (!p) return;
    const ev = ["scroll", "pointermove", "pointerdown", "keydown", "touchstart", "wheel"];
    const human = () => {
      if (document.visibilityState !== "visible") return;
      track("page_view", { ref: document.referrer.slice(0, 80) });
      ev.forEach((k) => window.removeEventListener(k, human));
    };
    ev.forEach((k) => window.addEventListener(k, human, { passive: true }));
    return () => ev.forEach((k) => window.removeEventListener(k, human));
  }, [p]); // eslint-disable-line react-hooks/exhaustive-deps

  if (missing) return <div className="mx-auto max-w-[560px] px-4 py-24 text-center text-fg-2">This page is no longer available.</div>;
  if (!p) return <div className="mx-auto max-w-[560px] px-4 py-24 text-center text-muted">…</div>;
  const de = p.language === "de";
  const [title] = [HOOK[p.hook]?.[de ? 1 : 0] ?? HOOK.sector[de ? 1 : 0]];

  const onTime = (e: React.SyntheticEvent<HTMLVideoElement>) => {
    const v = e.currentTarget;
    if (!v.duration) return;
    const pct = (v.currentTime / v.duration) * 100;
    for (const q of [25, 50, 75]) if (pct >= q) track(`progress_${q}`);
  };

  return (
    <div className="mx-auto max-w-[860px] px-4 pb-20 pt-10 sm:px-8">
      <div className="flex items-baseline justify-between border-b-2 border-b-fg pb-2">
        <span className="font-serif text-3xl">rejo</span>
        <span className="text-sm text-muted">{de ? "Für" : "For"} {p.first_name ? `${p.first_name}, ` : ""}{p.firm}</span>
      </div>
      <h1 className="headline mt-8 text-[32px] leading-tight sm:text-[40px]">{title}</h1>
      <p className="mt-3 max-w-[640px] text-[17px] leading-relaxed text-fg-2">
        {de ? "rejo bildet die Lieferketten hinter Ihren Positionen ab, jede Verbindung mit Quelle, und meldet, wenn eine Nachricht bei einem Lieferanten mehrere Ihrer Titel trifft."
            : "rejo maps the supply chains behind your holdings, every link with its source, and tells you when news at one supplier hits several of your names at once."}
      </p>
      <div className="mt-6 overflow-hidden rounded-md border border-line-2 bg-black">
        <video controls playsInline preload="metadata" poster={p.video.poster} className="aspect-video w-full"
          onPlay={() => track("play")} onTimeUpdate={onTime} onEnded={() => track("progress_100")}>
          <source src={p.video.src} type="video/mp4" />
          <track kind="captions" src={p.video.captions} srcLang="en" label="English" default />
        </video>
      </div>
      {p.youtube && <div className="mt-2 text-right text-sm"><a href={p.youtube} target="_blank" rel="noopener noreferrer"
        className="text-fg-2 hover:text-accent-ink hover:underline">{de ? "Auch auf YouTube" : "Also on YouTube"} ↗</a></div>}
      {map?.suppliers?.length >= 3 && (
        <section className="mt-10">
          <h2 className="kicker mb-1 border-b border-line pb-1">{de ? "Ihre Positionen und ihre Lieferanten" : "Your holdings and their suppliers"}</h2>
          <p className="mb-3 text-sm text-fg-2">{de
            ? "Rot: Lieferanten, von denen mehrere Ihrer Positionen abhängen. Jede Linie ist eine belegte Lieferbeziehung (Maus darüber für die Quelle)."
            : "Red: suppliers several of your holdings depend on. Every line is a sourced supply link (hover for the source)."}</p>
          <HoldingsMap m={map} onTouch={() => track("map_click")} />
          <p className="mt-2 text-xs text-muted">{de ? "Positionen" : "Holdings"}: {map.basis}{map.mapped ? ` · ${map.mapped} ${de ? "von" : "of"} ${map.disclosed} ${de ? "in rejo abgebildet" : "mapped in rejo"}` : ""}.
            {de ? " Ein Ausschnitt; in rejo sehen Sie alle Lieferanten und Kunden, mehrere Ebenen tief." : " A preview; in rejo you see every supplier and customer, several tiers deep."}</p>
        </section>)}
      {p.facts?.length > 0 && (
        <section className="mt-8">
          <h2 className="kicker mb-2 border-b border-line pb-1">{de ? "Was wir in Ihren Positionen gefunden haben" : "What we found in your holdings"}</h2>
          <ul className="space-y-2 text-[15px]">{p.facts.map((f: any, i: number) => (
            <li key={i} className="leading-snug">{f.text}{" "}
              <a href={f.url} target="_blank" rel="noopener noreferrer" className="text-sm text-accent-ink hover:underline">{de ? "Quelle" : "source"} ↗</a></li>))}</ul>
        </section>)}
      <section className="mt-12">
        <h2 className="kicker mb-4 border-b border-line pb-1">{de ? "Was rejo macht" : "What rejo does"}</h2>
        <div className="grid gap-6 sm:grid-cols-3">{(de ? FEATURES_DE : FEATURES).map(([img, t, d]) => (
          <div key={img}>
            <img src={`/demo/${img}`} alt={t} loading="lazy" className="aspect-[4/3] w-full rounded-sm border border-line-2 bg-panel object-cover object-left-top" />
            <h3 className="headline mt-3 text-xl">{t}</h3>
            <p className="mt-1 text-sm leading-relaxed text-fg-2">{d}</p>
          </div>))}</div>
        <p className="mt-6 text-sm text-fg-2">{de
          ? "Heute abgedeckt: 995 Unternehmen, rund 40.000 belegte Lieferbeziehungen, 1.820 Quellen in 29 Kanälen (Filings, Regulatoren, Fachpresse, Branchen-X)."
          : "Covered today: 995 companies, about 40,000 sourced supply links, 1,820 sources across 29 channels (filings, regulators, trade press, industry X)."}{" "}
          <a href="/demo/rejo-one-pager.pdf" target="_blank" rel="noopener" onClick={() => track("pdf_download")} className="font-[600] text-accent-ink hover:underline">
            {de ? "One-Pager (PDF) zum Weiterleiten ↓" : "One-page PDF to forward ↓"}</a></p>
      </section>
      <section className="mt-10 border-t border-line pt-6">
        <h2 className="headline text-2xl">{de ? "15 Minuten, an zwei Ihrer Positionen" : "15 minutes, on two of your holdings"}</h2>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <a href={p.booking || `mailto:${p.contact}?subject=${encodeURIComponent(`rejo – ${p.firm}`)}`} target={p.booking ? "_blank" : undefined}
            rel="noopener noreferrer" onClick={() => track("cta_click", { cta: p.booking ? "calendar" : "reply" })}
            className="inline-flex h-11 items-center rounded-sm bg-accent px-5 font-[600] text-white hover:opacity-90">
            {p.booking ? (de ? "Termin im Kalender wählen" : "Pick a time in my calendar") : (de ? "15 Minuten vereinbaren" : "Book 15 minutes")}</a>
          <span className="text-sm text-muted">{de ? "oder einfach auf die E-Mail antworten" : "or just reply to the email"} · Doğukan Gündoğan</span>
        </div>
        <Note token={token} de={de} onSent={() => track("cta_click", { cta: "message" })} />
      </section>
      <p className="mt-12 text-xs text-muted">rejo · Munich, Germany · <a href="https://investrejo.com/impressum" className="hover:underline">Impressum</a> ·{" "}
        <a href="https://investrejo.com/privacy" className="hover:underline">Privacy</a> ·{" "}
        <a href={`/api/outreach/u/${token}`} className="hover:underline">{de ? "Keine weiteren Nachrichten" : "No more emails"}</a></p>
    </div>
  );
}
