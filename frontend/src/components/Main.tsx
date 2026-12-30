import TermsGate from './TermsGate';
import { initViewport } from '../lib/viewport';
import { useEffect, useRef, useState } from 'react';
import { api, ApiError, errMsg, isNetError, setRevListener } from '../lib/api';
import { useOffline } from '../lib/net';
import { dropPushForLogout } from '../lib/push';
import { cachedState, clearOutbox, flush, forgetState, pendingCount, pruneDone, saveState, setOwner, takeFailures, useOutbox } from '../lib/offline';
import { getLang, setLang, t } from '../lib/i18n';
import DialogHost, { askAlert, askConfirm } from '../lib/ask';
import { SPORT_NAME } from '../lib/stats';
import { isStaffRole, type AppState } from '../lib/types';
import Players from './Players';
import Videos from './Videos';
import Tactics from './Tactics';
import Match from './Match';
import Schedule from './Schedule';
import Notes from './Notes';
import Chat from './Chat';
import Account from './Account';
import Install from './Install';
import NavIcon from './NavIcon';

type Page = 'Roster & stats' | 'Videos' | 'Tactics' | 'Live match' | 'Schedule' | 'Notes' | 'Team chat';
const POLL_MS = 2500;

export default function Main() {
  useEffect(() => { initViewport(); }, []);
  const [state, setState] = useState<AppState | null>(null);
  const PAGES = ['Roster & stats', 'Videos', 'Tactics', 'Live match', 'Schedule', 'Notes', 'Team chat'];
  const [page, setPage] = useState<Page>(() => { try { const h = decodeURIComponent(location.hash.slice(1)); return (PAGES.includes(h) ? h : 'Roster & stats') as Page; } catch { return 'Roster & stats'; } });
  useEffect(() => { try { history.replaceState(null, '', location.pathname + location.search + '#' + encodeURIComponent(page)); } catch { /* ignore */ } }, [page]);   // a refresh stays on the same tab
  const wantTab = useRef<string>(typeof location === 'undefined' ? '' : new URLSearchParams(location.search).get('tab') ?? '');
  const [waiting, setWaiting] = useState(false);
  const [selId, setSelId] = useState<string | null>(null);
  const [unread, setUnread] = useState(0);
  const [account, setAccount] = useState(false);
  const [menu, setMenu] = useState(false);
  const [nomail, setNomail] = useState(false);
  const rev = useRef(-1);
  const offline = useOffline(), { pending } = useOutbox();
  const [bootErr, setBootErr] = useState('');
  const loadRef = useRef<(first: boolean) => Promise<void>>(async () => {});

  useEffect(() => {
    let alive = true;
    async function load(first: boolean) {
      const t0 = Date.now();
      try {
        const s = await api.get<AppState | { unchanged: true; rev: number }>(`/api/state?rev=${rev.current}`);
        if (!alive) return;
        setBootErr(''); setWaiting(false);
        if ('unchanged' in s) { pruneDone(t0); if (pendingCount()) void flush(); return; }
        rev.current = s.rev;
        setOwner(s.user.username);
        setState(s); saveState(s);
        pruneDone(t0);
        if (first) document.title = `Teamora - ${s.team.name}`;
        if (pendingCount()) void flush();
      } catch (e) {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 401) location.replace('/');
        else if (isNetError(e)) {                       // server or internet is away: open with the last picture of the team, if there is one
          if (first) { const c = cachedState(); if (c) { setState(c); document.title = `Teamora - ${c.team.name}`; } else setBootErr(errMsg(e)); }
        } else {
          const me = await api.get<{ user: { pending?: boolean } | null }>('/api/me').catch(() => null);     // a new player or parent waits for the head coach
          if (me?.user?.pending) setWaiting(true); else if (first) alert(errMsg(e));
        }
      }
    }
    loadRef.current = load;
    setRevListener(r => { rev.current = r === rev.current + 1 ? r : -1; });
    load(true);
    const i = setInterval(() => { if (!document.hidden) load(false); }, POLL_MS);
    const again = () => { rev.current = -1; void load(false); };            // the outbox has just been sent / the connection is back: fetch the new picture now
    window.addEventListener('teamora:refresh', again); window.addEventListener('online', again);
    return () => { alive = false; clearInterval(i); setRevListener(null); window.removeEventListener('teamora:refresh', again); window.removeEventListener('online', again); };
  }, []);

  useEffect(() => {                                   // entries the server refused: tell the person once
    const f = takeFailures();
    if (f.length) void askAlert(t('{0} entry(ies) of the live match could not be saved:', f.length) + '\n' + [...new Set(f)].join('\n'));
  });

  useEffect(() => {                                   // Back / forward restored this page from the browser cache: make sure we are still logged in
    const show = (e: PageTransitionEvent) => { if (e.persisted) api.get<{ user: unknown }>('/api/me').then(r => { if (!r.user) location.replace('/'); }).catch(() => {}); };
    window.addEventListener('pageshow', show);
    return () => window.removeEventListener('pageshow', show);
  }, []);

  useEffect(() => {                                   // a tapped notification opens the right tab
    const open = (tab: string) => { if (tab) setPage(p => (PAGES.includes(tab) ? (tab as Page) : p)); };
    const onMsg = (e: MessageEvent) => { if (e.data?.type === 'teamora-open') open(String(e.data.tab ?? '')); };
    navigator.serviceWorker?.addEventListener('message', onMsg);
    if (wantTab.current) { open(wantTab.current); wantTab.current = ''; try { history.replaceState(null, '', location.pathname); } catch { /* ignore */ } }
    return () => navigator.serviceWorker?.removeEventListener('message', onMsg);
  }, []);

  if (!state && waiting) return (
    <div className="bootbox"><h2>{t('Waiting for your coach')}</h2><p>{t('Waiting for your coach to approve you. This page updates by itself.')}</p>
      <button className="card" onClick={async () => { await api.post('/api/logout').catch(() => {}); location.replace('/'); }}>{t('Log out')}</button></div>
  );
  if (!state) return bootErr
    ? <div className="bootbox"><h2>{t('Teamora cannot reach the server')}</h2><p>{bootErr}</p><button onClick={() => { setBootErr(''); void loadRef.current(true); }}>{t('Try again')}</button></div>
    : <p style={{ padding: 20 }}>{t('Loading…')}</p>;

  const staff = isStaffRole(state.user.role), isHead = state.user.role === 'Coach', isParent = state.user.role === 'Parent';
  const update = (fn: (s: AppState) => AppState) => setState(s => (s ? fn(s) : s));
  const props = { state, update, isCoach: staff, isHead, isParent };
  const pages: Page[] = ['Roster & stats'];
  if (!isParent) pages.push('Videos', 'Tactics');
  if (staff) pages.push('Live match');
  pages.push('Schedule', 'Notes', 'Team chat');

  async function logout() {
    await flush();
    if (pendingCount() && !(await askConfirm(t('Some live-match entries are not sent yet. Log out anyway? They stay on this phone and are sent after the next login.')))) return;
    await dropPushForLogout();
    await api.post('/api/logout').catch(() => {}); forgetState(); if (!pendingCount()) clearOutbox(); location.replace('/');
  }
  const heading = page === 'Roster & stats' && !staff ? 'Team roster & stats' : page;
  const lang = getLang();

  return (
    <div className="layout">
      <DialogHost />
      {state.user.terms === false && <TermsGate />}
      <aside className="side">
        <img src="/img/logo.png" alt="Teamora" />
        <button className="menu-btn card" aria-label={t('Menu')} aria-expanded={menu} onClick={() => setMenu(m => !m)}>☰</button>
        <nav className="navs">
          {pages.map(p => (
            <button key={p} className={'nav ' + (page === p ? 'on' : '')} onClick={() => { setPage(p); setMenu(false); }}>
              <NavIcon name={p} /><span className="navtext">{t(p)}</span>{p === 'Team chat' && unread > 0 && page !== p && <span className="badge">{unread}</span>}
            </button>
          ))}
        </nav>
        <div className={'account' + (menu ? ' open' : '')}>
          {state.user.displayName}<br />
          {t(state.user.role)} · {t(SPORT_NAME[state.team.sport])}<br />
          {state.team.name}
          {staff && <><br />{t('Team code')}: <b style={{ color: 'var(--fg)', letterSpacing: 1 }}>{state.team.code}</b></>}
          {isHead && <><br />{t('Assistant code')}: <b>{state.staffCode}</b><button className="card block" onClick={async () => { if (await askConfirm(t('Create new codes? The old ones stop working.'), { danger: true })) api.post('/api/team/new-codes').catch(e => alert(errMsg(e))); }}>{t('New codes')}</button></>}
          <div className="lang" style={{ marginTop: 6 }}>
            <a href="#" className={lang === 'en' ? 'on' : ''} onClick={e => { e.preventDefault(); setLang('en'); }}>EN</a>
            <a href="#" className={lang === 'cs' ? 'on' : ''} onClick={e => { e.preventDefault(); setLang('cs'); }}>CZ</a>
          </div>
          <Install />
          <button className="card block" onClick={() => setAccount(true)}>{t('Account')}</button>
          <button className="card block" onClick={logout}>{t('Log out')}</button>
        </div>
      </aside>

      <main className="content">
        {!state.user.email && !nomail && (
          <div className="mailbar">
            <span>{t('Please add your email address - you need it to reset a forgotten password.')}</span>
            <div className="row"><button onClick={() => setAccount(true)}>{t('Add email')}</button><button className="card" onClick={() => setNomail(true)}>{t('Later')}</button></div>
          </div>
        )}
        {(offline || pending > 0) && (
          <div className={'netbar' + (offline ? ' off' : '')} role="status">
            <b>{offline ? t('No connection') : t('Sending…')}</b>
            <span>{offline ? t('The live match keeps working: events are saved on this phone and sent when the connection is back.') : ''}{pending > 0 && ` ${t('{0} waiting', pending)}`}</span>
          </div>
        )}
        <h1>{t(heading)}</h1>
        {isHead && !!state.pending?.length && (
          <div className="panel">
            <b>{t('Join requests')}</b>
            {state.pending.map(r => (
              <div className="row" key={r.username}>
                <span style={{ flex: 1 }}>{r.name} ({r.username}) · {t(r.role)}{r.child && ` · ${r.child}`}</span>
                {[true, false].map(ok => <button key={String(ok)} className={ok ? 'good' : 'card'} onClick={() => api.post(`/api/join/${r.username}`, { approve: ok }).catch(e => alert(errMsg(e)))}>{t(ok ? 'Approve' : 'Reject')}</button>)}
              </div>
            ))}
          </div>
        )}
        {/* all tabs stay mounted so video playback, the board and the chat survive tab switches */}
        <div hidden={page !== 'Roster & stats'}><Players {...props} selId={selId} setSelId={setSelId} /></div>
        {!isParent && <div hidden={page !== 'Videos'}><Videos {...props} /></div>}
        {!isParent && <div hidden={page !== 'Tactics'}><Tactics {...props} selId={selId} /></div>}
        {staff && <div hidden={page !== 'Live match'}><Match {...props} /></div>}
        <div hidden={page !== 'Schedule'}><Schedule {...props} /></div>
        <div hidden={page !== 'Notes'}><Notes {...props} /></div>
        <div hidden={page !== 'Team chat'}><Chat canModerate={staff} active={page === 'Team chat'} onUnread={setUnread} /></div>
      </main>
      {account && <Account username={state.user.username} email={state.user.email} onClose={() => setAccount(false)} onEmail={e => setState({ ...state, user: { ...state.user, email: e } })} />}
    </div>
  );
}
