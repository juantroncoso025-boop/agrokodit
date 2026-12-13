const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const origin = 'https://agrokodit.test';
const assets = ['/sin-conexion/', '/manifest.webmanifest', '/static/cartelera/css/offline.css'];
const source = fs.readFileSync('pagina/static/cartelera/js/service-worker.js', 'utf8');

function worker(network = async () => new Response('respuesta del servidor'), preferencias = new Map()) {
    const events = {}, entries = new Map(), removed = [];
    let added = [], claimed = false, promoted = false;
    const cache = {
        addAll: async urls => {
            added = urls;
            for (const request of urls) entries.set(request.url, new Response('documento publico'));
        },
        match: async request => entries.get(new URL(typeof request === 'string' ? request : request.url, origin).href)?.clone(),
    };
    const configuracion = {
        put: async (clave, valor) => { preferencias.set(clave, valor); },
        match: async clave => preferencias.get(clave)?.clone(),
    };
    const context = vm.createContext({
        self: {
            AGRO_OFFLINE: {version: 'prueba', paginaOffline: '/sin-conexion/', recursos: assets},
            location: {origin}, clients: {claim: async () => { claimed = true; }},
            skipWaiting: async () => { promoted = true; },
            addEventListener: (name, callback) => { events[name] = callback; },
        },
        caches: {open: async nombre => nombre === 'agrokodit-configuracion' ? configuracion : cache,
            keys: async () => ['otro-sitio', 'agrokodit-publico-anterior', 'agrokodit-publico-prueba', 'agrokodit-configuracion'],
            delete: async key => { removed.push(key); }},
        fetch: network, URL, Request, Response,
    });
    vm.runInContext(source, context);
    return {
        entries, removed,
        get added() { return added; }, get claimed() { return claimed; },
        get promoted() { return promoted; },
        async install() { let promise; events.install({waitUntil: value => { promise = value; }}); await promise; },
        async activate() { let promise; events.activate({waitUntil: value => { promise = value; }}); await promise; },
        async soloOnline(valor) {
            let promise;
            events.message({data: {tipo: 'agrokodit-navegacion', soloOnline: valor}, waitUntil: value => { promise = value; }});
            await promise;
        },
        fetch(path, options = {}) {
            let response;
            events.fetch({request: {url: new URL(path, origin).href, method: 'GET', mode: 'navigate', ...options}, respondWith: value => { response = value; }});
            return response;
        },
    };
}

test('instala solo el documento neutro y los recursos publicos declarados', async () => {
    const sw = worker();
    await sw.install();
    assert.deepEqual(Array.from(sw.added, request => new URL(request.url).pathname), assets);
    assert.ok(sw.added.every(request => request.credentials === 'omit'));
    assert.equal(sw.promoted, true);
    assert.equal(sw.entries.size, assets.length);
});

test('elimina solo caches anteriores de AgroKODIT', async () => {
    const sw = worker();
    await sw.activate();
    assert.deepEqual(sw.removed, ['agrokodit-publico-anterior']);
    assert.equal(sw.claimed, true);
});

test('abre la aplicacion guardada aunque no haya red ni servidor', async () => {
    const sw = worker(async () => { throw new TypeError('sin red'); });
    await sw.install();
    assert.equal(await (await sw.fetch('/sin-conexion/')).text(), 'documento publico');
    assert.equal(await (await sw.fetch('/gestion/trabajadores/')).text(), 'documento publico');
});

test('el HTML autenticado llega de la red y nunca se almacena en cache', async () => {
    const sw = worker(async () => new Response('datos privados'));
    await sw.install();
    assert.equal(await (await sw.fetch('/administrador/')).text(), 'datos privados');
    assert.equal(sw.entries.has(origin + '/administrador/'), false);
});

test('las API y los POST pasan directamente al servidor', () => {
    const sw = worker();
    assert.equal(sw.fetch('/api/offline/descargar/', {mode: 'cors'}), undefined);
    assert.equal(sw.fetch('/api/offline/sincronizar/', {method: 'POST', mode: 'cors'}), undefined);
    assert.equal(sw.fetch('/login/', {method: 'POST'}), undefined);
    assert.equal(sw.fetch('https://externo.test/pagina'), undefined);
});

test('no oculta errores de permisos con una pagina sin conexion', async () => {
    const sw = worker(async () => new Response('denegado', {status: 403}));
    await sw.install();
    assert.equal((await sw.fetch('/administrador/')).status, 403);
});

test('un fallo HTTP real se conserva y no se oculta con la aplicacion sin conexion', async () => {
    const sw = worker(async () => new Response('servidor caido', {status: 503}));
    await sw.install();
    assert.equal((await sw.fetch('/panel/')).status, 503);
});

test('la navegacion a sin-conexion consulta el servidor y respeta el destino del usuario', async () => {
    const sw = worker(async () => new Response('panel de jefe de cuadrilla'));
    await sw.install();
    assert.equal(await (await sw.fetch('/sin-conexion/')).text(), 'panel de jefe de cuadrilla');
});

test('un panel lento espera la red y no tiene un corte artificial de cinco segundos', async () => {
    let terminar;
    const sw = worker(() => new Promise(resolve => { terminar = resolve; }));
    await sw.install();
    const respuesta = sw.fetch('/supervisor/');
    await new Promise(resolve => setImmediate(resolve));
    terminar(new Response('panel autenticado'));
    assert.equal(await (await respuesta).text(), 'panel autenticado');
});

test('la preferencia de solo conexion nunca devuelve la pantalla offline', async () => {
    const sw = worker(async () => { throw new TypeError('sin red'); });
    await sw.install();
    await sw.soloOnline(true);
    await assert.rejects(sw.fetch('/supervisor/'), /sin red/);
    await assert.rejects(sw.fetch('/sin-conexion/'), /sin red/);
});

test('la preferencia persiste al reiniciar el worker y otras cuentas pueden recuperar el modo offline', async () => {
    const preferencias = new Map();
    const sinRed = async () => { throw new TypeError('sin red'); };
    const anterior = worker(sinRed, preferencias);
    await anterior.soloOnline(true);
    const actual = worker(sinRed, preferencias);
    await actual.install();
    await assert.rejects(actual.fetch('/panel/'), /sin red/);
    await actual.soloOnline(false);
    assert.equal(await (await actual.fetch('/panel/')).text(), 'documento publico');
});

test('los estilos guardados funcionan sin red', async () => {
    let calls = 0;
    const sw = worker(async () => { calls++; throw new TypeError('sin red'); });
    await sw.install();
    assert.equal(await (await sw.fetch('/static/cartelera/css/offline.css', {mode: 'cors'})).text(), 'documento publico');
    assert.equal(calls, 0);
});
