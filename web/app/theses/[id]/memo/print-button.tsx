"use client";

export function PrintButton() {
  return <button onClick={() => window.print()} className="rounded-sm border border-line-2 px-3 py-1.5 hover:border-fg">Print</button>;
}
