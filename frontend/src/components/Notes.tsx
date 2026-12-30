import { useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { askConfirm } from '../lib/ask';
import { when } from '../lib/util';
import { useLongPress } from '../lib/longpress';
import ActionSheet from './ActionSheet';
import { REACTIONS, type Note, type NoteKind, type Reaction, type TabProps } from '../lib/types';

/** Announcements (everyone; staff can pin them, everybody can react), drills & set plays (not parents), opponent scouting (staff only). */
export default function Notes({ state, update, isCoach, isParent }: TabProps) {
  const kinds: [NoteKind, string][] = [['Announcement', 'Announcements']];
  if (!isParent) kinds.push(['Drill', 'Drills & set plays']);
  if (isCoach) kinds.push(['Scouting', 'Opponent scouting']);
  const [kind, setKind] = useState<NoteKind>('Announcement');
  const [selId, setSelId] = useState<string | null>(null);
  const [f, setF] = useState({ title: '', body: '' });
  const [menu, setMenu] = useState<Note | null>(null);
  const lp = useLongPress();
  const list = state.notes.filter(n => n.kind === kind);
  const sel = list.find(n => n.id === selId) ?? list[0] ?? null;
  const setNote = (n: Note) => update(s => ({ ...s, notes: s.notes.map(x => (x.id === n.id ? n : x)) }));

  async function add() {
    if (!f.title.trim()) return alert(t('Give it a title.'));
    try {
      const r = await api.post<{ note: Note }>('/api/notes', { kind, ...f });
      update(s => ({ ...s, notes: [r.note, ...s.notes] })); setSelId(r.note.id); setF({ title: '', body: '' });
    } catch (e) { alert(errMsg(e)); }
  }
  async function remove(n: Note | null = sel) {
    if (!n || !(await askConfirm(t('Delete "{0}"?', n.title), { danger: true }))) return;
    try { await api.del(`/api/notes/${n.id}`); update(s => ({ ...s, notes: s.notes.filter(x => x.id !== n.id) })); }
    catch (e) { alert(errMsg(e)); }
  }
  async function pin(n: Note) {
    try {
      await api.patch(`/api/notes/${n.id}`, { pinned: !n.pinned });
      update(s => ({ ...s, notes: s.notes.map(x => (x.id === n.id ? { ...x, pinned: !n.pinned } : x)).sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.ts - a.ts) }));
    } catch (e) { alert(errMsg(e)); }
  }
  async function react(n: Note, r: Reaction) {
    try { const res = await api.put<{ note: Note }>(`/api/notes/${n.id}/react`, { kind: r }); setNote({ ...n, reactions: res.note.reactions, mine: res.note.mine }); }
    catch (e) { alert(errMsg(e)); }
  }

  return (
    <div>
      <div className="tabs">{kinds.map(([k, l]) => <button key={k} className={kind === k ? 'on' : ''} onClick={() => setKind(k)}>{t(l)}</button>)}</div>
      <div className="row top">
        {isCoach && (
          <div className="panel" style={{ width: 330, flex: 'none', maxWidth: '100%' }}>
            <label className="cap" htmlFor="nt">{t('Title')}</label>
            <input id="nt" maxLength={120} value={f.title} onChange={e => setF({ ...f, title: e.target.value })} />
            <label className="cap" htmlFor="nb">{t('Text (drill steps, set-play idea, opponent notes, message...)')}</label>
            <textarea id="nb" style={{ minHeight: 190 }} maxLength={5000} value={f.body} onChange={e => setF({ ...f, body: e.target.value })} />
            <button className="block" onClick={add}>{t('Add to the selected tab')}</button>
            <button className="card block" disabled={!sel || sel.kind !== 'Announcement'} onClick={() => sel && pin(sel)}>{sel?.pinned ? t('Unpin selected') : t('Pin selected')}</button>
            <button className="danger block" disabled={!sel} onClick={() => remove()}>{t('Delete selected')}</button>
          </div>
        )}
        <div style={{ flex: 1, minWidth: 0 }}>
          <ul className="list">
            {list.map(n => (
              <li key={n.id} onClick={() => setSelId(n.id)} {...(isCoach ? lp(() => setMenu(n)) : {})}
                className={(n.id === sel?.id ? 'sel ' : '') + (n.pinned ? 'pinned ' : '') + (isCoach ? 'pressable' : '')}>
                {n.pinned && <span className="pin" title={t('Pinned')} aria-label={t('Pinned')}>📌</span>}
                {when(n.ts)} &nbsp; {n.title}{n.kind === 'Announcement' && n.author && <small> - {n.author}</small>}
                {n.kind === 'Announcement' && Object.values(n.reactions).some(v => v?.length) && (
                  <span className="mini-react">{REACTIONS.filter(([k]) => n.reactions[k]?.length).map(([k, e]) => <span key={k}>{e}{n.reactions[k]!.length}</span>)}</span>
                )}
              </li>
            ))}
          </ul>
          <div className="note-card" style={{ marginTop: 12, minHeight: 160 }}>
            {sel ? <>
              <h3>{sel.pinned && <span className="pin">📌</span>}{sel.title}</h3>{sel.body}
              {sel.kind === 'Announcement' && (
                <div className="reacts">
                  {REACTIONS.map(([k, e]) => {
                    const who = sel.reactions[k] ?? [];
                    return (
                      <button key={k} className={'react' + (sel.mine === k ? ' on' : '')} title={who.join(', ') || t('React')} aria-label={`${e} ${who.length}`} aria-pressed={sel.mine === k} onClick={() => react(sel, k)}>
                        <span>{e}</span>{who.length > 0 && <b>{who.length}</b>}
                      </button>
                    );
                  })}
                </div>
              )}
              {sel.kind === 'Announcement' && Object.values(sel.reactions).some(v => v?.length) && (
                <small className="reactors">{REACTIONS.filter(([k]) => sel.reactions[k]?.length).map(([k, e]) => `${e} ${sel.reactions[k]!.join(', ')}`).join('   ·   ')}</small>
              )}
            </> : t('Nothing here yet.')}
          </div>
        </div>
      </div>
      {menu && (
        <ActionSheet title={menu.title} onClose={() => setMenu(null)} actions={[
          { icon: '📌', label: menu.pinned ? t('Unpin') : t('Pin to the top'), hidden: menu.kind !== 'Announcement', onClick: () => pin(menu) },
          { icon: '🗑', label: t('Delete'), danger: true, onClick: () => remove(menu) },
        ]} />
      )}
    </div>
  );
}
