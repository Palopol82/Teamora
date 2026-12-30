import { useEffect, useRef, useState } from 'react';
import Modal from './Modal';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { Select } from './Select';
import { askConfirm } from '../lib/ask';
import { fmt, hasGoalies, isDerived, kindOf, sheetOf, totals } from '../lib/stats';
import { splitRow } from '../lib/util';
import { daysLeft, HAND_OPTIONS, HAND_TITLE, handKind, handText } from '../lib/injury';
import { lineSport, rotSport, toggleUnit, unitFull, unitLabel, unitOptions, unitsFor } from '../lib/units';
import type { AppState, Player, SheetKind } from '../lib/types';

type Upd = (fn: (s: AppState) => AppState) => void;
const setPlayers = (update: Upd, players: Player[]) => update(s => ({ ...s, players }));
const replaceOne = (update: Upd, p: Player) => update(s => ({ ...s, players: s.players.map(x => (x.id === p.id ? p : x)) }));

// ---------------------------------------------------------------- add player
export function AddPlayer({ state, update, onClose }: { state: AppState; update: Upd; onClose: () => void }) {
  const { sport } = state;
  const [f, setF] = useState({ name: '', number: '0', position: sport.positions[0].code, position2: '', starter: false, hand: '', units: [] as string[] });
  const [err, setErr] = useState('');
  const hk = handKind(sport.type);
  async function save() {
    if (!f.name.trim()) return setErr(t('Name is required (max 60 characters).'));
    try {
      const r = await api.post<{ player: Player; demoted: boolean }>('/api/players', { ...f, number: Number(f.number) || 0 });
      update(s => ({ ...s, players: [...s.players, r.player] }));
      if (r.demoted) alert(t('The starting lineup is full ({0}). Added as a substitute.', sport.starters));
      onClose();
    } catch (e) { setErr(errMsg(e)); }
  }
  return (
    <Modal title={t('Add player')} onClose={onClose}>
      <label className="cap" htmlFor="an">{t('Name')}</label>
      <input id="an" autoFocus value={f.name} onChange={e => setF({ ...f, name: e.target.value })} onKeyDown={e => e.key === 'Enter' && save()} />
      <label className="cap" htmlFor="ano">{t('Number')}</label>
      <input id="ano" type="number" min={0} max={99} value={f.number} onChange={e => setF({ ...f, number: e.target.value })} />
      <label className="cap" htmlFor="ap">{t('Main position')}</label>
      <Select id="ap" value={f.position} onChange={e => setF({ ...f, position: e.target.value, units: f.units.filter(u => !lineSport(sport) || unitsFor(sport, e.target.value).includes(u) || !sport.units.includes(u)) })}>
        {sport.positions.map(p => <option key={p.code} value={p.code}>{p.code} - {t(p.name)}</option>)}
      </Select>
      <label className="cap" htmlFor="ap2">{t('Secondary position (optional)')}</label>
      <Select id="ap2" value={f.position2} onChange={e => setF({ ...f, position2: e.target.value })}>
        <option value="">{t('(none)')}</option>
        {sport.positions.filter(p => p.code !== f.position).map(p => <option key={p.code} value={p.code}>{p.code} - {t(p.name)}</option>)}
      </Select>
      <label className="cap" htmlFor="ah">{t(HAND_TITLE[hk])}</label>
      <Select id="ah" value={f.hand} onChange={e => setF({ ...f, hand: e.target.value })}>
        <option value="">{t('(not set)')}</option>
        {(['L', 'R', 'B'] as const).map(h => <option key={h} value={h}>{t(HAND_OPTIONS[hk][h])}</option>)}
      </Select>
      {!lineSport(sport) && <label className="cap"><input type="checkbox" checked={f.starter} onChange={e => setF({ ...f, starter: e.target.checked })} /> {t('Part of the starting {0}', sport.starters)}</label>}
      {unitOptions(sport).length > 0 && (<>
        <label className="cap">{t(lineSport(sport) ? 'Lines' : 'Rotation')}</label>
        <div className="chips">
          {(lineSport(sport) ? unitsFor(sport, f.position) : unitOptions(sport)).map(u => {
            const full = unitFull(sport, state.players, u) && !f.units.includes(u);
            return (
              <label key={u} className={(f.units.includes(u) ? 'on' : '') + (full ? ' full' : '')} title={full ? t('{0} is full', t(u)) : undefined}>
                <input type="checkbox" hidden disabled={full} checked={f.units.includes(u)} onChange={e => setF({ ...f, units: toggleUnit(sport, f.units, u, e.target.checked) })} />{unitLabel(sport, state.players, u, t(u))}
              </label>
            );
          })}
        </div>
      </>)}
      <p className="err" role="alert">{err}</p>
      <div className="row end"><button className="card" onClick={onClose}>{t('Cancel')}</button><button onClick={save}>{t('Add player')}</button></div>
    </Modal>
  );
}

