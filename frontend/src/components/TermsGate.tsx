import { useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';

/** Accounts made before the terms existed (or before they changed) accept them once. */
export default function TermsGate() {
  const [done, setDone] = useState(false);
  const [err, setErr] = useState('');
  if (done) return null;
  return (
    <div className="gate" role="dialog" aria-modal="true">
      <div>
        <p>{t('I accept the terms and the privacy policy. I am at least 15, or my parent or guardian agrees.')}</p>
        <p><a href="/terms/" target="_blank">{t('Terms')}</a> <a href="/privacy/" target="_blank">{t('Privacy policy')}</a></p>
        <p className="err" role="alert">{err}</p>
        <button className="block" onClick={() => api.post('/api/terms', {}).then(() => setDone(true)).catch(e => setErr(errMsg(e)))}>{t('I agree')}</button>
      </div>
    </div>
  );
}
