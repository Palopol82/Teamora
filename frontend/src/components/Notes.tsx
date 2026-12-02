import { useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { when } from '../lib/util';
import type { Note, NoteKind, TabProps } from '../lib/types';

/** Announcements (everyone), drills & set plays (not parents), opponent scouting (staff only). */
export default function Notes({ state, update, isCoach, isParent }: TabProps) {
  const kinds: [NoteKind, string][] = [['Announcement', 'Announcements']];
  if (!isParent) kinds.push(['Drill', 'Drills & set plays']);
  if (isCoach) kinds.push(['Scouting', 'Opponent scouting']);
  const [kind, setKind] = useState<NoteKind>('Announcement');
  const [selId, setSelId] = useState<string | null>(null);
  const [f, setF] = useState({ title: '', body: '' });
  const list = state.notes.filter(n => n.kind === kind);
  const sel = list.find(n => n.id === selId) ?? list[0] ?? null;

  async function add() {
    if (!f.title.trim()) return alert(t('Give it a title.'));
    try {
      const r = await api.post<{ note: Note }>('/api/notes', { kind, ...f });
      update(s => ({ ...s, notes: [r.note, ...s.notes] })); setSelId(r.note.id); setF({ title: '', body: '' });
    } catch (e) { alert(errMsg(e)); }
  }
  async function remove() {
    if (!sel || !confirm(t('Delete "{0}"?', sel.title))) return;
    try { await api.del(`/api/notes/${sel.id}`); update(s => ({ ...s, notes: s.notes.filter(n => n.id !== sel.id) })); }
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
            <button className="danger block" disabled={!sel} onClick={remove}>{t('Delete selected')}</button>
          </div>
        )}
        <div style={{ flex: 1, minWidth: 0 }}>
          <ul className="list">
            {list.map(n => <li key={n.id} className={n.id === sel?.id ? 'sel' : ''} onClick={() => setSelId(n.id)}>
              {when(n.ts)} &nbsp; {n.title}{n.kind === 'Announcement' && n.author && <small> - {n.author}</small>}</li>)}
          </ul>
          <div className="note-card" style={{ marginTop: 12, minHeight: 160 }}>
            {sel ? <><h3>{sel.title}</h3>{sel.body}</> : t('Nothing here yet.')}
          </div>
        </div>
      </div>
    </div>
  );
}
