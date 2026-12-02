import { useEffect, useRef, useState } from 'react';
import { api, ApiError, errMsg, setRevListener } from '../lib/api';
import { getLang, setLang, t } from '../lib/i18n';
import { SPORT_NAME } from '../lib/stats';
import { isStaffRole, type AppState } from '../lib/types';
import Players from './Players';
import Videos from './Videos';
import Tactics from './Tactics';
import Match from './Match';
import Schedule from './Schedule';
import Notes from './Notes';
import Chat from './Chat';

type Page = 'Roster & stats' | 'Videos' | 'Tactics' | 'Live match' | 'Schedule' | 'Notes' | 'Team chat';
const POLL_MS = 2500;

export default function Main() {
  const [state, setState] = useState<AppState | null>(null);
  const [page, setPage] = useState<Page>('Roster & stats');
  const [selId, setSelId] = useState<string | null>(null);
  const [unread, setUnread] = useState(0);
  const rev = useRef(-1);

  useEffect(() => {
    let alive = true;
    async function load(first: boolean) {
      try {
        const s = await api.get<AppState | { unchanged: true; rev: number }>(`/api/state?rev=${rev.current}`);
        if (!alive || 'unchanged' in s) return;
        rev.current = s.rev;
        setState(s);
        if (first) document.title = `Teamora - ${s.team.name}`;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) location.href = '/';
        else if (first) alert(errMsg(e));
      }
    }
    setRevListener(r => { rev.current = r === rev.current + 1 ? r : -1; });
    load(true);
    const i = setInterval(() => { if (!document.hidden) load(false); }, POLL_MS);
    return () => { alive = false; clearInterval(i); setRevListener(null); };
  }, []);

  if (!state) return <p style={{ padding: 20 }}>{t('Loading…')}</p>;

  const staff = isStaffRole(state.user.role), isHead = state.user.role === 'Coach', isParent = state.user.role === 'Parent';
  const update = (fn: (s: AppState) => AppState) => setState(s => (s ? fn(s) : s));
  const props = { state, update, isCoach: staff, isHead, isParent };
  const pages: Page[] = ['Roster & stats'];
  if (!isParent) pages.push('Videos', 'Tactics');
  if (staff) pages.push('Live match');
  pages.push('Schedule', 'Notes', 'Team chat');

  async function logout() { await api.post('/api/logout').catch(() => {}); location.href = '/'; }
  const heading = page === 'Roster & stats' && !staff ? 'Team roster & stats' : page;
  const lang = getLang();

  return (
    <div className="layout">
      <aside className="side">
        <img src="/img/logo.png" alt="Teamora" />
        {pages.map(p => (
          <button key={p} className={'nav ' + (page === p ? 'on' : '')} onClick={() => setPage(p)}>
            {t(p)}{p === 'Team chat' && unread > 0 && page !== p && <span className="badge">{unread}</span>}
          </button>
        ))}
        <div className="account">
          {state.user.displayName}<br />
          {t(state.user.role)} · {t(SPORT_NAME[state.team.sport])}<br />
          {state.team.name}
          {staff && <><br />{t('Team code')}: <b style={{ color: 'var(--fg)', letterSpacing: 1 }}>{state.team.code}</b></>}
          <div className="lang" style={{ marginTop: 6 }}>
            <a href="#" className={lang === 'en' ? 'on' : ''} onClick={e => { e.preventDefault(); setLang('en'); }}>EN</a>
            <a href="#" className={lang === 'cs' ? 'on' : ''} onClick={e => { e.preventDefault(); setLang('cs'); }}>CZ</a>
          </div>
          <button className="card block" onClick={logout}>{t('Log out')}</button>
        </div>
      </aside>

      <main className="content">
        <h1>{t(heading)}</h1>
        {/* all tabs stay mounted so video playback, the board and the chat survive tab switches */}
        <div hidden={page !== 'Roster & stats'}><Players {...props} selId={selId} setSelId={setSelId} /></div>
        {!isParent && <div hidden={page !== 'Videos'}><Videos {...props} /></div>}
        {!isParent && <div hidden={page !== 'Tactics'}><Tactics {...props} selId={selId} /></div>}
        {staff && <div hidden={page !== 'Live match'}><Match {...props} /></div>}
        <div hidden={page !== 'Schedule'}><Schedule {...props} /></div>
        <div hidden={page !== 'Notes'}><Notes {...props} /></div>
        <div hidden={page !== 'Team chat'}><Chat active={page === 'Team chat'} onUnread={setUnread} /></div>
      </main>
    </div>
  );
}
