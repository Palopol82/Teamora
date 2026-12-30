import { useState } from 'react';
import Modal from './Modal';
import { api, ApiError, errMsg } from '../lib/api';
import { askConfirm } from '../lib/ask';
import { t } from '../lib/i18n';
import PasswordInput from './PasswordInput';
import PushSettings from './PushSettings';
import { EMAIL_OK, passwordProblem, PASSWORD_RULE } from '../lib/password';

/** Change your own password. (A forgotten password is reset by the head coach / an assistant: Roster -> Team members.) */
export default function Account({ username, email, onClose, onEmail }: { username: string; email: string; onClose: () => void; onEmail: (e: string) => void }) {
  const [em, setEm] = useState({ email, password: '', err: '', done: false });
  const [f, setF] = useState({ old: '', next: '', again: '' });
  const [err, setErr] = useState('');
  const [done, setDone] = useState(false);
  const [del, setDel] = useState({ password: '', err: '' });
  const upd = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  async function save(e: React.FormEvent) {
    e.preventDefault(); setErr('');
    if (passwordProblem(f.next)) return setErr(t(PASSWORD_RULE));
    if (f.next !== f.again) return setErr(t('Passwords do not match.'));
    try { await api.post('/api/password', { old: f.old, new: f.next }); setDone(true); setF({ old: '', next: '', again: '' }); }
    catch (ex) { setErr(errMsg(ex)); }
  }
  async function saveEmail(e: React.FormEvent) {
    e.preventDefault(); setEm({ ...em, err: '', done: false });
    if (!EMAIL_OK(em.email)) return setEm({ ...em, err: t('Please enter a valid email address.') });
    try { await api.post('/api/email', { email: em.email.trim(), password: em.password }); onEmail(em.email.trim()); setEm({ ...em, password: '', err: '', done: true }); }
    catch (ex) { setEm({ ...em, err: errMsg(ex) }); }
  }
  async function deleteAccount(e: React.FormEvent) {
    e.preventDefault(); setDel({ ...del, err: '' });
    if (!del.password) return setDel({ ...del, err: t('Enter your password to confirm.') });
    try {
      if (!(await askConfirm(t('Delete your account for good? This cannot be undone.'), { danger: true, ok: t('Delete account') }))) return;
      try { await api.post('/api/account/delete', { password: del.password }); }
      catch (ex) {
        if (!(ex instanceof ApiError && ex.status === 409)) throw ex;
        if (!(await askConfirm(errMsg(ex), { danger: true, ok: t('Delete team and account') }))) return;       // head coach: the team goes too
        await api.post('/api/account/delete', { password: del.password, deleteTeam: true });
      }
      location.replace('/');
    } catch (ex) { setDel({ ...del, err: errMsg(ex) }); }
  }
  return (
    <Modal title={t('Account')} onClose={onClose}>
      <form noValidate onSubmit={saveEmail}>
        <label className="cap" htmlFor="aem">{t('Email')}</label>
        <input id="aem" type="email" autoComplete="email" value={em.email} onChange={e => setEm({ ...em, email: e.target.value, done: false })} />
        <label className="cap" htmlFor="aemp">{t('Current password')}</label>
        <PasswordInput id="aemp" autoComplete="current-password" value={em.password} onChange={e => setEm({ ...em, password: e.target.value })} />
        <p className="err" role="alert">{em.err}</p>
        {em.done && <p className="ok" role="status">{t('Email saved.')}</p>}
        <div className="row end"><button>{t('Save email')}</button></div>
      </form>
      <hr style={{ borderColor: 'var(--border)' }} />
      <PushSettings />
      <p><a href="/api/export" download>{t('Download my data')}</a></p>
      <p><a href="/privacy/" target="_blank">{t('Privacy policy')}</a> <a href="/terms/" target="_blank">{t('Terms')}</a></p>
      <hr style={{ borderColor: 'var(--border)' }} />
      <form onSubmit={save}>
        <p className="hint">{t('Logged in as')} <b>{username}</b></p>
        <label className="cap" htmlFor="ao">{t('Current password')}</label>
        <PasswordInput id="ao" autoComplete="current-password" value={f.old} onChange={upd('old')} />
        <label className="cap" htmlFor="an1">{t('New password')}</label>
        <PasswordInput id="an1" autoComplete="new-password" value={f.next} onChange={upd('next')} />
        <label className="cap" htmlFor="an2">{t('Confirm password')}</label>
        <PasswordInput id="an2" autoComplete="new-password" value={f.again} onChange={upd('again')} />
        <small>{t(PASSWORD_RULE)}</small>
        <p className="err" role="alert">{err}</p>
        {done && <p className="ok" role="status">{t('Password changed.')}</p>}
        <div className="row end"><button type="button" className="card" onClick={onClose}>{t('Close')}</button><button>{t('Change password')}</button></div>
      </form>
      <hr style={{ borderColor: 'var(--border)' }} />
      <form onSubmit={deleteAccount} className="dangerzone">
        <p className="hint">{t('Delete account')}</p>
        <small>{t('Removes your login for good. Players stay in the roster without an account. A head coach deletes the whole team with it.')}</small>
        <label className="cap" htmlFor="adp">{t('Your password')}</label>
        <PasswordInput id="adp" autoComplete="current-password" value={del.password} onChange={e => setDel({ password: e.target.value, err: '' })} />
        <p className="err" role="alert">{del.err}</p>
        <div className="row end"><button className="danger">{t('Delete my account')}</button></div>
      </form>
    </Modal>
  );
}
