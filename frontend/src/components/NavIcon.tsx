/** Small line icons for the tabs (no extra files, they take the text colour). */
const PATHS: Record<string, string> = {
  'Roster & stats': 'M16 11a3 3 0 1 0-3-3 3 3 0 0 0 3 3zM8 11a3 3 0 1 0-3-3 3 3 0 0 0 3 3zM8 13c-2.7 0-6 1.3-6 4v2h12v-2c0-2.7-3.3-4-6-4zM16 13c-.4 0-.8 0-1.2.1 1.2.9 2.2 2.1 2.2 3.9v2h5v-2c0-2.7-3.3-4-6-4z',
  'Videos': 'M4 5h11a2 2 0 0 1 2 2v2.5l4-2.5v10l-4-2.5V17a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z',
  'Tactics': 'M3 4h18v16H3zM12 4v16M3 12h5M16 12h5M12 9.500a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z',
  'Live match': 'M12 5a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 9v4.5l3 1.500M9 2h6',
  'Schedule': 'M5 4h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM3 9h18M8 2v4M16 2v4',
  'Notes': 'M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h8',
  'Team chat': 'M4 4h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-8l-5 4v-4H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z',
};
export default function NavIcon({ name }: { name: string }) {
  return (
    <svg className="navicon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name] ?? ''} />
    </svg>
  );
}
