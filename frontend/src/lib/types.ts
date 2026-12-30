export type SportType = 'Football' | 'Basketball' | 'Volleyball' | 'Floorball' | 'IceHockey' | 'AmericanFootball' | 'Rugby';
/** Coach = head coach (creates the team). Assistant has the same rights except members / onboarding. */
export type Role = 'Coach' | 'Assistant' | 'Player' | 'Parent';
export type Tool = 'Select' | 'Free' | 'Line' | 'Arrow' | 'Text' | 'Circle' | 'Zone';

/** x/y = spot on the full surface, hx/hy = spot in the attacking-half picture (all 0..1). */
export interface Pos { code: string; name: string; x: number; y: number; hx: number; hy: number }

/** A derived column is never typed in: 'sum' = sum of the `of` columns, 'pct' = of[0] / of[1] * 100. */
export interface Derived { col: string; op: 'sum' | 'pct' | 'wsum'; of: string[]; w?: number[] }
export interface Sheet { stats: string[]; derived: Derived[] }
export type SheetKind = 'skater' | 'goalie';

/** What a logged event adds to a player's row (by column name); null = not for that kind of player. */
export interface EventDef {
  code: string; label: string; skater: Record<string, number> | null; goalie: Record<string, number> | null;
  team: boolean;                                   // a team event needs no player (opponent score, opponent error ...)
  pts: number; opp: number;                        // points it gives us / the opponent (scoreboard)
  hidden?: boolean;                               // old event kept only for existing matches
  follows: boolean;                                // logged together with another event (assists follow a goal)
}
/** A picture of the playing surface. rect / halfRect = where the playing surface is inside the picture (0..1). */
export interface View {
  name: string; asset: string; kind: 'Full' | 'Half'; rect?: number[]; halfRect?: number[]; portrait?: boolean; defendersInBox?: boolean;
}
export interface SportInfo {
  type: SportType; name: string; starters: number; subs: null | { mode: 'free' | 'limited' | 'volleyball'; max?: number | null; maxPerSet?: number; reenter?: boolean; libero?: string };
  positions: Pos[]; lineup: string[]; units: string[];
  unitCaps: Record<string, number>;               // hard limit of players per line
  goalieUnits: string[];                           // lines only goalies may be in (all other lines: skaters only)
  extra: null | { unit: string; max: number };     // the 'Extra attacker' line (empty net)
  assist: null | { for: string[]; max: number };   // events that ask for assists, and how many
  unitGroups: string[][];                          // a player can be on only one unit of the same group
  rotation: null | { unit: string; auto: string[] };   // volleyball: the libero rotates with the players tagged with this unit
  score: 'total' | 'sets';
  goaliePositions: string[];                       // players with this MAIN position use the goalie sheet
  sheets: { skater: Sheet; goalie?: Sheet };       // goalkeepers have their own stat sheet (football, floorball, hockey)
  events: EventDef[]; views: View[];
}

export interface User { username: string; displayName: string; role: Role; teamCode: string; child: string; email: string; terms?: boolean }
export interface TeamInfo { code: string; name: string; sport: SportType; onboarded: boolean }

export interface GameStat { label: string; kind: SheetKind; values: number[] }
export interface Player {
  id: string; name: string; number: number; position: string; position2: string;
  starter: boolean; injured: boolean;
  injuredUntil: string;                             // ISO date the injury ends ('' = unknown)
  hand: '' | 'L' | 'R' | 'B';                       // dominant hand / foot / stick side
  linked: boolean;                                  // has a registered account
  me: boolean;                                      // this is the logged-in player
  units: string[]; extraOrder: number; hasPhoto: boolean;
  injury: string; goal: string; notes: string;      // injury/goal: staff + the player; notes: staff only (the server filters)
  stats: GameStat[];
}

// x/y are normalised 0..1 (relative to the picture) so drawings scale with the canvas
export interface Marker { x: number; y: number; label: string; name?: string; pos?: string; own: boolean; ball?: boolean }   // label = shirt number, pos = position code
export interface Shape {
  kind: 'Free' | 'Line' | 'Arrow' | 'Text' | 'Circle' | 'Zone';
  x1: number; y1: number; x2: number; y2: number;
  text?: string; color: string; dashed: boolean;
  pts?: number[];        // Free (pen) line: x0,y0,x1,y1,... (0..1)
  via?: number[];        // Line / Arrow: movable points between start and end: x,y,x,y,... (0..1)
  step?: number;         // animated tactics: the step (slide) this drawing belongs to; none = shown on every step
}
export interface Keyframe { id: string; time: number; note: string; shapes: Shape[]; hasFrame: boolean }
export interface Tag { id: string; time: number; type: string; playerId: string | null }
export interface VideoItem { id: string; title: string; keyframes: Keyframe[]; tags: Tag[] }
/** One step of an animated tactic: where every marker stands (same order as Tactic.markers). */
/** cx/cy: control point of the curve a marker follows from the previous step to this one (null = straight line) */
/** via: the movable points of that path (flat x,y,x,y...; null = straight line); newer than cx/cy, which only old files still use */
export interface Step { xs: number[]; ys: number[]; cx?: (number | null)[]; cy?: (number | null)[]; via?: (number[] | null)[] }
export interface Tactic {
  id: string; name: string; tag: string; view: number; stepMs: number;
  markers: Marker[]; shapes: Shape[]; steps: Step[];
}

export interface EventComment { id: number; display: string; role: Role; text: string; ts: number; mine: boolean }
export interface Rsvp { user: string; display: string; going: boolean }
export interface TeamEvent {
  id: string; title: string; kind: 'Match' | 'Training';
  startsAt: string;                 // local time "YYYY-MM-DDTHH:MM"
  location: string; notes: string; rsvps: Rsvp[]; comments: EventComment[];
  checked: boolean; attended: string[];   // attendance (staff only)
}
export type NoteKind = 'Announcement' | 'Drill' | 'Scouting';
export type Reaction = 'up' | 'down' | 'heart' | 'laugh' | 'wow';
export const REACTIONS: [Reaction, string][] = [['up', '👍'], ['down', '👎'], ['heart', '❤️'], ['laugh', '😂'], ['wow', '😮']];
export interface Note {
  id: string; kind: NoteKind; title: string; body: string; author: string; ts: number;
  pinned: boolean; reactions: Partial<Record<Reaction, string[]>>; mine: Reaction | '';
}
export interface MatchEvent { id: string; clock: number; playerId: string; type: string; outId?: string; kind?: 'sub' | 'libero'; set?: number; assistOf?: string }
/** Who is on the court right now (the server replays the substitution log). */
export interface Court { on: string[]; used: number; max: number | null; set: number; mode: 'free' | 'limited' | 'volleyball'; out: string[]; closed: string[] }
export interface Score { us: number; them: number; mode: 'total' | 'sets'; sets?: { us: number; them: number }[]; setsUs?: number; setsThem?: number }
export interface Match { id: string; name: string; ts: number; events: MatchEvent[]; court: Court | null; score: Score; emptyNet: string[] }

export interface ChatMessage {
  id: number; sender: string; role: Role; text: string; ts: number; mine: boolean; edited: number;
  replyTo: null | { id: number; sender: string; text: string };
}
export interface ChatChannel { key: 'team' | 'coaches' | 'parents'; name: string; unread: number; lastId: number; lastSender: string; lastText: string }

export interface AppState {
  staffCode?: string;
  pending?: { username: string; name: string; role: string; child: string }[];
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
