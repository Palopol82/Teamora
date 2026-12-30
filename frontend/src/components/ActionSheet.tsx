import { useEffect, type ReactNode } from 'react';
import { t } from '../lib/i18n';

export interface SheetAction { label: string; onClick: () => void; danger?: boolean; icon?: string; hidden?: boolean }

/** A small menu that slides up from the bottom on a phone (centered on a computer): "what do you want to do with this?"
 *  `top` = optional extra content above the actions (a message preview, a row of emoji ...). */
export default function ActionSheet({ title, actions, onClose, top }: { title: string; actions: SheetAction[]; onClose: () => void; top?: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <div className="overlay sheet-bg" onPointerDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title}>
        {title && <div className="sheet-title-line">{title}</div>}
        {top}
        {actions.filter(a => !a.hidden).map(a => (
          <button key={a.label} className={(a.danger ? 'danger' : 'card') + ' sheet-act'} onClick={() => { onClose(); a.onClick(); }}>
            {a.icon && <span className="sheet-ico" aria-hidden="true">{a.icon}</span>}<span>{a.label}</span>
          </button>
        ))}
        <button className="sheet-cancel" onClick={onClose}>{t('Cancel')}</button>
      </div>
    </div>
  );
}
