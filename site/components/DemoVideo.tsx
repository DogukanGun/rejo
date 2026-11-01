"use client";

import { useEffect, useRef, useState } from "react";

/** preview: a short, silent, small file for the inline loop; full: the version with sound for the player. */
export type Demo = { preview: string; full: string; poster: string; captions?: string; title: string; caption?: string; duration?: string };

/** A product demo: a muted, looping preview that plays only while on screen (nothing downloads before it scrolls near),
 *  and a click that opens the full video with sound and controls. */
export function DemoVideo({ demo, className = "" }: { demo: Demo; className?: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const v = ref.current;
    if (!v || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) { v.preload = "auto"; v.play().catch(() => {}); } else v.pause();
    }, { rootMargin: "200px 0px", threshold: 0.25 });
    io.observe(v);
    return () => io.disconnect();
  }, []);
  useEffect(() => {
    const play = () => setOpen(true);
    window.addEventListener("rejo:play-demo", play);
    return () => window.removeEventListener("rejo:play-demo", play);
  }, []);
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", k);
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", k); document.body.style.overflow = ""; };
  }, [open]);
  return (
    <figure className={className}>
      <button type="button" onClick={() => setOpen(true)} aria-label={`Play demo: ${demo.title}`}
        className="group relative block w-full overflow-hidden border border-line-2 bg-ink shadow-[0_30px_70px_-40px_rgba(40,25,10,.55)]">
        <video ref={ref} muted playsInline loop preload="none" poster={demo.poster} className="aspect-video w-full object-cover" aria-hidden>
          <source src={demo.preview} type="video/mp4" />
        </video>
        <span className="absolute inset-0 bg-gradient-to-t from-black/45 via-transparent to-transparent opacity-80 transition-opacity group-hover:opacity-100" />
        <span className="absolute bottom-4 left-4 flex items-center gap-3 text-left text-white">
          <span className="grid h-12 w-12 place-items-center rounded-full bg-accent shadow-lg transition-transform group-hover:scale-110">
            <svg viewBox="0 0 24 24" className="ml-0.5 h-5 w-5" fill="currentColor" aria-hidden><path d="M7 4.5v15l13-7.5z" /></svg></span>
          <span><span className="block text-[15px] font-semibold">{demo.title}</span>
            {demo.duration && <span className="text-xs opacity-80">Watch with sound · {demo.duration}</span>}</span>
        </span>
      </button>
      {demo.caption && <figcaption className="mt-2 text-sm text-fg-2">{demo.caption}</figcaption>}
      {open && (
        <div role="dialog" aria-modal aria-label={demo.title} className="fixed inset-0 z-50 grid place-items-center bg-black/85 p-4 backdrop-blur-sm"
          onClick={() => setOpen(false)}>
          <div className="story-in w-full max-w-[1200px]" onClick={(e) => e.stopPropagation()}>
            <video autoPlay controls playsInline poster={demo.poster} className="aspect-video w-full bg-black">
              <source src={demo.full} type="video/mp4" />
              {demo.captions && <track kind="captions" src={demo.captions} srcLang="en" label="English" />}
            </video>
            <div className="mt-3 flex items-center justify-between text-white">
              <span className="font-semibold">{demo.title}</span>
              <button type="button" onClick={() => setOpen(false)} className="text-sm opacity-80 hover:opacity-100">Close ✕</button>
            </div>
          </div>
        </div>)}
    </figure>
  );
}
