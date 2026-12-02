import { useMemo, useRef } from 'react';
import { locale } from './i18n';

const p2 = (n: number) => String(n).padStart(2, '0');

/** Next full hour as "YYYY-MM-DDTHH:MM" in local time - the format <input type="datetime-local"> uses. */
export function nextHour() {
  const d = new Date();
  d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1);
  return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}T${p2(d.getHours())}:00`;
}
/** "YYYY-MM-DDTHH:MM" is local time: parse it as local (new Date(iso) would also do, this is explicit). */
export const parseLocal = (iso: string) => new Date(iso);
export const day = (iso: string) => parseLocal(iso).toLocaleDateString(locale(), { weekday: 'short', day: 'numeric', month: 'short' });
export const dayLong = (iso: string) => parseLocal(iso).toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
export const clock = (iso: string) => parseLocal(iso).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
export const when = (ts: number) => new Date(ts).toLocaleString(locale(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
export const todayLabel = () => new Date().toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' });
/** 83 -> "01:23" (match clock / video time) */
export const mmss = (sec: number) => `${p2(Math.floor(sec / 60))}:${p2(Math.floor(sec % 60))}`;

/** Save a file from the browser (export image, .ics ...). */
export function download(name: string, blob: Blob) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/** Undo / redo stacks for the drawing boards. Push the state BEFORE you change it. */
export function useHistory<T>() {
  const undoS = useRef<T[]>([]), redoS = useRef<T[]>([]);
  return useMemo(() => ({
    push(s: T) { undoS.current.push(s); if (undoS.current.length > 100) undoS.current.shift(); redoS.current = []; },
    undo(cur: T): T | null { const p = undoS.current.pop(); if (p === undefined) return null; redoS.current.push(cur); return p; },
    redo(cur: T): T | null { const p = redoS.current.pop(); if (p === undefined) return null; undoS.current.push(cur); return p; },
    clear() { undoS.current = []; redoS.current = []; },
  }), []);
}

/** Split one CSV / pasted-Excel line: tab, semicolon or comma (the first one found), quotes allowed. */
export function splitRow(line: string): string[] {
  const sep = line.includes('\t') ? '\t' : line.includes(';') ? ';' : ',';
  const out: string[] = [];
  let cur = '', q = false;
  for (const ch of line) {
    if (ch === '"') q = !q;
    else if (ch === sep && !q) { out.push(cur.trim()); cur = ''; }
    else cur += ch;
  }
  out.push(cur.trim());
  return out;
}
