import { useEffect, useRef, useState } from 'react';
import { t } from '../lib/i18n';
import { askText } from '../lib/ask';
import type { Marker, Shape, SportType, Tool } from '../lib/types';
import { curve, toFlat, viaPoints } from '../lib/path';

// One canvas for the tactical board (court picture + player tokens) and for keyframe stills (image + drawings).
// Everything is stored in 0..1 coordinates relative to the picture, so it scales with the canvas size.

const R = 16;   // marker radius in px
type Pt = { x: number; y: number };
const EMPTY_SHAPES: Shape[] = [];

interface Props {
  markers?: Marker[];
  shapes: Shape[];
  image?: HTMLImageElement | null;         // court picture or video still
  sport?: SportType;                       // decides how the "ball" looks (puck, basketball, volleyball ...)
  /** Animated tactics: only drawings of this step (and drawings without a step) are shown; new drawings get this step. */
  stepFilter?: number | null;
  anim?: Pt[] | null;                      // positions while a tactic is playing (same order as markers)
  tool: Tool; color: string; dashed: boolean;
  height?: number;
  canvasRef?: { current: HTMLCanvasElement | null };   // lets the parent grab the picture (video / GIF export)
  showNames?: boolean;                     // draw the names under the players (default yes)
  labelMode?: 'number' | 'position';       // what is written inside the circle
  onEditMarker?: (index: number) => void;
  onLongPress?: (hit: { kind: 'marker' | 'shape'; index: number }) => void;   // finger held on a player / drawing (touch screens)  // double click on a player / opponent
  plain?: boolean;                         // transparent overlay on a video: no "no picture" note
  fill?: boolean;                          // fill the parent box instead of using a fixed height
  readOnly?: boolean;                      // players only look: no drawing, dragging or deleting
  /** Animated tactics: where every marker stood on the previous step (same order as markers). via (or the old cx/cy) = the movable points of the path. */
  ghost?: ({ x: number; y: number; cx?: number | null; cy?: number | null; via?: number[] | null } | null)[] | null;
  /** The person dragged one of the movable points of a movement path: the new list of points (null = straight again). */
  onVia?: (index: number, via: number[] | null) => void;
  /** Called after a change is finished (pointer up / delete), never on every mouse move. */
  onChange: (markers: Marker[], shapes: Shape[]) => void;
}

