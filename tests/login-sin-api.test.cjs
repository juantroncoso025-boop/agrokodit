const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function pagina({modal = false, almacenamiento = true, soloOnline = false, documentoOffline = false} = {}) {
    const eventos = {}, ventana = {}, enlaces = [], llamadas = [], mensajes = [];
    const campo = {value: '', dataset: {}, addEventListener() {}, focus() {}};
    const dialogo = {
        open: false,
        showModal() { this.open = true; },
        close() { this.open = false; },
        addEventListener(nombre, accion) { eventos[`modal:${nombre}`] = accion; },
        querySelector(selector) {
            if (selector === '[data-cerrar-login]') return {addEventListener() {}};
            return campo;
        },
    };
    const enlace = {addEventListener(nombre, accion) { enlaces.push(accion); }};
    const document = {
        readyState: 'complete', documentElement: {dataset: {}},
        body: {dataset: {usuarioActual: '', soloOnline: String(soloOnline)}, hasAttribute: () => documentoOffline, classList: {add() {}, remove() {}}},
        currentScript: {dataset: {worker: '/service-worker.js'}},
        getElementById: id => id === 'modal-login' && modal ? dialogo : null,
        querySelector: () => null,
        querySelectorAll: selector => selector === '[data-abrir-login]' && modal ? [enlace] : [],
        addEventListener(nombre, accion) { eventos[nombre] = accion; },
    };
    const context = vm.createContext({
        document, URL, queueMicrotask,
        localStorage: {getItem: () => null},
        window: {isSecureContext: true, ...(almacenamiento ? {indexedDB: {}} : {}),
            addEventListener(nombre, accion) { ventana[nombre] = accion; }},
        navigator: {serviceWorker: {register: async () => ({}),
            ready: Promise.resolve({active: {postMessage: mensaje => mensajes.push(mensaje)}})}},
        indexedDB: {open() {
            const solicitud = {};
            queueMicrotask(() => { solicitud.error = new Error('almacenamiento no disponible'); solicitud.onerror(); });
            return solicitud;
        }},
        fetch: async (...args) => { llamadas.push(args); throw new Error('Solicitud de red inesperada desde el login'); },
    });
    // Los scripts comunes reales del login y el script del diálogo de inicio.
    for (const nombre of ['tema', 'navegacion', 'rut', 'offline-store', 'pwa', ...(modal ? ['login'] : [])]) {
        vm.runInContext(fs.readFileSync(`pagina/static/cartelera/js/${nombre}.js`, 'utf8'), context);
    }
    return {eventos, ventana, enlaces, llamadas, dialogo, mensajes};
}

test('el documento autenticado comunica al worker si esa cuenta requiere conexion', async () => {
    for (const soloOnline of [true, false]) {
        const actual = pagina({soloOnline});
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(actual.mensajes.length, 1);
        assert.equal(actual.mensajes[0].tipo, 'agrokodit-navegacion');
        assert.equal(actual.mensajes[0].soloOnline, soloOnline);
    }
});

test('el documento publico offline no cambia la preferencia de la cuenta', async () => {
    const actual = pagina({documentoOffline: true});
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(actual.mensajes, []);
});

test('cargar el login anónimo no consulta ninguna API, con o sin IndexedDB', async () => {
    for (const almacenamiento of [true, false]) {
        const actual = pagina({almacenamiento});
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(actual.llamadas, []);
    }
});

test('abrir el diálogo de login no consulta la API de sesión', async () => {
    const actual = pagina({modal: true});
    let prevenido = false;
    actual.enlaces[0]({button: 0, preventDefault() { prevenido = true; }});
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(prevenido, true);
    assert.equal(actual.dialogo.open, true);
    assert.deepEqual(actual.llamadas, []);
});

test('la PWA permite el POST nativo del login y no lo reemplaza por peticiones API', async () => {
    const actual = pagina();
    let prevenido = false;
    await actual.eventos.submit({
        target: {action: 'http://127.0.0.1:8000/login/'},
        preventDefault() { prevenido = true; },
    });
    assert.equal(prevenido, false);
    assert.deepEqual(actual.llamadas, []);
});