// ---------------------------------------------------------------- shrink a photo before upload
async function shrink(file: File): Promise<Blob> {
  const bmp = await createImageBitmap(file);
  const k = Math.min(1, 1800 / Math.max(bmp.width, bmp.height));
  const w = Math.max(1, Math.round(bmp.width * k)), h = Math.max(1, Math.round(bmp.height * k));
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, w, h); ctx.drawImage(bmp, 0, 0, w, h);
  return new Promise((res, rej) => c.toBlob(b => (b ? res(b) : rej(new Error(t('Could not process the picture.')))), 'image/jpeg', 0.9));
}

// ---------------------------------------------------------------- player profile
export function Profile({ state, update, player, staff, onClose }: {
  state: AppState; update: Upd; player: Player; staff: boolean; onClose: () => void;
}) {
  const { sport } = state;
  const p = state.players.find(x => x.id === player.id) ?? player;     // always the freshest copy
  const [txt, setTxt] = useState({ injury: p.injury, goal: p.goal, notes: p.notes, name: p.name, number: String(p.number), days: String(daysLeft(p.injuredUntil) ?? '') });
  const hk = handKind(sport.type);
  const left = daysLeft(p.injuredUntil);
  const [err, setErr] = useState('');
  const [bust, setBust] = useState(0);
  const file = useRef<HTMLInputElement>(null);
  const kind: SheetKind = kindOf(sport, p), sheet = sheetOf(sport, kind);
  const games = p.stats.filter(g => g.kind === kind);

  async function patch(body: Record<string, unknown>) {
    setErr('');
    try { replaceOne(update, (await api.patch<{ player: Player }>(`/api/players/${p.id}`, body)).player); }
    catch (e) { setErr(errMsg(e)); }
  }
  async function photo(f?: File) {
    if (file.current) file.current.value = '';
    if (!f) return;
    try {
      const fd = new FormData(); fd.append('photo', await shrink(f), 'photo.jpg');
      replaceOne(update, (await api.post<{ player: Player }>(`/api/players/${p.id}/photo`, fd)).player);
      setBust(Date.now());
    } catch (e) { setErr(errMsg(e)); }
  }
  async function remove() {
    if (!(await askConfirm(t('Remove {0} from the roster?', p.name), { danger: true }))) return;
    try { await api.del(`/api/players/${p.id}`); update(s => ({ ...s, players: s.players.filter(x => x.id !== p.id) })); onClose(); }
    catch (e) { setErr(errMsg(e)); }
  }
  async function clear() {
    if (!(await askConfirm(t('Delete all stats of {0}?', p.name), { danger: true }))) return;
    try { replaceOne(update, (await api.del<{ player: Player }>(`/api/players/${p.id}/stats`)).player); }
    catch (e) { setErr(errMsg(e)); }
  }
  const sum = totals(sheet, games), avg = totals(sheet, games, true);
  const canPhoto = p.hasPhoto && (staff || p.me);

  return (
    <Modal title={`#${p.number} ${p.name}`} onClose={onClose} wide>
      <div className="row top">
        <div style={{ width: 110, flex: 'none' }}>
          {canPhoto ? <img className="photo" src={`/media/photo/${p.id}?v=${bust}`} alt="" /> : <div className="photo ph">👤</div>}
          {staff && <>
            <button className="card block" onClick={() => file.current?.click()}>{t('Photo')}</button>
            <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={e => photo(e.target.files?.[0])} />
          </>}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          {staff ? (
            <>
              <div className="row">
                <input style={{ flex: 1, minWidth: 140 }} aria-label={t('Name')} value={txt.name} onChange={e => setTxt({ ...txt, name: e.target.value })}
                  onBlur={() => txt.name.trim() && txt.name !== p.name && patch({ name: txt.name })} />
                <input style={{ width: 80 }} type="number" min={0} max={99} aria-label={t('Number')} value={txt.number}
                  onChange={e => setTxt({ ...txt, number: e.target.value })} onBlur={() => Number(txt.number) !== p.number && patch({ number: Number(txt.number) || 0 })} />
              </div>
              <div className="row">
                <Select style={{ flex: 1 }} aria-label={t('Main position')} value={p.position} onChange={e => patch({ position: e.target.value })}>
                  {sport.positions.map(x => <option key={x.code} value={x.code}>{x.code} - {t(x.name)}</option>)}
                </Select>
                <Select style={{ flex: 1 }} aria-label={t('Secondary position (optional)')} value={p.position2} onChange={e => patch({ position2: e.target.value })}>
                  <option value="">{t('(none)')}</option>
                  {sport.positions.filter(x => x.code !== p.position).map(x => <option key={x.code} value={x.code}>{x.code} - {t(x.name)}</option>)}
                </Select>
              </div>
              <div className="row">
                {!lineSport(sport) && <label><input type="checkbox" checked={p.starter} onChange={e => patch({ starter: e.target.checked })} /> {t('Starter')}</label>}
                <label><input type="checkbox" checked={p.injured} onChange={e => { patch({ injured: e.target.checked }); setTxt({ ...txt, days: '' }); }} /> {t('Injured')}</label>
              </div>
              <div className="row">
                <label htmlFor="ph">{t(HAND_TITLE[hk])}</label>
                <Select id="ph" style={{ flex: 1 }} value={p.hand} onChange={e => patch({ hand: e.target.value })}>
                  <option value="">{t('(not set)')}</option>
                  {(['L', 'R', 'B'] as const).map(h => <option key={h} value={h}>{t(HAND_OPTIONS[hk][h])}</option>)}
                </Select>
              </div>
              {unitOptions(sport).length > 0 && (
                <div className="chips">
                  {(lineSport(sport) ? unitsFor(sport, p.position) : unitOptions(sport)).map(u => {
                    const full = unitFull(sport, state.players, u, p.id) && !p.units.includes(u);
                    return (
                      <label key={u} className={(p.units.includes(u) ? 'on' : '') + (full ? ' full' : '')} title={full ? t('{0} is full', t(u)) : undefined}>
                        <input type="checkbox" hidden disabled={full} checked={p.units.includes(u)}
                          onChange={e => patch({ units: toggleUnit(sport, p.units, u, e.target.checked) })} />{unitLabel(sport, state.players, u, t(u), p.id)}
                      </label>
                    );
                  })}
                </div>
              )}
            </>
          ) : (
            <p>
              {p.position}{p.position2 && ` / ${p.position2}`}{!lineSport(sport) && <> · {p.starter ? t('Starter') : t('Sub')}</>}{p.injured && <b className="inj"> · {t('Injured')}{left !== null && ` (${t('{0} days left', left)})`}</b>}
              {p.hand && <><br />{t(HAND_TITLE[hk])}: {t(handText(sport.type, p.hand))}</>}
              {p.units.length > 0 && <><br />{p.units.map(u => t(u)).join(', ')}</>}
            </p>
          )}
          {p.injured && (<>
            <label className="cap" htmlFor="pi">{t('Injury')}</label>
            {staff ? <input id="pi" value={txt.injury} maxLength={200} onChange={e => setTxt({ ...txt, injury: e.target.value })} onBlur={() => txt.injury !== p.injury && patch({ injury: txt.injury })} />
                   : <div>{p.injury || '-'}</div>}
            {staff && (<>
              <label className="cap" htmlFor="pd">{t('Injured for (days)')}</label>
              <div className="row">
                <input id="pd" type="number" min={0} max={730} style={{ width: 110 }} value={txt.days} placeholder={t('unknown')}
                  onChange={e => setTxt({ ...txt, days: e.target.value })}
                  onBlur={() => String(left ?? '') !== txt.days && patch({ injuryDays: Number(txt.days) || 0 })} />
                {left !== null && <small>{t('{0} days left', left)}</small>}
              </div>
            </>)}
            {!staff && left !== null && <small>{t('{0} days left', left)}</small>}
          </>)}
          <label className="cap" htmlFor="pg">{t('Goal for this season')}</label>
          {staff ? <input id="pg" value={txt.goal} maxLength={300} onChange={e => setTxt({ ...txt, goal: e.target.value })} onBlur={() => txt.goal !== p.goal && patch({ goal: txt.goal })} />
                 : <div>{p.goal || '-'}</div>}
          {staff && <>
            <label className="cap" htmlFor="pnotes">{t("Coach's private notes")}</label>
            <textarea id="pnotes" value={txt.notes} maxLength={3000} onChange={e => setTxt({ ...txt, notes: e.target.value })} onBlur={() => txt.notes !== p.notes && patch({ notes: txt.notes })} />
          </>}
        </div>
      </div>

      <div className="sheet-title">{t(kind === 'goalie' ? 'Goalkeeper stats' : 'Stats')}</div>
      {games.length === 0 ? <p className="hint">{t('No stats yet.')}</p> : (
        <div className="tablewrap" style={{ maxHeight: '30vh' }}>
          <table className="grid">
            <thead><tr><th className="left">{t('Game')}</th>{sheet.stats.map(c => <th key={c}>{t(c)}</th>)}</tr></thead>
            <tbody>
              {games.map(g => <tr key={g.label}><td className="left">{g.label}</td>{g.values.map((v, i) => <td key={i}>{fmt(v)}</td>)}</tr>)}
              <tr className="total"><td className="left">{t('Total')}</td>{sum.map((v, i) => <td key={i}>{fmt(v)}</td>)}</tr>
              <tr className="total"><td className="left">{t('Per game')}</td>{avg.map((v, i) => <td key={i}>{fmt(v)}</td>)}</tr>
            </tbody>
          </table>
        </div>
      )}
      <p className="err" role="alert">{err}</p>
      {staff && <div className="row end">
        <button className="card" disabled={!p.stats.length} onClick={clear}>{t('Clear stats')}</button>
        <button className="danger" onClick={remove}>{t('Remove player')}</button>
      </div>}
    </Modal>
  );
}

