"use client";

import { useState } from "react";
import { APP } from "@/lib/site";

const ROLES = ["Portfolio manager", "Analyst", "CIO / Head of research", "Risk", "Other"];
const AUM = ["", "< $250M", "$250M – $1B", "$1B – $10B", "> $10B"];

/** Request access: posts to the app's API; the team approves and sends an invite link. */
export function RequestForm() {
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  const [err, setErr] = useState("");
  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body = Object.fromEntries(["name", "firm", "role", "email", "aum"].map((k) => [k, String(f.get(k) ?? "").trim()]));
    if (f.get("website")) return;  // honeypot
    setState("busy"); setErr("");
    try {
      const r = await fetch(`${APP}/api/auth/request`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({})))?.detail ?? `HTTP ${r.status}`);
      setState("done");
    } catch (x) {
      setErr(String((x as Error).message || x)); setState("error");
    }
  };
  if (state === "done") return (
    <div className="border-y-2 border-y-accent py-6" role="status">
      <div className="headline text-3xl">Thank you. We'll be in touch.</div>
      <p className="mt-2 text-fg-2">We review every request personally. Once approved you'll receive a sign-in link by email.</p>
    </div>);
  const field = "mt-1 w-full rounded-sm border border-line-2 bg-panel px-3 py-2.5 text-[15px] focus:border-fg focus:outline-none";
  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" aria-label="Request access">
      <label className="text-sm">Name<input name="name" required autoComplete="name" className={field} /></label>
      <label className="text-sm">Work email<input name="email" type="email" required autoComplete="email" className={field} /></label>
      <label className="text-sm">Firm<input name="firm" required autoComplete="organization" className={field} /></label>
      <label className="text-sm">Role<select name="role" className={field} defaultValue={ROLES[0]}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></label>
      <label className="text-sm sm:col-span-2">Assets under management <span className="text-muted">(optional)</span>
        <select name="aum" className={field} defaultValue="">{AUM.map((a) => <option key={a} value={a}>{a || "Prefer not to say"}</option>)}</select></label>
      <input name="website" tabIndex={-1} autoComplete="off" className="hidden" aria-hidden />
      <div className="flex flex-wrap items-center gap-4 sm:col-span-2">
        <button type="submit" disabled={state === "busy"} className="rounded-sm bg-accent px-6 py-3 font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60">
          {state === "busy" ? "Sending…" : "Request access"}</button>
        <span className="text-xs text-muted">We use these details only to review your request. See our <a href="/privacy/" className="underline">privacy notice</a>.</span>
      </div>
      {state === "error" && <p className="text-sm text-down sm:col-span-2" role="alert">Something went wrong ({err}). Please try again or email hello@investrejo.com.</p>}
    </form>
  );
}
