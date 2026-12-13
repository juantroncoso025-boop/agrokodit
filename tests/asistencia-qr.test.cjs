const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {randomUUID} = require('node:crypto');
const source = fs.readFileSync('pagina/static/cartelera/js/asistencia-qr.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));

function entorno({seguro = true, fallo = false, sesionVencida = false, cosecha = false, consultar = false, falloHtml = false} = {}) {
    const elementos = new Map();
    const obtener = id => {
        if (!elementos.has(id)) elementos.set(id, {id, hidden: false, disabled: false, textContent: '', value: '', checked: false,
            eventos: {}, addEventListener(tipo, fn) { this.eventos[tipo] = fn; },
            click() { return this.eventos.click?.(); }, showModal() { this.open = true; }, close() { this.open = false; }});
        return elementos.get(id);
    };
    const form = obtener('confirmar-qr');
    form.hidden = true;
    form.elements = {csrfmiddlewaretoken: {value: 'csrf-local'}};
    const campos = Object.entries({fecha: '2026-11-17', predio: 'Fundo norte', huerto: 'Manzanos', cuartel: 'Norte', variedad: '1', kilos: '25.50', observaciones: ''}).map(([name, value]) => Object.assign(obtener(name), {name, value}));
    obtener('variedad').selectedOptions = [{textContent: 'Manzana Gala'}];
    form.querySelector = () => obtener('variedad');
    form.querySelectorAll = selector => selector === '[name]' || selector.startsWith('input:') ? campos : [obtener('entrada'), obtener('salida')];
    form.reportValidity = () => obtener('identidad-qr').checked;
    obtener('aplicacion-qr').dataset = {identificar: '/identificar/', registrar: '/registrar/', modo: cosecha ? 'cosecha' : ''};
    const llamadas = [];
    const destinos = [];
    let instancia;
    class Scanner {
        constructor() { instancia = this; this.paradas = 0; }
        async start(camara, opciones, exito) { this.detectar = exito; }
        async stop() { this.paradas++; }
    }
    vm.runInNewContext(source, {
        document: {getElementById: obtener, addEventListener() {}},
        window: {isSecureContext: seguro, location: {search: '', assign(url) { destinos.push(url); }}, addEventListener() {}},
        navigator: {mediaDevices: {getUserMedia() {}}},
        Html5Qrcode: Scanner, Html5QrcodeSupportedFormats: {QR_CODE: 0},
        AbortController, URLSearchParams, setTimeout, clearTimeout, crypto: {randomUUID},
        fetch: async (url, opciones) => {
            const datos = JSON.parse(opciones.body);
            llamadas.push({url, datos, opciones});
            const cabecera = {headers: {get: () => 'application/json'}};
            if (url === '/identificar/') return {...cabecera, ok: true, json: async () => consultar ? {tipo: 'cosecha', url: '/cosechas/1/ficha/'} : {tipo: 'trabajador', nombre: 'Ana María Pérez', rol: 'Cosechador', rut: '11111111-1', confirmacion: 'firma-servidor'}};
            if (sesionVencida) return {ok: true, redirected: true, headers: {get: () => 'text/html'}};
            if (falloHtml) { falloHtml = false; return {ok: false, status: 502, headers: {get: () => 'text/html'}}; }
            if (fallo) { fallo = false; return {...cabecera, ok: false, status: 503, json: async () => ({error: 'Pendiente de Atlas'})}; }
            return {...cabecera, ok: true, json: async () => (cosecha ? {mensaje: 'Cosecha registrada correctamente', fecha: '2026-11-17', hora: '14:30:00', kilos: '25.50', cuartel: 'Norte', trabajador: 'Ana María Pérez', estado: 'Registrado', almacenamiento: 'Guardada en Atlas', url: '/cosechas/1/ficha/'} : {mensaje: 'Asistencia registrada correctamente', fecha: '2026-11-16', entrada: '08:00:00', salida: null, atlas: 'Guardada en Atlas'})};
        },
    });
    return {obtener, llamadas, destinos, scanner: () => instancia};
}

test('la camara se abre por accion del usuario y se cierra al identificar', async () => {
    const app = entorno();
    assert.equal(app.scanner(), undefined);
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-opaco');
    await tick();
    assert.equal(app.scanner().paradas, 1);
    assert.equal(app.obtener('nombre-trabajador-qr').textContent, 'Ana María Pérez');
    assert.equal(app.obtener('confirmar-qr').hidden, false);
    assert.equal(app.llamadas.length, 1);
    assert.equal(app.llamadas[0].opciones.headers['X-CSRFToken'], 'csrf-local');
    assert.equal(app.obtener('identidad-qr').checked, false);
});

test('confirma identidad y reintenta con el mismo UUID y accion sin duplicar ni alternar', async () => {
    const app = entorno({fallo: true});
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-opaco');
    await tick();
    const submit = app.obtener('confirmar-qr').eventos.submit;
    submit({preventDefault() {}, submitter: {value: 'entrada'}});
    await tick();
    assert.equal(app.llamadas.length, 1);
    app.obtener('identidad-qr').checked = true;
    submit({preventDefault() {}, submitter: {value: 'entrada'}});
    await tick();
    assert.equal(app.obtener('reintentar-qr').hidden, false);
    assert.equal(app.obtener('abrir-camara').disabled, true);
    const original = app.llamadas[1].datos;
    await app.obtener('reintentar-qr').click();
    assert.deepEqual(app.llamadas[2].datos, original);
    assert.equal(original.accion, 'entrada');
    assert.equal(original.identidad_confirmada, true);
    assert.equal(app.obtener('estado-qr').textContent, 'Asistencia registrada correctamente');
});

test('sin contexto seguro informa la limitacion sin solicitar la camara', async () => {
    const app = entorno({seguro: false});
    await app.obtener('abrir-camara').click();
    assert.equal(app.scanner(), undefined);
    assert.match(app.obtener('estado-qr').textContent, /HTTPS/);
});

test('una redireccion al login no se presenta como asistencia guardada', async () => {
    const app = entorno({sesionVencida: true});
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-opaco');
    await tick();
    app.obtener('identidad-qr').checked = true;
    app.obtener('resultado-qr').hidden = true;
    app.obtener('confirmar-qr').eventos.submit({preventDefault() {}, submitter: {value: 'entrada'}});
    await tick();
    assert.equal(app.obtener('resultado-qr').hidden, true);
    assert.match(app.obtener('estado-qr').textContent, /iniciar sesi/);
});

test('cosecha requiere revisar kilos y confirmar antes de enviar', async () => {
    const app = entorno({cosecha: true});
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-personal');
    await tick();
    app.obtener('identidad-qr').checked = true;
    app.obtener('confirmar-qr').eventos.submit({preventDefault() {}});
    assert.equal(app.llamadas.length, 1);
    assert.equal(app.obtener('confirmacion-cosecha').open, true);
    assert.match(app.obtener('resumen-confirmacion-cosecha').textContent, /25.50 kilos de Manzana Gala/);
    assert.equal(app.obtener('kilos').disabled, true);
    await app.obtener('guardar-cosecha-confirmada').click();
    await tick();
    assert.equal(app.llamadas.length, 2);
    assert.equal(app.llamadas[1].datos.cosecha.kilos, '25.50');
    assert.equal(app.llamadas[1].datos.accion, undefined);
    assert.equal(app.obtener('ver-cosecha-qr').href, '/cosechas/1/ficha/');
    assert.equal(app.obtener('estado-qr').textContent, 'Cosecha registrada correctamente');
});

test('cancelar confirmacion conserva formulario sin registrar cosecha', async () => {
    const app = entorno({cosecha: true});
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-personal');
    await tick();
    app.obtener('identidad-qr').checked = true;
    app.obtener('confirmar-qr').eventos.submit({preventDefault() {}});
    await app.obtener('cancelar-cosecha').click();
    assert.equal(app.llamadas.length, 1);
    assert.equal(app.obtener('kilos').value, '25.50');
    assert.equal(app.obtener('kilos').disabled, false);
    assert.equal(app.obtener('confirmacion-cosecha').open, false);
});

test('doble clic y reintento de cosecha conservan el mismo UUID y kilos', async () => {
    const app = entorno({cosecha: true, fallo: true});
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-personal');
    await tick();
    app.obtener('identidad-qr').checked = true;
    const enviar = () => app.obtener('confirmar-qr').eventos.submit({preventDefault() {}});
    enviar(); enviar();
    await app.obtener('guardar-cosecha-confirmada').click();
    await tick();
    const original = app.llamadas[1].datos;
    assert.equal(app.obtener('reintentar-qr').hidden, false);
    await app.obtener('reintentar-qr').click();
    assert.deepEqual(app.llamadas[2].datos, original);
});

test('QR de cosecha abre consulta sin crear otro registro', async () => {
    const app = entorno({cosecha: true, consultar: true});
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-de-cosecha');
    await tick();
    assert.deepEqual(app.destinos, ['/cosechas/1/ficha/']);
    assert.equal(app.llamadas.length, 1);
    assert.equal(app.obtener('confirmar-qr').hidden, true);
});

test('un error HTML del servidor conserva la cosecha para reintentar sin duplicar', async () => {
    const app = entorno({cosecha: true, falloHtml: true});
    await app.obtener('abrir-camara').click();
    app.scanner().detectar('qr-personal');
    await tick();
    app.obtener('identidad-qr').checked = true;
    app.obtener('confirmar-qr').eventos.submit({preventDefault() {}});
    await app.obtener('guardar-cosecha-confirmada').click();
    await tick();
    assert.equal(app.obtener('reintentar-qr').hidden, false);
    const original = app.llamadas[1].datos;
    await app.obtener('reintentar-qr').click();
    assert.deepEqual(app.llamadas[2].datos, original);
});
