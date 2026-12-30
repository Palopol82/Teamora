import { useEffect, useRef, useState } from 'react';
import { t } from './i18n';

/** In-app replacements for the browser's prompt() / confirm() / alert() pop-ups. Mount <DialogHost/> once; call askText() etc. anywhere. */
type Opt = { value: string; label: string };
type Req =
  | { kind: 'text'; title: string; value: string; placeholder?: string; resolve: (v: string | null) => void }
  | { kind: 'choice'; title: string; options: Opt[]; value?: string; resolve: (v: string | null) => void }
  | { kind: 'confirm'; message: string; danger?: boolean; ok?: string; resolve: (v: boolean) => void }
  | { kind: 'alert'; message: string; resolve: () => void }
  | { kind: 'pick'; title: string; options: Opt[]; max: number; none: string; resolve: (v: string[]) => void }
  | { kind: 'datetime'; title: string; value: string; resolve: (v: string | null) => void };

let push: ((r: Req) => void) | null = null;
let seq = 0;

export function askText(title: string, value = '', placeholder?: string): Promise<string | null> {
  return new Promise(resolve => { if (push) push({ kind: 'text', title, value, placeholder, resolve }); else resolve(window.prompt(title, value)); });
}
export function askChoice(title: string, options: Opt[], value?: string): Promise<string | null> {
  return new Promise(resolve => { if (push) push({ kind: 'choice', title, options, value, resolve }); else resolve(null); });
}
/** Pick up to `max` of the options (checkboxes). The result is the chosen values - [] for "none" or when the box is dismissed. */
export function askPick(title: string, options: Opt[], max: number, none: string): Promise<string[]> {
  return new Promise(resolve => { if (push) push({ kind: 'pick', title, options, max, none, resolve }); else resolve([]); });
}
export function askConfirm(message: string, opts: { danger?: boolean; ok?: string } = {}): Promise<boolean> {
  return new Promise(resolve => { if (push) push({ kind: 'confirm', message, ...opts, resolve }); else resolve(window.confirm(message)); });
}
/** value and result look like "2026-12-18T18:00" (what <input type=datetime-local> uses) */
export function askDateTime(title: string, value: string): Promise<string | null> {
  return new Promise(resolve => { if (push) push({ kind: 'datetime', title, value, resolve }); else resolve(null); });
}
export function askAlert(message: string): Promise<void> {
  return new Promise(resolve => { if (push) push({ kind: 'alert', message, resolve }); else { window.alert(message); resolve(); } });
}

export default function DialogHost() {
  const [queue, setQueue] = useState<(Req & { id: number })[]>([]);
  useEffect(() => {
    push = r => setQueue(q => [...q, { ...r, id: ++seq }]);
    const native = window.alert;
    window.alert = (m?: unknown) => { void askAlert(String(m ?? '')); };      // every old alert(...) now uses the in-app box too
    return () => { push = null; window.alert = native; };
  }, []);
  const cur = queue[0];
  if (!cur) return null;
  const done = () => setQueue(q => q.slice(1));
  return <Box key={cur.id} req={cur} done={done} />;
}

function Box({ req, done }: { req: Req; done: () => void }) {
  const [text, setText] = useState(req.kind === 'text' ? req.value : '');
  const [picked, setPicked] = useState<string[]>([]);
  const inp = useRef<HTMLInputElement>(null);
  useEffect(() => { inp.current?.focus(); inp.current?.select(); }, []);
  const cancel = () => { if (req.kind === 'confirm') req.resolve(false); else if (req.kind === 'alert') req.resolve(); else if (req.kind === 'pick') req.resolve([]); else req.resolve(null); done(); };
  const accept = () => { if (req.kind === 'text') req.resolve(text); else if (req.kind === 'confirm') req.resolve(true); else if (req.kind === 'alert') req.resolve(); else if (req.kind === 'pick') req.resolve(picked); done(); };
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') cancel(); else if (e.key === 'Enter' && req.kind !== 'choice' && !(e.target as HTMLElement)?.closest('button')) { e.preventDefault(); accept(); } };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  });
  const title = req.kind === 'text' || req.kind === 'choice' || req.kind === 'datetime' || req.kind === 'pick' ? req.title : req.message;
  if (req.kind === 'datetime') return <DateTimeBox req={req} done={done} />;
  return (
    <div className="overlay sheet-bg ask-bg" onPointerDown={e => { if (e.target === e.currentTarget && req.kind !== 'alert') cancel(); }}>
      <div className={'sheet ask' + (req.kind === 'choice' || req.kind === 'pick' ? ' ask-choice' : '')} role="dialog" aria-modal="true" aria-label={title}>
        {req.kind === 'text' && (<>
          <div className="ask-title">{req.title}</div>
          <input ref={inp} className="ask-input" value={text} placeholder={req.placeholder} onChange={e => setText(e.target.value)} enterKeyHint="done" />
        </>)}
        {req.kind === 'choice' && (<>
          <div className="ask-title">{req.title}</div>
          <div className="ask-list">
            {req.options.map(o => (
              <button key={o.value} data-value={o.value} ref={o.value === req.value ? (el => el?.scrollIntoView({ block: 'center' })) : undefined} className={'ask-opt' + (o.value === req.value ? ' on' : '')} onClick={() => { req.resolve(o.value); done(); }}>
                <span>{o.label}</span><i className="ask-radio" aria-hidden="true" />
              </button>
            ))}
          </div>
        </>)}
        {req.kind === 'pick' && (<>
          <div className="ask-title">{req.title}</div>
          <div className="ask-list">
            {req.options.map(o => {
              const on = picked.includes(o.value);
              return (
                <button key={o.value} data-value={o.value} className={'ask-opt' + (on ? ' on' : '')} disabled={!on && picked.length >= req.max}
                  onClick={() => setPicked(on ? picked.filter(x => x !== o.value) : [...picked, o.value])}>
                  <span>{o.label}</span><i className="ask-check" aria-hidden="true">{on ? '✓' : ''}</i>
                </button>
              );
            })}
          </div>
        </>)}
        {(req.kind === 'confirm' || req.kind === 'alert') && <div className="ask-msg">{req.message}</div>}
        <div className="ask-btns">
          {req.kind === 'pick' ? <button className="card" onClick={cancel}>{req.none}</button> : req.kind !== 'alert' && <button className="card" onClick={cancel}>{t('Cancel')}</button>}
          {req.kind !== 'choice' && <button className={req.kind === 'confirm' && req.danger ? 'danger' : ''} onClick={accept} autoFocus={req.kind !== 'text' && req.kind !== 'pick'}>{req.kind === 'confirm' && req.ok ? req.ok : req.kind === 'pick' ? t('Done') : t('OK')}</button>}
        </div>
      </div>
    </div>
  );
}

