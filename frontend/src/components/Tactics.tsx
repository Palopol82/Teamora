import { useEffect, useMemo, useRef, useState } from 'react';
import AnnotationCanvas from './AnnotationCanvas';
import AnnotationBar, { defaultBar, type BarState } from './AnnotationBar';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { useHistory } from '../lib/util';
import { findPos, type Marker, type Pos, type Shape, type Step, type Tactic, type TabProps } from '../lib/types';

const surname = (n: string) => n.trim().split(/\s+/).pop() ?? n;
const cl = (v: number) => Math.max(0.03, Math.min(0.97, v));
type Pt = { x: number; y: number };
type Board = { markers: Marker[]; shapes: Shape[] };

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
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const hist = useHistory<Board>();
  const raf = useRef(0);
  const loopRef = useRef(false);
  loopRef.current = loop;
  const V = sport.views[Math.min(view, sport.views.length - 1)];
  const puck = sport.type === 'IceHockey';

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

  const stop = () => { cancelAnimationFrame(raf.current); setAnim(null); };
  const change = (b: Board, keepSteps = false) => {
    hist.push(board);
    setBoard(b);
    if (!keepSteps && b.markers.length !== board.markers.length) { setSteps([]); setCur(-1); }
    else if (cur >= 0) setSteps(s => s.map((st, i) => (i === cur ? capture(b.markers) : st)));   // dragging edits the chosen step
  };
  const capture = (m: Marker[]): Step => ({ xs: m.map(x => x.x), ys: m.map(x => x.y) });
  const undo = () => { const b = hist.undo(board); if (b) { setBoard(b); stop(); } };
  const redo = () => { const b = hist.redo(board); if (b) { setBoard(b); stop(); } };

  // ---------- putting players on the board ----------
  function put(list: typeof players, replaceOwn: boolean) {
    const fit = list.filter(p => !p.injured).sort((a, b) => a.number - b.number);
    if (fit.length < list.length) alert(t('{0} injured player(s) were skipped.', list.length - fit.length));
    if (!fit.length) return;
    const keep = replaceOwn ? board.markers.filter(m => !m.own || m.ball) : board.markers;
    const taken = new Set<string>();
    for (const m of keep.filter(x => x.own && !x.ball))                       // spots that are already occupied
      for (const p of sport.positions) { const q = spot(p); if ((q.x - m.x) ** 2 + (q.y - m.y) ** 2 < 0.002) taken.add(p.code); }
    const map = new Map<string, Pos>();                                       // main position, else secondary, else nearest free
    for (const p of fit) { const pos = findPos(sport, p.position); if (pos && !taken.has(pos.code)) { taken.add(pos.code); map.set(p.id, pos); } }
    for (const p of fit.filter(x => !map.has(x.id))) { const pos = findPos(sport, p.position2); if (pos && !taken.has(pos.code)) { taken.add(pos.code); map.set(p.id, pos); } }
    for (const p of fit.filter(x => !map.has(x.id))) {
      const home = findPos(sport, p.position) ?? sport.positions[0];
      const free = sport.positions.filter(x => !taken.has(x.code)).sort((a, b) => ((a.x - home.x) ** 2 + (a.y - home.y) ** 2) - ((b.x - home.x) ** 2 + (b.y - home.y) ** 2))[0];
      if (free) { taken.add(free.code); map.set(p.id, free); }
    }
    let spare = 0;
    const add: Marker[] = fit.map(p => {
      const pos = map.get(p.id), q = pos ? spot(pos) : { x: cl(0.1 + 0.09 * spare++), y: 0.95 };
      return { x: q.x, y: q.y, own: true, label: String(p.number), name: surname(p.name) };
    });
    change({ ...board, markers: [...keep, ...add] });
  }
  const placeSquad = () => {
    const st = players.filter(p => p.starter);
    if (!st.length) return alert(t('Mark some players as starters first (Players tab).'));
    put(st, true);
  };
  function addLine() {
    const u = window.prompt(t('Which line / unit?') + '\n' + sport.units.map((x, i) => `${i + 1} = ${t(x)}`).join('\n'));
    const unit = sport.units[Number(u) - 1];
    if (!unit) return;
    const ps = players.filter(p => p.units.includes(unit));
    if (!ps.length) return alert(t('Nobody is in "{0}" yet. Select players on the Roster tab and use "Lines...".', t(unit)));
    put(ps, false);
  }
  function placeOpponents() {
    const opp: Marker[] = sport.lineup.flatMap(code => {
      const p = findPos(sport, code);
      if (!p) return [];
      let o;
      if (V.kind === 'Full') o = { x: 1 - p.x, y: 1 - p.y, hx: 0, hy: 0 };
      else if (V.defendersInBox) o = { x: 0, y: 0, hx: 0.62 + 0.36 * (1 - p.hx), hy: 1 - p.hy };      // defending their goal
      else o = { x: 0, y: 0, hx: Math.min(0.97, p.hx + 0.08), hy: p.hy + (0.5 - p.hy) * 0.15 };        // marking our players
      const q = spot(o);
      return [{ x: q.x, y: q.y, own: false, label: 'X' }];
    });
    change({ ...board, markers: [...board.markers.filter(m => m.own || m.ball), ...opp] });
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
    const next = steps.length ? [...steps, capture(board.markers)] : [capture(board.markers), capture(board.markers)];
    setSteps(next); setCur(next.length - 1);
  }
  function showStep(i: number) {
    stop(); setCur(i);
    const s = steps[i];
    if (s) setBoard(b => ({ ...b, markers: b.markers.map((m, k) => ({ ...m, x: s.xs[k] ?? m.x, y: s.ys[k] ?? m.y })) }));
  }
  function delStep() {
    if (cur < 0) return;
    const next = steps.filter((_, i) => i !== cur);
    setSteps(next.length > 1 ? next : []); setCur(-1);
  }
  function play(list = steps, ms = stepMs) {
    if (list.length < 2) return alert(t('Add at least two steps to play an animation.'));
    cancelAnimationFrame(raf.current);
    const start = performance.now();
    const tick = (now: number) => {
      const pos = (now - start) / ms, i = Math.floor(pos);
      if (i >= list.length - 1) {
        if (loopRef.current) return play(list, ms);
        setAnim(null); return;
      }
      let f = pos - i; f = f * f * (3 - 2 * f);                              // ease in / out
      const a = list[i], b = list[i + 1];
      setAnim(board.markers.map((m, k) => {
        const x0 = a.xs[k] ?? m.x, y0 = a.ys[k] ?? m.y, x1 = b.xs[k] ?? m.x, y1 = b.ys[k] ?? m.y;
        return { x: x0 + (x1 - x0) * f, y: y0 + (y1 - y0) * f };
      }));
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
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
    setBoard({ markers: x.markers, shapes: x.shapes }); setSteps(x.steps); setCur(-1);
  }
  async function remove(x: Tactic) {
    if (!confirm(t('Delete the tactic "{0}"?', x.name))) return;
    try { await api.del(`/api/tactics/${x.id}`); update(s => ({ ...s, tactics: s.tactics.filter(y => y.id !== x.id) })); }
    catch (e) { alert(errMsg(e)); }
  }
  function clearBoard() { stop(); hist.push(board); setBoard({ markers: [], shapes: [] }); setSteps([]); setCur(-1); }
  function changeView(i: number) {
    if ((board.markers.length || board.shapes.length) && !confirm(t('Changing the picture clears the board. Continue?'))) return;
    stop(); hist.clear(); setView(i); setBoard({ markers: [], shapes: [] }); setSteps([]); setCur(-1);
  }

  const tags = useMemo(() => [...new Set(tactics.map(x => x.tag).filter(Boolean))].sort(), [tactics]);
  const shown = tactics.filter(x => !filter || x.tag === filter);
  const sel = players.find(p => p.id === selId);

  return (
    <div>
      {isCoach && <>
        <div className="row">
          <select style={{ width: 200 }} aria-label={t('Picture')} value={view} onChange={e => changeView(Number(e.target.value))}>
            {sport.views.map((v, i) => <option key={v.name} value={i}>{t(v.name)}</option>)}
          </select>
          <button onClick={placeSquad}>{t('Add whole squad')}</button>
          <button onClick={placeOpponents}>{t('Add opponent team')}</button>
          <button className="card" onClick={() => (sel ? put([sel], false) : alert(t('Select a player in the Players tab first.')))}>{t('Add selected player')}</button>
          {sport.units.length > 0 && <button className="card" onClick={addLine}>{t('Add line...')}</button>}
          <button className="card" onClick={() => change({ ...board, markers: [...board.markers, { x: 0.7, y: 0.5, own: false, label: 'X' }] })}>{t('Add opponent')}</button>
          <button className="card" onClick={addBall}>{t('Add ball')}</button>
          {sport.type === 'Volleyball' && <button className="card" onClick={rotate}>{t('Rotate')}</button>}
          <button className="danger" onClick={clearBoard}>{t('Clear board')}</button>
        </div>
        <AnnotationBar s={bar} set={setBar} onUndo={undo} onRedo={redo} onClear={() => change({ ...board, shapes: [] })} />
        <div className="row">
          <input style={{ width: 200 }} placeholder={t('Tactic name')} aria-label={t('Tactic name')} value={name} onChange={e => setName(e.target.value)} />
          <input style={{ width: 150 }} placeholder={t('Tag (e.g. corner)')} aria-label={t('Tag')} value={tag} onChange={e => setTag(e.target.value)} />
          <button onClick={save}>{t('Save tactic')}</button>
        </div>
      </>}

      <div className="row">
        <button className="good" onClick={() => (anim ? stop() : play())}>{anim ? t('Stop') : t('Play')}</button>
        <label><input type="checkbox" checked={loop} onChange={e => setLoop(e.target.checked)} /> {t('Loop')}</label>
        <label>{t('Speed')} <input type="range" min={300} max={4000} step={100} style={{ width: 120 }} value={4300 - stepMs}
          onChange={e => setStepMs(4300 - Number(e.target.value))} /></label>
        {steps.map((_, i) => <button key={i} className={cur === i ? 'on' : 'card'} onClick={() => showStep(i)}>{i + 1}</button>)}
        {isCoach && <>
          <button className="card" onClick={addStep}>{t('Add step')}</button>
          <button className="card" disabled={cur < 0} onClick={delStep}>{t('Delete step')}</button>
        </>}
      </div>

      <div className="row top">
        <div style={{ flex: 1, minWidth: 0 }}>
          <AnnotationCanvas image={img} puck={puck} anim={anim} markers={board.markers} shapes={board.shapes} {...bar}
            height={V.portrait ? 760 : 560} readOnly={!isCoach} onChange={(m, s) => change({ markers: m, shapes: s })} />
          <small>{isCoach ? t('Drag players to move them. Right-click a player or drawing to delete it.') : t('Click a saved tactic to look at it on the board.')}</small>
        </div>
        <div style={{ width: 240, flex: 'none' }}>
          {t('Saved tactics')}
          {tags.length > 0 && (
            <select aria-label={t('Tag')} value={filter} onChange={e => setFilter(e.target.value)}>
              <option value="">{t('All tags')}</option>
              {tags.map(x => <option key={x}>{x}</option>)}
            </select>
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
    </div>
  );
}
