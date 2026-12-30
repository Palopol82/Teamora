// Movement paths and drawn lines: a smooth curve through the start, a number of movable points, and the end.
// All coordinates are normalised (0..1) unless a function says otherwise.

export type P = { x: number; y: number };

/** How many movable points a path of this length gets (longer path = more points). len is in picture units (0..~1.4). */
export function handleCount(len: number): number {
  if (len < 0.05) return 0;
  return Math.max(1, Math.min(5, Math.round(len / 0.2)));
}

const flat = (a: number[] | null | undefined): P[] => {
  const out: P[] = [];
  for (let i = 0; a && i + 1 < a.length; i += 2) out.push({ x: a[i], y: a[i + 1] });
  return out;
};
export const toFlat = (ps: P[]): number[] => ps.flatMap(p => [p.x, p.y]);

/** The movable points of a path from a to b: the stored ones, the old single bend (cx/cy), or evenly spaced default ones on a straight line. */
export function viaPoints(a: P, b: P, via?: number[] | null, cx?: number | null, cy?: number | null): { pts: P[]; stored: boolean } {
  const v = flat(via);
  if (v.length) return { pts: v, stored: true };
  if (cx != null && cy != null) return { pts: [{ x: 0.25 * a.x + 0.5 * cx + 0.25 * b.x, y: 0.25 * a.y + 0.5 * cy + 0.25 * b.y }], stored: true };   // old files: one bend, the curve passes the middle
  const n = handleCount(Math.hypot(b.x - a.x, b.y - a.y)), pts: P[] = [];
  for (let k = 1; k <= n; k++) pts.push({ x: a.x + ((b.x - a.x) * k) / (n + 1), y: a.y + ((b.y - a.y) * k) / (n + 1) });
  return { pts, stored: false };
}

/** A smooth (Catmull-Rom) curve through all the points, as a list of sample points. */
export function curve(points: P[], per = 14): P[] {
  if (points.length < 3) return points.slice();
  const out: P[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[Math.max(0, i - 1)], p1 = points[i], p2 = points[i + 1], p3 = points[Math.min(points.length - 1, i + 2)];
    for (let s = 0; s < per; s++) {
      const t = s / per, t2 = t * t, t3 = t2 * t;
      out.push({
        x: 0.5 * (2 * p1.x + (-p0.x + p2.x) * t + (2 * p0.x - 5 * p1.x + 4 * p2.x - p3.x) * t2 + (-p0.x + 3 * p1.x - 3 * p2.x + p3.x) * t3),
        y: 0.5 * (2 * p1.y + (-p0.y + p2.y) * t + (2 * p0.y - 5 * p1.y + 4 * p2.y - p3.y) * t2 + (-p0.y + 3 * p1.y - 3 * p2.y + p3.y) * t3),
      });
    }
  }
  out.push(points[points.length - 1]);
  return out;
}

/** The point at fraction f (0..1) of the way along the curve's length (so the speed is even). */
export function along(samples: P[], f: number): P {
  if (samples.length < 2) return samples[0] ?? { x: 0, y: 0 };
  let total = 0; const seg: number[] = [];
  for (let i = 1; i < samples.length; i++) { const d = Math.hypot(samples[i].x - samples[i - 1].x, samples[i].y - samples[i - 1].y); seg.push(d); total += d; }
  if (total < 1e-9) return samples[0];
  let want = Math.max(0, Math.min(1, f)) * total;
  for (let i = 0; i < seg.length; i++) {
    if (want <= seg[i] || i === seg.length - 1) { const k = seg[i] ? Math.min(1, want / seg[i]) : 0; return { x: samples[i].x + (samples[i + 1].x - samples[i].x) * k, y: samples[i].y + (samples[i + 1].y - samples[i].y) * k }; }
    want -= seg[i];
  }
  return samples[samples.length - 1];
}

/** Where a marker is at fraction f of the move from a to b (through its stored points, if any). */
export function movePoint(a: P, b: P, via: number[] | null | undefined, cx: number | null | undefined, cy: number | null | undefined, f: number): P {
  const v = viaPoints(a, b, via, cx, cy);
  if (!v.stored) return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
  return along(curve([a, ...v.pts, b]), f);
}
