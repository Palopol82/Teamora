import { useState } from 'react';
import Modal from './Modal';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { clock, day, dayLong, nextHour } from '../lib/util';
import type { TabProps, TeamEvent } from '../lib/types';

export default function Schedule({ state, update, isCoach, isParent }: TabProps) {
  const { events, user, players } = state;
  const [selId, setSelId] = useState<string | null>(null);
  const [dlg, setDlg] = useState<null | 'att' | 'report'>(null);
  const [f, setF] = useState({ title: '', kind: 'Match' as TeamEvent['kind'], startsAt: nextHour(), location: '', notes: '' });
  const ev = events.find(e => e.id === selId) ?? events[0] ?? null;
  const replace = (e: TeamEvent) => update(s => ({ ...s, events: s.events.map(x => (x.id === e.id ? e : x)) }));

  function row(e: TeamEvent) {
    const go = e.rsvps.filter(r => r.going).length, no = e.rsvps.length - go;
    const mine = e.rsvps.find(r => r.user === user.username);
    let s = `${day(e.startsAt)}  ${clock(e.startsAt)}     ${t(e.kind).toUpperCase()}     ${e.title}`;
    if (e.location) s += `     @ ${e.location}`;
    s += `          ✓ ${go}    ✗ ${no}`;
    if (mine) s += mine.going ? `     ${t('(you: going)')}` : `     ${t("(you: can't make it)")}`;
    return s;
  }
  async function add() {
    if (!f.title.trim()) return alert(t('Give the event a title.'));
    try {
      const r = await api.post<{ event: TeamEvent }>('/api/events', f);
      update(s => ({ ...s, events: [...s.events, r.event].sort((a, b) => a.startsAt.localeCompare(b.startsAt)) }));
      setSelId(r.event.id); setF({ ...f, title: '', location: '', notes: '' });
    } catch (e) { alert(errMsg(e)); }
  }
  async function remove() {
    if (!ev || !confirm(t('Delete "{0}"?', ev.title))) return;
    try { await api.del(`/api/events/${ev.id}`); update(s => ({ ...s, events: s.events.filter(x => x.id !== ev.id) })); setSelId(null); }
    catch (e) { alert(errMsg(e)); }
  }
  async function rsvp(going: boolean) {
    if (!ev) return alert(t('Select an event first.'));
    try { replace((await api.put<{ event: TeamEvent }>(`/api/events/${ev.id}/rsvp`, { going })).event); }
    catch (e) { alert(errMsg(e)); }
  }
  const names = (e: TeamEvent, going: boolean) => e.rsvps.filter(r => r.going === going).map(r => r.display).join(', ') || '-';
  const canRsvp = !isCoach;

  return (
    <div className="row top">
      {isCoach && (
        <div className="panel" style={{ width: 300, flex: 'none', maxWidth: '100%' }}>
          <label className="cap" htmlFor="et">{t('Title (e.g. vs Slavia, Tuesday practice)')}</label>
          <input id="et" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} />
          <label className="cap" htmlFor="ek">{t('Type')}</label>
          <select id="ek" value={f.kind} onChange={e => setF({ ...f, kind: e.target.value as TeamEvent['kind'] })}>
            <option value="Match">{t('Match')}</option><option value="Training">{t('Training')}</option>
          </select>
          <label className="cap" htmlFor="ed">{t('Date & time')}</label>
          <input id="ed" type="datetime-local" value={f.startsAt} onChange={e => setF({ ...f, startsAt: e.target.value })} />
          <label className="cap" htmlFor="el">{t('Location')}</label>
          <input id="el" value={f.location} onChange={e => setF({ ...f, location: e.target.value })} />
          <label className="cap" htmlFor="en">{t('Notes')}</label>
          <textarea id="en" value={f.notes} onChange={e => setF({ ...f, notes: e.target.value })} />
          <button className="block" onClick={add}>{t('Add event')}</button>
          <button className="danger block" disabled={!ev} onClick={remove}>{t('Delete selected event')}</button>
          <button className="card block" disabled={!ev} onClick={() => setDlg('att')}>{t('Mark attendance...')}</button>
          <button className="card block" onClick={() => setDlg('report')}>{t('Attendance report')}</button>
        </div>
      )}

      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="row"><a href="/api/schedule.ics">{t('Export to calendar (.ics)')}</a></div>
        <ul className="list" style={{ minHeight: 160 }}>
          {events.map(e => <li key={e.id} className={e.id === ev?.id ? 'sel' : ''} onClick={() => setSelId(e.id)} style={{ whiteSpace: 'pre-wrap' }}>{row(e)}</li>)}
        </ul>
        <div className="panel" style={{ marginTop: 12, minHeight: 190 }}>
          {!ev ? t('No event selected.') : (
            <>
              <b>{ev.title}</b> &nbsp;·&nbsp; {t(ev.kind)}<br />
              {dayLong(ev.startsAt)}, {clock(ev.startsAt)}{ev.location && `   @ ${ev.location}`}
              {ev.notes && <p style={{ whiteSpace: 'pre-wrap' }}>{ev.notes}</p>}
              <p>{t('Going')}: {names(ev, true)}<br />{t("Can't make it")}: {names(ev, false)}</p>
              {isCoach && ev.checked && <p className="ok">{t('Attendance taken')}: {ev.attended.length} / {players.length}</p>}
              {canRsvp && (
                <div className="row">
                  <button className="good" onClick={() => rsvp(true)}>{t("I'm going")}</button>
                  <button className="danger" onClick={() => rsvp(false)}>{t("Can't make it")}</button>
                  {isParent && <small>{t('Answer for your child.')}</small>}
                </div>
              )}
            </>
          )}
        </div>
      </div>
      {dlg === 'att' && ev && <Attendance ev={ev} state={state} onSaved={replace} onClose={() => setDlg(null)} />}
      {dlg === 'report' && <Report state={state} onClose={() => setDlg(null)} />}
    </div>
  );
}

