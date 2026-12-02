import { t } from '../lib/i18n';
import type { Tool } from '../lib/types';

export interface BarState { tool: Tool; color: string; dashed: boolean }
export const defaultBar: BarState = { tool: 'Select', color: '#ffd700', dashed: false };

/** Drawing toolbar shared by the tactical board and the keyframe editor. */
export default function AnnotationBar({ s, set, onUndo, onRedo, onClear }: {
  s: BarState; set: (s: BarState) => void; onUndo: () => void; onRedo: () => void; onClear: () => void;
}) {
  return (
    <div className="row">
      {(['Select', 'Line', 'Arrow', 'Circle', 'Zone', 'Text'] as Tool[]).map(x => (
        <button key={x} className={s.tool === x ? 'on' : 'card'} onClick={() => set({ ...s, tool: x })}>{t(x)}</button>
      ))}
      <label><input type="checkbox" checked={s.dashed} onChange={e => set({ ...s, dashed: e.target.checked })} /> {t('Dashed')}</label>
      <input type="color" aria-label={t('Pen color')} style={{ width: 44, padding: 0 }} value={s.color} onChange={e => set({ ...s, color: e.target.value })} />
      <button className="card" onClick={onUndo}>{t('Undo')}</button>
      <button className="card" onClick={onRedo}>{t('Redo')}</button>
      <button className="card" onClick={onClear}>{t('Clear')}</button>
    </div>
  );
}
