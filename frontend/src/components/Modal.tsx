import { useEffect, type ReactNode } from 'react';
import { t } from '../lib/i18n';

/** A dialog on top of the page (replaces the desktop app's pop-up forms). Esc or a click outside closes it. */
export default function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={'dialog' + (wide ? ' wide' : '')} role="dialog" aria-modal="true" aria-label={title}>
        <div className="dlg-head"><b>{title}</b><button className="card" aria-label={t('Close')} onClick={onClose}>✕</button></div>
        <div className="dlg-body">{children}</div>
      </div>
    </div>
  );
}