function Attendance({ ev, state, onSaved, onClose }: { ev: TeamEvent; state: TabProps['state']; onSaved: (e: TeamEvent) => void; onClose: () => void }) {
  const going = new Set(ev.rsvps.filter(r => r.going).map(r => r.display.trim().toLowerCase()));
  const [sel, setSel] = useState<string[]>(() => ev.checked ? ev.attended : state.players.filter(p => going.has(p.name.trim().toLowerCase())).map(p => p.id));
  async function save() {
    try { onSaved((await api.put<{ event: TeamEvent }>(`/api/events/${ev.id}/attendance`, { attended: sel })).event); onClose(); }
    catch (e) { alert(errMsg(e)); }
  }
  return (
    <Modal title={t('Who was there? - {0}', ev.title)} onClose={onClose}>
      <ul className="list" style={{ maxHeight: '50vh' }}>
        {[...state.players].sort((a, b) => a.number - b.number).map(p => (
          <li key={p.id}><label style={{ display: 'flex', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={sel.includes(p.id)} onChange={e => setSel(e.target.checked ? [...sel, p.id] : sel.filter(x => x !== p.id))} />#{p.number} {p.name}</label></li>
        ))}
      </ul>
      <div className="row end"><button className="card" onClick={onClose}>{t('Cancel')}</button><button onClick={save}>{t('Save attendance')}</button></div>
    </Modal>
  );
}

function Report({ state, onClose }: { state: TabProps['state']; onClose: () => void }) {
  const done = state.events.filter(e => e.checked);
  const tr = done.filter(e => e.kind === 'Training').length, ma = done.filter(e => e.kind === 'Match').length;
  const cnt = (id: string, kind?: string) => done.filter(e => (!kind || e.kind === kind) && e.attended.includes(id)).length;
  const rows = [...state.players].sort((a, b) => cnt(b.id) - cnt(a.id));
  return (
    <Modal title={t('Attendance report')} onClose={onClose} wide>
      {!done.length ? <p className="hint">{t('No attendance has been taken yet. Select an event and press "Mark attendance".')}</p> : (
        <div className="tablewrap"><table className="grid">
          <thead><tr><th className="left">{t('Player')}</th><th>{t('Trainings')}</th><th>{t('Matches')}</th><th>{t('Total')}</th><th>%</th></tr></thead>
          <tbody>{rows.map(p => {
            const a = cnt(p.id, 'Training'), b = cnt(p.id, 'Match');
            return <tr key={p.id}><td className="left">#{p.number} {p.name}</td><td>{a} / {tr}</td><td>{b} / {ma}</td><td>{a + b} / {done.length}</td><td>{Math.floor(100 * (a + b) / done.length)}%</td></tr>;
          })}</tbody></table></div>
      )}
    </Modal>
  );
}
