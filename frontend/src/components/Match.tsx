import { useEffect, useRef, useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { kindOf } from '../lib/stats';
import { mmss } from '../lib/util';
import type { Match as MatchT, MatchEvent, Player, TabProps } from '../lib/types';

/** Live match logging (staff): tap an event for the selected player; the stats are built when the match is finished.
 *  The event log is stored on the server (so it survives a reload); the clock runs in this browser. */
export default function Match({ state, update }: TabProps) {
  const { sport, players, match } = state;
  const [pid, setPid] = useState<string | null>(null);
  const [secs, setSecs] = useState(0);
  const [running, setRunning] = useState(false);
  const startedAt = useRef(0), base = useRef(0);          // clock = base + time since the last "start"
  const key = match ? `teamora.clock.${match.id}` : '';

  const clockNow = () => Math.floor(base.current + (running ? (Date.now() - startedAt.current) / 1000 : 0));
  useEffect(() => {                                       // remember the clock of the open match across page reloads
    base.current = 0; setRunning(false); setSecs(0);
    if (!key) return;
    try {
      const s = JSON.parse(localStorage.getItem(key) ?? 'null');
      if (s) { base.current = s.base; if (s.running) { startedAt.current = s.startedAt; setRunning(true); } }
    } catch { /* no saved clock */ }
  }, [key]);
  useEffect(() => {
    const i = setInterval(() => setSecs(clockNow()), 500);
    return () => clearInterval(i);
  });
  const remember = (b: number, r: boolean, s: number) => { try { if (key) localStorage.setItem(key, JSON.stringify({ base: b, running: r, startedAt: s })); } catch { /* ignore */ } };
  const start = () => { if (running) return; startedAt.current = Date.now(); setRunning(true); remember(base.current, true, startedAt.current); };
  const pause = () => { if (!running) return; base.current = clockNow(); setRunning(false); setSecs(base.current); remember(base.current, false, 0); };
  const reset = () => { base.current = 0; setRunning(false); setSecs(0); remember(0, false, 0); };

  const fit = players.filter(p => !p.injured).sort((a, b) => Number(b.starter) - Number(a.starter) || a.number - b.number);
  const sel = players.find(p => p.id === pid) ?? null;
  const setMatch = (m: MatchT | null) => update(s => ({ ...s, match: m }));

  async function create() {
    if (match && !confirm(t('A match is still open. Finish or discard it first?\n\nYes = start a new one anyway (the open one stays saved).'))) return;
    const name = (prompt(t('Match name (e.g. vs Slavia, 12 Nov)')) ?? '').trim();
    if (!name) return;
    try { setMatch((await api.post<{ match: MatchT }>('/api/matches', { name })).match); }
    catch (e) { alert(errMsg(e)); }
  }
  async function log(type: string) {
    if (!match) return alert(t('Press "New match" first.'));
    if (!sel) return alert(t('Select a player in the list first.'));
    try {
      const r = await api.post<{ event: MatchEvent }>(`/api/matches/${match.id}/events`, { playerId: sel.id, type, clock: clockNow() });
      setMatch({ ...match, events: [...match.events, r.event] });
    } catch (e) { alert(errMsg(e)); }
  }
  async function removeEvent(id: string) {
    if (!match) return;
    try { await api.del(`/api/matches/${match.id}/events/${id}`); setMatch({ ...match, events: match.events.filter(e => e.id !== id) }); }
    catch (e) { alert(errMsg(e)); }
  }
  async function finish() {
    if (!match) return;
    if (!match.events.length && !confirm(t('No events were logged. Finish anyway?'))) return;
    try {
      const r = await api.post<{ players: Player[]; saved: number; name: string }>(`/api/matches/${match.id}/finish`);
      update(s => ({ ...s, players: r.players, match: null }));
      reset(); try { localStorage.removeItem(key); } catch { /* ignore */ }
      alert(t('Saved "{0}" to the stats of {1} player(s).', r.name, r.saved));
    } catch (e) { alert(errMsg(e)); }
  }
  async function discard() {
    if (!match || !confirm(t('Discard this match and its events?'))) return;
    try { await api.del(`/api/matches/${match.id}`); setMatch(null); reset(); }
    catch (e) { alert(errMsg(e)); }
  }

  const label = (code: string) => t(sport.events.find(e => e.code === code)?.label ?? code);
  const who = (id: string) => { const p = players.find(x => x.id === id); return p ? `#${p.number} ${p.name}` : ''; };
  const selKind = sel ? kindOf(sport, sel) : null;

  return (
    <div>
      <div className="row">
        <button onClick={create}>{t('New match')}</button>
        <span className="bigclock" aria-label={t('Match clock')}>{mmss(secs)}</span>
        <button className="good" onClick={start} disabled={running}>{t('Start / resume')}</button>
        <button className="card" onClick={pause} disabled={!running}>{t('Pause')}</button>
        <button className="card" onClick={reset}>{t('Reset clock')}</button>
        <button disabled={!match} onClick={finish}>{t('Finish & save to stats')}</button>
        <button className="danger" disabled={!match} onClick={discard}>{t('Discard match')}</button>
      </div>
      <div className="hint">
        {match ? <>{t('Match: {0}', match.name)} &nbsp;·&nbsp; {t('{0} event(s) logged', match.events.length)}</> : t('No match running. Press "New match".')}
      </div>

      <div className="row top">
        <div style={{ width: 300, flex: 'none', maxWidth: '100%' }}>
          <div className="hint">{t('1. Select the player')}</div>
          <ul className="list" style={{ maxHeight: 420 }}>
            {fit.map(p => (
              <li key={p.id} className={p.id === pid ? 'sel' : ''} onClick={() => setPid(p.id)}>
                #{p.number} {p.name} <small>{p.position}{p.starter ? '' : ` · ${t('Sub')}`}</small>
              </li>
            ))}
          </ul>
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="hint">{t('2. Tap what happened')}</div>
          <div className="evbtns">
            {sport.events.map(e => (
              <button key={e.code} disabled={!match || (selKind !== null && !e[selKind])} onClick={() => log(e.code)}>{t(e.label)}</button>
            ))}
          </div>
          <div className="hint" style={{ marginTop: 14 }}>{t('Event log (newest first)')}</div>
          <ul className="list" style={{ maxHeight: 300 }}>
            {[...(match?.events ?? [])].reverse().map(e => (
              <li key={e.id} style={{ display: 'flex' }}>
                <span style={{ flex: 1 }}>{mmss(e.clock)} &nbsp; {label(e.type)} &nbsp; <small>{who(e.playerId)}</small></span>
                <a href="#" aria-label={t('Delete')} style={{ color: 'salmon' }} onClick={ev => { ev.preventDefault(); removeEvent(e.id); }}>✕</a>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
