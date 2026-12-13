const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('pagina/static/cartelera/js/precio-cosecha.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));
function entorno() {
    const elementos = new Map();
    const obtener = id => {
        if (!elementos.has(id)) elementos.set(id, {value: '', textContent: '', dataset: {}, eventos: {},
            addEventListener(tipo, fn) { this.eventos[tipo] = fn; }});
        return elementos.get(id);
    };
    obtener('aplicacion-qr').dataset.precio = '/frutas/precios/consultar/';
    const pendientes = [];
    vm.runInNewContext(source, {
        document: {getElementById: obtener, addEventListener() {}}, URLSearchParams,
        setTimeout(fn) { fn(); return 1; }, clearTimeout() {},
        fetch(url, opciones) { return new Promise((resolve, reject) => pendientes.push({url, opciones, resolve, reject})); },
    });
    const resolver = (indice, datos) => pendientes[indice].resolve({ok: true, headers: {get: () => 'application/json'}, json: async () => datos});
    return {obtener, pendientes, resolver};
}
test('consultar precio real y valor de produccion sin calcular sueldos', async () => {
    const app = entorno();
    app.obtener('id_variedad').value = 'gala';
    app.obtener('id_kilos').value = '100';
    app.obtener('id_variedad').eventos.change();
    assert.match(app.pendientes[0].url, /variedad=gala&kilos=100/);
    assert.equal(app.pendientes[0].opciones.cache, 'no-store');
    app.resolver(0, {precio_texto: '$ 350', valor_texto: '$ 35.000'});
    await tick();
    assert.equal(app.obtener('precio-kilo-cosecha').textContent, '$ 350');
    assert.equal(app.obtener('valor-produccion-cosecha').textContent, '$ 35.000');
    assert.match(app.obtener('aplicacion-qr').dataset.resumenPrecio, /No corresponde al sueldo/);
});
test('sin precio se muestra pendiente y nunca un valor inventado', async () => {
    const app = entorno();
    app.obtener('id_variedad').value = 'fuji';
    app.obtener('id_variedad').eventos.change();
    app.resolver(0, {precio_texto: 'Precio pendiente de configuración', valor_texto: 'Precio pendiente de configuración'});
    await tick();
    assert.equal(app.obtener('valor-produccion-cosecha').textContent, 'Precio pendiente de configuración');
});
test('cambiar variedad ignora respuestas anteriores aunque lleguen despues', async () => {
    const app = entorno();
    app.obtener('id_variedad').value = 'gala';
    app.obtener('id_variedad').eventos.change();
    app.obtener('id_variedad').value = 'fuji';
    app.obtener('id_variedad').eventos.change();
    app.resolver(1, {precio_texto: '$ 400', valor_texto: '$ 40.000'});
    await tick();
    app.resolver(0, {precio_texto: '$ 350', valor_texto: '$ 35.000'});
    await tick();
    assert.equal(app.obtener('precio-kilo-cosecha').textContent, '$ 400');
    assert.equal(app.obtener('valor-produccion-cosecha').textContent, '$ 40.000');
});
test('un error de red limpia el resumen anterior e informa el fallo', async () => {
    const app = entorno();
    app.obtener('id_variedad').value = 'gala';
    app.obtener('id_variedad').eventos.change();
    app.pendientes[0].reject(new Error('Sin conexión'));
    await tick();
    assert.equal(app.obtener('aplicacion-qr').dataset.resumenPrecio, undefined);
    assert.equal(app.obtener('precio-kilo-cosecha').textContent, 'No se pudo consultar el precio');
    assert.equal(app.obtener('valor-produccion-cosecha').textContent, 'Sin conexión');
});
