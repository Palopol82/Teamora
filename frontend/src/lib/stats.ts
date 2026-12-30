import type { GameStat, Player, Sheet, SheetKind, SportInfo, SportType } from './types';

/** English name of a sport (translate with t()). */
export const SPORT_NAME: Record<SportType, string> = {
  Football: 'Football', Basketball: 'Basketball', Volleyball: 'Volleyball', Floorball: 'Floorball', IceHockey: 'Ice hockey',
  AmericanFootball: 'American football', Rugby: 'Rugby',
};
export const SPORT_TYPES = Object.keys(SPORT_NAME) as SportType[];

// Stat sheets: field players and goalkeepers have SEPARATE sheets. Derived columns (points = goals + assists,
// save % = saves / shots against ...) are never typed in - this is the same formula the server applies on save.

export const isGoalie = (sport: SportInfo, p: Pick<Player, 'position'>) => sport.goaliePositions.includes(p.position);
export const kindOf = (sport: SportInfo, p: Pick<Player, 'position'>): SheetKind => (isGoalie(sport, p) ? 'goalie' : 'skater');
export const sheetOf = (sport: SportInfo, kind: SheetKind): Sheet => (kind === 'goalie' && sport.sheets.goalie ? sport.sheets.goalie : sport.sheets.skater);
export const hasGoalies = (sport: SportInfo) => !!sport.sheets.goalie;

export const isDerived = (sheet: Sheet, col: string) => sheet.derived.some(d => d.col === col);

/** Same as sports.derive() on the server: base columns as given, derived columns computed. */
export function derive(sheet: Sheet, values: (number | undefined)[]): number[] {
  const cols = sheet.stats;
  const v = cols.map((_, i) => (Number.isFinite(values[i]) ? (values[i] as number) : 0));
  for (const d of sheet.derived) {
    const a = d.of.map(c => v[cols.indexOf(c)]);
    v[cols.indexOf(d.col)] = d.op === 'sum' ? a.reduce((s, x) => s + x, 0) : d.op === 'wsum' ? a.reduce((s, x, k) => s + x * (d.w?.[k] ?? 1), 0) : a[1] ? Math.round((a[0] / a[1]) * 1000) / 10 : 0;
  }
  return v;
}

/** A player's rows on one sheet (a player whose position changed may have rows on both). */
export const gamesOn = (p: Player, kind: SheetKind) => p.stats.filter(g => g.kind === kind);

/** Totals (or averages per game) over rows of one sheet. Percentages are recomputed from the summed columns. */
export function totals(sheet: Sheet, rows: GameStat[], perGame = false): number[] {
  const sum = sheet.stats.map((_, i) => rows.reduce((s, g) => s + (g.values[i] ?? 0), 0));
  const n = perGame ? Math.max(1, rows.length) : 1;
  return derive(sheet, sum.map(x => x / n));
}

/** 12 -> "12", 2.5 -> "2.5", 33.333 -> "33.3" */
export const fmt = (d: number) => String(Math.round(d * 10) / 10);
export const isPct = (col: string) => col.endsWith('%');

/** All game labels of the team, in the order they were first saved. */
export function gameLabels(players: Player[]): string[] {
  const seen: string[] = [];
  for (const p of players) for (const g of p.stats) if (!seen.includes(g.label)) seen.push(g.label);
  return seen;
}
