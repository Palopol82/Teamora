import { useEffect, useRef, useState } from 'react';

export interface MenuItem { label: string; onClick: () => void; icon?: string; disabled?: boolean; hidden?: boolean; checked?: boolean; danger?: boolean }

/** A button that opens a small menu of related actions (a drop-down on a computer, a bottom sheet on a phone). Keeps the toolbars short and tidy. */
export default function MenuButton({ label, items, icon, className = 'card', align = 'left' }: { label: string; items: MenuItem[]; icon?: string; className?: string; align?: 'left' | 'right' }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const shown = items.filter(i => !i.hidden);
  useEffect(() => {
    if (!open) return;
    const down = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('pointerdown', down); window.addEventListener('keydown', key);
    return () => { window.removeEventListener('pointerdown', down); window.removeEventListener('keydown', key); };
  }, [open]);
  if (!shown.length) return null;
  return (
    <div className="menuwrap" ref={box}>
      <button type="button" className={className + ' menubtn' + (open ? ' open' : '')} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        {icon && <span aria-hidden="true">{icon} </span>}{label}<i className="selbtn-chev" aria-hidden="true" />
      </button>
      {open && (
        <div className={'popmenu ' + align} role="menu">
          {shown.map(i => (
            <button key={i.label} role="menuitem" className={'popitem' + (i.danger ? ' danger-text' : '')} disabled={i.disabled}
              onClick={() => { setOpen(false); i.onClick(); }}>
              <span className="popico" aria-hidden="true">{i.checked !== undefined ? (i.checked ? '✓' : '') : i.icon ?? ''}</span><span>{i.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
