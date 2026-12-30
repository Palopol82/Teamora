import { t } from '../lib/i18n';
import type { Tool } from '../lib/types';

export interface BarState { tool: Tool; color: string; dashed: boolean }
const COLORS = ['#ffd700', '#ff4d4d', '#ff9f1a', '#34d399', '#38bdf8', '#a78bfa', '#ffffff', '#111827'];
export const defaultBar: BarState = { tool: 'Select', color: '#ffd700', dashed: false };

/** Drawing toolbar shared by the tactical board and the keyframe editor. */
export default function AnnotationBar({ s, set, onUndo, onRedo, onClear }: {
  s: BarState; set: (s: BarState) => void; onUndo: () => void; onRedo: () => void; onClear: () => void;
}) {
  return (
    <div className="row toolbar annobar">
      {(['Select', 'Free', 'Line', 'Arrow', 'Circle', 'Zone', 'Text'] as Tool[]).map(x => (
        <button key={x} className={s.tool === x ? 'on' : 'card'} onClick={() => set({ ...s, tool: x })}>{t(x === 'Free' ? 'Pen' : x)}</button>
      ))}
      <label><input type="checkbox" checked={s.dashed} onChange={e => set({ ...s, dashed: e.target.checked })} /> {t('Dashed')}</label>
      <div className="swatches" role="group" aria-label={t('Pen color')}>
        {COLORS.map(c => (
          <button key={c} type="button" className={'swatch' + (s.color === c ? ' on' : '')} style={{ background: c }} aria-label={c} aria-pressed={s.color === c} onClick={() => set({ ...s, color: c })} />
        ))}
      </div>
      <button className="card" onClick={onUndo}>{t('Undo')}</button>
      <button className="card" onClick={onRedo}>{t('Redo')}</button>
      <button className="card" onClick={onClear}>{t('Clear')}</button>
    </div>
  );
}
