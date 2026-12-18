/* Þjónustuþráður (service worker) mælaborðsins.
 *
 * Gerir mælaborðið að forriti sem má setja upp á tölvu (Edge/Chrome → „Setja upp“):
 *  - Þegar forritið er opnað er alltaf reynt fyrst að sækja nýjustu síðu og gögn af netinu.
 *  - Allt sem sótt er geymist í skyndiminni tölvunnar, svo forritið virkar án nettengingar
 *    og sýnir þá síðustu gögn sem sótt voru.
 *  - Gögnin sjálf uppfærast daglega í GitHub-verkferlinu „innsofnun“ (06:17 UTC).
 *
 * Hækkið VERSION ef breyta þarf skyndiminninu sjálfu (t.d. nýjum CDN-slóðum).
 */
const VERSION = 'v1';
const CACHE = 'nit-' + VERSION;
const TILES = 'nit-kortaflisar';
const MAX_TILES = 400;          // aðeins flísar sem hafa sést, ekki niðurhal á heilu korti
const NET_TIMEOUT_MS = 8000;    // eftir það er vistað afrit sýnt (og netsvarið vistað þegar það berst)

const SHELL = [
  './',
  'merki.png',
  'manifest.webmanifest',
  'app/ikon-192.png',
  'app/ikon-512.png',
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css',
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js',
  'https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js',
  'https://fonts.googleapis.com/css2?family=Raleway:wght@600;700;800&family=Nunito:wght@400;600;700;800&display=swap',
];
const DATA = [
  'data/dashboard.json',
  'data/vegakort.json',
  'data/ferdaleidir.json',
  'data/framkvaemdasjodur.json',
];
const CORS_HOSTS = ['cdnjs.cloudflare.com', 'fonts.googleapis.com', 'fonts.gstatic.com'];

const abs = p => new URL(p, self.registration.scope).href;

// Vistar svar með tímastimpli svo síðan geti sagt hvenær gögnin voru sótt.
async function put(cache, key, res) {
  if (!res || !(res.ok || res.type === 'opaque')) return res;
  if (res.type === 'opaque') { await cache.put(key, res.clone()); return res; }
  const h = new Headers(res.headers);
  h.set('x-nit-fetched', new Date().toISOString());
  const body = await res.clone().blob();
  await cache.put(key, new Response(body, { status: res.status, statusText: res.statusText, headers: h }));
  return res;
}

async function fromCache(key, offline) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(key, { ignoreSearch: true });
  if (!hit) return null;
  if (!offline) return hit;
  const h = new Headers(hit.headers);
  h.set('x-nit-offline', '1');
  return new Response(await hit.blob(), { status: hit.status, statusText: hit.statusText, headers: h });
}

// Netið fyrst; vistað afrit ef netið bregst eða svarar ekki í tæka tíð.
async function networkFirst(event, key) {
  const cache = await caches.open(CACHE);
  const net = fetch(event.request).then(res => put(cache, key, res));
  event.waitUntil(net.catch(() => {}));
  try {
    const res = await Promise.race([
      net,
      new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), NET_TIMEOUT_MS)),
    ]);
    if (res.ok) return res;
    throw new Error('HTTP ' + res.status);
  } catch (e) {
    const hit = await fromCache(key, true);
    if (hit) return hit;
    return net; // ekkert afrit til: skila því sem netið gefur (eða villunni)
  }
}

async function cacheFirst(event, cacheName, limit) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(event.request);
  if (hit) return hit;
  const res = await fetch(event.request);
  if (res.ok || res.type === 'opaque') {
    await cache.put(event.request, res.clone());
    if (limit) {
      const keys = await cache.keys();
      for (let i = 0; i < keys.length - limit; i++) await cache.delete(keys[i]);
    }
  }
  return res;
}

async function refreshAll() {
  const cache = await caches.open(CACHE);
  const out = {};
  await Promise.all(DATA.map(async p => {
    try { const r = await fetch(abs(p), { cache: 'no-cache' }); await put(cache, abs(p), r); out[p] = r.ok; }
    catch (e) { out[p] = false; }
  }));
  return out;
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // Hvert fyrir sig: ein bilun á ekki að stöðva uppsetningu.
    await Promise.all([...SHELL, ...DATA].map(async p => {
      try {
        const u = abs(p), cross = new URL(u).origin !== self.location.origin;
        const r = await fetch(u, cross ? { mode: 'cors', credentials: 'omit' } : { cache: 'no-cache' });
        await put(cache, u, r);
      } catch (e) {}
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith('nit-') && k !== CACHE && k !== TILES) await caches.delete(k);
    await self.clients.claim();
  })());
});

self.addEventListener('message', event => {
  if (event.data && event.data.type === 'refresh') {
    event.waitUntil(refreshAll().then(r => event.source && event.source.postMessage({ type: 'refreshed', result: r })));
  }
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.origin === self.location.origin) {
    const scope = new URL(self.registration.scope);
    if (req.mode === 'navigate' || url.pathname === scope.pathname || url.pathname.endsWith('/index.html')) {
      event.respondWith(networkFirst(event, abs('./')));
      return;
    }
    if (url.pathname.includes('/data/') && url.pathname.endsWith('.json')) {
      event.respondWith(networkFirst(event, url.origin + url.pathname));
      return;
    }
    event.respondWith(networkFirst(event, url.origin + url.pathname));
    return;
  }
  if (url.hostname.endsWith('tile.openstreetmap.org')) {
    event.respondWith(cacheFirst(event, TILES, MAX_TILES));
    return;
  }
  if (CORS_HOSTS.includes(url.hostname)) {
    event.respondWith(cacheFirst(event, CACHE));
  }
});
