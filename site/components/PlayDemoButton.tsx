"use client";

/** Opens the demo player directly (DemoVideo listens for "rejo:play-demo"); without JS it is a plain link to #demo. */
export function PlayDemoButton({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <a href="#demo" className={className} onClick={(e) => { e.preventDefault(); window.dispatchEvent(new Event("rejo:play-demo")); }}>
      {children}
    </a>
  );
}
