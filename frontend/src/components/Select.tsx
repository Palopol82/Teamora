import { Children, isValidElement, type ChangeEvent, type CSSProperties, type ReactNode } from 'react';
import { askChoice, askDateTime } from '../lib/ask';
import { t } from '../lib/i18n';


const text = (n: ReactNode): string => Children.toArray(n).map(c => (typeof c === 'string' || typeof c === 'number' ? String(c) : isValidElement(c) ? text((c.props as { children?: ReactNode }).children) : '')).join('');
function options(children: ReactNode): { value: string; label: string; disabled: boolean }[] {
  const out: { value: string; label: string; disabled: boolean }[] = [];
  const walk = (n: ReactNode) => Children.forEach(n, c => {
    if (!isValidElement(c)) return;
    const p = c.props as { value?: string | number; children?: ReactNode; disabled?: boolean };
    if (c.type === 'option') { const label = text(p.children); out.push({ value: p.value === undefined ? label : String(p.value), label, disabled: !!p.disabled }); }
    else walk(p.children);
  });
  walk(children);
  return out;
}

interface SelectProps {
  id?: string; value: string | number; onChange?: (e: ChangeEvent<HTMLSelectElement>) => void; disabled?: boolean;
  children?: ReactNode; style?: CSSProperties; className?: string; 'aria-label'?: string; title?: string;
}

/** Looks the same on every device: a button that opens a roomy in-app list (instead of the browser's own dropdown). Same props as <select>. */
export function Select({ children, onChange, value, disabled, style, className, id, title, ...rest }: SelectProps) {
  const label = rest['aria-label'];
  const opts = options(children);
  const cur = opts.find(o => o.value === String(value));
  const open = async () => {
    const v = await askChoice(label || (id && document.querySelector(`label[for="${id}"]`)?.textContent) || t('Choose'), opts.filter(o => !o.disabled).map(o => ({ value: o.value, label: o.label || '—' })), String(value));
    if (v !== null && v !== String(value)) onChange?.({ target: { value: v }, currentTarget: { value: v } } as unknown as ChangeEvent<HTMLSelectElement>);
  };
  return (
    <button type="button" id={id} className={'selbtn ' + (className ?? '')} style={style} disabled={disabled} aria-label={label} aria-haspopup="listbox" title={title} onClick={open}>
      <span>{cur?.label || '—'}</span><i className="selbtn-chev" aria-hidden="true" />
    </button>
  );
}

/** A button that opens an in-app calendar + time list on every device. value looks like 2026-12-18T18:00 */
export function DateTimeField({ id, value, onChange }: { id?: string; value: string; onChange: (v: string) => void }) {
  const shown = value ? new Date(value).toLocaleString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : t('Pick date and time');
  return (
    <button type="button" id={id} className="selbtn" onClick={async () => { const v = await askDateTime(t('Date & time'), value); if (v) onChange(v); }}>
      <span>{shown}</span><i className="selbtn-chev" aria-hidden="true" />
    </button>
  );
}
