import { useEffect, useRef } from 'react';
import { t } from '../lib/i18n';
import type { Marker, Shape, Tool } from '../lib/types';

// One canvas for the tactical board (court picture + player tokens) and for keyframe stills (image + drawings).
// Everything is stored in 0..1 coordinates relative to the picture, so it scales with the canvas size.

const R = 16;   // marker radius in px
type Pt = { x: number; y: number };
const EMPTY_SHAPES: Shape[] = [];

interface Props {
  markers?: Marker[];
  shapes: Shape[];
  image?: HTMLImageElement | null;         // court picture or video still
  puck?: boolean;                          // the "ball" is drawn as a hockey puck
  anim?: Pt[] | null;                      // positions while a tactic is playing (same order as markers)
  tool: Tool; color: string; dashed: boolean;
  height?: number;
  readOnly?: boolean;                      // players only look: no drawing, dragging or deleting
  /** Called after a change is finished (pointer up / delete), never on every mouse move. */
  onChange: (markers: Marker[], shapes: Shape[]) => void;
}

export default function AnnotationCanvas(props: Props) {
  const cv = useRef<HTMLCanvasElement>(null);
  const P = useRef(props);
  P.current = props;
  const live = useRef({
    markers: [] as Marker[], shapes: [] as Shape[], temp: null as Shape | null,
    dragM: null as Marker | null, dragS: null as Shape | null, last: { x: 0, y: 0 }, moved: false,
  });

  useEffect(() => {
    live.current.markers = (props.markers ?? []).map(m => ({ ...m }));
    live.current.shapes = (props.shapes ?? EMPTY_SHAPES).map(s => ({ ...s }));
    draw();
  }, [props.markers, props.shapes, props.image, props.anim, props.puck]);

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
    return distSeg(p, a, toPx(s.x2, s.y2)) < 8;
  }
  const lastWhere = <T,>(arr: T[], f: (x: T) => boolean) => [...arr].reverse().find(f);
  const pos = (e: React.PointerEvent): Pt => {
    const r = cv.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const commit = () => { draw(); P.current.onChange(live.current.markers, live.current.shapes); };

  // ---------------- pointer events (mouse + touch + pen) ----------------
  function down(e: React.PointerEvent) {
    if (P.current.readOnly || P.current.anim) return;
    const L = live.current, p = pos(e), n = toNorm(p);
    if (e.button === 2) {                                   // right click deletes what is under the cursor
      const m = lastWhere(L.markers, x => nearMarker(x, p));
      if (m) { L.markers = L.markers.filter(x => x !== m); return commit(); }
      const s = lastWhere(L.shapes, x => hitShape(x, p));
      if (s) { L.shapes = L.shapes.filter(x => x !== s); commit(); }
      return;
    }
    if (e.button !== 0) return;
    cv.current!.setPointerCapture(e.pointerId);
    L.last = n;
    const { tool, color, dashed } = P.current;
    if (tool === 'Select') {
      L.dragM = lastWhere(L.markers, x => nearMarker(x, p)) ?? null;
      if (!L.dragM) L.dragS = lastWhere(L.shapes, x => hitShape(x, p)) ?? null;
    } else if (tool === 'Text') {
      const txt = window.prompt(t('Add text'));
      if (txt && txt.trim()) {
        L.shapes.push({ kind: 'Text', x1: n.x, y1: n.y, x2: n.x, y2: n.y, text: txt.trim(), color, dashed: false });
        commit();
      }
    } else {
      L.temp = { kind: tool, x1: n.x, y1: n.y, x2: n.x, y2: n.y, color, dashed };
    }
  }

  function move(e: React.PointerEvent) {
    const L = live.current, n = toNorm(pos(e));
    if (L.dragM) { L.dragM.x = n.x; L.dragM.y = n.y; L.moved = true; }
    else if (L.dragS) {
      const dx = n.x - L.last.x, dy = n.y - L.last.y, s = L.dragS;
      s.x1 += dx; s.y1 += dy; s.x2 += dx; s.y2 += dy;
      L.last = n; L.moved = true;
    } else if (L.temp) { L.temp.x2 = n.x; L.temp.y2 = n.y; }
    else return;
    draw();
  }

  function up() {
    const L = live.current;
    let changed = L.moved;
    if (L.temp) {
      const a = toPx(L.temp.x1, L.temp.y1), b = toPx(L.temp.x2, L.temp.y2);
      if (Math.hypot(a.x - b.x, a.y - b.y) > 6) { L.shapes.push(L.temp); changed = true; }   // ignore stray clicks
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
    else {
      ctx.fillStyle = 'gray'; ctx.font = '14px "Segoe UI", sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
      ctx.fillText(t('No picture - you can still draw here'), 10, 24);
    }

    const L = live.current;
    for (const s of L.shapes) drawShape(ctx, s);
    if (L.temp) drawShape(ctx, L.temp);

    const anim = P.current.anim;
    ctx.font = 'bold 11px "Segoe UI", sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    L.markers.forEach((m, i) => {
      const p = anim && anim[i] ? toPx(anim[i].x, anim[i].y) : toPx(m.x, m.y);
      if (m.ball) {
        if (P.current.puck) {
          ctx.beginPath(); ctx.ellipse(p.x, p.y, 10, 6, 0, 0, Math.PI * 2); ctx.fillStyle = '#000'; ctx.fill();
          ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.stroke();
        } else {
          ctx.beginPath(); ctx.arc(p.x, p.y, 8, 0, Math.PI * 2); ctx.fillStyle = '#fff'; ctx.fill();
          ctx.strokeStyle = '#000'; ctx.lineWidth = 1; ctx.stroke();
        }
        return;
      }
      ctx.beginPath(); ctx.arc(p.x, p.y, R, 0, Math.PI * 2);
      ctx.fillStyle = m.own ? 'royalblue' : 'crimson'; ctx.fill();
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = '#fff';
      ctx.fillText(m.label, p.x, p.y);
      if (m.name) {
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
    const p2 = toPx(s.x2, s.y2);
    ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.lineTo(p2.x, p2.y); ctx.stroke();
    ctx.setLineDash([]);
    if (s.kind === 'Arrow') {
      const ang = Math.atan2(p2.y - p1.y, p2.x - p1.x), len = 14;
      ctx.beginPath(); ctx.moveTo(p2.x, p2.y);
      ctx.lineTo(p2.x - len * Math.cos(ang - 0.4), p2.y - len * Math.sin(ang - 0.4));
      ctx.lineTo(p2.x - len * Math.cos(ang + 0.4), p2.y - len * Math.sin(ang + 0.4));
      ctx.closePath(); ctx.fill();
    }
  }

  return (
    <canvas
      ref={cv} className="board" aria-label={t('Tactics board')}
      style={{ height: props.height ?? 560, touchAction: 'none', cursor: props.readOnly || props.tool === 'Select' ? 'default' : 'crosshair' }}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onContextMenu={e => e.preventDefault()}
    />
  );
}
