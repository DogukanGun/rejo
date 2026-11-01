"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";

/** A word that cycles through `words`; its box eases to each word's width, so the sentence around it never gaps.
 *  Server HTML shows the first word, so the sentence reads correctly without JS. */
export function Rotator({ words, every = 2600 }: { words: string[]; every?: number }) {
  const [i, setI] = useState(0);
  const [w, setW] = useState<number | undefined>(undefined);
  const probe = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = setInterval(() => setI((k) => (k + 1) % words.length), every);
    return () => clearInterval(t);
  }, [words.length, every]);
  useLayoutEffect(() => { if (probe.current) setW(probe.current.offsetWidth); }, [i]);
  return (
    <span className="relative inline-block whitespace-nowrap align-bottom transition-[width] duration-500 ease-[cubic-bezier(.7,0,.3,1)]" style={{ width: w }}>
      <span ref={probe} className="invisible absolute left-0 top-0" aria-hidden>{words[i]}</span>
      <span key={i} className="word-in inline-block text-fg">{words[i]}</span>
    </span>
  );
}
