import { useEffect, useState } from 'react';
import { api, ApiError, errMsg, isNetError } from './api';
import { isOffline } from './net';
import type { AppState, Match, MatchEvent, Score, SportInfo } from './types';

// Live match without a connection.
// Every live-match action (new match, event + assists, delete event, finish, discard) is written to an "outbox" on this phone
// and sent to the server as soon as it can be reached. Each entry carries an id chosen here, so sending it twice changes nothing.
// What the screen shows is the server's match with the waiting entries applied on top (overlayMatch).

export type Op =
  | { k: 'create'; id: string; name: string; ts: number; done?: number }
  | { k: 'event'; mid: string; id: string; playerId: string; type: string; clock: number; assists: { pid: string; id: string }[]; done?: number }
  | { k: 'del'; mid: string; eid: string; done?: number }
  | { k: 'finish'; mid: string; done?: number }
  | { k: 'discard'; mid: string; done?: number };

const OPS_KEY = 'teamora.outbox.v1', STATE_KEY = 'teamora.state.v1';
let owner = '', ops: Op[] = [], failures: string[] = [], sending = false;
const subs = new Set<() => void>();
const notify = () => subs.forEach(f => f());

function load() {
  try {
    const j = JSON.parse(localStorage.getItem(OPS_KEY) ?? 'null');
    if (j && typeof j.owner === 'string' && Array.isArray(j.ops)) { owner = j.owner; ops = j.ops; }
  } catch { /* nothing saved */ }
}
function save() { try { localStorage.setItem(OPS_KEY, JSON.stringify({ owner, ops })); } catch { /* storage full or blocked: the entries stay in memory */ } }
load();

export const newId = (): string => {
  const a = new Uint8Array(16);
  (globalThis.crypto ?? { getRandomValues: (x: Uint8Array) => x.map(() => Math.floor(Math.random() * 256)) }).getRandomValues(a);
  return Array.from(a, b => b.toString(16).padStart(2, '0')).join('');
};

/** Which account the waiting entries belong to (entries of another account on a shared phone are dropped). */
export function setOwner(name: string) {
  if (owner && owner !== name) { ops = []; }
  owner = name; save(); notify();
}
export const pendingCount = () => ops.filter(o => !o.done).length;
export const getOps = () => ops;

export function useOutbox(): { ops: Op[]; pending: number } {
  const [, bump] = useState(0);
  useEffect(() => { const f = () => bump(n => n + 1); subs.add(f); return () => { subs.delete(f); }; }, []);
  return { ops, pending: pendingCount() };
}
/** Entries that the server refused (shown once to the person). */
export const takeFailures = (): string[] => { const f = failures; failures = []; return f; };

export function queue(op: Op) { ops = [...ops, op]; save(); notify(); void flush(); }
/** Delete a logged event; if it never reached the server it is simply taken back. */
export function queueDelete(mid: string, eid: string) {
  const i = ops.findIndex(o => o.k === 'event' && o.id === eid && !o.done);
  if (i >= 0 && !sending) { ops = ops.filter((_, j) => j !== i); save(); notify(); return; }
  queue({ k: 'del', mid, eid });
}

/** Send the waiting entries in order. Stops at the first one the server cannot be reached for. */
export async function flush(): Promise<void> {
  if (sending) return;
  sending = true;
  let progressed = false;
  try {
    for (const op of [...ops]) {
      if (op.done) continue;
      try {
        if (op.k === 'create') await api.post('/api/matches', { id: op.id, name: op.name, ts: op.ts });
        else if (op.k === 'event') await api.post(`/api/matches/${op.mid}/events`, { id: op.id, playerId: op.playerId, type: op.type, clock: op.clock, assists: op.assists.map(a => a.pid), assistIds: op.assists.map(a => a.id) });
        else if (op.k === 'del') await api.del(`/api/matches/${op.mid}/events/${op.eid}`);
        else if (op.k === 'finish') await api.post(`/api/matches/${op.mid}/finish`);
        else await api.del(`/api/matches/${op.mid}`);
      } catch (e) {
        if (isNetError(e)) break;                                   // still offline: keep everything, try again later
        if (e instanceof ApiError && e.status === 401) break;       // logged out: keep the entries for the next login
        if (!(e instanceof ApiError && (e.status === 404 || e.status === 409))) failures.push(errMsg(e));   // 404 / 409: it is already gone / already done
      }
      op.done = Date.now(); progressed = true; save(); notify();
    }
  } finally { sending = false; }
  if (progressed) window.dispatchEvent(new Event('teamora:refresh'));   // fetch the server's new picture now
}
/** Forget the entries that the server's picture (fetched after `before`) already contains. */
export function pruneDone(before: number) {
  const n = ops.length;
  ops = ops.filter(o => !(o.done && o.done < before));
  if (ops.length !== n) { save(); notify(); }
}
export function clearOutbox() { ops = []; save(); notify(); }

// ---------------------------------------------------------------- what the screen shows
/** The scoreboard from the event log (same rules as the server's score_of). */
export function scoreOf(sport: SportInfo, events: MatchEvent[]): Score {
  const defs = new Map(sport.events.map(e => [e.code, e]));
  let us = 0, them = 0; const sets: { us: number; them: number }[] = [];
  for (const e of events) {
    if (e.type === 'SET' && sport.score === 'sets') { sets.push({ us, them }); us = them = 0; continue; }
    const d = defs.get(e.type);
    if (d) { us += d.pts; them += d.opp; }
  }
  const out: Score = { us, them, mode: sport.score };
  if (sport.score === 'sets') { out.sets = sets; out.setsUs = sets.filter(x => x.us > x.them).length; out.setsThem = sets.filter(x => x.them > x.us).length; }
  return out;
}

/** The open match as the server has it, with the waiting entries applied. */
export function overlayMatch(sport: SportInfo, server: Match | null, list: Op[]): Match | null {
  let m = server, touched = false;
  for (const op of list) {
    if (op.k === 'create') {
      if (!m || m.id !== op.id) { m = { id: op.id, name: op.name, ts: op.ts, events: [], court: null, score: scoreOf(sport, []), emptyNet: [] }; touched = true; }
    } else if (!m || m.id !== op.mid) continue;
    else if (op.k === 'event') {
      if (m.events.some(e => e.id === op.id)) continue;
      const add: MatchEvent[] = [{ id: op.id, clock: op.clock, playerId: op.playerId, type: op.type } as MatchEvent,
        ...op.assists.map(a => ({ id: a.id, clock: op.clock, playerId: a.pid, type: 'ast', assistOf: op.id } as MatchEvent))];
      m = { ...m, events: [...m.events, ...add] }; touched = true;
    } else if (op.k === 'del') {
      if (m.events.some(e => e.id === op.eid || e.assistOf === op.eid)) { m = { ...m, events: m.events.filter(e => e.id !== op.eid && e.assistOf !== op.eid) }; touched = true; }
    } else { m = null; touched = true; }          // finish / discard
  }
  return m && touched ? { ...m, score: scoreOf(sport, m.events) } : m;
}

// ---------------------------------------------------------------- the last picture of the team, for opening the app without a connection
export function saveState(s: AppState) { try { localStorage.setItem(STATE_KEY, JSON.stringify(s)); } catch { /* too big or blocked */ } }
export function cachedState(): AppState | null {
  try { const s = JSON.parse(localStorage.getItem(STATE_KEY) ?? 'null'); return s && s.user && s.team ? s : null; } catch { return null; }
}
export function forgetState() { try { localStorage.removeItem(STATE_KEY); } catch { /* ignore */ } }
export const offlineNow = isOffline;
