/** Keeps the page usable while the on-screen keyboard is open (phones / tablets).
 *  --vvh / --vvt = height / top of the part of the page that is really visible (the keyboard is not part of it); pop-ups and the chat are sized with them.
 *  A field that gets focus is scrolled into view once the keyboard has slid up. */
let started = false;
export function initViewport() {
  if (started || typeof window === 'undefined') return;
  started = true;
  const root = document.documentElement;
  const vv = window.visualViewport;
  const apply = () => {
    root.style.setProperty('--vvh', `${vv ? vv.height : window.innerHeight}px`);
    root.style.setProperty('--vvt', `${vv ? vv.offsetTop : 0}px`);
    window.dispatchEvent(new Event('teamora:viewport'));
  };
  apply();
  vv?.addEventListener('resize', apply);
  vv?.addEventListener('scroll', apply);
  window.addEventListener('resize', apply);
  document.addEventListener('focusin', e => {
    const el = e.target as HTMLElement | null;
    if (!el || !/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || (el as HTMLInputElement).type === 'checkbox' || (el as HTMLInputElement).type === 'radio') return;
    for (const ms of [120, 380, 700]) setTimeout(() => { if (document.activeElement === el) el.scrollIntoView({ block: 'center', behavior: 'smooth' }); }, ms);
  });
}
