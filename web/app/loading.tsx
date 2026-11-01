/** Shown instantly on navigation while the page's data loads, so the app never looks frozen. */
export default function Loading() {
  return (
    <div className="mx-auto max-w-[1300px] animate-pulse px-8 py-7" aria-busy="true" aria-label="Loading">
      <div className="h-3 w-28 bg-accent-soft" />
      <div className="mt-3 h-10 w-[55%] bg-panel-3" />
      <div className="mt-3 h-4 w-[70%] bg-panel-2" />
      <div className="mt-8 grid gap-6 md:grid-cols-3">
        {[0, 1, 2].map((i) => (
          <div key={i} className="border-t-2 border-t-line-3 pt-3">
            <div className="h-3 w-24 bg-panel-3" />
            <div className="mt-3 space-y-2">{[0, 1, 2, 3, 4].map((j) => <div key={j} className="h-4 bg-panel-2" style={{ width: `${90 - j * 9}%` }} />)}</div>
          </div>))}
      </div>
      <div className="mt-8 space-y-3">{[0, 1, 2, 3].map((i) => <div key={i} className="h-14 border-b border-line bg-panel-2/60" />)}</div>
    </div>
  );
}
