import type { Player, SportInfo } from './types';

/** Sports with lines / units (floorball, hockey, American football): the roster shows lines instead of starters. */
export const lineSport = (s: SportInfo) => s.units.length > 0;
/** Sports where some players rotate (volleyball libero). */
export const rotSport = (s: SportInfo) => !!s.rotation;
/** The things a coach can put a player on: the lines, or the rotation tag. */
export const unitOptions = (s: SportInfo): string[] => (s.units.length ? s.units : s.rotation ? [s.rotation.unit] : []);

/** Tick `u`: any other unit of the same group is dropped (a player cannot be on Line 1 and Line 2 at once). */
export function toggleUnit(s: SportInfo, units: string[], u: string, on: boolean): string[] {
  if (!on) return units.filter(x => x !== u);
  const grp = s.unitGroups.find(g => g.includes(u)) ?? [u];
  return [...units.filter(x => !grp.includes(x)), u];
}

/** Libero-type players are always "in rotation"; others when the coach tagged them. */
export const inRotation = (s: SportInfo, p: Pick<Player, 'position' | 'units'>) =>
  !!s.rotation && (s.rotation.auto.includes(p.position) || p.units.includes(s.rotation.unit));

/** Sort key: the first line (in the sport's order) a player belongs to; players without a line last. */
export const lineRank = (s: SportInfo, p: Pick<Player, 'units'>) => {
  const i = Math.min(...p.units.map(u => s.units.indexOf(u)).filter(i => i >= 0), 999);
  return i;
};

/** Lines this player may be put on: goalies only the goalie lines, skaters only the others. */
export const unitsFor = (s: SportInfo, position: string) =>
  s.units.filter(u => s.goalieUnits.length === 0 || s.goalieUnits.includes(u) === s.goaliePositions.includes(position));
export const unitCount = (players: Pick<Player, 'id' | 'units'>[], u: string, exceptId?: string) =>
  players.filter(p => p.id !== exceptId && p.units.includes(u)).length;
/** A full line refuses new players (the ones already on it stay). */
export const unitFull = (s: SportInfo, players: Pick<Player, 'id' | 'units'>[], u: string, exceptId?: string) => {
  const cap = s.unitCaps[u];
  return cap != null && unitCount(players, u, exceptId) >= cap;
};
/** "Line 1 (4/5)" */
export const unitLabel = (s: SportInfo, players: Pick<Player, 'id' | 'units'>[], u: string, name: string, exceptId?: string) => {
  const cap = s.unitCaps[u];
  return cap == null ? name : `${name} (${unitCount(players, u, exceptId)}/${cap})`;
};
