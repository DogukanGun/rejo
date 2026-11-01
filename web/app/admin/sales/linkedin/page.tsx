"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { call, capi } from "@/lib/api";
import { Badge, Button, Chip, Empty, PageHead } from "@/components/ui";

/** LinkedIn, one firm at a time, as fast as hand-sending gets (LinkedIn has no messaging API and bans automation):
 * "Open on LinkedIn" copies the text and opens the person search in one reused tab; paste, send, come back, next. */
export default function LinkedInQueue() {
  const [step, setStep] = useState<"connect" | "followup">("connect");
  const [items, setItems] = useState<any[] | null>(null);
  const [i, setI] = useState(0);
  const [kind, setKind] = useState<"note" | "message">("note");
  const [copied, setCopied] = useState<string | null>(null);
  const [done, setDone] = useState(0);
  const [prio, setPrio] = useState("");

  useEffect(() => {
    setItems(null); setI(0); setDone(0);
    setKind(step === "connect" ? "note" : "message");
    capi(`/admin/sales/linkedin-queue?step=${step}`).then((d) => setItems(d.items)).catch(() => setItems([]));
  }, [step]);

  const list = (items ?? []).filter((x) => !prio || x.priority === prio);
  const cur = list[i];
  const text = cur ? (kind === "note" ? cur.note : cur.message) : "";

  const copy = useCallback(async (t: string, label: string) => {
    try { await navigator.clipboard.writeText(t); setCopied(label); setTimeout(() => setCopied(null), 1600); } catch { setCopied("copy failed: select the text"); }
  }, []);
  const setSal = async (v: string) => {   // Mr / Ms is chosen by hand: the note is rebuilt with it on the server
    if (!cur) return;
    await call(`/admin/sales/${cur.id}`, "PATCH", { salutation: v });
    const d = await capi(`/admin/sales/linkedin-queue?step=${step}`);
    setItems((xs) => (xs ?? []).map((x) => d.items.find((y: any) => y.id === x.id) ?? x));
  };
  const open = async () => { if (!cur) return; await copy(text, kind === "note" ? "Note copied" : "Message copied"); window.open(cur.search_url, "rejo-linkedin"); };
  const mark = useCallback(async (status: string | null) => {
    if (!cur) return;
    if (status) { await call(`/admin/sales/${cur.id}`, "PATCH", { status }); setDone((d) => d + 1);
      setItems((xs) => (xs ?? []).filter((x) => x.id !== cur.id)); setI((n) => Math.min(n, list.length - 2 < 0 ? 0 : list.length - 2)); }
    else setI((n) => (n + 1) % Math.max(1, list.length));   // skip: later in this round
  }, [cur, list.length]);

  useEffect(() => {  // keys: O open + copy, C copy, S sent, K skip, N not on LinkedIn, T toggle note/message
    const h = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input, textarea, select") || e.metaKey || e.ctrlKey || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === "o") open();
      else if (k === "c") copy(text, "Copied");
      else if (k === "s") mark(step === "connect" ? "linkedin_sent" : "linkedin_messaged");
      else if (k === "k") mark(null);
      else if (k === "n" && step === "connect") mark("no_linkedin");
      else if (k === "t") setKind((x) => (x === "note" ? "message" : "note"));
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  return (
    <div className="mx-auto max-w-[1000px] space-y-5 px-8 py-7">
      <div className="text-sm"><Link href="/admin?tab=sales" className="text-fg-2 hover:text-fg">← Reach list</Link></div>
      <PageHead eyebrow="Sales · LinkedIn" title="LinkedIn queue"
        subtitle="One firm at a time. Open on LinkedIn copies the text and opens the person search in the same tab every time: paste (⌘V), send, come back, mark sent." />
      <div className="flex flex-wrap items-center gap-2">
        <Chip active={step === "connect"} onClick={() => setStep("connect")}>1 · Connect (not contacted yet)</Chip>
        <Chip active={step === "followup"} onClick={() => setStep("followup")}>2 · Accepted → send the full message</Chip>
        <span className="mx-1 h-4 w-px bg-line-2" />
        {["", "A", "B", "C"].map((p) => <Chip key={p} active={prio === p} onClick={() => { setPrio(p); setI(0); }}>{p ? `Priority ${p}` : "All"}</Chip>)}
        <span className="ml-auto text-sm text-muted">{items == null ? "" : `${list.length} left${done ? ` · ${done} done now` : ""}`}</span>
      </div>
      {items == null ? null : !cur ? (
        <Empty>{step === "connect" ? "Nobody left to contact on LinkedIn." : "No sent notes waiting. When someone accepts, they show up here."}</Empty>
      ) : (
        <div className="grid gap-6 md:grid-cols-[1fr_1.25fr]">
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-xs text-muted"><span className="mono">{cur.priority}</span>{cur.country}<span>· {i + 1} of {list.length}</span></div>
            <h2 className="headline text-[34px] leading-tight">{cur.contact_name || "No named contact"}</h2>
            {cur.contact_name && (
              <div className="flex items-center gap-1 text-xs text-muted">
                <span className="mr-1">Address as</span>
                {[["", cur.language === "de" ? "Guten Tag (neutral)" : "Full name"], ["mr", cur.language === "de" ? "Herr" : "Mr."], ["ms", cur.language === "de" ? "Frau" : "Ms."]].map(([v, l]) => (
                  <Chip key={v} active={(cur.salutation ?? "") === v} onClick={() => setSal(v)}>{l}</Chip>))}
                <span className="ml-1">only if you know it</span>
              </div>)}
            <div className="text-fg-2">{cur.contact_title && <>{cur.contact_title} · </>}<span className="font-[600] text-fg">{cur.firm}</span></div>
            {cur.facts.length > 0 && <ul className="space-y-1 border-l-2 border-accent pl-3 text-sm text-fg-2">{cur.facts.map((f: any, k: number) => <li key={k}>{f.text}</li>)}</ul>}
            <div className="flex flex-wrap gap-3 text-sm">
              <a href={`${cur.page_url}?preview=1`} target="_blank" rel="noopener noreferrer" className="text-accent-ink hover:underline">Their page ↗</a>
              <Link href={`/admin/sales/${cur.id}`} className="text-fg-2 hover:underline">Firm details</Link>
            </div>
            <div className="space-y-2 pt-2">
              <button onClick={open} className="flex h-12 w-full items-center justify-center gap-2 rounded-sm bg-[#0a66c2] text-[15px] font-[650] text-white hover:opacity-90">
                Open on LinkedIn &amp; copy {kind === "note" ? "note" : "message"} <span className="text-xs opacity-75">O</span></button>
              <div className="grid grid-cols-3 gap-2">
                <Button kind="primary" onClick={() => mark(step === "connect" ? "linkedin_sent" : "linkedin_messaged")}>Sent → next <span className="text-xs opacity-75">S</span></Button>
                <Button onClick={() => mark(null)}>Skip <span className="text-xs text-muted">K</span></Button>
                {step === "connect" && <Button kind="ghost" onClick={() => mark("no_linkedin")}>No profile <span className="text-xs text-muted">N</span></Button>}
              </div>
              {copied && <p className="text-sm font-[600] text-[var(--up)]">✓ {copied}. Paste it in LinkedIn with ⌘V.</p>}
            </div>
          </div>
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Chip active={kind === "note"} onClick={() => setKind("note")}>Connection note</Chip>
              <Chip active={kind === "message"} onClick={() => setKind("message")}>Full message</Chip>
              <span className="text-xs text-muted">T to switch</span>
              <span className={`ml-auto num text-xs ${kind === "note" && text.length > 300 ? "text-down" : "text-muted"}`}>{text.length}{kind === "note" ? " / 300" : ""}</span>
            </div>
            <textarea readOnly value={text} rows={kind === "note" ? 7 : 16} onFocus={(e) => e.currentTarget.select()}
              className="w-full rounded-sm border border-line-2 bg-panel px-3 py-2 text-[14px] leading-relaxed" />
            <Button onClick={() => copy(text, "Copied")}>Copy <span className="text-xs text-muted">C</span></Button>
            <div className="rounded-sm border border-line p-3 text-xs leading-relaxed text-fg-2">
              {step === "connect"
                ? <><b>Not connected yet</b> (most of them): on their profile press <i>Connect</i> → <i>Add a note</i> → paste the note (LinkedIn allows 300 characters).
                  <br /><b>Already connected:</b> switch to <i>Full message</i> (T) and use <i>Message</i>. <Badge v="tip" tone="neutral" /> Free accounts get a few notes a month; Premium or Sales Navigator removes the limit.</>
                : <>They accepted your request: open their profile, press <i>Message</i>, paste the full message, then <i>Sent → next</i>.</>}
            </div>
          </div>
        </div>)}
    </div>
  );
}
