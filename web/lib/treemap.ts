/** Squarified treemap (Bruls, Huizing, van Wijk 2000). Pure: values in, rectangles out. */
export type Rect = { x: number; y: number; w: number; h: number };
export type Placed<T> = Rect & { item: T };

function worst(row: number[], side: number): number {
  const s = row.reduce((a, b) => a + b, 0);
  const mx = Math.max(...row), mn = Math.min(...row);
  return Math.max((side * side * mx) / (s * s), (s * s) / (side * side * mn));
}

export function squarify<T>(items: T[], value: (t: T) => number, box: Rect): Placed<T>[] {
  const total = items.reduce((a, t) => a + Math.max(0, value(t)), 0);
  if (!total || box.w <= 0 || box.h <= 0) return [];
  const scale = (box.w * box.h) / total;
  const queue = items.map((t) => ({ t, a: Math.max(0, value(t)) * scale })).filter((x) => x.a > 0).sort((a, b) => b.a - a.a);
  const out: Placed<T>[] = [];
  let { x, y, w, h } = box;
  while (queue.length) {
    const side = Math.min(w, h);
    const row: typeof queue = [queue.shift()!];
    while (queue.length && worst([...row, queue[0]].map((r) => r.a), side) <= worst(row.map((r) => r.a), side)) row.push(queue.shift()!);
    const sum = row.reduce((a, r) => a + r.a, 0);
    if (w >= h) {  // lay the row out as a column on the left
      const cw = sum / h;
      let cy = y;
      for (const r of row) { const rh = r.a / cw; out.push({ x, y: cy, w: cw, h: rh, item: r.t }); cy += rh; }
      x += cw; w -= cw;
    } else {       // as a row on top
      const rh = sum / w;
      let cx = x;
      for (const r of row) { const rw = r.a / rh; out.push({ x: cx, y, w: rw, h: rh, item: r.t }); cx += rw; }
      y += rh; h -= rh;
    }
  }
  return out;
}
