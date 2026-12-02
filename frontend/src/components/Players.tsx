import { useState } from 'react';
import { AddPlayer, Games, ImportPlayers, Leaders, Lines, Members, Profile } from './PlayerDialogs';
import StatsDialog from './StatsDialog';
import { api } from '../lib/api';
import { t } from '../lib/i18n';
import { fmt, gamesOn, hasGoalies, kindOf, sheetOf, totals } from '../lib/stats';
import type { Player, SheetKind, TabProps } from '../lib/types';

interface Props extends TabProps { selId: string | null; setSelId: (id: string | null) => void }
type Dlg = null | 'add' | 'stats' | 'games' | 'leaders' | 'lines' | 'import' | 'members' | 'profile';

export default function Players({ state, update, isCoach, isHead, isParent, selId, setSelId }: Props) {
  const { sport, players, team } = state;
  const [dlg, setDlg] = useState<Dlg>(null);
  const [game, setGame] = useState<string | undefined>(undefined);
  const [avg, setAvg] = useState(false);
  const sel = players.find(p => p.id === selId) ?? null;
  const count = players.filter(p => p.starter).length;
  const gameCount = new Set(players.flatMap(p => p.stats.map(g => g.label))).size;
  const sorted = [...players].sort((a, b) => Number(b.starter) - Number(a.starter) || a.number - b.number);
  const split = hasGoalies(sport);
  const open = (p: Player) => { setSelId(p.id); setDlg('profile'); };

  function table(kind: SheetKind) {
    const rows = sorted.filter(p => kindOf(sport, p) === kind);
    if (!rows.length) return null;
    const sheet = sheetOf(sport, kind);
    const showStats = !isParent;
    return (
      <div key={kind}>
        {split && <div className="sheet-title">{t(kind === 'goalie' ? 'Goalkeepers' : 'Field players')}</div>}
        <div className="tablewrap">
          <table className="grid">
            <thead>
              <tr>
                <th>#</th><th className="left">{t('Player')}</th><th>{t('Pos')}</th><th>{t('Status')}</th>
                {showStats && sheet.stats.map(c => <th key={c}>{t(c)}</th>)}
                {showStats && <th>{t('GP')}</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map(p => {
                const g = gamesOn(p, kind), tot = totals(sheet, g, avg);
                return (
                  <tr key={p.id} className={(p.id === selId ? 'sel ' : '') + (p.me ? 'me' : '')} onClick={() => setSelId(p.id)} onDoubleClick={() => !isParent && open(p)}>
                    <td>{p.number}</td>
                    <td className="left">{p.name}{p.injured && <span className="inj" title={t('Injured')}> ✚</span>}</td>
                    <td>{p.position}{p.position2 && <small>/{p.position2}</small>}</td>
                    <td className={p.injured ? 'inj' : p.starter ? 'starter' : 'sub'}>{p.injured ? t('Injured') : p.starter ? t('Starter') : t('Sub')}</td>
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

  return (
    <div>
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
        {t('Starting lineup')} {count} / {sport.starters} &nbsp;·&nbsp; {t('Squad')} {players.length}
        {!isParent && <> &nbsp;·&nbsp; {t('Games')} {gameCount}</>}
      </div>

      <div className="row">
        {isCoach && <>
          <button onClick={() => setDlg('add')}>{t('Add player')}</button>
          <button onClick={() => { setGame(undefined); setDlg('stats'); }} disabled={!players.length}>{t('Add game stats')}</button>
          <button className="card" onClick={() => setDlg('games')} disabled={!gameCount}>{t('Games')}</button>
          <button className="card" onClick={() => setDlg('import')}>{t('Import players')}</button>
          {isHead && <button className="card" onClick={() => setDlg('members')}>{t('Team members')}</button>}
        </>}
        {!isParent && <button className="card" onClick={() => setDlg('leaders')}>{t('Team leaders')}</button>}
        {!isParent && sport.units.length > 0 && <button className="card" onClick={() => setDlg('lines')}>{t('Lines')}</button>}
        {!isParent && <button className="card" disabled={!sel} onClick={() => setDlg('profile')}>{t('Player profile')}</button>}
        {!isParent && <label><input type="checkbox" checked={avg} onChange={e => setAvg(e.target.checked)} /> {t('Per game')}</label>}
      </div>

      {split ? (['skater', 'goalie'] as SheetKind[]).map(table) : table('skater')}
      {!players.length && <p className="hint">{isCoach ? t('Add your first player with the button above.') : t('The coach has not added any players yet.')}</p>}

      {dlg === 'add' && <AddPlayer state={state} update={update} onClose={() => setDlg(null)} />}
      {dlg === 'stats' && <StatsDialog state={state} update={update} game={game} onClose={() => setDlg(null)} />}
      {dlg === 'games' && <Games state={state} update={update} onClose={() => setDlg(null)} onEdit={l => { setGame(l); setDlg('stats'); }} />}
      {dlg === 'leaders' && <Leaders state={state} onClose={() => setDlg(null)} />}
      {dlg === 'lines' && <Lines state={state} onClose={() => setDlg(null)} />}
      {dlg === 'import' && <ImportPlayers state={state} update={update} onClose={() => setDlg(null)} />}
      {dlg === 'members' && <Members onClose={() => setDlg(null)} onRemoved={() => update(s => s)} />}
      {dlg === 'profile' && sel && <Profile state={state} update={update} player={sel} staff={isCoach} onClose={() => setDlg(null)} />}
    </div>
  );
}