/** The ball of each sport: basketball, volleyball, football, floorball ball or ice hockey puck. */
function drawBall(ctx: CanvasRenderingContext2D, p: Pt, sport?: SportType) {
  ctx.save(); ctx.lineWidth = 1; ctx.setLineDash([]);
  const disc = (r: number, fill: string, stroke = '#000') => { ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.fillStyle = fill; ctx.fill(); ctx.strokeStyle = stroke; ctx.stroke(); };
  const line = (x1: number, y1: number, x2: number, y2: number) => { ctx.beginPath(); ctx.moveTo(p.x + x1, p.y + y1); ctx.lineTo(p.x + x2, p.y + y2); ctx.stroke(); };
  const clip = (r: number) => { ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.clip(); };
  if (sport === 'IceHockey') {
    ctx.beginPath(); ctx.ellipse(p.x, p.y, 10, 6, 0, 0, Math.PI * 2); ctx.fillStyle = '#000'; ctx.fill();
    ctx.strokeStyle = '#fff'; ctx.stroke();
  } else if (sport === 'AmericanFootball') {
    ctx.beginPath(); ctx.ellipse(p.x, p.y, 13, 7.5, -0.35, 0, Math.PI * 2); ctx.fillStyle = '#7a4318'; ctx.fill(); ctx.strokeStyle = '#2a1405'; ctx.stroke();
    ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(-0.35); ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.moveTo(-3.5, 0); ctx.lineTo(3.5, 0); ctx.stroke();
    for (let i = -2; i <= 2; i++) { ctx.beginPath(); ctx.moveTo(i * 1.6, -2.2); ctx.lineTo(i * 1.6, 2.2); ctx.stroke(); }
    ctx.beginPath(); ctx.moveTo(-9, -4.6); ctx.lineTo(-9, 4.6); ctx.moveTo(9, -4.6); ctx.lineTo(9, 4.6); ctx.stroke();   // the white stripes
    ctx.restore();
  } else if (sport === 'Rugby') {
    ctx.beginPath(); ctx.ellipse(p.x, p.y, 13, 8.5, -0.35, 0, Math.PI * 2); ctx.fillStyle = '#f2efe6'; ctx.fill(); ctx.strokeStyle = '#333'; ctx.stroke();
    ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(-0.35); ctx.strokeStyle = '#555'; ctx.lineWidth = 1;
    for (const k of [-4, 0, 4]) { ctx.beginPath(); ctx.moveTo(k, -8); ctx.quadraticCurveTo(k + 1.5, 0, k, 8); ctx.stroke(); }
    ctx.restore();
  } else if (sport === 'Basketball') {
    disc(11, '#e8731a', '#3a1c00');
    ctx.save(); clip(11); ctx.strokeStyle = '#3a1c00';
    line(-11, 0, 11, 0); line(0, -11, 0, 11);
    ctx.beginPath(); ctx.arc(p.x - 12, p.y, 9, -1.2, 1.2); ctx.stroke();
    ctx.beginPath(); ctx.arc(p.x + 12, p.y, 9, Math.PI - 1.2, Math.PI + 1.2); ctx.stroke();
    ctx.restore();
  } else if (sport === 'Volleyball') {
    disc(11, '#ffffff', '#1d4ed8');
    ctx.save(); clip(11);
    ctx.fillStyle = '#facc15'; ctx.fillRect(p.x - 11, p.y - 4, 22, 5);       // yellow band
    ctx.fillStyle = '#2563eb'; ctx.fillRect(p.x - 11, p.y + 1, 22, 4);       // blue band
    ctx.strokeStyle = '#1d4ed8';
    ctx.beginPath(); ctx.arc(p.x - 9, p.y - 9, 12, 0.2, 1.5); ctx.stroke();
    ctx.beginPath(); ctx.arc(p.x + 10, p.y + 9, 12, Math.PI + 0.2, Math.PI + 1.5); ctx.stroke();
    ctx.restore();
  } else if (sport === 'Football') {
    disc(10, '#ffffff');
    ctx.fillStyle = '#000'; ctx.beginPath();
    for (let i = 0; i < 5; i++) { const a = -Math.PI / 2 + (i * 2 * Math.PI) / 5; ctx.lineTo(p.x + 4.2 * Math.cos(a), p.y + 4.2 * Math.sin(a)); }
    ctx.closePath(); ctx.fill();
    for (let i = 0; i < 5; i++) { const a = -Math.PI / 2 + (i * 2 * Math.PI) / 5; line(4.2 * Math.cos(a), 4.2 * Math.sin(a), 9.5 * Math.cos(a), 9.5 * Math.sin(a)); }
  } else if (sport === 'Floorball') {
    disc(8, '#ffffff', '#444');                                              // light plastic ball with holes
    ctx.fillStyle = '#444';
    for (let i = 0; i < 6; i++) { const a = (i * Math.PI) / 3; ctx.beginPath(); ctx.arc(p.x + 4.6 * Math.cos(a), p.y + 4.6 * Math.sin(a), 1.3, 0, Math.PI * 2); ctx.fill(); }
    ctx.beginPath(); ctx.arc(p.x, p.y, 1.3, 0, Math.PI * 2); ctx.fill();
  } else disc(8, '#fff');
  ctx.restore();
}

/** On a phone the board gets a height that fits the narrow screen (tall pictures stay tall, wide ones get shorter). */
function boardH(h: number) {
  const w = typeof window === 'undefined' ? 1000 : Math.min(window.innerWidth, 900) - 24;
  if (w > 700) return h;
  return Math.round(h > 600 ? Math.min(h, w * 1.35) : Math.min(h, Math.max(240, w * 0.66)));
}

