// Teamora service worker: makes the app installable and keeps the static files (pictures, scripts) cached.
// It NEVER touches /api or /media, so data and videos always come live from the server.
const CACHE = 'teamora-static-v1.10.0';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/') || u.pathname.startsWith('/media/')) return;
  const immutable = u.pathname.startsWith('/_astro/') || u.pathname.startsWith('/img/');
  if (immutable) {   // hashed build files and pictures: cache first
    e.respondWith(caches.open(CACHE).then(async c => {
      const hit = await c.match(r); if (hit) return hit;
      const res = await fetch(r); if (res.ok) c.put(r, res.clone()); return res;
    }));
  } else if (r.mode === 'navigate') {   // pages: always try the network so updates show up, fall back to cache offline
    // A gateway error (Cloudflare's 502 / 530 "tunnel down" page, 503, 504 ...) is treated like "no connection":
    // the saved copy of the app opens, or the branded "Server unavailable" screen shows - never the grey error page.
    const saved = () => caches.match(r, { ignoreSearch: true }).then(h => h || offlinePage());
    e.respondWith(fetch(r).then(res => {
      if (res.status >= 502 && res.status <= 530) return saved();
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(r, copy)); }   // clone BEFORE the page starts reading the answer
      return res;
    }).catch(saved));
  }
});

// ---------- push notifications (v1.9.4) ----------
// A push must always show a notification (the browser cancels the subscription of apps that stay silent).
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = { title: 'Teamora', body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'Teamora', {
    body: d.body || '', tag: d.tag || undefined, renotify: !!d.tag, icon: '/icon-192.png', badge: '/icon-192.png', data: { tab: d.tab || '' },
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const tab = (e.notification.data && e.notification.data.tab) || '';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    for (const c of list) {
      if (c.url.indexOf('/app') >= 0 && 'focus' in c) { c.postMessage({ type: 'teamora-open', tab }); return c.focus(); }   // already open: switch its tab
    }
    return self.clients.openWindow('/app' + (tab ? '?tab=' + encodeURIComponent(tab) : ''));
  }));
});

// The screen shown when the app cannot be reached and no copy of the page is cached.
function offlinePage() {
  const html = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0b1020"><title>Teamora</title><style>
*{box-sizing:border-box}html{background:#0b1020;min-height:100%}html,body{margin:0}
body{min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:20px;background:#0b1020 radial-gradient(120% 90% at 50% 0%,#18244a 0%,#0b1020 60%) no-repeat;background-attachment:fixed;color:#e8ecf6;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.box{width:100%;max-width:380px;text-align:center;padding:34px 26px 28px;background:#121a33;border:1px solid #26335c;border-radius:20px;box-shadow:0 20px 60px #0008}
.logo{height:44px;max-width:70%;object-fit:contain;margin-bottom:18px}
.ic{width:84px;height:84px;margin:0 auto 14px;display:block;color:#7fa2ff}
h1{font-size:22px;margin:0 0 8px}p{margin:0 0 22px;color:#a9b4d3}
button{width:100%;padding:14px;border:0;border-radius:12px;font:600 16px inherit;font-family:inherit;color:#fff;background:linear-gradient(180deg,#3d72f0,#2b5bd0);cursor:pointer}
button:active{transform:translateY(1px)}small{display:block;margin-top:14px;color:#7f8bb0;min-height:1.4em}
.dot{animation:p 1.6s infinite}.dot:nth-child(2){animation-delay:.25s}.dot:nth-child(3){animation-delay:.5s}@keyframes p{50%{opacity:.25}}
</style></head><body><div class="box">
<img class="logo" src="/img/logo.png" alt="" onerror="this.style.display='none'">
<svg class="ic" viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
<path d="M8 25a34 34 0 0 1 48 0"/><path d="M15 33a23 23 0 0 1 34 0"/><path d="M23 41a12 12 0 0 1 18 0"/><circle cx="32" cy="49" r="2.6" fill="currentColor"/><path d="M10 10l44 44" stroke="#ff6b6b"/></svg>
<h1 id="h"></h1><p id="p"></p><button id="b"></button><small id="s"></small></div>
<script>
var cs=/^cs|^sk/i.test(navigator.language||'');
var T=cs?{h:'Jste offline',p:'Vaše zařízení není připojené k internetu. Zkontrolujte Wi-Fi nebo mobilní data.',h2:'Server je nedostupný',p2:'Teamora se momentálně nemůže připojit k serveru. Zkuste to prosím za chvíli.',b:'Zkusit znovu',s:'Zkouším to znovu',ok:'Zpět online…'}
:{h:"You're offline",p:'Your device is not connected to the internet. Check your Wi-Fi or mobile data.',h2:'Server unavailable',p2:'Teamora cannot reach the server right now. Please try again in a moment.',b:'Try again',s:'Retrying',ok:'Back online…'};
function show(){var off=!navigator.onLine;h.textContent=off?T.h:T.h2;p.textContent=off?T.p:T.p2;}
show();b.textContent=T.b;
function go(){s.innerHTML=T.s+' <span class="dot">.</span><span class="dot">.</span><span class="dot">.</span>';
fetch('/',{cache:'no-store'}).then(function(r){if(r.ok||r.status<500){s.textContent=T.ok;location.reload();}else fail()}).catch(fail)}
function fail(){s.textContent='';show()}
b.onclick=go;addEventListener('online',go);addEventListener('offline',show);setInterval(function(){if(navigator.onLine)go()},15000);
</script></body></html>`;
  return new Response(html, { status: 503, headers: { 'content-type': 'text/html; charset=utf-8' } });
}
