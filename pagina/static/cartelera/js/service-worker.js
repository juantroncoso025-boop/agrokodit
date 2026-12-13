const CACHE = 'agrokodit-publico-' + self.AGRO_OFFLINE.version;
const OFFLINE = self.AGRO_OFFLINE.paginaOffline;
const RECURSOS = self.AGRO_OFFLINE.recursos;
const PUBLICOS = new Set(RECURSOS.map(url => new URL(url, self.location.origin).href));
const CONFIGURACION = 'agrokodit-configuracion';
const PREFERENCIA = new URL('/__agrokodit_config__/solo-online', self.location.origin).href;
let soloOnline;

self.addEventListener('install', event => {
    event.waitUntil((async () => {
        const cache = await caches.open(CACHE);
        // La URL pública puede redirigir una sesión concreta a su panel.
        // El precaché siempre debe descargarla como visitante anónimo.
        await cache.addAll(RECURSOS.map(url => new Request(new URL(url, self.location.origin), {credentials: 'omit', cache: 'reload'})));
        await self.skipWaiting();
    })());
});
self.addEventListener('message', event => {
    if (event.data?.tipo !== 'agrokodit-navegacion' || typeof event.data.soloOnline !== 'boolean') return;
    soloOnline = event.data.soloOnline;
    event.waitUntil(caches.open(CONFIGURACION).then(cache => cache.put(PREFERENCIA, new Response(String(soloOnline)))));
});
const requiereConexion = async () => {
    if (soloOnline === undefined) {
        try {
            const preferencia = await (await caches.open(CONFIGURACION)).match(PREFERENCIA);
            const guardada = preferencia ? (await preferencia.text()) === 'true' : false;
            if (soloOnline === undefined) soloOnline = guardada;
        } catch (_) { return false; }
    }
    return soloOnline;
};
self.addEventListener('activate', event => {
    event.waitUntil((async () => {
        for (const key of await caches.keys()) {
            if (key.startsWith('agrokodit-publico-') && key !== CACHE) await caches.delete(key);
        }
        await self.clients.claim();
    })());
});
self.addEventListener('fetch', event => {
    const request = event.request;
    if (request.method !== 'GET' || new URL(request.url).origin !== self.location.origin) return;
    // Nunca guardar HTML autenticado, API, CSRF, contraseñas ni envíos POST.
    if (PUBLICOS.has(request.url) && request.mode !== 'navigate') {
        event.respondWith((async () => {
            const cache = await caches.open(CACHE);
            return (await cache.match(request)) || fetch(request);
        })());
    } else if (request.mode === 'navigate') {
        event.respondWith((async () => {
            const necesitaConexion = await requiereConexion();
            if (necesitaConexion) return fetch(request);
            try {
                // Una respuesta lenta o un error HTTP no equivalen a estar sin red.
                return await fetch(request);
            } catch (_) { /* El teléfono puede tener señal y el servidor estar desconectado. */ }
            return (await caches.open(CACHE)).match(OFFLINE);
        })());
    }
});
