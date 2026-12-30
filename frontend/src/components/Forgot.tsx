import { useEffect, useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import PasswordInput from './PasswordInput';
import { EMAIL_OK, passwordProblem, PASSWORD_RULE } from '../lib/password';

/** Forgot password: 1) enter the email -> a 6-digit code is mailed  2) enter the code + a new password. */
export default function Forgot({ onBack }: { onBack: () => void }) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [email, setEmail] = useState(''); const [code, setCode] = useState('');
  const [pw, setPw] = useState(''); const [pw2, setPw2] = useState('');
  const [err, setErr] = useState(''); const [busy, setBusy] = useState(false); const [user, setUser] = useState('');
  useEffect(() => { api.get<{ enabled: boolean }>('/api/forgot/status').then(r => setEnabled(r.enabled)).catch(() => setEnabled(false)); }, []);

  async function send(e: React.FormEvent) {
    e.preventDefault(); setErr('');
    if (!EMAIL_OK(email)) return setErr(t('Please enter a valid email address.'));
    setBusy(true);
    try { await api.post('/api/forgot', { email: email.trim() }); setStep(2); } catch (ex) { setErr(errMsg(ex)); }
    setBusy(false);
  }
  async function confirm(e: React.FormEvent) {
    e.preventDefault(); setErr('');
    if (passwordProblem(pw)) return setErr(t(PASSWORD_RULE));
    if (pw !== pw2) return setErr(t('Passwords do not match.'));
    setBusy(true);
    try { const r = await api.post<{ username: string }>('/api/forgot/confirm', { email: email.trim(), code: code.trim(), password: pw }); setUser(r.username); setStep(3); }
    catch (ex) { setErr(errMsg(ex)); }
    setBusy(false);
  }
  return (
    <div className="auth-bg">
      <form className="login" noValidate onSubmit={step === 1 ? send : confirm}>
        <img className="logo" src="/img/logo.png" alt="Teamora" />
        <h2>{t('Forgot your password?')}</h2>
        {enabled === false && <p className="err">{t('This server cannot send emails yet. Ask your head coach to reset your password (Roster -> Team members).')}</p>}
        {enabled && step === 1 && (<>
          <p className="hint">{t('Enter the email address of your account. We send you a 6-digit code.')}</p>
          <label className="cap" htmlFor="fe">{t('Email')}</label>
          <input id="fe" type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} />
          <p className="err" role="alert">{err}</p>
          <button className="block" disabled={busy}>{t('Send code')}</button>
        </>)}
        {step === 2 && (<>
          <p className="hint">{t('If an account with this email exists, a code was sent. It works for 15 minutes.')}</p>
          <label className="cap" htmlFor="fc">{t('6-digit code')}</label>
          <input id="fc" inputMode="numeric" maxLength={6} autoComplete="one-time-code" value={code} onChange={e => setCode(e.target.value)} />
          <label className="cap" htmlFor="fp">{t('New password')}</label>
          <PasswordInput id="fp" autoComplete="new-password" value={pw} onChange={e => setPw(e.target.value)} />
          <label className="cap" htmlFor="fp2">{t('Confirm password')}</label>
          <PasswordInput id="fp2" autoComplete="new-password" value={pw2} onChange={e => setPw2(e.target.value)} />
          <small>{t(PASSWORD_RULE)}</small>
          <p className="err" role="alert">{err}</p>
          <button className="block" disabled={busy}>{t('Change password')}</button>
        </>)}
        {step === 3 && <p className="ok" role="status">{t('Password changed.')} {t('Username')}: <b>{user}</b></p>}
        <p><a href="#" onClick={e => { e.preventDefault(); onBack(); }}>{t('Back to log in')}</a></p>
      </form>
    </div>
  );
}
