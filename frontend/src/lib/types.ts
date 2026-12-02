export type SportType = 'Football' | 'Basketball' | 'Volleyball' | 'Floorball' | 'IceHockey';
/** Coach = head coach (creates the team). Assistant has the same rights except members / onboarding. */
export type Role = 'Coach' | 'Assistant' | 'Player' | 'Parent';
export type Tool = 'Select' | 'Line' | 'Arrow' | 'Text' | 'Circle' | 'Zone';

/** x/y = spot on the full surface, hx/hy = spot in the attacking-half picture (all 0..1). */
export interface Pos { code: string; name: string; x: number; y: number; hx: number; hy: number }

/** A derived column is never typed in: 'sum' = sum of the `of` columns, 'pct' = of[0] / of[1] * 100. */
export interface Derived { col: string; op: 'sum' | 'pct'; of: string[] }
export interface Sheet { stats: string[]; derived: Derived[] }
export type SheetKind = 'skater' | 'goalie';

/** What a logged event adds to a player's row (by column name); null = not for that kind of player. */
export interface EventDef { code: string; label: string; skater: Record<string, number> | null; goalie: Record<string, number> | null }
/** A picture of the playing surface. rect / halfRect = where the playing surface is inside the picture (0..1). */
export interface View {
  name: string; asset: string; kind: 'Full' | 'Half'; rect?: number[]; halfRect?: number[]; portrait?: boolean; defendersInBox?: boolean;
}
export interface SportInfo {
  type: SportType; name: string; starters: number; positions: Pos[]; lineup: string[]; units: string[];
  goaliePositions: string[];                       // players with this MAIN position use the goalie sheet
  sheets: { skater: Sheet; goalie?: Sheet };       // goalkeepers have their own stat sheet (football, floorball, hockey)
  events: EventDef[]; views: View[];
}

export interface User { username: string; displayName: string; role: Role; teamCode: string; child: string }
export interface TeamInfo { code: string; name: string; sport: SportType; onboarded: boolean }

export interface GameStat { label: string; kind: SheetKind; values: number[] }
export interface Player {
  id: string; name: string; number: number; position: string; position2: string;
  starter: boolean; injured: boolean;
  linked: boolean;                                  // has a registered account
  me: boolean;                                      // this is the logged-in player
  units: string[]; hasPhoto: boolean;
  injury: string; goal: string; notes: string;      // injury/goal: staff + the player; notes: staff only (the server filters)
  stats: GameStat[];
}

// x/y are normalised 0..1 (relative to the picture) so drawings scale with the canvas
export interface Marker { x: number; y: number; label: string; name?: string; own: boolean; ball?: boolean }
export interface Shape {
  kind: 'Line' | 'Arrow' | 'Text' | 'Circle' | 'Zone';
  x1: number; y1: number; x2: number; y2: number;
  text?: string; color: string; dashed: boolean;
}
export interface Keyframe { id: string; time: number; note: string; shapes: Shape[]; hasFrame: boolean }
export interface Tag { id: string; time: number; type: string; playerId: string | null }
export interface VideoItem { id: string; title: string; keyframes: Keyframe[]; tags: Tag[] }
/** One step of an animated tactic: where every marker stands (same order as Tactic.markers). */
export interface Step { xs: number[]; ys: number[] }
export interface Tactic {
  id: string; name: string; tag: string; view: number; stepMs: number;
  markers: Marker[]; shapes: Shape[]; steps: Step[];
}

export interface Rsvp { user: string; display: string; going: boolean }
export interface TeamEvent {
  id: string; title: string; kind: 'Match' | 'Training';
  startsAt: string;                 // local time "YYYY-MM-DDTHH:MM"
  location: string; notes: string; rsvps: Rsvp[];
  checked: boolean; attended: string[];   // attendance (staff only)
}
export type NoteKind = 'Announcement' | 'Drill' | 'Scouting';
export interface Note { id: string; kind: NoteKind; title: string; body: string; author: string; ts: number }
export interface MatchEvent { id: string; clock: number; playerId: string; type: string }
export interface Match { id: string; name: string; ts: number; events: MatchEvent[] }

export interface ChatMessage { id: number; sender: string; role: Role; text: string; ts: number }
export interface ChatChannel { key: 'team' | 'coaches' | 'parents'; name: string; unread: number; lastId: number; lastSender: string; lastText: string }

export interface AppState {
  rev: number;                      // team revision - changes whenever anything is edited
  user: User; team: TeamInfo; sport: SportInfo;
  players: Player[]; videos: VideoItem[]; tactics: Tactic[]; events: TeamEvent[]; notes: Note[];
  match: Match | null;              // the open live match (staff only)
}

/** Props every tab receives. `update` applies a change to the in-memory copy of the server state. */
export interface TabProps {
  state: AppState;
  update: (fn: (s: AppState) => AppState) => void;
  isCoach: boolean;                 // staff = Coach or Assistant (the server enforces this too)
  isHead: boolean;                  // the head coach
  isParent: boolean;
}

export const findPos = (sport: SportInfo, code: string) => sport.positions.find(p => p.code === code);
export const isStaffRole = (r: Role) => r === 'Coach' || r === 'Assistant';
