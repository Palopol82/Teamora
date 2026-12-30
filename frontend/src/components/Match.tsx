import { useEffect, useMemo, useRef, useState } from 'react';
import { api, errMsg, isNetError } from '../lib/api';
import { flush, newId, overlayMatch, pendingCount, queue, queueDelete, useOutbox } from '../lib/offline';
import { isOffline } from '../lib/net';
import { t } from '../lib/i18n';
import { Select } from './Select';
import MenuButton from './MenuButton';
import { askText, askConfirm, askPick } from '../lib/ask';
import { kindOf } from '../lib/stats';
import { inRotation, lineRank, lineSport } from '../lib/units';
import { mmss } from '../lib/util';
import type { Match as MatchT, MatchEvent, Player, TabProps } from '../lib/types';

/** Live match logging (staff): tap an event for the selected player; the stats are built when the match is finished.
 *  The event log is stored on the server (so it survives a reload); the clock runs in this browser. */
export default function Match({ state, update }: TabProps) {
  const { sport, players, team } = state;
  const { ops } = useOutbox();
  const match = useMemo(() => overlayMatch(sport, state.match, ops), [sport, state.match, ops]);   // the server's match + what is still waiting to be sent
  const [pid, setPid] = useState<string | null>(null);
  const [subOut, setSubOut] = useState(''); const [subIn, setSubIn] = useState('');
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
      if (!s) { base.current = Math.max(0, ...(match?.events ?? []).map(e => e.clock)); setSecs(base.current); }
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

  const lines = lineSport(sport);
  const fit = players.filter(p => !p.injured).sort((a, b) => lines ? lineRank(sport, a) - lineRank(sport, b) || a.number - b.number : Number(b.starter) - Number(a.starter) || a.number - b.number);
  const sel = players.find(p => p.id === pid) ?? null;
  const setMatch = (m: MatchT | null) => update(s => ({ ...s, match: m }));

  async function create() {
    if (match) return alert(t('A match is still open. Finish or discard it first.'));
    const name = ((await askText(t('Match name (e.g. vs Slavia, 12 Nov)'))) ?? '').trim();
    if (!name) return;
    queue({ k: 'create', id: newId(), name, ts: Date.now() });
  }
  async function log(type: string, team = false) {
    if (!match) return alert(t('Press "New match" first.'));
    if (!team && !sel) return alert(t('Select a player in the list first.'));
    let assists: string[] = [];
    if (!team && sport.assist?.for.includes(type)) {
      // right after a goal: who assisted? (the linemates of the scorer come first)
      const mates = (p: Player) => (p.units.some(u => sel!.units.includes(u)) ? 0 : 1);
      const options = fit.filter(p => p.id !== sel!.id && !!sport.events.find(e => e.code === 'ast')?.[kindOf(sport, p)])
        .sort((a, b) => mates(a) - mates(b) || a.number - b.number).map(p => ({ value: p.id, label: `#${p.number} ${p.name}` }));
      if (options.length) assists = await askPick(t('Assist for {0}?', `#${sel!.number} ${sel!.name}`), options, sport.assist.max, t('No assist'));
    }
    queue({ k: 'event', mid: match.id, id: newId(), playerId: team ? '' : sel!.id, type, clock: clockNow(), assists: assists.map(pid => ({ pid, id: newId() })) });   // shows at once, is sent when possible
  }
  /** Substitutions, injuries, empty net and the next set need the server's rules: only when everything logged so far has arrived. */
  async function online(): Promise<boolean> {
    await flush();
    if (pendingCount() > 0 || isOffline()) { alert(t('This needs a connection. Everything you logged is safe on this phone and is sent when the connection is back.')); return false; }
    return true;
  }
  async function injury() {
    if (!match || !sel) return alert(t('Select a player in the list first.'));
    const note = await askText(t('Injury of {0} - what happened?', sel.name), t('Injured in {0}', match.name));
    if (note === null || !(await online())) return;
    try {
      const r = await api.post<{ match: MatchT; players: Player[] }>(`/api/matches/${match.id}/injury`, { playerId: sel.id, note, clock: clockNow() });
      update(s => ({ ...s, players: r.players, match: r.match }));
      if (court?.on.includes(sel.id)) setSubOut(sel.id);             // he has to leave the court: pick who comes on
      setPid(null);
    } catch (e) { alert(errMsg(e)); }
  }
  const extraOn = match?.emptyNet ?? [];
  async function emptyNet(action: 'pull' | 'back') {
    if (!match) return alert(t('Press "New match" first.'));
    if (!(await online())) return;
    try { setMatch((await api.post<{ match: MatchT }>(`/api/matches/${match.id}/emptynet`, { action, clock: clockNow() })).match); }
    catch (e) { alert(errMsg(e)); }
  }
  async function removeEvent(id: string) {
    if (!match || !(await askConfirm(t('Delete this event?'), { danger: true }))) return;
    queueDelete(match.id, id);
  }
  async function finish() {
    if (!match) return;
    if (!match.events.length && !(await askConfirm(t('No events were logged. Finish anyway?')))) return;
    await flush();
    if (pendingCount() === 0 && !isOffline()) {                        // everything arrived: finish now and tell the result
      try {
        const r = await api.post<{ players: Player[]; saved: number; name: string }>(`/api/matches/${match.id}/finish`);
        update(s => ({ ...s, players: r.players, match: null }));
        reset(); try { localStorage.removeItem(key); } catch { /* ignore */ }
        alert(t('Saved "{0}" to the stats of {1} player(s).', r.name, r.saved));
        return;
      } catch (e) { if (!isNetError(e)) { alert(errMsg(e)); return; } }
    }
    queue({ k: 'finish', mid: match.id });                              // no connection: it is finished and saved to the stats as soon as it is back
    reset(); try { localStorage.removeItem(key); } catch { /* ignore */ }
    alert(t('Match finished. It will be added to the stats as soon as the connection is back.'));
  }
  async function discard() {
    if (!match || !(await askConfirm(t('Discard this match and its events?'), { danger: true }))) return;
    queue({ k: 'discard', mid: match.id }); reset();
  }

  // ---------- substitutions (only sports that have them: football, basketball, volleyball, rugby) ----------
  const cfg = sport.subs, court = match?.court ?? null;
  const isLibero = (p: Player) => cfg?.mode === 'volleyball' && p.position === cfg.libero;
  const rotating = (p: Player) => inRotation(sport, p) && sport.rotation!.auto.includes(p.position);       // the libero: not on the bench, in the rotation
  const onCourt = court ? fit.filter(p => court.on.includes(p.id)) : [];
  const off = court ? fit.filter(p => !court.on.includes(p.id)) : fit;
  const rotation = off.filter(rotating), bench = off.filter(p => !rotating(p));
  const rotMates = players.filter(p => sport.rotation && p.units.includes(sport.rotation.unit) && !isLibero(p)).map(p => p.id);   // who the libero rotates with
  const canCome = (p: Player) => !(cfg?.mode === 'limited' && !cfg.reenter && court?.out.includes(p.id));
  const left = court && court.max !== null ? Math.max(0, court.max - court.used) : null;
  const inP = players.find(p => p.id === subIn), outP = players.find(p => p.id === subOut);
  const outChoices = onCourt.filter(p => !(inP && isLibero(inP) && rotMates.length > 0 && !isLibero(p) && !rotMates.includes(p.id)));
  async function substitute() {
    if (!match) return alert(t('Press "New match" first.'));
    if (!subOut || !subIn) return alert(t('Choose the player who goes off and the player who comes on.'));
    if (!(await online())) return;
    try {
      const r = await api.post<{ match: MatchT }>(`/api/matches/${match.id}/subs`, { outId: subOut, inId: subIn, clock: clockNow() });
      setMatch(r.match); setSubOut(''); setSubIn('');
    } catch (e) { alert(errMsg(e)); }
  }
  async function nextSet() {
    if (!match || !(await askConfirm(t('Start set {0}? The starting lineup is on the court again and the substitutions are counted from zero.', (court?.set ?? 1) + 1))) || !(await online())) return;
    try { setMatch((await api.post<{ match: MatchT }>(`/api/matches/${match.id}/set`, { clock: clockNow() })).match); setSubOut(''); setSubIn(''); }
    catch (e) { alert(errMsg(e)); }
  }
  const label = (code: string) => t(sport.events.find(e => e.code === code)?.label ?? code);
  const who = (id: string) => { const p = players.find(x => x.id === id); return p ? `#${p.number} ${p.name}` : ''; };
  const logLine = (e: MatchEvent) => e.type === 'SUB'
    ? <>⇄ {who(e.playerId)} <small>{t('for')} {who(e.outId ?? '')}{e.kind === 'libero' ? ` · ${t('libero')}` : ''}{e.set && cfg?.mode === 'volleyball' ? ` · ${t('set')} ${e.set}` : ''}</small></>
    : e.type === 'SET' ? <b>{t('Set {0} starts', e.set ?? 0)}</b>
    : e.type === 'INJ' ? <><span className="inj">✚ {t('Injury')}</span> &nbsp; <small>{who(e.playerId)}</small></>
    : e.type === 'EN' ? <><b>{t('Empty net')}</b> &nbsp; <small>{who(e.playerId)} {t('comes on')}</small></>
    : e.type === 'ENB' ? <b>{t('Goalie back')}</b>
    : e.assistOf ? <>&nbsp;&nbsp;↳ {t('Assist')} &nbsp; <small>{who(e.playerId)}</small></>
    : <>{label(e.type)} &nbsp; <small>{who(e.playerId) || (sport.events.find(x => x.code === e.type)?.opp ? t('Opponent') : t('Team'))}</small></>;
  const selKind = sel ? kindOf(sport, sel) : null;
  const playerEvents = sport.events.filter(e => !e.team && !e.follows), teamEvents = sport.events.filter(e => e.team && !e.hidden);
  const sc = match?.score;

  /** the player list: on the court / rotation / bench (sports with substitutions), or by line (line sports), or everybody */
  const row = (p: Player, extra = '') => (
    <li key={p.id} className={p.id === pid ? 'sel' : ''} onClick={() => setPid(p.id)}>#{p.number} {p.name} <small>{p.position}{extra}</small></li>
  );
  const lineGroups = lines ? [...sport.units, ''].map(u => ({ u, ps: fit.filter(p => (p.units.find(x => sport.units.includes(x)) ?? '') === u) })).filter(g => g.ps.length) : [];

  return (
    <div>
      <div className="scoreboard" role="group" aria-label={t('Scoreboard')}>
        <div className="sb-team"><span>{team.name}</span></div>
        <div className="sb-score">
          <b aria-label={t('Our score')}>{sc?.us ?? 0}</b><i>:</i><b aria-label={t('Opponent score')}>{sc?.them ?? 0}</b>
        </div>
        <div className="sb-team opp"><span>{t('Opponent')}</span></div>
        {sc?.mode === 'sets' && (
          <div className="sb-sets">
            <span>{t('Sets')} <b>{sc.setsUs ?? 0} : {sc.setsThem ?? 0}</b></span>
            {sc.sets?.map((s, i) => <span key={i} className="sb-set">{s.us}:{s.them}</span>)}
            {court && <span className="sb-set cur">{t('Set {0}', court.set)}</span>}
          </div>
        )}
      </div>
      <div className="row toolbar">
        <button onClick={create}>{t('New match')}</button>
        <span className="bigclock" aria-label={t('Match clock')}>{mmss(secs)}</span>
        <button className="good" onClick={start} disabled={running}>{t('Start / resume')}</button>
        <button className="card" onClick={pause} disabled={!running}>{t('Pause')}</button>
        <MenuButton label={t('Match')} icon="⚙" items={[
          { icon: '✔', label: t('Finish & save to stats'), onClick: finish, disabled: !match },
          { icon: '↺', label: t('Reset clock'), onClick: reset },
          { icon: '🗑', label: t('Discard match'), onClick: discard, disabled: !match, danger: true },
        ]} />
      </div>
      <div className="hint">
        {match ? <>{t('Match: {0}', match.name)} &nbsp;·&nbsp; {t('{0} event(s) logged', match.events.length)}</> : t('No match running. Press "New match".')}
      </div>

      <div className="row top">
        <div style={{ width: 300, flex: 'none', maxWidth: '100%' }}>
          <div className="hint">{t('1. Select the player')}</div>
          <ul className="list tall playerlist plist">
            {court ? <>
              <li className="hint" style={{ cursor: 'default' }}>{t('On the court')}</li>
              {onCourt.map(p => row(p, rotating(p) ? ` · ${t('Rotation')}` : ''))}
              {rotation.length > 0 && <li className="hint" style={{ cursor: 'default' }}>{t('Rotation')}</li>}
              {rotation.map(p => row(p))}
              <li className="hint" style={{ cursor: 'default' }}>{t('Bench')}</li>
              {bench.map(p => row(p))}
            </> : lines ? lineGroups.map(g => <span key={g.u}><li className="hint" style={{ cursor: 'default' }}>{g.u ? t(g.u) : t('No line')}</li>{g.ps.map(p => row(p))}</span>)
              : fit.map(p => row(p, !p.starter ? ` · ${t('Sub')}` : ''))}
          </ul>
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="hint">{t('2. Tap what happened')}{sel && <b className="selchip"> · #{sel.number} {sel.name}</b>}</div>
          <div className="evbtns">
            {playerEvents.map(e => (
              <button key={e.code} className={/against/i.test(e.label) ? 'oppbtn card' : ''} disabled={!match || !selKind || !e[selKind]} onClick={() => log(e.code)}>{t(e.label)}</button>
            ))}
            <button className="injbtn" disabled={!match || !sel} onClick={injury}>✚ {t('Injury')}</button>
          </div>
          {sport.extra && (
            <div className="evbtns" style={{ marginTop: 8 }}>
              <button className="card" disabled={!match} onClick={() => emptyNet('pull')}>🥅 {t(extraOn.length ? 'Another extra attacker' : 'Empty net')}</button>
              {extraOn.length > 0 && <button className="good" onClick={() => emptyNet('back')}>{t('Goalie back')}</button>}
              {extraOn.length > 0 && <span className="hint" style={{ alignSelf: 'center' }}>{extraOn.map(who).join(', ')}</span>}
            </div>
          )}
          {teamEvents.length > 0 && (<>
            <div className="hint" style={{ marginTop: 12 }}>{t('Opponent & team')} <small>{t('(no player needed)')}</small></div>
            <div className="evbtns">
              {teamEvents.map(e => <button key={e.code} className={e.opp ? 'card oppbtn' : 'good'} disabled={!match} onClick={() => log(e.code, true)}>{t(e.label)}</button>)}
            </div>
          </>)}
          {cfg && match && court && (
            <div className="panel" style={{ marginTop: 14 }}>
              <div className="hint" style={{ marginTop: 0 }}>
                {t('Substitution')} &nbsp;·&nbsp;
                {cfg.mode === 'volleyball' ? t('Set {0}: {1} of {2} substitutions used', court.set, court.used, court.max ?? 0)
                  : cfg.mode === 'limited' ? t('{0} of {1} substitutions used', court.used, court.max ?? 0)
                  : t('Unlimited - players may come back')}
              </div>
              <div className="row">
                <Select aria-label={t('Goes off')} value={subOut} onChange={e => setSubOut(e.target.value)}>
                  <option value="">{t('Goes off…')}</option>
                  {outChoices.map(p => <option key={p.id} value={p.id}>#{p.number} {p.name}{isLibero(p) ? ` (${t('libero')})` : ''}</option>)}
                </Select>
                <Select aria-label={t('Comes on')} value={subIn} onChange={e => setSubIn(e.target.value)}>
                  <option value="">{t('Comes on…')}</option>
                  {off.filter(canCome).map(p => <option key={p.id} value={p.id}>#{p.number} {p.name}{isLibero(p) ? ` (${t('libero')})` : ''}</option>)}
                </Select>
                <button disabled={!subOut || !subIn || left === 0 && !(cfg.mode === 'volleyball')} onClick={substitute}>{t('Substitute')}</button>
                {cfg.mode === 'volleyball' && <button className="card" onClick={nextSet}>{t('Next set')}</button>}
              </div>
              {cfg.mode === 'volleyball' && <small>{t('The libero is free: not counted, any number of times - he can only be replaced by the player he replaced. A starter may leave once and come back once, only for his substitute.')}{rotMates.length > 0 && ' ' + t('He rotates with the players tagged "Rotation" in the roster.')}</small>}
              {cfg.mode === 'limited' && <small>{t('A player who was substituted cannot come back.')}</small>}
              {outP && inP && isLibero(inP) && rotMates.length > 0 && !rotMates.includes(outP.id) && <small className="inj"> {t('The libero only rotates with the players in the rotation.')}</small>}
            </div>
          )}
          <div className="hint" style={{ marginTop: 14 }}>{t('Event log (newest first)')}</div>
          <ul className="list" style={{ maxHeight: 300 }}>
            {[...(match?.events ?? [])].reverse().map(e => (
              <li key={e.id} style={{ display: 'flex' }}>
                <span style={{ flex: 1 }}>{mmss(e.clock)} &nbsp; {logLine(e)}</span>
                <a href="#" className="xdel" aria-label={t('Delete')} style={{ color: 'salmon' }} onClick={ev => { ev.preventDefault(); removeEvent(e.id); }}>✕</a>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
