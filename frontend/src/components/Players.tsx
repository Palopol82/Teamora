import { daysLeft } from '../lib/injury';
import { useState } from 'react';
import { AddPlayer, Games, ImportPlayers, Leaders, Lines, Members, Profile } from './PlayerDialogs';
import StatsDialog from './StatsDialog';
import ActionSheet from './ActionSheet';
import MenuButton from './MenuButton';
import { inRotation, lineRank, lineSport, rotSport, toggleUnit, unitFull, unitLabel, unitOptions, unitsFor } from '../lib/units';
import { useLongPress } from '../lib/longpress';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { askChoice, askConfirm } from '../lib/ask';
import { fmt, gamesOn, hasGoalies, kindOf, sheetOf, totals } from '../lib/stats';
import type { Player, SheetKind, TabProps } from '../lib/types';

interface Props extends TabProps { selId: string | null; setSelId: (id: string | null) => void }
type Dlg = null | 'add' | 'stats' | 'games' | 'leaders' | 'lines' | 'import' | 'members' | 'profile';

export default function Players({ state, update, isCoach, isHead, isParent, selId, setSelId }: Props) {
  const { sport, players, team } = state;
  const [dlg, setDlg] = useState<Dlg>(null);
  const [game, setGame] = useState<string | undefined>(undefined);
  const [avg, setAvg] = useState(false);
  const [menu, setMenu] = useState<Player | null>(null);          // long press / right click on a player
  const lp = useLongPress();
  const [sort, setSort] = useState<{ col: string; dir: 1 | -1 } | null>(null);   // click a column title: 1st click best/first, 2nd reverses, 3rd = default order
  const sel = players.find(p => p.id === selId) ?? null;
  const lines = lineSport(sport), rot = rotSport(sport);
  const count = players.filter(p => p.starter).length;
  const onLines = players.filter(p => p.units.length > 0).length;
  const rotCount = players.filter(p => inRotation(sport, p)).length;
  const gameCount = new Set(players.flatMap(p => p.stats.map(g => g.label))).size;
  const sorted = [...players].sort((a, b) =>
    lines ? lineRank(sport, a) - lineRank(sport, b) || a.number - b.number
    : rot ? Number(b.starter || inRotation(sport, b)) - Number(a.starter || inRotation(sport, a)) || a.number - b.number
    : Number(b.starter) - Number(a.starter) || a.number - b.number);
  /** what the "Status" column shows: lines in line sports, starter / rotation / sub otherwise */
  const status = (p: Player): { text: string; cls: string } => {
    if (p.injured) return { text: t('Injured'), cls: 'inj' };
    if (lines) return p.units.length ? { text: p.units.map(u => t(u)).join(', '), cls: 'starter' } : { text: t('No line'), cls: 'sub' };
    if (rot && sport.rotation!.auto.includes(p.position)) return { text: t('Rotation'), cls: 'rotation' };
    if (p.starter) return { text: t('Starter') + (inRotation(sport, p) ? ' · ' + t('Rotation') : ''), cls: 'starter' };
    return { text: t('Sub') + (inRotation(sport, p) ? ' · ' + t('Rotation') : ''), cls: inRotation(sport, p) ? 'rotation' : 'sub' };
  };
  const split = hasGoalies(sport);
  const open = (p: Player) => { setSelId(p.id); setDlg('profile'); };

  /** click on a column heading: numbers start with the highest value, text with A-Z; a third click returns to the normal order */
  const clickSort = (col: string, numeric: boolean) => setSort(s0 => {
    if (!s0 || s0.col !== col) return { col, dir: numeric ? -1 : 1 };
    return s0.dir === (numeric ? -1 : 1) ? { col, dir: (numeric ? 1 : -1) as 1 | -1 } : null;
  });
  const arrow = (col: string) => (sort?.col === col ? (sort.dir === 1 ? ' ▲' : ' ▼') : '');
  const aria = (col: string) => (sort?.col === col ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none') as 'ascending' | 'descending' | 'none';
  const TH = ({ col, numeric, children, className }: { col: string; numeric?: boolean; children: React.ReactNode; className?: string }) => (
    <th className={'sortable ' + (className ?? '')} role="columnheader" aria-sort={aria(col)} tabIndex={0} title={t('Click to sort')}
      onClick={() => clickSort(col, !!numeric)} onKeyDown={e => (e.key === 'Enter' || e.key === ' ') && clickSort(col, !!numeric)}>{children}{arrow(col)}</th>
  );

  function table(kind: SheetKind) {
    let rows = sorted.filter(p => kindOf(sport, p) === kind);
    if (!rows.length) return null;
    const sheet = sheetOf(sport, kind);
    const showStats = !isParent;
    if (sort) {                                         // value to compare for the chosen column
      const val = (p: Player): number | string => {
        if (sort.col === '#') return p.number;
        if (sort.col === 'name') return p.name.toLocaleLowerCase();
        if (sort.col === 'pos') return p.position;
        if (sort.col === 'status') return lines ? lineRank(sport, p) : p.injured ? 2 : p.starter ? 0 : 1;
        const g = gamesOn(p, kind);
        if (sort.col === 'gp') return g.length;
        const i = Number(sort.col.slice(5));
        return g.length ? totals(sheet, g, avg)[i] : -Infinity;           // players without games go last when sorting high-to-low
      };
      rows = [...rows].sort((a, b) => {
        const x = val(a), y = val(b);
        const c = typeof x === 'string' ? x.localeCompare(y as string) : x === y ? 0 : x < (y as number) ? -1 : 1;
        return (c * sort.dir) || a.number - b.number;
      });
    }
    return (
      <div key={kind}>
        {split && <div className="sheet-title">{t(kind === 'goalie' ? 'Goalkeepers' : 'Field players')}</div>}
        <div className="tablewrap">
          <table className="grid">
            <thead>
              <tr>
                <TH col="#" numeric>#</TH><TH col="name" className="left">{t('Player')}</TH><TH col="pos">{t('Pos')}</TH><TH col="status">{t(lines ? 'Line' : 'Status')}</TH>
                {showStats && sheet.stats.map((c, i) => <TH key={c} col={'stat:' + i} numeric>{t(c)}</TH>)}
                {showStats && <TH col="gp" numeric>{t('GP')}</TH>}
              </tr>
            </thead>
            <tbody>
              {rows.map(p => {
                const g = gamesOn(p, kind), tot = totals(sheet, g, avg);
                return (
                  <tr key={p.id} {...(isParent ? {} : lp(() => { setSelId(p.id); setMenu(p); }))} className={'pressable ' + (p.id === selId ? 'sel ' : '') + (p.me ? 'me' : '')} onClick={() => setSelId(p.id)} onDoubleClick={() => !isParent && open(p)}>
                    <td>{p.number}</td>
                    <td className="left">{p.name}{p.injured && <span className="inj" title={t('Injured')}> ✚{daysLeft(p.injuredUntil) !== null && ` ${daysLeft(p.injuredUntil)}${t('d')}`}</span>}</td>
                    <td>{p.position}{p.position2 && <small>/{p.position2}</small>}</td>
                    <td className={status(p).cls}>{status(p).text}</td>
                    {showStats && tot.map((v, i) => <td key={i}>{g.length ? fmt(v) : '-'}</td>)}
                    {showStats && <td>{g.length}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  async function toggleStarter(p: Player) {
    try { const r = await api.patch<{ player: Player }>(`/api/players/${p.id}`, { starter: !p.starter }); update(s0 => ({ ...s0, players: s0.players.map(x => (x.id === p.id ? r.player : x)) })); }
    catch (e) { alert(errMsg(e)); }
  }
  /** hold a player -> "Set line": pick one line per kind (a player cannot be on Line 1 and Line 2 at once) */
  async function setUnits(p: Player) {
    const opts = unitOptions(sport);
    if (!lines) {                                                  // rotation: just tag / untag
      const on = p.units.includes(opts[0]);
      try { const r = await api.patch<{ player: Player }>(`/api/players/${p.id}`, { units: on ? [] : [opts[0]] }); update(s0 => ({ ...s0, players: s0.players.map(x => (x.id === p.id ? r.player : x)) })); }
      catch (e) { alert(errMsg(e)); }
      return;
    }
    const mine = lines ? unitsFor(sport, p.position).filter(u => p.units.includes(u) || !unitFull(sport, state.players, u, p.id)) : opts;
    const v = await askChoice(t(lines ? 'Line' : 'Rotation'), [...(lines ? [{ value: '', label: t('No line') }] : []), ...mine.map(u => ({ value: u, label: lines ? unitLabel(sport, state.players, u, t(u), p.id) : t(u) }))], p.units[0] ?? '');
    if (v === null) return;
    const units = v === '' ? [] : toggleUnit(sport, p.units, v, rot && p.units.includes(v) ? false : true);
    try { const r = await api.patch<{ player: Player }>(`/api/players/${p.id}`, { units }); update(s0 => ({ ...s0, players: s0.players.map(x => (x.id === p.id ? r.player : x)) })); }
    catch (e) { alert(errMsg(e)); }
  }
  async function removePlayer(p: Player) {
    if (!(await askConfirm(t('Remove {0} from the roster?', p.name), { danger: true }))) return;
    try { await api.del(`/api/players/${p.id}`); update(s0 => ({ ...s0, players: s0.players.filter(x => x.id !== p.id) })); if (selId === p.id) setSelId(null); }
    catch (e) { alert(errMsg(e)); }
  }

  return (
    <div>
      {menu && (
        <ActionSheet title={`#${menu.number} ${menu.name}`} onClose={() => setMenu(null)} actions={[
          { icon: '👤', label: t('Open profile'), onClick: () => open(menu) },
          ...(isCoach ? [
            ...(lines ? [] : [{ icon: '★', label: menu.starter ? t('Make substitute') : t('Make starter'), onClick: () => toggleStarter(menu) }]),
            ...(unitOptions(sport).length ? [{ icon: '≡', label: lines ? t('Set line') : menu.units.length ? t('Take out of the rotation') : t('Put into the rotation'), onClick: () => setUnits(menu) }] : []),
            { icon: '🗑', label: t('Remove player'), danger: true, onClick: () => removePlayer(menu) },
          ] : []),
        ]} />
      )}
      {isHead && !team.onboarded && (
        <div className="panel" style={{ marginBottom: 10 }}>
          <b>{t('Welcome to Teamora!')}</b>
          <p>{t('Share the team code {0} with your players, assistants and parents. Then add or import your roster.', team.code)}</p>
          <div className="row">
            <button onClick={() => setDlg('import')}>{t('Import players')}</button>
            <button className="card" onClick={() => setDlg('add')}>{t('Add player')}</button>
            <button className="card" onClick={() => { api.post('/api/team/onboarded').catch(() => {}); update(s => ({ ...s, team: { ...s.team, onboarded: true } })); }}>{t('Got it')}</button>
          </div>
        </div>
      )}

      <div className="hint">
        {lines ? <>{t('On a line')} {onLines} / {players.length}</> : <>{t('Starting lineup')} {count} / {sport.starters}{rot && <> &nbsp;·&nbsp; {t('Rotation')} {rotCount}</>}</>} &nbsp;·&nbsp; {t('Squad')} {players.length}
        {!isParent && <> &nbsp;·&nbsp; {t('Games')} {gameCount}</>}
      </div>

      <div className="row toolbar">
        {isCoach && <>
          {!(isHead && !team.onboarded) && <button onClick={() => setDlg('add')}>{t('Add player')}</button>}
          <button onClick={() => { setGame(undefined); setDlg('stats'); }} disabled={!players.length}>{t('Add game stats')}</button>
        </>}
        {!isParent && <MenuButton label={t('Stats')} icon="📊" items={[
          { icon: '🏆', label: t('Team leaders'), onClick: () => setDlg('leaders') },
          { icon: '🗓', label: t('Games'), onClick: () => setDlg('games'), hidden: !isCoach, disabled: !gameCount },
          { label: t('Per game'), checked: avg, onClick: () => setAvg(!avg) },
        ]} />}
        {isCoach && <MenuButton label={t('Team')} icon="👥" items={[
          { icon: '👥', label: t('Team members'), onClick: () => setDlg('members') },
          { icon: '⇪', label: t('Import players'), onClick: () => setDlg('import') },
          { icon: '≡', label: t(lines ? 'Lines' : 'Rotation'), onClick: () => setDlg('lines'), hidden: !(lines || rot) },
        ]} />}
        {!isCoach && !isParent && (lines || rot) && <button className="card" onClick={() => setDlg('lines')}>{t(lines ? 'Lines' : 'Rotation')}</button>}
        {!isParent && <button className="card" disabled={!sel} onClick={() => setDlg('profile')}>{t('Player profile')}</button>}
      </div>

      {split ? (['skater', 'goalie'] as SheetKind[]).map(table) : table('skater')}
      {!players.length && <p className="hint">{isCoach ? t('Add your first player with the button above.') : t('The coach has not added any players yet.')}</p>}

      {dlg === 'add' && <AddPlayer state={state} update={update} onClose={() => setDlg(null)} />}
      {dlg === 'stats' && <StatsDialog state={state} update={update} game={game} onClose={() => setDlg(null)} />}
      {dlg === 'games' && <Games state={state} update={update} onClose={() => setDlg(null)} onEdit={l => { setGame(l); setDlg('stats'); }} />}
      {dlg === 'leaders' && <Leaders state={state} onClose={() => setDlg(null)} />}
      {dlg === 'lines' && <Lines state={state} update={update} staff={isCoach} onClose={() => setDlg(null)} />}
      {dlg === 'import' && <ImportPlayers state={state} update={update} onClose={() => setDlg(null)} />}
      {dlg === 'members' && <Members isHead={isHead} onClose={() => setDlg(null)} onRemoved={() => update(s => s)} />}
      {dlg === 'profile' && sel && <Profile state={state} update={update} player={sel} staff={isCoach} onClose={() => setDlg(null)} />}
    </div>
  );
}
