import { movePoint } from '../lib/path';
import { useEffect, useMemo, useRef, useState } from 'react';
import AnnotationCanvas from './AnnotationCanvas';
import Modal from './Modal';
import ActionSheet from './ActionSheet';
import MenuButton from './MenuButton';
import AnnotationBar, { defaultBar, type BarState } from './AnnotationBar';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { Select } from './Select';
import { askText, askChoice, askConfirm } from '../lib/ask';
import { GifWriter, quantize } from '../lib/gif';
import { download, useHistory } from '../lib/util';
import { lineRank, lineSport } from '../lib/units';
import { findPos, type Marker, type Player, type Shape, type Step, type Tactic, type TabProps } from '../lib/types';

const surname = (n: string) => n.trim().split(/\s+/).pop() ?? n;
const cl = (v: number) => Math.max(0.03, Math.min(0.97, v));
type Pt = { x: number; y: number };
type Board = { markers: Marker[]; shapes: Shape[] };
const unstep = (shapes: Shape[]) => shapes.map(({ step: _s, ...rest }) => rest as Shape);   // no animation any more: drawings belong to the board again

export default function Tactics({ state, update, isCoach, selId }: TabProps & { selId: string | null }) {
  const { sport, players, tactics } = state;
  const [board, setBoard] = useState<Board>({ markers: [], shapes: [] });
  const [view, setView] = useState(0);
  const [bar, setBar] = useState<BarState>(defaultBar);
  const [name, setName] = useState('');
  const [tag, setTag] = useState('');
  const [filter, setFilter] = useState('');
  const [steps, setSteps] = useState<Step[]>([]);
  const [cur, setCur] = useState(-1);
  const [stepMs, setStepMs] = useState(1500);
  const [loop, setLoop] = useState(false);
  const [anim, setAnim] = useState<Pt[] | null>(null);
  const [playing, setPlaying] = useState(false);          // set at once when Play is pressed (anim only exists from the first frame)
  const [animStep, setAnimStep] = useState<number | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [exp, setExp] = useState<null | { kind: 'video' | 'gif'; t0: number }>(null);
  const expRef = useRef<null | { armed: boolean; finish: () => void; cancel: () => void }>(null);
  const [secs, setSecs] = useState(0);
  const [sheet, setSheet] = useState<{ kind: 'marker' | 'shape'; index: number } | null>(null);   // long press on the board
  const [picker, setPicker] = useState<string[] | null>(null);                                      // 'Add player': ids ticked in the roster list
  const [showNames, setShowNames] = useState(true);
  const [labelMode, setLabelMode] = useState<'number' | 'position'>('number');
  const [assign, setAssign] = useState<null | { list: Player[]; keep: Marker[]; choice: Record<string, string> }>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const hist = useHistory<Board>();
  const raf = useRef(0);
  const loopRef = useRef(false);
  loopRef.current = loop;
  const V = sport.views[Math.min(view, sport.views.length - 1)];

  useEffect(() => {                                   // load the court picture of the chosen view
    const i = new Image();
    i.onload = () => setImg(i);
    i.src = `/img/courts/${V.asset}`;
  }, [V.asset]);
  useEffect(() => () => cancelAnimationFrame(raf.current), []);

  // ---------- geometry: preset position -> spot on the picture ----------
  const spot = (p: { x: number; y: number; hx: number; hy: number }): Pt => {
    if (V.kind === 'Half' && V.halfRect) {
      const [rx, ry, rw, rh] = V.halfRect;
      const u = V.portrait ? p.hy : p.hx, v = V.portrait ? 1 - p.hx : p.hy;
      return { x: cl(rx + u * rw), y: cl(ry + v * rh) };
    }
    const [rx, ry, rw, rh] = V.rect ?? [0, 0, 1, 1];
    return { x: cl(rx + p.x * rw), y: cl(ry + p.y * rh) };
  };
  const centre = (): Pt => {
    const [rx, ry, rw, rh] = (V.kind === 'Half' ? V.halfRect : V.rect) ?? [0, 0, 1, 1];
    return { x: rx + rw / 2, y: ry + rh / 2 };
  };

  // ---------- which half of the court a team may spawn on ----------
  // Full pitch: my team stays on the side its positions are on (never over the halfway line / net), the opponents on the other side.
  const ownLeft = sport.positions.reduce((a, p) => a + p.x, 0) / sport.positions.length < 0.5;
  const range = (own: boolean): [number, number] => {
    const [rx, , rw] = (V.kind === 'Half' ? V.halfRect : V.rect) ?? [0, 0, 1, 1];
    if (V.kind === 'Half') return [rx + 0.04 * rw, rx + 0.96 * rw];
    const left = own === ownLeft;
    return left ? [rx + 0.03 * rw, rx + 0.47 * rw] : [rx + 0.53 * rw, rx + 0.97 * rw];
  };
  const inHalf = (q: Pt, own: boolean): Pt => { const [lo, hi] = range(own); return { x: Math.min(hi, Math.max(lo, q.x)), y: q.y }; };

  const stop = () => { cancelAnimationFrame(raf.current); setAnim(null); setAnimStep(null); setPlaying(false); };
  const change = (b: Board, keepSteps = false) => {
    hist.push(board);
    if (!keepSteps && b.markers.length !== board.markers.length) { setSteps([]); setCur(-1); b = { ...b, shapes: unstep(b.shapes) }; }
    else if (cur >= 0) setSteps(s => s.map((st, i) => (i === cur ? { ...capture(b.markers), cx: st.cx, cy: st.cy, via: st.via } : st)));   // dragging edits the chosen step
    setBoard(b);
  };
  const capture = (m: Marker[]): Step => ({ xs: m.map(x => x.x), ys: m.map(x => x.y) });
  const undo = () => { const b = hist.undo(board); if (b) { setBoard(b); stop(); } };
  const redo = () => { const b = hist.redo(board); if (b) { setBoard(b); stop(); } };

  // ---------- putting players on the board ----------
  function put(list: Player[], replaceOwn: boolean) {
    const fit = list.filter(p => !p.injured).sort((x, y) => x.number - y.number);
    if (fit.length < list.length) alert(t('{0} injured player(s) were skipped.', list.length - fit.length));
    if (!fit.length) return;
    const keep = replaceOwn ? board.markers.filter(m => !m.own || m.ball) : board.markers;
    const taken = new Set<string>();
    for (const m of keep.filter(x => x.own && !x.ball))                       // spots that are already occupied
      for (const p of sport.positions) { const q = spot(p); if ((q.x - m.x) ** 2 + (q.y - m.y) ** 2 < 0.002) taken.add(p.code); }
    const choice: Record<string, string> = {};                                // main position, else secondary, else nearest free
    for (const p of fit) { const pos = findPos(sport, p.position); if (pos && !taken.has(pos.code)) { taken.add(pos.code); choice[p.id] = pos.code; } }
    for (const p of fit.filter(x => !choice[x.id])) { const pos = findPos(sport, p.position2); if (pos && !taken.has(pos.code)) { taken.add(pos.code); choice[p.id] = pos.code; } }
    for (const p of fit.filter(x => !choice[x.id])) {
      const home = findPos(sport, p.position) ?? sport.positions[0];
      const free = sport.positions.filter(x => !taken.has(x.code)).sort((a, b) => ((a.x - home.x) ** 2 + (a.y - home.y) ** 2) - ((b.x - home.x) ** 2 + (b.y - home.y) ** 2))[0];
      if (free) { taken.add(free.code); choice[p.id] = free.code; }
    }
    const clash = new Set(fit.map(p => p.position)).size < fit.length;       // two or more players share a main position: let the coach decide
    if (clash) setAssign({ list: fit, keep, choice });
    else place(fit, keep, choice);
  }
  /** Put the players on the board: choice = position code per player ('' = no spot, goes to the bottom row). */
  function place(fit: Player[], keep: Marker[], choice: Record<string, string>) {
    let spare = 0;
    const used: Record<string, number> = {};
    const add: Marker[] = fit.map(p => {
      const pos = findPos(sport, choice[p.id] ?? '');
      const [lo, hi] = range(true);
      let q = pos ? spot(pos) : { x: lo + ((spare++ % 6) + 0.5) / 6 * (hi - lo), y: 0.95 };
      if (pos) { const n = (used[pos.code] = (used[pos.code] ?? -1) + 1); q = { x: cl(q.x + 0.05 * n), y: cl(q.y + 0.03 * n) }; }   // two on one spot: side by side
      q = inHalf(q, true);
      return { x: q.x, y: q.y, own: true, label: String(p.number), name: surname(p.name), pos: pos?.code ?? p.position };
    });
    change({ ...board, markers: [...keep, ...add] });
  }
  const placeSquad = () => {
    if (lineSport(sport)) return void addLine();                       // line sports: a squad is a line (or unit), not "the starters"
    const st = players.filter(p => p.starter);
    if (!st.length) return alert(t('Mark some players as starters first (Players tab).'));
    put(st, true);
  };
  async function addLine() {
    const unit = await askChoice(t('Which line / unit?'), sport.units.map(x => ({ value: x, label: t(x) })));
    if (!unit) return;
    const ps = players.filter(p => p.units.includes(unit));
    if (!ps.length) return alert(t('Nobody is in "{0}" yet. Select players on the Roster tab and use "Lines...".', t(unit)));
    put(ps, false);
  }
  function placeOpponents() {
    const taken = new Set(board.markers.filter(m => !m.own && !m.ball).map(m => m.label));
    let no = 0;
    const nextNo = () => { do { no++; } while (taken.has(String(no))); taken.add(String(no)); return String(no); };
    const opp: Marker[] = sport.lineup.flatMap(code => {
      const p = findPos(sport, code);
      if (!p) return [];
      let o;
      if (V.kind === 'Full') o = { x: 1 - p.x, y: 1 - p.y, hx: 0, hy: 0 };
      else if (V.defendersInBox) o = { x: 0, y: 0, hx: 0.62 + 0.36 * (1 - p.hx), hy: 1 - p.hy };      // defending their goal
      else o = { x: 0, y: 0, hx: Math.min(0.97, p.hx + 0.08), hy: p.hy + (0.5 - p.hy) * 0.15 };        // marking our players
      const q = inHalf(spot(o), false);
      return [{ x: q.x, y: q.y, own: false, label: '', pos: code }];
    });
    opp.forEach(m => { m.label = nextNo(); });
    change({ ...board, markers: [...board.markers.filter(m => m.own || m.ball), ...opp] });
  }
  function addOpponent() {
    const used = new Set(board.markers.filter(m => !m.own && !m.ball).map(m => m.label));
    let no = 1; while (used.has(String(no))) no++;
    const [lo, hi] = range(false), n = board.markers.filter(m => !m.own && !m.ball).length;
    const c = centre();
    change({ ...board, markers: [...board.markers, { x: lo + ((n % 5) + 0.5) / 5 * (hi - lo), y: cl(c.y + (((n % 3) - 1) * 0.12)), own: false, label: String(no) }] });
  }
  /** double click on a player / opponent: change number and name */
  async function editMarker(i: number) {
    const m = board.markers[i];
    if (!m || !isCoach) return;
    const no = await askText(t('Number'), m.label); if (no === null) return;
    const nm = await askText(t('Name (empty = none)'), m.name ?? ''); if (nm === null) return;
    change({ ...board, markers: board.markers.map((x, k) => (k === i ? { ...x, label: no.trim().slice(0, 3) || x.label, name: nm.trim().slice(0, 20) || undefined } : x)) });
  }
  const addBall = () => { const c = centre(); change({ ...board, markers: [...board.markers, { x: c.x, y: c.y, own: false, label: '', ball: true }] }); };

  // volleyball rotation: everybody moves to the next position and the move is recorded as a step
  function rotate() {
    const order = ['OPP', 'MB2', 'OH2', 'OH1', 'MB1', 'S'];
    const spots = order.map(c => spot(findPos(sport, c)!));
    const own = board.markers.filter(m => m.own && !m.ball);
    if (!own.length) return alert(t('Add your squad first.'));
    const base = steps.length ? steps : [capture(board.markers)];
    const markers = board.markers.map(m => {
      if (!m.own || m.ball) return m;
      let best = 0, bd = Infinity;
      spots.forEach((s, i) => { const d = (s.x - m.x) ** 2 + (s.y - m.y) ** 2; if (d < bd) { bd = d; best = i; } });
      if (bd > 0.006) return m;                                              // not on a rotation spot (the libero)
      const n = spots[(best + 1) % spots.length];
      return { ...m, x: n.x, y: n.y };
    });
    hist.push(board);
    setBoard({ ...board, markers });
    setSteps([...base, capture(markers)]); setCur(base.length);
  }

  // ---------- steps + animation ----------
  function addStep() {
    if (!board.markers.length) return;
    if (!steps.length) {                                   // first steps: drawings made so far belong to step 1
      setBoard(bd => ({ ...bd, shapes: bd.shapes.map(x => (x.step === undefined ? { ...x, step: 0 } : x)) }));
      setSteps([capture(board.markers), capture(board.markers)]); setCur(1);
    } else { setSteps([...steps, capture(board.markers)]); setCur(steps.length); }
  }
  function showStep(i: number) {
    stop(); setCur(i);
    const s = steps[i];
    if (s) setBoard(b => ({ ...b, markers: b.markers.map((m, k) => ({ ...m, x: s.xs[k] ?? m.x, y: s.ys[k] ?? m.y })) }));
  }
  function delStep() {
    if (cur < 0) return;
    const next = steps.filter((_, i) => i !== cur);
    if (next.length > 1) {                                 // the drawings of that step go with it, later steps move up
      setBoard(b => ({ ...b, shapes: b.shapes.filter(x => x.step !== cur).map(x => (x.step !== undefined && x.step > cur ? { ...x, step: x.step - 1 } : x)) }));
      setSteps(next); setCur(Math.min(cur, next.length - 1));
    } else {
      setBoard(b => ({ ...b, shapes: unstep(b.shapes.filter(x => x.step === undefined || x.step === 0)) }));
      setSteps([]); setCur(-1);
    }
  }
  function play(list = steps, ms = stepMs) {
    if (list.length < 2) return alert(t('Add at least two steps to play an animation.'));
    cancelAnimationFrame(raf.current);
    const base = board.markers, start = performance.now();
    setPlaying(true);                                      // the button already says "Stop" - no second click needed
    const tick = (now: number) => {
      const pos = Math.max(0, (Math.max(now, performance.now()) - start) / ms), i = Math.floor(pos);   // rAF timestamps can be slightly older than `start`: never go negative
      if (i >= list.length - 1) {
        if (loopRef.current && !expRef.current) return play(list, ms);
        return showStep(0);                                // finished: back to the first step
      }
      let f = pos - i; f = f * f * (3 - 2 * f);            // ease in / out
      const a = list[i], b = list[i + 1];
      setAnimStep(Math.min(list.length - 1, Math.round(pos)));
      setAnim(base.map((m, k) => {
        const x0 = a.xs[k] ?? m.x, y0 = a.ys[k] ?? m.y, x1 = b.xs[k] ?? m.x, y1 = b.ys[k] ?? m.y;
        return movePoint({ x: x0, y: y0 }, { x: x1, y: y1 }, b.via?.[k], b.cx?.[k], b.cy?.[k], f);   // along the path (straight, or through its movable points)
      }));
      raf.current = requestAnimationFrame(tick);
    };
    tick(start);                                           // first frame immediately
  }

  // ---------- export the animation as a video or a GIF (recorded in this browser while it plays) ----------
  useEffect(() => {                                        // the animation has ended: hold the last picture a moment, then finish
    if (!playing && exp && expRef.current?.armed) { const f = expRef.current; const id = setTimeout(() => f.finish(), 900); return () => clearTimeout(id); }
  }, [playing]);
  useEffect(() => {
    if (!exp) return;
    const id = setInterval(() => setSecs(Math.floor((Date.now() - exp.t0) / 1000)), 500);
    return () => clearInterval(id);
  }, [exp]);

  function exportAnim(kind: 'video' | 'gif') {
    if (steps.length < 2) return alert(t('Add at least two steps to play an animation.'));
    const src = canvasRef.current;
    if (!src || src.width < 2 || expRef.current) return;
    let mime = '';
    if (kind === 'video') {
      const MR = (window as unknown as { MediaRecorder?: typeof MediaRecorder }).MediaRecorder;
      mime = MR ? ['video/mp4;codecs=avc1', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].find(m => MR.isTypeSupported(m)) ?? '' : '';
      if (!mime) return alert(t('This browser cannot record video. Use "Download GIF" instead.'));
    }
    stop(); showStep(0);
    const W = kind === 'gif' ? 560 : Math.min(src.width, 1280) & ~1, H = (Math.round((W * src.height) / src.width)) & ~1;
    const out = document.createElement('canvas'); out.width = W; out.height = H;
    const o = out.getContext('2d', { willReadFrequently: kind === 'gif' })!;
    const label = name.trim() || t('Tactics');
    const paint = () => {
      o.fillStyle = '#081228'; o.fillRect(0, 0, W, H); o.drawImage(src, 0, 0, W, H);
      o.font = `bold ${Math.round(H / 26)}px "Segoe UI", sans-serif`; o.textBaseline = 'bottom'; o.textAlign = 'left';
      o.fillStyle = '#000'; o.fillText(label, 11, H - 9); o.fillStyle = '#fff'; o.fillText(label, 10, H - 10);
    };
    const file = (label.replace(/[^\p{L}\p{N}_-]+/gu, '_') || 'tactic');
    let timer = 0, done = false, rec: MediaRecorder | null = null, gif: GifWriter | null = null;
    const t0 = performance.now(), chunks: Blob[] = [];
    const end = (save: boolean) => {
      if (done) return; done = true; clearInterval(timer); expRef.current = null; setExp(null); stop();
      if (rec) { if (rec.state !== 'inactive') { rec.onstop = () => { if (save) download(`${file}.${mime.includes('mp4') ? 'mp4' : 'webm'}`, new Blob(chunks, { type: mime.split(';')[0] })); }; rec.stop(); } }
      else if (gif && save) download(`${file}.gif`, gif.finish(performance.now() - t0));
    };
    paint();
    if (kind === 'video') {
      rec = new MediaRecorder(out.captureStream(30), { mimeType: mime, videoBitsPerSecond: 4_000_000 });
      rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
      rec.start(500);
      timer = window.setInterval(paint, 1000 / 30);
    } else {
      gif = new GifWriter(W, H);
      const grab = () => {
        paint();
        gif!.addFrame(quantize(o.getImageData(0, 0, W, H).data, W, H), performance.now() - t0);
        if (gif!.bytes > 40 * 1024 * 1024) { alert(t('The GIF got too big - make the animation shorter.')); end(false); }
      };
      grab(); timer = window.setInterval(grab, 80);
    }
    expRef.current = { armed: false, finish: () => end(true), cancel: () => end(false) };
    setSecs(0); setExp({ kind, t0: Date.now() });
    setTimeout(() => { if (expRef.current) { expRef.current.armed = true; play(); } }, 700);        // short pause on the first picture
  }

  // ---------- save / open / delete ----------
  async function save() {
    const n = name.trim();
    if (!n) return alert(t('Give the tactic a name.'));
    try {
      const { tactic } = await api.put<{ tactic: Tactic }>('/api/tactics', { name: n, tag: tag.trim(), view, stepMs, markers: board.markers, shapes: board.shapes, steps });
      update(s => ({ ...s, tactics: [...s.tactics.filter(x => x.name !== tactic.name), tactic].sort((a, b) => a.name.localeCompare(b.name)) }));
    } catch (e) { alert(errMsg(e)); }
  }
  function open(x: Tactic) {
    stop(); hist.clear();
    setView(x.view); setName(x.name); setTag(x.tag); setStepMs(x.stepMs);
    let k = 0;   // older tactics have opponents marked "X": give them numbers
    const taken = new Set(x.markers.filter(m => !m.own && !m.ball && m.label !== 'X').map(m => m.label));
    const marks = x.markers.map(m => { if (m.own || m.ball || m.label !== 'X') return m; do { k++; } while (taken.has(String(k))); return { ...m, label: String(k) }; });
    setBoard({ markers: marks, shapes: x.shapes }); setSteps(x.steps); setCur(x.steps.length > 1 ? 0 : -1);
  }
  async function remove(x: Tactic) {
    if (!(await askConfirm(t('Delete the tactic "{0}"?', x.name), { danger: true }))) return;
    try { await api.del(`/api/tactics/${x.id}`); update(s => ({ ...s, tactics: s.tactics.filter(y => y.id !== x.id) })); }
    catch (e) { alert(errMsg(e)); }
  }
  function clearBoard() { stop(); hist.push(board); setBoard({ markers: [], shapes: [] }); setSteps([]); setCur(-1); }
  async function changeView(i: number) {
    if ((board.markers.length || board.shapes.length) && !(await askConfirm(t('Changing the picture clears the board. Continue?'), { danger: true }))) return;
    stop(); hist.clear(); setView(i); setBoard({ markers: [], shapes: [] }); setSteps([]); setCur(-1);
  }

  /** animation editing: where everybody stood on the previous step (faded) + the bend of the path to the current step */
  const ghost = useMemo(() => {
    if (cur < 1 || !steps[cur - 1] || playing) return null;
    const prev = steps[cur - 1], st = steps[cur];
    return board.markers.map((_, k) => (prev.xs[k] == null ? null : { x: prev.xs[k], y: prev.ys[k], cx: st?.cx?.[k] ?? null, cy: st?.cy?.[k] ?? null, via: st?.via?.[k] ?? null }));
  }, [cur, steps, board.markers, playing]);
  function setVia(k: number, via: number[] | null) {
    setSteps(ss => ss.map((st, i) => {
      if (i !== cur) return st;
      const n = board.markers.length, av = Array.from({ length: n }, (_, j) => st.via?.[j] ?? null);
      av[k] = via;
      const cx = st.cx ? st.cx.map((v, j) => (j === k ? null : v)) : undefined, cy = st.cy ? st.cy.map((v, j) => (j === k ? null : v)) : undefined;   // the old single bend is replaced by the new points
      return { ...st, via: av, ...(cx ? { cx } : {}), ...(cy ? { cy } : {}) };
    }));
  }
  const tags = useMemo(() => [...new Set(tactics.map(x => x.tag).filter(Boolean))].sort(), [tactics]);
  const shown = tactics.filter(x => !filter || x.tag === filter);
  const onBoard = (p: Player) => board.markers.some(m => m.own && !m.ball && m.label === String(p.number) && (m.name ?? '') === surname(p.name));
  const mark = (k: number) => board.markers[k];
  const sheetActions = (): { title: string; actions: { label: string; danger?: boolean; onClick: () => void }[] } | null => {
    if (!sheet) return null;
    if (sheet.kind === 'marker') {
      const m = mark(sheet.index); if (!m) return null;
      const rm = { label: t('Remove from the board'), danger: true, onClick: () => change({ ...board, markers: board.markers.filter((_, k) => k !== sheet.index) }) };
      if (m.ball) return { title: t('Ball'), actions: [{ ...rm, label: t('Remove the ball') }] };
      return { title: `${m.own ? '' : t('Opponent') + ' '}#${m.label}${m.name ? ' ' + m.name : ''}`, actions: [{ label: t('Change number / name'), onClick: () => editMarker(sheet.index) }, rm] };
    }
    const s = board.shapes[sheet.index]; if (!s) return null;
    const del = { label: t('Delete this drawing'), danger: true, onClick: () => change({ ...board, shapes: board.shapes.filter((_, k) => k !== sheet.index) }) };
    return { title: t('Drawing'), actions: s.kind === 'Text' ? [{ label: t('Edit text'), onClick: async () => {
      const v = await askText(t('Add text'), s.text ?? ''); if (v && v.trim()) change({ ...board, shapes: board.shapes.map((x, k) => (k === sheet.index ? { ...x, text: v.trim() } : x)) });
    } }, del] : [del] };
  };
  const sh = sheetActions();

  return (
    <div>
      {isCoach && <>
        <div className="row toolbar">
          <Select style={{ width: 200 }} aria-label={t('Picture')} value={view} onChange={e => changeView(Number(e.target.value))}>
            {sport.views.map((v, i) => <option key={v.name} value={i}>{t(v.name)}</option>)}
          </Select>
          <MenuButton label={t('Add')} icon="＋" className="" items={[
            { icon: '👥', label: t(lineSport(sport) ? 'Add line...' : 'Add whole squad'), onClick: placeSquad },
            { icon: '🔴', label: t('Add opponent team'), onClick: placeOpponents },
            { icon: '👤', label: t('Add player'), onClick: () => setPicker([]) },
            { icon: '🔺', label: t('Add opponent'), onClick: addOpponent },
            { icon: '⚽', label: t('Add ball'), onClick: addBall },
          ]} />
          <MenuButton label={t('Board')} icon="🧰" items={[
            { icon: '↶', label: t('Undo'), onClick: undo },
            { icon: '↷', label: t('Redo'), onClick: redo },
            { icon: '⟳', label: t('Rotate'), onClick: rotate, hidden: sport.type !== 'Volleyball' },
            { icon: '🗑', label: t('Clear board'), onClick: clearBoard, danger: true },
          ]} />
          <input style={{ width: 190 }} placeholder={t('Tactic name')} aria-label={t('Tactic name')} value={name} onChange={e => setName(e.target.value)} />
          <input style={{ width: 140 }} placeholder={t('Tag (e.g. corner)')} aria-label={t('Tag')} value={tag} onChange={e => setTag(e.target.value)} />
          <button onClick={save}>{t('Save tactic')}</button>
        </div>
        <AnnotationBar s={bar} set={setBar} onUndo={undo} onRedo={redo} onClear={() => change({ ...board, shapes: steps.length > 1 ? board.shapes.filter(x => x.step !== cur) : [] })} />
      </>}

      <div className="row toolbar">
        <button className="good" onClick={() => (playing ? stop() : play())}>{playing ? t('Stop') : t('Play')}</button>
        {steps.length > 0 && <div className="stepchips" role="group" aria-label={t('Steps')}>
          {steps.map((_, i) => <button key={i} className={cur === i ? 'on' : 'card'} aria-label={t('Step {0}', i + 1)} onClick={() => showStep(i)}>{i + 1}</button>)}
        </div>}
        {isCoach && <MenuButton label={t('Steps')} icon="🎞" items={[
          { icon: '＋', label: t('Add step'), onClick: addStep },
          { icon: '✕', label: t('Delete step'), onClick: delStep, disabled: cur < 0 },
        ]} />}
        <MenuButton label={t('View')} icon="👁" items={[
          { label: t('Loop'), checked: loop, onClick: () => setLoop(!loop) },
          { label: t('Names'), checked: showNames, onClick: () => setShowNames(!showNames) },
          { label: t('Show positions in the circle'), checked: labelMode === 'position', onClick: () => setLabelMode(labelMode === 'position' ? 'number' : 'position') },
        ]} />
        <MenuButton label={t('Export')} icon="⬇" items={[
          { icon: '🎬', label: t('Download video'), onClick: () => exportAnim('video'), disabled: steps.length < 2 || !!exp },
          { icon: '🖼', label: t('Download GIF'), onClick: () => exportAnim('gif'), disabled: steps.length < 2 || !!exp },
        ]} />
        <label className="speed">{t('Speed')} <input type="range" min={300} max={4000} step={100} value={4300 - stepMs}
          onChange={e => setStepMs(4300 - Number(e.target.value))} /></label>
        {exp && <><span role="status">{t('Recording… {0}s - keep this tab open.', secs)}</span><button className="danger" onClick={() => expRef.current?.cancel()}>{t('Cancel')}</button></>}
      </div>

      <div className="row top">
        <div style={{ flex: 1, minWidth: 0 }}>
          <AnnotationCanvas canvasRef={canvasRef} image={img} sport={sport.type} showNames={showNames} labelMode={labelMode} onEditMarker={editMarker} onLongPress={isCoach ? setSheet : undefined} anim={anim} ghost={ghost} onVia={isCoach ? setVia : undefined} stepFilter={steps.length > 1 ? (animStep ?? cur) : null} markers={board.markers} shapes={board.shapes} {...bar}
            height={V.portrait ? 760 : 560} readOnly={!isCoach} onChange={(m, s) => change({ markers: m, shapes: s })} />
          <small>{isCoach ? t('Drag players to move them. Right-click a player or drawing to delete it.') + (ghost ? ' ' + t('Drag the white dot on a dotted path to bend it.') : '') : t('Click a saved tactic to look at it on the board.')}</small>
        </div>
        <div style={{ width: 240, flex: 'none' }}>
          {t('Saved tactics')}
          {tags.length > 0 && (
            <Select aria-label={t('Tag')} value={filter} onChange={e => setFilter(e.target.value)}>
              <option value="">{t('All tags')}</option>
              {tags.map(x => <option key={x}>{x}</option>)}
            </Select>
          )}
          <ul className="list">
            {shown.map(x => (
              <li key={x.id} onClick={() => open(x)}>
                {x.name}{x.tag && <small> · {x.tag}</small>}{x.steps.length > 1 && <small> ▶</small>}
                {isCoach && <a href="#" aria-label={t('Delete')} style={{ float: 'right', color: 'salmon' }}
                  onClick={e => { e.preventDefault(); e.stopPropagation(); remove(x); }}>✕</a>}
              </li>
            ))}
          </ul>
        </div>
      </div>
      {sh && <ActionSheet title={sh.title} actions={sh.actions} onClose={() => setSheet(null)} />}
      {picker && (
        <Modal title={t('Add player to the board')} onClose={() => setPicker(null)}>
          <p className="hint">{t('Tick the players you want on the board.')}</p>
          <ul className="list" style={{ maxHeight: '50vh' }}>
            {[...players].sort((a, b) => lineSport(sport) ? lineRank(sport, a) - lineRank(sport, b) || a.number - b.number : Number(b.starter) - Number(a.starter) || a.number - b.number).map(p => {
              const off = p.injured || onBoard(p), on = picker.includes(p.id);
              return (
                <li key={p.id} className={on ? 'sel' : ''} style={{ opacity: off ? 0.5 : 1, cursor: off ? 'default' : 'pointer' }}
                  onClick={() => !off && setPicker(on ? picker.filter(x => x !== p.id) : [...picker, p.id])}>
                  <input type="checkbox" readOnly disabled={off} checked={on} style={{ width: 'auto', minHeight: 0, marginRight: 8 }} aria-label={p.name} />
                  #{p.number} {p.name} <small>{p.position}{lineSport(sport) ? (p.units.length ? ` · ${p.units.map(u => t(u)).join(', ')}` : '') : p.starter ? '' : ` · ${t('Sub')}`}{p.injured ? ` · ${t('Injured')}` : onBoard(p) ? ` · ${t('on the board')}` : ''}</small>
                </li>
              );
            })}
          </ul>
          <div className="row end">
            <button className="card" onClick={() => setPicker(null)}>{t('Cancel')}</button>
            <button disabled={!picker.length} onClick={() => { put(players.filter(p => picker.includes(p.id)), false); setPicker(null); }}>{t('Add')}{picker.length ? ` (${picker.length})` : ''}</button>
          </div>
        </Modal>
      )}
      {assign && (
        <Modal title={t('Which position for each player?')} onClose={() => setAssign(null)}>
          <p className="hint">{t('Some players have the same position. Choose where each one stands on the board.')}</p>
          <ul className="list">
            {assign.list.map(p => (
              <li key={p.id} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <span style={{ flex: 1 }}>#{p.number} {p.name} <small>{p.position}{p.position2 && `/${p.position2}`}</small></span>
                <Select style={{ width: 190 }} aria-label={`${p.name} ${t('Position')}`} value={assign.choice[p.id] ?? ''}
                  onChange={e => setAssign({ ...assign, choice: { ...assign.choice, [p.id]: e.target.value } })}>
                  <option value="">{t('(no spot - bottom row)')}</option>
                  {sport.positions.map(x => <option key={x.code} value={x.code}>{x.code} - {t(x.name)}</option>)}
                </Select>
              </li>
            ))}
          </ul>
          <div className="row end">
            <button className="card" onClick={() => setAssign(null)}>{t('Cancel')}</button>
            <button onClick={() => { place(assign.list, assign.keep, assign.choice); setAssign(null); }}>{t('Place players')}</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
