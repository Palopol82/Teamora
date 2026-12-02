import { useEffect, useState } from 'react';
import { api, errMsg } from '../lib/api';
import { getLang, setLang, t } from '../lib/i18n';
import { SPORT_NAME, SPORT_TYPES } from '../lib/stats';
import type { Pos, Role, SportType, User } from '../lib/types';

const ROLES: Role[] = ['Coach', 'Assistant', 'Player', 'Parent'];

export default function Login() {
  const [reg, setReg] = useState(false);
  const [role, setRole] = useState<Role>('Coach');
  const [f, setF] = useState({ username: '', password: '', password2: '', team: '', display: '', code: '', child: '', number: '0' });
  const [sport, setSport] = useState<SportType | null>(null);
  const [positions, setPositions] = useState<Pos[]>([]);     // positions of the sport of the typed team code
  const [pos1, setPos1] = useState(''); const [pos2, setPos2] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const upd = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setF({ ...f, [k]: k === 'code' ? e.target.value.toUpperCase() : e.target.value });
  const coach = role === 'Coach', player = role === 'Player', parent = role === 'Parent';
  const lang = getLang();

  // already logged in? go straight to the app
  useEffect(() => {
    api.get<{ user: User | null }>('/api/me').then(r => { if (r.user) location.href = '/app'; }).catch(() => {});
  }, []);

  // players pick their position from the list of the team they join
  useEffect(() => {
    setPositions([]); setPos1(''); setPos2('');
    if (!reg || !player || f.code.length !== 6) return;
    let alive = true;
    api.get<{ positions: Pos[] }>(`/api/team-info?code=${encodeURIComponent(f.code)}`)
      .then(r => { if (alive) { setPositions(r.positions); setPos1(r.positions[0]?.code ?? ''); } })
      .catch(() => {});
    return () => { alive = false; };
  }, [reg, player, f.code]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr('');
    const username = f.username.trim();
    if (reg) {   // same checks as the desktop LoginForm (the server repeats them)
      if (username.length < 3 || !/^[A-Za-z0-9_-]+$/.test(username)) return setErr(t('Username: 3+ characters (letters, digits, _ or -).'));
      if (f.password.length < 6) return setErr(t('Password must have at least 6 characters.'));
      if (f.password !== f.password2) return setErr(t('Passwords do not match.'));
      if (coach && !sport) return setErr(t('Please choose your sport.'));
      if (!coach && f.display.trim().length < 2) return setErr(t('Please enter your name.'));
      if (player && (f.code.length !== 6 || !pos1)) return setErr(t('Enter a valid team code and pick your main position.'));
      if (parent && f.child.trim().length < 2) return setErr(t("Please enter your child's name."));
    }
    setBusy(true);
    try {
      await api.post(reg ? '/api/register' : '/api/login',
        reg ? { username, password: f.password, role, team: f.team, sport, display: f.display, code: f.code, child: f.child,
                number: Number(f.number) || 0, position: pos1, position2: pos2 }
            : { username, password: f.password, role });
      location.href = '/app';
    } catch (ex) {
      setErr(errMsg(ex));
      setBusy(false);
    }
  }

  const title = reg ? (coach ? 'Create a coach account' : 'Join your team') : 'Welcome back';

  return (
    <div className="auth-bg">
      <form className="login" onSubmit={submit}>
        <img className="logo" src="/img/logo.png" alt="Teamora" />
        <div className="lang">
          <a href="#" className={lang === 'en' ? 'on' : ''} onClick={e => { e.preventDefault(); setLang('en'); }}>English</a>
          <a href="#" className={lang === 'cs' ? 'on' : ''} onClick={e => { e.preventDefault(); setLang('cs'); }}>Čeština</a>
        </div>
        <h2>{t(title)}</h2>

        <div className="seg" role="group" aria-label="Account type">
          {ROLES.map(r => (
            <button type="button" key={r} className={role === r ? 'on' : ''} onClick={() => { setRole(r); setErr(''); }}>{t(r)}</button>
          ))}
        </div>

        <label className="cap" htmlFor="u">{t('Username')}</label>
        <input id="u" autoComplete="username" value={f.username} onChange={upd('username')} />
        <label className="cap" htmlFor="p">{t('Password')}</label>
        <input id="p" type="password" autoComplete={reg ? 'new-password' : 'current-password'} value={f.password} onChange={upd('password')} />

        {reg && (
          <>
            <label className="cap" htmlFor="p2">{t('Confirm password')}</label>
            <input id="p2" type="password" autoComplete="new-password" value={f.password2} onChange={upd('password2')} />
            {coach ? (
              <>
                <label className="cap" htmlFor="t">{t('Team name')}</label>
                <input id="t" value={f.team} onChange={upd('team')} />
                <label className="cap">{t('Your sport')}</label>
                <div className="row">
                  {SPORT_TYPES.map(s => (
                    <button type="button" key={s} className={sport === s ? 'on' : 'card'} onClick={() => setSport(s)}>{t(SPORT_NAME[s])}</button>
                  ))}
                </div>
              </>
            ) : (
              <>
                <label className="cap" htmlFor="d">{t('Your name (as on the roster)')}</label>
                <input id="d" value={f.display} onChange={upd('display')} />
                <label className="cap" htmlFor="c">{t('Team code (from the head coach)')}</label>
                <input id="c" value={f.code} maxLength={6} autoComplete="off" onChange={upd('code')} />
                {player && (
                  <>
                    <label className="cap" htmlFor="n">{t('Shirt number')}</label>
                    <input id="n" type="number" min={0} max={99} value={f.number} onChange={upd('number')} />
                    <label className="cap" htmlFor="p1">{t(positions.length ? 'Main position' : 'Main position (enter the team code first)')}</label>
                    <select id="p1" value={pos1} onChange={e => setPos1(e.target.value)} disabled={!positions.length}>
                      {positions.map(p => <option key={p.code} value={p.code}>{p.code} - {t(p.name)}</option>)}
                    </select>
                    <label className="cap" htmlFor="p2s">{t('Secondary position (optional)')}</label>
                    <select id="p2s" value={pos2} onChange={e => setPos2(e.target.value)} disabled={!positions.length}>
                      <option value="">{t('(none)')}</option>
                      {positions.filter(p => p.code !== pos1).map(p => <option key={p.code} value={p.code}>{p.code} - {t(p.name)}</option>)}
                    </select>
                  </>
                )}
                {parent && (
                  <>
                    <label className="cap" htmlFor="ch">{t("Your child's name")}</label>
                    <input id="ch" value={f.child} onChange={upd('child')} />
                  </>
                )}
              </>
            )}
          </>
        )}

        <p className="err" role="alert">{err}</p>
        <button className="block" disabled={busy}>
          {reg ? t('Create account') : t('Log in as {0}', t(role).toLowerCase())}
        </button>
        <p>
          <a href="#" onClick={e => { e.preventDefault(); setReg(!reg); setErr(''); }}>
            {t(reg ? 'Already have an account? Log in' : 'No account yet? Register')}
          </a>
        </p>
      </form>
    </div>
  );
}
