import { tServer } from './i18n';

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

// Every successful change returns the team's new revision number. Main.tsx listens here so it
// can tell "my own change" (rev + 1, nothing to reload) from "someone else changed things too".
let revListener: ((rev: number) => void) | null = null;
export const setRevListener = (f: ((rev: number) => void) | null) => { revListener = f; };

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin' };
  if (body instanceof FormData) {
    init.body = body;                                   // browser sets the multipart boundary
  } else if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  const res = await fetch(url, init);
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, tServer((json as { error?: string }).error ?? res.statusText));
  const rev = (json as { rev?: unknown }).rev;
  if (method !== 'GET' && typeof rev === 'number') revListener?.(rev);
  return json as T;
}

export const api = {
  get: <T>(url: string) => request<T>('GET', url),
  post: <T>(url: string, body?: unknown) => request<T>('POST', url, body),
  patch: <T>(url: string, body?: unknown) => request<T>('PATCH', url, body),
  put: <T>(url: string, body?: unknown) => request<T>('PUT', url, body),
  del: <T>(url: string, body?: unknown) => request<T>('DELETE', url, body),
};

export const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));
