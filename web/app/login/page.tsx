"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Button } from "@/components/ui";

const SITE = process.env.NEXT_PUBLIC_SITE_URL ?? "https://investrejo.com";

function Login() {
  const sp = useSearchParams();
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "sent" | "error">("idle");
  const err = sp.get("error");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setState("busy");
    try {
      const r = await fetch("/api/auth/magic", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email }) });
      setState(r.ok ? "sent" : "error");
    } catch { setState("error"); }
  };
  return (
    <div className="mx-auto flex min-h-[80vh] max-w-[440px] flex-col justify-center px-6">
      <div className="kicker">rejo</div>
      <h1 className="headline mt-2 text-[44px] leading-none">Sign in</h1>
      <p className="dek mt-3">We send a one-time link to the email your access was approved for.</p>
      {err && <p className="mt-4 border-l-[3px] border-[var(--warn)] pl-3 text-sm text-fg-2">
        {err === "expired" ? "That link has expired or was already used. Ask for a new one below." : "This account is not active."}</p>}
      {state === "sent" ? (
        <p className="mt-6 border-t-2 border-t-fg pt-4 text-md">If <b>{email}</b> has access, a sign-in link is on its way. It works once and expires in 15 minutes.</p>
      ) : (
        <form onSubmit={submit} className="mt-6 space-y-3 border-t-2 border-t-fg pt-4">
          <label className="block text-sm text-fg-2" htmlFor="email">Work email</label>
          <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)}
            className="h-10 w-full rounded-sm border border-line-2 bg-panel px-3 text-md" />
          <Button kind="primary" type="submit" disabled={state === "busy"}>{state === "busy" ? "Sending…" : "Email me a sign-in link"}</Button>
          {state === "error" && <p className="text-sm text-down">Something went wrong. Try again in a minute.</p>}
        </form>)}
      <p className="mt-8 text-sm text-fg-2">No access yet? <a href={`${SITE}/#request`} className="font-[600] text-accent-ink hover:underline">Request access</a></p>
    </div>
  );
}

export default function LoginPage() {
  return <Suspense><Login /></Suspense>;
}
