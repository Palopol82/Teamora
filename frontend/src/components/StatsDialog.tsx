import { useMemo, useState } from 'react';
import Modal from './Modal';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { Select } from './Select';
import { derive, fmt, isDerived, kindOf, sheetOf } from '../lib/stats';
import { todayLabel } from '../lib/util';
import type { AppState, GameStat, Player, SheetKind } from '../lib/types';

const order = (a: Player, b: Player) => Number(b.starter) - Number(a.starter) || a.number - b.number;

/** "Add game stats": type goals, assists ... for each player; points / shots against / save % are filled in automatically.
 *  Field players and goalkeepers are on separate sheets. */
export default function StatsDialog({ state, update, onClose, game }: {
  state: AppState; update: (fn: (s: AppState) => AppState) => void; onClose: () => void; game?: string;
}) {
  const { sport, players } = state;
  const labels = useMemo(() => {
    const seen: string[] = [];
    for (const p of players) for (const g of p.stats) if (!seen.includes(g.label)) seen.push(g.label);
    return seen;
  }, [players]);

  const load = (label: string): Record<string, string[]> => {
    const out: Record<string, string[]> = {};
    for (const p of players) {
      const k = kindOf(sport, p), g = p.stats.find((x: GameStat) => x.label === label && x.kind === k);
      if (g) out[p.id] = g.values.map(v => String(v));
    }
    return out;
  };

  const [label, setLabel] = useState(game ?? '');
  const [original, setOriginal] = useState<string | undefined>(game);
  const [vals, setVals] = useState<Record<string, string[]>>(() => (game ? load(game) : {}));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const open = (l: string) => { setLabel(l); setOriginal(l || undefined); setVals(l ? load(l) : {}); };
  const set = (p: Player, i: number, v: string) =>
    setVals(m => { const row = [...(m[p.id] ?? [])]; row[i] = v; return { ...m, [p.id]: row }; });

  async function save() {
    const name = label.trim() || todayLabel();
    const entries = players.map(p => {
      const sheet = sheetOf(sport, kindOf(sport, p)), row = vals[p.id] ?? [];
      const any = sheet.stats.some((c, i) => !isDerived(sheet, c) && (row[i] ?? '') !== '');
      return { playerId: p.id, values: any ? sheet.stats.map((c, i) => (isDerived(sheet, c) ? 0 : Number(row[i]) || 0)) : null };
    });
    if (entries.every(e => e.values === null) && !original) return setErr(t('Type the stats of at least one player.'));
    setBusy(true); setErr('');
    try {
      const r = await api.post<{ players: Player[] }>('/api/games', { label: name, original, entries });
      update(s => ({ ...s, players: r.players }));
      onClose();
    } catch (e) { setErr(errMsg(e)); setBusy(false); }
  }

  const kinds: SheetKind[] = sport.sheets.goalie ? ['skater', 'goalie'] : ['skater'];
  return (
    <Modal title={original ? t('Edit game stats') : t('Add game stats')} onClose={onClose} wide>
      <div className="row">
        <input style={{ flex: 1, minWidth: 180 }} aria-label={t('Game')} placeholder={t('Name this game (e.g. vs Slavia, 12 Nov)')}
          value={label} onChange={e => setLabel(e.target.value)} />
        <Select style={{ width: 220 }} aria-label={t('Edit an existing game')} value={original ?? ''} onChange={e => open(e.target.value)}>
          <option value="">{t('New game')}</option>
          {labels.map(l => <option key={l} value={l}>{l}</option>)}
        </Select>
      </div>
      <p className="hint">{t('Type the basic numbers. Columns in grey (points, shots against, save %) are calculated automatically.')}</p>
      {kinds.map(kind => {
        const sheet = sheetOf(sport, kind);
        const rows = players.filter(p => kindOf(sport, p) === kind).sort(order);
        if (!rows.length) return null;
        return (
          <div key={kind}>
            <div className="sheet-title">{t(kind === 'goalie' ? 'Goalkeepers' : sport.sheets.goalie ? 'Field players' : 'Players')}</div>
            <div className="tablewrap" style={{ maxHeight: '38vh' }}>
              <table className="grid">
                <thead><tr><th>#</th><th className="left">{t('Player')}</th>{sheet.stats.map(c => <th key={c}>{t(c)}</th>)}</tr></thead>
                <tbody>
                  {rows.map(p => {
                    const row = vals[p.id] ?? [];
                    const shown = derive(sheet, sheet.stats.map((_, i) => (row[i] === undefined || row[i] === '' ? 0 : Number(row[i]))));
                    const any = sheet.stats.some((c, i) => !isDerived(sheet, c) && (row[i] ?? '') !== '');
                    return (
                      <tr key={p.id}>
                        <td>{p.number}</td><td className="left">{p.name}</td>
                        {sheet.stats.map((c, i) => isDerived(sheet, c)
                          ? <td key={c} className="ro">{any ? fmt(shown[i]) : ''}</td>
                          : <td key={c}><input type="number" step="any" aria-label={`${p.name} ${c}`} value={row[i] ?? ''}
                              onChange={e => set(p, i, e.target.value)} /></td>)}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
      <p className="err" role="alert">{err}</p>
      <div className="row end"><button className="card" onClick={onClose}>{t('Cancel')}</button><button disabled={busy} onClick={save}>{t('Save')}</button></div>
    </Modal>
  );
}
