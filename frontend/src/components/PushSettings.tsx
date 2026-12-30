import { useEffect, useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { currentSubscription, disablePush, enablePush, pushSupport, type Prefs } from '../lib/push';

const ALL: Prefs = { chat: 1, notes: 1, schedule: 1 };

/** Notifications on this device (Account window). */
export default function PushSettings() {
  const support = pushSupport();
  const [avail, setAvail] = useState<boolean | null>(null);       // does the server have notifications switched on?
  const [on, setOn] = useState(false);
  const [prefs, setPrefs] = useState<Prefs>(ALL);
  const [msg, setMsg] = useState(''), [busy, setBusy] = useState(false);

  useEffect(() => {
    if (support !== 'ok') return;
    let alive = true;
    (async () => {
      try {
        const k = await api.get<{ enabled: boolean }>('/api/push/key');
        const sub = await currentSubscription();
        if (!alive) return;
        setAvail(k.enabled);
        if (sub) {
          const r = await api.get<{ subscribed: boolean; prefs: Prefs }>(`/api/push/prefs?endpoint=${encodeURIComponent(sub.endpoint)}`);
          if (alive) { setOn(r.subscribed); setPrefs(r.prefs); }
        }
      } catch { if (alive) setAvail(false); }
    })();
    return () => { alive = false; };
  }, [support]);

  async function turnOn() {
    setBusy(true); setMsg('');
    try {
      const r = await enablePush(prefs);
      if (r === 'denied') setMsg(t('Notifications are blocked. Allow them for Teamora in your browser or phone settings, then try again.'));
      else if (r) setMsg(t('Notifications are not available on this server.'));
      else setOn(true);
    } catch (e) { setMsg(errMsg(e)); }
    setBusy(false);
  }
  async function turnOff() { setBusy(true); setMsg(''); try { await disablePush(); setOn(false); } catch (e) { setMsg(errMsg(e)); } setBusy(false); }
  async function change(k: keyof Prefs) {
    const next = { ...prefs, [k]: prefs[k] ? 0 : 1 }; setPrefs(next);
    const sub = await currentSubscription();
    if (sub) api.put('/api/push/prefs', { endpoint: sub.endpoint, prefs: next }).catch(e => setMsg(errMsg(e)));
  }
  async function test() {
    setMsg('');
    const sub = await currentSubscription();
    if (!sub) return;
    try { const r = await api.post<{ ok: boolean }>('/api/push/test', { endpoint: sub.endpoint }); setMsg(r.ok ? t('Test notification sent.') : t('The test notification could not be delivered.')); }
    catch (e) { setMsg(errMsg(e)); }
  }

  return (
    <div className="pushbox">
      <p className="hint">{t('Notifications')}</p>
      {support === 'ios-home-screen' && <small>{t('On iPhone: tap Share, then "Add to Home Screen", open Teamora from the new icon and switch notifications on here.')}</small>}
      {support === 'unsupported' && <small>{t('This browser cannot show notifications.')}</small>}
      {support === 'ok' && avail === false && <small>{t('Notifications are not available on this server.')}</small>}
      {support === 'ok' && avail !== false && (<>
        <div className="chips">
          {([['chat', 'Chat messages'], ['notes', 'Announcements'], ['schedule', 'New events']] as const).map(([k, label]) => (
            <label key={k} className={prefs[k] ? 'on' : ''}><input type="checkbox" checked={!!prefs[k]} onChange={() => change(k)} /> {t(label)}</label>
          ))}
        </div>
        <div className="row">
          {on ? <><button type="button" className="card" disabled={busy} onClick={turnOff}>{t('Turn off on this device')}</button><button type="button" className="card" onClick={test}>{t('Send test')}</button></>
              : <button type="button" disabled={busy || avail === null} onClick={turnOn}>{t('Turn on notifications')}</button>}
        </div>
        {on && <small className="ok">{t('Notifications are on for this device.')}</small>}
      </>)}
      {msg && <small role="status">{msg}</small>}
    </div>
  );
}