// ---------------------------------------------------------------- leaders
export function Leaders({ state, onClose }: { state: AppState; onClose: () => void }) {
  const { sport, players } = state;
  const kinds: SheetKind[] = hasGoalies(sport) ? ['skater', 'goalie'] : ['skater'];
  return (
    <Modal title={t('Team leaders')} onClose={onClose} wide>
      {kinds.map(kind => {
        const sheet = sheetOf(sport, kind);
        const rows = players.filter(p => p.stats.some(g => g.kind === kind));
        if (!rows.length) return null;
        const tot = new Map(rows.map(p => [p.id, totals(sheet, p.stats.filter(g => g.kind === kind))]));
        return (
          <div key={kind}>
            <div className="sheet-title">{t(kind === 'goalie' ? 'Goalkeepers' : hasGoalies(sport) ? 'Field players' : 'Players')}</div>
            <div className="evbtns" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))' }}>
              {sheet.stats.map((c, i) => {
                const worse = c === 'GA' || c === 'PIM' || c === 'TO' || c === 'Yellow' || c === 'Red';   // lower is better: not a "leader"
                const top = [...rows].filter(p => (tot.get(p.id)![i] ?? 0) > 0).sort((a, b) => tot.get(b.id)![i] - tot.get(a.id)![i]).slice(0, 3);
                if (worse || !top.length) return null;
                return (
                  <div key={c} className="note-card">
                    <b>{t(c)}</b>{isDerived(sheet, c) && <small> ({t('auto')})</small>}
                    {top.map(p => <div key={p.id}>{p.name} <b style={{ float: 'right' }}>{fmt(tot.get(p.id)![i])}</b></div>)}
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
      {!players.some(p => p.stats.length) && <p className="hint">{t('No stats yet.')}</p>}
    </Modal>
  );
}

// ---------------------------------------------------------------- games list (edit / delete)
export function Games({ state, update, onEdit, onClose }: { state: AppState; update: Upd; onEdit: (label: string) => void; onClose: () => void }) {
  const labels: string[] = [];
  for (const p of state.players) for (const g of p.stats) if (!labels.includes(g.label)) labels.push(g.label);
  async function del(l: string) {
    if (!(await askConfirm(t('Delete the game "{0}" for all players?', l), { danger: true }))) return;
    try { setPlayers(update, (await api.del<{ players: Player[] }>(`/api/games?label=${encodeURIComponent(l)}`)).players); }
    catch (e) { alert(errMsg(e)); }
  }
  return (
    <Modal title={t('Games')} onClose={onClose}>
      {labels.length === 0 && <p className="hint">{t('No stats yet.')}</p>}
      <ul className="list">
        {labels.map(l => (
          <li key={l} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <span style={{ flex: 1 }}>{l}</span>
            <button className="card" onClick={() => { onClose(); onEdit(l); }}>{t('Edit')}</button>
            <button className="danger" onClick={() => del(l)}>{t('Delete')}</button>
          </li>
        ))}
      </ul>
    </Modal>
  );
}

// ---------------------------------------------------------------- lines (floorball / hockey)
export function Lines({ state, update, staff, onClose }: { state: AppState; update: Upd; staff: boolean; onClose: () => void }) {
  const { sport, players } = state;
  const rot = rotSport(sport) && !lineSport(sport);
  const inRot = (p: Player) => p.units.includes(sport.rotation!.unit) || sport.rotation!.auto.includes(p.position);
  async function moveExtra(list: Player[], i: number, d: number) {
    const ids = list.map(p => p.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    try { const r = await api.post<{ players: Player[] }>('/api/extra-order', { ids }); setPlayers(update, r.players); }
    catch (e) { alert(errMsg(e)); }
  }
  return (
    <Modal title={t(rot ? 'Rotation' : 'Lines')} onClose={onClose} wide>
      {rot ? (
        <div className="note-card">
          <b>{t(sport.rotation!.unit)}</b>
          {players.filter(inRot).sort((a, b) => a.number - b.number).map(p => <div key={p.id}>#{p.number} {p.name} <small>{p.position}{sport.rotation!.auto.includes(p.position) ? ` · ${t('rotates in')}` : ''}</small></div>)}
        </div>
      ) : (
        <div className="linegrid">
          {sport.units.map(u => {
            const isExtra = sport.extra?.unit === u;
            const list = players.filter(p => p.units.includes(u)).sort(isExtra ? (a, b) => a.extraOrder - b.extraOrder : (a, b) => a.number - b.number);
            return (
              <div key={u} className="note-card">
                <b>{unitLabel(sport, players, u, t(u))}</b>
                {list.map((p, i) => (
                  <div key={p.id} className="row" style={{ alignItems: 'center', gap: 6 }}>
                    <span style={{ flex: 1 }}>{isExtra && <b>{i + 1}. </b>}#{p.number} {p.name} <small>{p.position}</small></span>
                    {isExtra && staff && (<>
                      <button className="card mini" aria-label={t('Move up')} disabled={i === 0} onClick={() => moveExtra(list, i, -1)}>↑</button>
                      <button className="card mini" aria-label={t('Move down')} disabled={i === list.length - 1} onClick={() => moveExtra(list, i, 1)}>↓</button>
                    </>)}
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      )}
      <p className="hint">{t(rot ? 'The libero only swaps with the players in the rotation. Tag them in their profile (click the player).' : 'Put a player on a line in his profile (click the player). A player can be on one line of each kind only.')}</p>
    </Modal>
  );
}

// ---------------------------------------------------------------- roster import (CSV / pasted from Excel)
export function ImportPlayers({ state, update, onClose }: { state: AppState; update: Upd; onClose: () => void }) {
  const [text, setText] = useState('');
  const [msg, setMsg] = useState('');
  const rows = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean).map(splitRow);
  const isHead = rows[0] && rows[0].some(c => /^(name|jm[eé]no|number|č[ií]slo|#)$/i.test(c));
  // columns: number; name; position   (a header line is skipped; "name; number; position" order is detected)
  const parsed = (isHead ? rows.slice(1) : rows).map(r => {
    const numFirst = /^\d+$/.test(r[0] ?? '');
    return numFirst ? { number: Number(r[0]), name: r[1] ?? '', position: r[2] ?? '' } : { name: r[0] ?? '', number: Number(r[1]) || 0, position: r[2] ?? '' };
  }).filter(r => r.name);

  async function pick(f?: File) { if (f) setText(await f.text()); }
  async function go() {
    try {
      const r = await api.post<{ added: number; skipped: number; players: Player[] }>('/api/players/bulk', { rows: parsed });
      setPlayers(update, r.players);
      setMsg(t('Added {0} player(s)', r.added) + (r.skipped ? t(', skipped {0} duplicate(s).', r.skipped) : '.'));
      setText('');
    } catch (e) { setMsg(errMsg(e)); }
  }
  return (
    <Modal title={t('Import players')} onClose={onClose}>
      <p className="hint">{t('One player per line: number, name, position. Copy the rows from Excel and paste them here, or open a CSV file.')}</p>
      <textarea style={{ minHeight: 160 }} aria-label={t('Players')} value={text} onChange={e => setText(e.target.value)} placeholder={'7;Jan Novák;C\n12;Petr Svoboda;G'} />
      <div className="row">
        <label className="card" style={{ padding: '8px 13px', cursor: 'pointer' }}>{t('Open CSV file')}
          <input type="file" accept=".csv,.txt,text/csv,text/plain" hidden onChange={e => pick(e.target.files?.[0])} /></label>
        <span style={{ flex: 1 }} />
        <small>{t('{0} player(s) found', parsed.length)}</small>
      </div>
      <p className="ok" role="status">{msg}</p>
      <div className="row end"><button className="card" onClick={onClose}>{t('Close')}</button><button disabled={!parsed.length} onClick={go}>{t('Import players')}</button></div>
    </Modal>
  );
}

// ---------------------------------------------------------------- members (staff: reset password, head coach: remove)
interface Member { username: string; displayName: string; role: string; child: string; canReset: boolean }
export function Members({ isHead, onClose, onRemoved }: { isHead: boolean; onClose: () => void; onRemoved: () => void }) {
  const [list, setList] = useState<Member[] | null>(null);
  const [sel, setSel] = useState<string[]>([]);
  const [err, setErr] = useState('');
  const [temp, setTemp] = useState<{ username: string; password: string } | null>(null);
  useEffect(() => { api.get<{ members: Member[] }>('/api/members').then(r => setList(r.members)).catch(e => setErr(errMsg(e))); }, []);
  async function remove() {
    if (!sel.length || !(await askConfirm(t('Remove {0} member(s) from the team? They will have to register again.', sel.length), { danger: true }))) return;
    try {
      await api.del('/api/members', { usernames: sel });
      setList(l => (l ?? []).filter(m => !sel.includes(m.username))); setSel([]); onRemoved();
    } catch (e) { setErr(errMsg(e)); }
  }
  async function reset(m: Member) {
    if (!(await askConfirm(t('Reset the password of {0}? They will be logged out and need the new temporary password.', m.displayName), { danger: true }))) return;
    try { setTemp(await api.post<{ username: string; password: string }>(`/api/members/${encodeURIComponent(m.username)}/reset-password`)); setErr(''); }
    catch (e) { setErr(errMsg(e)); }
  }
  return (
    <Modal title={t('Team members')} onClose={onClose}>
      {!list && !err && <p>{t('Loading…')}</p>}
      {list && list.length === 0 && <p className="hint">{t('Nobody has joined with the team code yet.')}</p>}
      {temp && (
        <div className="panel" role="status">
          {t('New temporary password for {0}:', temp.username)} <b className="mono" style={{ fontSize: 18, letterSpacing: 1 }}>{temp.password}</b>
          <br /><small>{t('Tell it to the person (it is shown only now). After logging in they can change it under "Account".')}</small>
        </div>
      )}
      <ul className="list">
        {(list ?? []).map(m => (
          <li key={m.username} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {isHead && <input type="checkbox" aria-label={m.displayName} checked={sel.includes(m.username)} onChange={e => setSel(e.target.checked ? [...sel, m.username] : sel.filter(x => x !== m.username))} />}
            <span style={{ flex: 1 }}>{m.displayName} <small>({m.username})</small><br /><small>{t(m.role)}{m.child && ` · ${m.child}`}</small></span>
            {m.canReset && <button className="card" onClick={() => reset(m)}>{t('Reset password')}</button>}
          </li>
        ))}
      </ul>
      <p className="err" role="alert">{err}</p>
      <div className="row end"><button className="card" onClick={onClose}>{t('Close')}</button>{isHead && <button className="danger" disabled={!sel.length} onClick={remove}>{t('Remove selected')}</button>}</div>
    </Modal>
  );
}
