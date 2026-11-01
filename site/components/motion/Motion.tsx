"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";

/** One observer for the whole site: `.reveal` elements fade up when they enter the viewport, `[data-count]` numbers
 *  count up from zero. The final text is in the HTML already, so crawlers and no-JS readers see the real content. */
export function Motion() {
  const path = usePathname();
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const els = [...document.querySelectorAll<HTMLElement>(".reveal:not(.in), [data-count]:not([data-counted])")];
    if (still || !("IntersectionObserver" in window)) {
      els.forEach((e) => e.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver((entries) => {
      for (const en of entries) {
        if (!en.isIntersecting) continue;
        const el = en.target as HTMLElement;
        io.unobserve(el);
        el.classList.add("in");
        if (el.dataset.count) countUp(el);
      }
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.12 });
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, [path]);
  return null;
}

function countUp(el: HTMLElement) {
  el.dataset.counted = "1";
  const end = Number(el.dataset.count);
  const fmt = (v: number) => Math.round(v).toLocaleString("en-US");
  const t0 = performance.now(), dur = 1400;
  const step = (t: number) => {
    const k = Math.min(1, (t - t0) / dur);
    el.textContent = fmt(end * (1 - Math.pow(1 - k, 3)));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