const pad = (n: number) => String(n).padStart(2, '0');
const MONTHS = () => [t('January'), t('February'), t('March'), t('April'), t('May'), t('June'), t('July'), t('August'), t('September'), t('October'), t('November'), t('December')];
const DAYS = () => [t('Mo'), t('Tu'), t('We'), t('Th'), t('Fr'), t('Sa'), t('Su')];

function DateTimeBox({ req, done }: { req: Extract<Req, { kind: 'datetime' }>; done: () => void }) {
  const init = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(req.value) ? req.value : (() => { const d = new Date(); d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`; })();
  const [y0, m0, d0] = init.slice(0, 10).split('-').map(Number);
  const [date, setDate] = useState({ y: y0, m: m0 - 1, d: d0 });
  const [view, setView] = useState({ y: y0, m: m0 - 1 });
  const [hh, setHh] = useState(Number(init.slice(11, 13)));
  const [mm, setMm] = useState(Number(init.slice(14, 16)));
  const hRef = useRef<HTMLButtonElement>(null), mRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { hRef.current?.scrollIntoView({ block: 'center' }); mRef.current?.scrollIntoView({ block: 'center' }); }, []);
  const cancel = () => { req.resolve(null); done(); };
  const ok = () => { req.resolve(`${date.y}-${pad(date.m + 1)}-${pad(date.d)}T${pad(hh)}:${pad(mm)}`); done(); };
  const first = (new Date(view.y, view.m, 1).getDay() + 6) % 7;            // Monday first
  const days = new Date(view.y, view.m + 1, 0).getDate();
  const cells = [...Array(first).fill(0), ...Array.from({ length: days }, (_, i) => i + 1)];
  const move = (n: number) => { const d = new Date(view.y, view.m + n, 1); setView({ y: d.getFullYear(), m: d.getMonth() }); };
  const today = new Date();
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') cancel(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  });
  return (
    <div className="overlay sheet-bg ask-bg" onPointerDown={e => { if (e.target === e.currentTarget) cancel(); }}>
      <div className="sheet ask dt" role="dialog" aria-modal="true" aria-label={req.title}>
        <div className="ask-title">{req.title}</div>
        <div className="dt-head">
          <button className="card" aria-label={t('Previous month')} onClick={() => move(-1)}>‹</button>
          <b>{MONTHS()[view.m]} {view.y}</b>
          <button className="card" aria-label={t('Next month')} onClick={() => move(1)}>›</button>
        </div>
        <div className="dt-grid">
          {DAYS().map(d => <span key={d} className="dt-dow">{d}</span>)}
          {cells.map((d, i) => d === 0 ? <span key={'e' + i} /> : (
            <button key={d} className={'dt-day' + (date.y === view.y && date.m === view.m && date.d === d ? ' on' : '') + (today.getFullYear() === view.y && today.getMonth() === view.m && today.getDate() === d ? ' today' : '')}
              onClick={() => setDate({ y: view.y, m: view.m, d })}>{d}</button>
          ))}
        </div>
        <div className="dt-time">
          <div className="dt-col" aria-label={t('Hour')}>
            {Array.from({ length: 24 }, (_, h) => <button key={h} ref={h === hh ? hRef : undefined} className={'dt-t' + (h === hh ? ' on' : '')} onClick={() => setHh(h)}>{pad(h)}</button>)}
          </div>
          <b className="dt-colon">:</b>
          <div className="dt-col" aria-label={t('Minute')}>
            {Array.from({ length: 60 }, (_, m) => <button key={m} ref={m === mm ? mRef : undefined} className={'dt-t' + (m === mm ? ' on' : '')} onClick={() => setMm(m)}>{pad(m)}</button>)}
          </div>
        </div>
        <div className="ask-btns">
          <button className="card" onClick={cancel}>{t('Cancel')}</button>
          <button className="card" onClick={() => { const n = new Date(); setDate({ y: n.getFullYear(), m: n.getMonth(), d: n.getDate() }); setView({ y: n.getFullYear(), m: n.getMonth() }); }}>{t('Today')}</button>
          <button onClick={ok}>{t('Set')}</button>
        </div>
      </div>
    </div>
  );
}
