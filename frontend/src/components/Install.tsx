import { useEffect, useState } from 'react';
import { t } from '../lib/i18n';

/** "Add to home screen": Android/Chrome gets a real install button, iPhone gets the Share -> Add to Home Screen hint. */
export default function Install() {
  const [ev, setEv] = useState<any>(null);
  const [help, setHelp] = useState(false);
  const standalone = typeof window !== 'undefined' &&
    (window.matchMedia('(display-mode: standalone)').matches || (navigator as any).standalone === true);
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const phone = window.matchMedia('(pointer: coarse)').matches;
  useEffect(() => {
    const on = (e: Event) => { e.preventDefault(); setEv(e); };
    window.addEventListener('beforeinstallprompt', on);
    return () => window.removeEventListener('beforeinstallprompt', on);
  }, []);
  if (standalone || !phone) return null;
  return (
    <>
      <button className="card block" onClick={() => (ev ? ev.prompt().then(() => setEv(null)) : setHelp(h => !h))}>{t('Add to home screen')}</button>
      {help && <small className="installhelp">{ios
        ? t('In Safari tap the Share button, then "Add to Home Screen".')
        : t('Open the browser menu (⋮) and choose "Add to Home screen" or "Install app".')}</small>}
    </>
  );
}
