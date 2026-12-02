import base from './cs';
import extra from './csExtra';

const cs: Record<string, string> = { ...base, ...extra };   // extra = strings that only exist in the web version

// Czech / English, like the desktop app's L.T(): the English text IS the key; a missing translation shows English.
export type Lang = 'en' | 'cs';

function initial(): Lang {
  try {
    const s = localStorage.getItem('teamora.lang');
    if (s === 'cs' || s === 'en') return s;
    return (navigator.language || '').toLowerCase().startsWith('cs') ? 'cs' : 'en';
  } catch { return 'en'; }
}

let lang: Lang = initial();
export const getLang = () => lang;
export const locale = () => (lang === 'cs' ? 'cs-CZ' : undefined);

/** Switch language: remembered in this browser, the page reloads so every screen is rebuilt. */
export function setLang(l: Lang) {
  try { localStorage.setItem('teamora.lang', l); } catch { /* private mode: still switches for this load */ }
  lang = l;
  location.reload();
}

/** Translate; {0}, {1} ... are replaced by the extra arguments. */
export function t(s: string, ...a: (string | number)[]): string {
  let r = lang === 'cs' ? (cs[s] ?? s) : s;
  a.forEach((v, i) => { r = r.split(`{${i}}`).join(String(v)); });
  return r;
}

// ---- server error messages ----
// The server answers in English. Messages with numbers inside ("The starting lineup is full (11).") are matched
// against the dictionary's templates ("... ({0}).") so they are translated too.
let templates: { re: RegExp; key: string }[] | null = null;
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function tServer(msg: string): string {
  if (lang !== 'cs') return msg;
  if (cs[msg]) return cs[msg];
  if (!templates) {
    templates = Object.keys(cs).filter(k => /\{\d\}/.test(k)).map(k => ({
      key: k,
      re: new RegExp('^' + k.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{\d\}/g, '(.+?)') + '$', 's'),
    }));
  }
  for (const { re, key } of templates) {
    const m = re.exec(msg);
    if (m) return t(key, ...m.slice(1).map(a => cs[a] ?? (cs[cap(a)] ? cs[cap(a)].toLowerCase() : a)));
  }
  return msg;
}