export default function AnnotationCanvas(props: Props) {
  const [, bump] = useState(0);   // re-render on rotate / resize so boardH() is recalculated
  useEffect(() => { const f = () => bump(n => n + 1); window.addEventListener('resize', f); return () => window.removeEventListener('resize', f); }, []);
  const cv = useRef<HTMLCanvasElement>(null);
  const P = useRef(props);
  P.current = props;
  const live = useRef({
    markers: [] as Marker[], shapes: [] as Shape[], temp: null as Shape | null,
    dragM: null as Marker | null, dragS: null as Shape | null, last: { x: 0, y: 0 }, moved: false,
    hold: 0 as unknown as ReturnType<typeof setTimeout> | 0, hx: 0, hy: 0, held: false,
    dragH: -1, dragK: -1, hv: null as Pt[] | null, tapT: 0, tapK: '',   // the path point that is being dragged (path index, point index) and the path's points while dragging
    dragV: -1, vk: -1, vv: null as Pt[] | null,                          // the same for a drawn line / arrow (shape index, point index, its points)
  });

  useEffect(() => {
    const L = live.current;
    if (!(L.dragM || L.dragS || L.dragH >= 0 || L.dragV >= 0 || L.temp)) {            // never swap the objects under a finger that is dragging them
      L.markers = (props.markers ?? []).map(m => ({ ...m }));
      L.shapes = (props.shapes ?? EMPTY_SHAPES).map(s => ({ ...s }));
    }
    draw();
  }, [props.markers, props.shapes, props.image, props.anim, props.sport, props.stepFilter, props.showNames, props.labelMode, props.ghost]);

  useEffect(() => {                                              // iOS Safari: stop the page from scrolling / selecting while a finger is on the board, and recover from a cancelled touch
    const c = cv.current!;
    const stopScroll = (e: TouchEvent) => { if (e.cancelable) e.preventDefault(); };
    c.addEventListener('touchstart', stopScroll, { passive: false });
    c.addEventListener('touchmove', stopScroll, { passive: false });
    const reset = () => { const L = live.current; if (L.dragM || L.dragS || L.temp || L.dragH >= 0 || L.dragV >= 0 || L.held) up(); };
    window.addEventListener('blur', reset); document.addEventListener('visibilitychange', reset);
    return () => { c.removeEventListener('touchstart', stopScroll); c.removeEventListener('touchmove', stopScroll); window.removeEventListener('blur', reset); document.removeEventListener('visibilitychange', reset); };
  }, []);

  useEffect(() => {
    const ro = new ResizeObserver(() => draw());
    ro.observe(cv.current!);
    return () => ro.disconnect();
  }, []);

  const size = () => ({ w: cv.current!.clientWidth, h: cv.current!.clientHeight });

  function area() {   // the picture fitted into the control, or the whole control
    const { w, h } = size(), img = P.current.image;
    if (!img || !img.width) return { x: 0, y: 0, w, h };
    const s = Math.min(w / img.width, h / img.height), iw = img.width * s, ih = img.height * s;
    return { x: (w - iw) / 2, y: (h - ih) / 2, w: iw, h: ih };
  }
  const toPx = (x: number, y: number): Pt => { const a = area(); return { x: a.x + x * a.w, y: a.y + y * a.h }; };
  const toNorm = (p: Pt): Pt => {
    const a = area();
    return { x: Math.max(0, Math.min(1, (p.x - a.x) / a.w)), y: Math.max(0, Math.min(1, (p.y - a.y) / a.h)) };
  };
  const fontPx = () => Math.max(11, area().h / 26);

  function distSeg(p: Pt, a: Pt, b: Pt) {
    const dx = b.x - a.x, dy = b.y - a.y, len = dx * dx + dy * dy;
    const k = len < 1e-3 ? 0 : Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len));
    return Math.hypot(a.x + k * dx - p.x, a.y + k * dy - p.y);
  }
  /** the visible movement paths: from where the marker stood on the previous step to where it stands now, with their movable points (pixels) */
  function paths() {
    const g = P.current.ghost, L = live.current;
    if (!g || P.current.anim) return [];
    const out: { i: number; a: Pt; b: Pt; hs: Pt[]; poly: Pt[]; stored: boolean }[] = [];
    L.markers.forEach((m, i) => {
      const q = g[i];
      if (!q) return;
      if (Math.hypot(q.x - m.x, q.y - m.y) < 0.004) return;
      const an = { x: q.x, y: q.y }, bn = { x: m.x, y: m.y };
      const v = viaPoints(an, bn, q.via, q.cx, q.cy);
      const pts = L.dragH === i && L.hv ? L.hv : v.pts;                       // while dragging, show the points as they are held
      const a = toPx(an.x, an.y), b = toPx(bn.x, bn.y), hs = pts.map(h => toPx(h.x, h.y));
      out.push({ i, a, b, hs, poly: hs.length ? curve([a, ...hs, b]) : [a, b], stored: v.stored || (L.dragH === i && !!L.hv) });
    });
    return out;
  }
  /** movable points of a drawn Line / Arrow (pixels): stored ones, or evenly spaced default ones on the straight line */
  function shapeHandles(s: Shape): { hs: Pt[]; stored: boolean } {
    const a = { x: s.x1, y: s.y1 }, b = { x: s.x2, y: s.y2 };
    const v = viaPoints(a, b, s.via);
    return { hs: v.pts.map(h => toPx(h.x, h.y)), stored: v.stored };
  }
  const shapePoly = (s: Shape): Pt[] => {
    const a = toPx(s.x1, s.y1), b = toPx(s.x2, s.y2);
    const L = live.current;
    if (L.dragV >= 0 && L.vv && L.shapes[L.dragV] === s) return curve([a, ...L.vv.map(h => toPx(h.x, h.y)), b]);   // while a point is being dragged
    if (!s.via || s.via.length < 2) return [a, b];
    const mid: Pt[] = []; for (let i = 0; i + 1 < s.via.length; i += 2) mid.push(toPx(s.via[i], s.via[i + 1]));
    return curve([a, ...mid, b]);
  };
  const nearMarker = (m: Marker, p: Pt) => {
    const c = toPx(m.x, m.y);
    return (c.x - p.x) ** 2 + (c.y - p.y) ** 2 <= R * R;
  };
  const box = (s: Shape) => {
    const a = toPx(s.x1, s.y1), b = toPx(s.x2, s.y2);
    return { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x), h: Math.abs(a.y - b.y) };
  };
  function hitShape(s: Shape, p: Pt) {
    const a = toPx(s.x1, s.y1);
    if (s.kind === 'Text') {
      const ctx = cv.current!.getContext('2d')!;
      ctx.font = `bold ${fontPx()}px "Segoe UI", sans-serif`;
      const w = ctx.measureText(s.text ?? '').width, h = fontPx() * 1.2;
      return p.x >= a.x && p.x <= a.x + w && p.y >= a.y && p.y <= a.y + h;
    }
    if (s.kind === 'Circle' || s.kind === 'Zone') {
      const b = box(s);
      return p.x >= b.x - 6 && p.x <= b.x + b.w + 6 && p.y >= b.y - 6 && p.y <= b.y + b.h + 6;
    }
    if (s.kind === 'Free' && s.pts) {
      for (let i = 0; i + 3 < s.pts.length; i += 2)
        if (distSeg(p, toPx(s.pts[i], s.pts[i + 1]), toPx(s.pts[i + 2], s.pts[i + 3])) < 8) return true;
      return false;
    }
    const poly = shapePoly(s);
    for (let i = 0; i + 1 < poly.length; i++) if (distSeg(p, poly[i], poly[i + 1]) < 8) return true;
    return false;
  }
  const lastWhere = <T,>(arr: T[], f: (x: T) => boolean) => [...arr].reverse().find(f);
  const sf = () => P.current.stepFilter;
  const visible = (s: Shape) => sf() == null || s.step === undefined || s.step === sf();
  const pos = (e: React.PointerEvent): Pt => {
    const r = cv.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const commit = () => { draw(); P.current.onChange(live.current.markers, live.current.shapes); };

  // ---------------- pointer events (mouse + touch + pen) ----------------
  const stamp = (s: Shape): Shape => (sf() != null && sf()! >= 0 ? { ...s, step: sf()! } : s);   // remember on which step it was drawn

  function down(e: React.PointerEvent) {
    if (P.current.readOnly || P.current.anim) return;
    const L = live.current, p = pos(e), n = toNorm(p);
    if (e.button === 2) {                                   // right click deletes what is under the cursor
      if (P.current.onVia) { const q = paths().find(x => x.stored && x.hs.some(h => Math.hypot(h.x - p.x, h.y - p.y) <= 12)); if (q) { P.current.onVia(q.i, null); return; } }
      const m = lastWhere(L.markers, x => nearMarker(x, p));
      if (m) { L.markers = L.markers.filter(x => x !== m); return commit(); }
      const s = lastWhere(L.shapes, x => visible(x) && hitShape(x, p));
      if (s) { L.shapes = L.shapes.filter(x => x !== s); commit(); }
      return;
    }
    if (e.button !== 0) return;
    try { cv.current!.setPointerCapture(e.pointerId); } catch { /* pointer already gone */ }
    if (L.hold) { clearTimeout(L.hold); L.hold = 0; }
    L.dragM = null; L.dragS = null; L.dragH = -1; L.dragK = -1; L.hv = null; L.dragV = -1; L.vk = -1; L.vv = null; L.temp = null; L.moved = false;   // a lost pointer-up (iOS does this) must never block the next gesture
    L.last = n; L.held = false;
    const reach = e.pointerType === 'mouse' ? 11 : 16;
    if (P.current.onVia) for (const q of paths()) {                                                       // grab a movable point of a movement path
      const k = q.hs.findIndex(h => Math.hypot(h.x - p.x, h.y - p.y) <= reach);
      if (k < 0) continue;
      const key = q.i + ':' + k, now = Date.now();
      if (L.tapK === key && now - L.tapT < 380 && q.stored) { L.tapK = ''; P.current.onVia(q.i, null); return; }   // double tap = straight line again
      L.tapK = key; L.tapT = now;
      L.dragH = q.i; L.dragK = k; L.hv = q.hs.map(h => toNorm(h)); L.moved = true; return;
    }
    if (P.current.tool === 'Select' && !P.current.readOnly && !lastWhere(L.markers, x => nearMarker(x, p))) {   // a movable point of a drawn line / arrow
      for (let si = L.shapes.length - 1; si >= 0; si--) {
        const s = L.shapes[si];
        if ((s.kind !== 'Line' && s.kind !== 'Arrow') || !visible(s)) continue;
        const sh = shapeHandles(s), k = sh.hs.findIndex(h => Math.hypot(h.x - p.x, h.y - p.y) <= reach);
        if (k < 0) continue;
        const key = 's' + si + ':' + k, now = Date.now();
        if (L.tapK === key && now - L.tapT < 380 && sh.stored) { L.tapK = ''; L.shapes[si] = { ...s, via: undefined }; commit(); return; }
        L.tapK = key; L.tapT = now;
        L.dragV = si; L.vk = k; L.vv = sh.hs.map(h => toNorm(h)); L.moved = true; return;
      }
    }
    if (e.pointerType !== 'mouse' && P.current.onLongPress) {         // hold still on a player or a drawing -> menu instead of dragging / drawing
      if (L.hold) clearTimeout(L.hold);
      L.hx = e.clientX; L.hy = e.clientY;
      L.hold = setTimeout(() => {
        L.hold = 0;
        const mi = L.markers.map((m, k) => ({ m, k })).reverse().find(x => nearMarker(x.m, p));
        const si = mi ? undefined : L.shapes.map((s, k) => ({ s, k })).reverse().find(x => visible(x.s) && hitShape(x.s, p));
        if (!mi && !si) return;
        L.held = true; L.temp = null; L.dragM = null; L.dragS = null; L.moved = false;   // the hold is not a stroke or a drag
        navigator.vibrate?.(15); draw();
        P.current.onLongPress!(mi ? { kind: 'marker', index: mi.k } : { kind: 'shape', index: si!.k });
      }, 600);
    }
    const { tool, color, dashed } = P.current;
    if (tool === 'Select') {
      L.dragM = lastWhere(L.markers, x => nearMarker(x, p)) ?? null;
      if (!L.dragM) L.dragS = lastWhere(L.shapes, x => visible(x) && hitShape(x, p)) ?? null;
    } else if (tool === 'Text') {
      void askText(t('Add text')).then(txt => {
        if (txt && txt.trim()) {
          L.shapes.push(stamp({ kind: 'Text', x1: n.x, y1: n.y, x2: n.x, y2: n.y, text: txt.trim(), color, dashed: false }));
          commit();
        }
      });
    } else {
      L.temp = stamp({ kind: tool, x1: n.x, y1: n.y, x2: n.x, y2: n.y, color, dashed, ...(tool === 'Free' ? { pts: [n.x, n.y] } : {}) });
    }
  }

  function dbl(e: React.MouseEvent) {
    if (P.current.readOnly || P.current.anim || !P.current.onEditMarker) return;
    const r = cv.current!.getBoundingClientRect(), p = { x: e.clientX - r.left, y: e.clientY - r.top };
    const i = live.current.markers.map((m, k) => ({ m, k })).reverse().find(x => !x.m.ball && nearMarker(x.m, p));
    if (i) P.current.onEditMarker(i.k);
  }

  function move(e: React.PointerEvent) {
    const L = live.current, n = toNorm(pos(e));
    if (L.hold && Math.hypot(e.clientX - L.hx, e.clientY - L.hy) > 14) { clearTimeout(L.hold); L.hold = 0; }
    if (L.held) return;
    if (L.dragH >= 0) { if (L.hv && L.dragK >= 0) L.hv[L.dragK] = n; }           // a path point follows the finger
    else if (L.dragV >= 0) { if (L.vv && L.vk >= 0) L.vv[L.vk] = n; }
    else if (L.dragM) { L.dragM.x = n.x; L.dragM.y = n.y; L.moved = true; }
    else if (L.dragS) {
      const dx = n.x - L.last.x, dy = n.y - L.last.y, s = L.dragS;
      s.x1 += dx; s.y1 += dy; s.x2 += dx; s.y2 += dy;
      if (s.pts) s.pts = s.pts.map((v, i) => v + (i % 2 ? dy : dx));
      if (s.via) s.via = s.via.map((v, i) => v + (i % 2 ? dy : dx));
      L.last = n; L.moved = true;
    } else if (L.temp) {
      L.temp.x2 = n.x; L.temp.y2 = n.y;
      if (L.temp.kind === 'Free' && L.temp.pts) {
        const a = toPx(L.temp.pts[L.temp.pts.length - 2], L.temp.pts[L.temp.pts.length - 1]), b = toPx(n.x, n.y);
        if (Math.hypot(a.x - b.x, a.y - b.y) > 2.5) L.temp.pts.push(n.x, n.y);          // skip points that are almost the same
      }
    }
    else return;
    draw();
  }

  function up() {
    const L = live.current;
    if (L.hold) { clearTimeout(L.hold); L.hold = 0; }
    if (L.held) { L.held = false; return draw(); }
    if (L.dragH >= 0) {
      const i = L.dragH, hv = L.hv;
      L.dragH = -1; L.dragK = -1; L.hv = null; L.moved = false;
      if (hv) P.current.onVia?.(i, toFlat(hv));
      return draw();
    }
    if (L.dragV >= 0) {
      const si = L.dragV, vv = L.vv;
      L.dragV = -1; L.vk = -1; L.vv = null; L.moved = false;
      if (vv && L.shapes[si]) { L.shapes[si] = { ...L.shapes[si], via: toFlat(vv) }; return commit(); }
      return draw();
    }
    let changed = L.moved;
    if (L.temp) {
      const a = toPx(L.temp.x1, L.temp.y1), b = toPx(L.temp.x2, L.temp.y2);
      const long = L.temp.kind === 'Free' ? (L.temp.pts?.length ?? 0) >= 6 : Math.hypot(a.x - b.x, a.y - b.y) > 6;
      if (long) { L.shapes.push(L.temp); changed = true; }   // ignore stray clicks
      L.temp = null;
    }
    L.dragM = null; L.dragS = null; L.moved = false;
    if (changed) commit(); else draw();
  }

  // ---------------- painting ----------------
  function draw() {
    const c = cv.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1, { w, h } = size();
    if (w < 2 || h < 2) return;   // tab is hidden (display:none) - the ResizeObserver redraws when it appears
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
      c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
    }
    const ctx = c.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const a = area(), { image } = P.current;
    if (image && image.width) ctx.drawImage(image, a.x, a.y, a.w, a.h);
    else if (!P.current.plain) {
      ctx.fillStyle = 'gray'; ctx.font = '14px "Segoe UI", sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
      ctx.fillText(t('No picture - you can still draw here'), 10, 24);
    }

    const L = live.current;
    for (const s of L.shapes) if (visible(s)) drawShape(ctx, s);
    if (L.temp) drawShape(ctx, L.temp);

    const anim = P.current.anim;
    const gh = P.current.ghost;
    if (gh && !anim) {                                              // previous step: faded players + dotted path (with arrow) to where they are now
      const pp = paths();
      L.markers.forEach((m, i) => {
        const q = gh[i];
        if (!q || m.ball || !pp.some(x => x.i === i)) return;
        const g = toPx(q.x, q.y);
        ctx.save(); ctx.globalAlpha = 0.38;
        ctx.beginPath(); ctx.arc(g.x, g.y, R, 0, Math.PI * 2); ctx.fillStyle = m.own ? 'royalblue' : 'crimson'; ctx.fill();
        ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.stroke();
        ctx.restore();
      });
      for (const q of pp) {
        const m = L.markers[q.i];
        ctx.save(); ctx.strokeStyle = m.ball ? '#facc15' : m.own ? '#9db8ff' : '#ff9aa6'; ctx.fillStyle = ctx.strokeStyle; ctx.lineWidth = 2.5; ctx.setLineDash([2, 7]); ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        ctx.beginPath(); ctx.moveTo(q.poly[0].x, q.poly[0].y); for (let k = 1; k < q.poly.length; k++) ctx.lineTo(q.poly[k].x, q.poly[k].y); ctx.stroke(); ctx.setLineDash([]);
        let from = q.poly[Math.max(0, q.poly.length - 2)];
        for (let k = q.poly.length - 2; k >= 0; k--) { from = q.poly[k]; if (Math.hypot(q.b.x - from.x, q.b.y - from.y) > 6) break; }   // direction of the last bit of the path
        const ang = Math.atan2(q.b.y - from.y, q.b.x - from.x), tip = { x: q.b.x - Math.cos(ang) * (m.ball ? 11 : R + 2), y: q.b.y - Math.sin(ang) * (m.ball ? 11 : R + 2) };
        ctx.beginPath(); ctx.moveTo(tip.x, tip.y);
        ctx.lineTo(tip.x - 11 * Math.cos(ang - 0.45), tip.y - 11 * Math.sin(ang - 0.45)); ctx.lineTo(tip.x - 11 * Math.cos(ang + 0.45), tip.y - 11 * Math.sin(ang + 0.45)); ctx.closePath(); ctx.fill();
        if (P.current.onVia && !P.current.readOnly) for (const h of q.hs) {      // the movable points: drag one to bend the path (double tap = straight again)
          ctx.beginPath(); ctx.arc(h.x, h.y, 7, 0, Math.PI * 2); ctx.fillStyle = '#fff'; ctx.globalAlpha = 0.92; ctx.fill();
          ctx.strokeStyle = '#1d4ed8'; ctx.lineWidth = 2; ctx.stroke();
        }
        ctx.restore();
      }
    }
    ctx.font = 'bold 11px "Segoe UI", sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    L.markers.forEach((m, i) => {
      const p = anim && anim[i] ? toPx(anim[i].x, anim[i].y) : toPx(m.x, m.y);
      if (m.ball) { drawBall(ctx, p, P.current.sport); return; }
      ctx.beginPath(); ctx.arc(p.x, p.y, R, 0, Math.PI * 2);
      ctx.fillStyle = m.own ? 'royalblue' : 'crimson'; ctx.fill();
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = '#fff';
      const txt = P.current.labelMode === 'position' && m.pos ? m.pos : m.label;
      const px = txt.length > 2 ? 9 : txt.length > 1 ? 11 : 12;           // long position codes get a smaller font
      ctx.font = `bold ${px}px "Segoe UI", sans-serif`;
      ctx.fillText(txt, p.x, p.y);
      if (m.name && P.current.showNames !== false) {
        ctx.font = 'bold 11px "Segoe UI", sans-serif';
        ctx.fillStyle = '#000'; ctx.fillText(m.name, p.x + 1, p.y + R + 9);     // shadow keeps names readable on any court
        ctx.fillStyle = '#fff'; ctx.fillText(m.name, p.x, p.y + R + 8);
      }
    });
  }

  function drawShape(ctx: CanvasRenderingContext2D, s: Shape) {
    const p1 = toPx(s.x1, s.y1);
    if (s.kind === 'Text') {
      ctx.font = `bold ${fontPx()}px "Segoe UI", sans-serif`; ctx.textAlign = 'left'; ctx.textBaseline = 'top';
      ctx.fillStyle = '#000'; ctx.fillText(s.text ?? '', p1.x + 1.5, p1.y + 1.5);   // shadow
      ctx.fillStyle = s.color; ctx.fillText(s.text ?? '', p1.x, p1.y);
      return;
    }
    ctx.strokeStyle = s.color; ctx.fillStyle = s.color; ctx.lineWidth = 3;
    ctx.setLineDash(s.dashed ? [8, 6] : []);
    if (s.kind === 'Free') {                      // pen: smooth curve through the recorded points
      const q = s.pts ?? [];
      if (q.length >= 4) {
        ctx.lineJoin = 'round'; ctx.lineCap = 'round';
        const px = (i: number) => toPx(q[i], q[i + 1]);
        ctx.beginPath(); const f = px(0); ctx.moveTo(f.x, f.y);
        for (let i = 2; i + 3 < q.length; i += 2) { const a = px(i), b = px(i + 2); ctx.quadraticCurveTo(a.x, a.y, (a.x + b.x) / 2, (a.y + b.y) / 2); }
        const l = px(q.length - 2); ctx.lineTo(l.x, l.y);
        ctx.stroke();
      }
      ctx.setLineDash([]);
      return;
    }
    if (s.kind === 'Circle' || s.kind === 'Zone') {
      const b = box(s);
      if (s.kind === 'Zone') {
        ctx.globalAlpha = 0.27; ctx.fillRect(b.x, b.y, b.w, b.h); ctx.globalAlpha = 1;
        ctx.strokeRect(b.x, b.y, b.w, b.h);
      } else {
        ctx.beginPath(); ctx.ellipse(b.x + b.w / 2, b.y + b.h / 2, b.w / 2, b.h / 2, 0, 0, Math.PI * 2); ctx.stroke();
      }
      ctx.setLineDash([]);
      return;
    }
    const p2 = toPx(s.x2, s.y2), poly = shapePoly(s);
    ctx.lineJoin = 'round'; ctx.beginPath(); ctx.moveTo(poly[0].x, poly[0].y); for (let k = 1; k < poly.length; k++) ctx.lineTo(poly[k].x, poly[k].y); ctx.stroke();
    ctx.setLineDash([]);
    if (P.current.tool === 'Select' && !P.current.readOnly && !P.current.anim && s !== live.current.temp) {   // movable points of the line (Select tool only)
      const sh = shapeHandles(s), L2 = live.current, si = L2.shapes.indexOf(s);
      const hs = L2.dragV >= 0 && L2.dragV === si && L2.vv ? L2.vv.map(h => toPx(h.x, h.y)) : sh.hs;
      ctx.save(); ctx.globalAlpha = 0.9; ctx.lineWidth = 2;
      for (const h of hs) { ctx.beginPath(); ctx.arc(h.x, h.y, 6, 0, Math.PI * 2); ctx.fillStyle = '#fff'; ctx.fill(); ctx.strokeStyle = s.color; ctx.stroke(); }
      ctx.restore();
    }
    if (s.kind === 'Arrow') {
      let prev = p1;
      for (let k = poly.length - 2; k >= 0; k--) { prev = poly[k]; if (Math.hypot(p2.x - prev.x, p2.y - prev.y) > 6) break; }
      const ang = Math.atan2(p2.y - prev.y, p2.x - prev.x), len = 14;
      ctx.beginPath(); ctx.moveTo(p2.x, p2.y);
      ctx.lineTo(p2.x - len * Math.cos(ang - 0.4), p2.y - len * Math.sin(ang - 0.4));
      ctx.lineTo(p2.x - len * Math.cos(ang + 0.4), p2.y - len * Math.sin(ang + 0.4));
      ctx.closePath(); ctx.fill();
    }
  }

  return (
    <canvas
      ref={el => { (cv as { current: HTMLCanvasElement | null }).current = el; if (props.canvasRef) props.canvasRef.current = el; }} className={'board' + (props.plain ? ' plain' : '')} aria-label={t('Tactics board')}
      style={{ height: props.fill ? '100%' : boardH(props.height ?? 560), touchAction: 'none', cursor: props.readOnly || props.tool === 'Select' ? 'default' : 'crosshair' }}
      onDoubleClick={dbl} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onContextMenu={e => e.preventDefault()}
    />
  );
}
