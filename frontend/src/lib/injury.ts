import type { Player, SportType } from './types';

/** Whole days until the injury ends (counted from today; 0 = ends today). null = no end date given. */
export function daysLeft(until: string, now = new Date()): number | null {
  if (!until) return null;
  const [y, m, d] = until.split('-').map(Number);
  const end = new Date(y, m - 1, d).getTime(), today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.max(0, Math.round((end - today) / 86400000));
}
export const isoPlus = (days: number, now = new Date()) => {
  const x = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
};

/** Players that are (still) injured on the given day (ISO date). Without an end date the injury counts for every upcoming day. */
export function injuredOn(players: Player[], iso: string): Player[] {
  return players.filter(p => p.injured && (!p.injuredUntil || p.injuredUntil >= iso));
}

/** The label of the "dominant side" field depends on the sport. */
export function handKind(s: SportType): 'foot' | 'hand' | 'stick' {
  return s === 'Football' || s === 'Rugby' ? 'foot' : s === 'Basketball' || s === 'Volleyball' || s === 'AmericanFootball' ? 'hand' : 'stick';
}
export const HAND_TITLE = { foot: 'Strong foot', hand: 'Dominant hand', stick: 'Shoots' } as const;
export const HAND_OPTIONS = {
  foot: { L: 'Left-footed', R: 'Right-footed', B: 'Both feet' },
  hand: { L: 'Left-handed', R: 'Right-handed', B: 'Both hands' },
  stick: { L: 'Shoots left', R: 'Shoots right', B: 'Both sides' },
} as const;
export function handText(s: SportType, h: string): string {
  return h === 'L' || h === 'R' || h === 'B' ? HAND_OPTIONS[handKind(s)][h] : '';
}
