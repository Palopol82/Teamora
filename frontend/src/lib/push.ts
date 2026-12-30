import { api } from './api';

// Web Push on this device: asks the browser for permission, subscribes, and tells the server where to send notifications.

export type Prefs = { chat: number; notes: number; schedule: number };
export const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
export const isStandalone = () => (window.matchMedia?.('(display-mode: standalone)').matches ?? false) || (navigator as unknown as { standalone?: boolean }).standalone === true;

/** 'ok' = can be switched on here; otherwise the reason why not. */
export function pushSupport(): 'ok' | 'unsupported' | 'ios-home-screen' {
  if (isIOS() && !isStandalone()) return 'ios-home-screen';              // iPhone: only the app added to the Home Screen can receive notifications
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window ? 'ok' : 'unsupported';
}

const key = (b64: string) => {
  const pad = '='.repeat((4 - (b64.length % 4)) % 4), raw = atob((b64 + pad).replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
};

/** The worker may never become ready (not registered, or no secure connection): never wait for it forever. */
const readyReg = (ms = 2500): Promise<ServiceWorkerRegistration | null> =>
  'serviceWorker' in navigator ? Promise.race([navigator.serviceWorker.ready, new Promise<null>(r => setTimeout(() => r(null), ms))]) : Promise.resolve(null);

export async function currentSubscription(): Promise<PushSubscription | null> {
  try { const reg = await readyReg(); return reg ? await reg.pushManager.getSubscription() : null; } catch { return null; }
}

/** Ask permission, subscribe and register on the server. Returns an error text, or '' when it worked. */
export async function enablePush(prefs: Prefs): Promise<string> {
  const info = await api.get<{ enabled: boolean; key: string }>('/api/push/key');
  if (!info.enabled) return 'unavailable';
  const perm = await Notification.requestPermission();
  if (perm !== 'granted') return 'denied';
  const reg = await readyReg(8000);
  if (!reg) return 'unavailable';
  let sub = await reg.pushManager.getSubscription();
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key(info.key) });
  await api.post('/api/push/subscribe', { ...sub.toJSON(), prefs });
  return '';
}

export async function disablePush(): Promise<void> {
  const sub = await currentSubscription();
  if (!sub) return;
  await api.post('/api/push/unsubscribe', { endpoint: sub.endpoint }).catch(() => {});
  await sub.unsubscribe().catch(() => {});
}
/** On log out: this device must stop getting this person's notifications. */
export async function dropPushForLogout(): Promise<void> {
  try { await disablePush(); } catch { /* best effort */ }
}
