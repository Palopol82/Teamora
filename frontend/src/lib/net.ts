import { useEffect, useState } from 'react';

// "Is the server reachable right now?" - set by every request (api.ts) and by the polling in Main.
let offline = false;
const subs = new Set<() => void>();
export const isOffline = () => offline;
export function setOnline(ok: boolean) {
  if (offline === !ok) return;
  offline = !ok;
  subs.forEach(f => f());
}
export function useOffline(): boolean {
  const [v, set] = useState(offline);
  useEffect(() => { const f = () => set(offline); subs.add(f); f(); return () => { subs.delete(f); }; }, []);
  return v;
}
