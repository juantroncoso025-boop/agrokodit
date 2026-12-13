const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('pagina/static/cartelera/js/trabajador-eliminar.js', 'utf8');

function entorno({dialogoCompatible = true, formularioExiste = true} = {}) {
    const elementos = new Map();
    const get = id => {
        if (!elementos.has(id)) elementos.set(id, {eventos: {}, disabled: false, open: false, focos: 0,
            addEventListener(evento, fn) { this.eventos[evento] = fn; },
            focus() { this.focos++; }, showModal() { this.open = true; },
            close() { this.open = false; this.eventos.close?.(); }});
        return elementos.get(id);
    };
    if (!dialogoCompatible) get('dialogo-eliminar-trabajador').showModal = undefined;
    vm.runInNewContext(source, {document: {getElementById: id => formularioExiste ? get(id) : null}});
    return get;
}

test('abre la confirmación sin enviar ni guardar el formulario y enfoca Cancelar', () => {
    const get = entorno();
    let detenido = false;
    get('abrir-eliminar-trabajador').eventos.click({preventDefault() { detenido = true; }});
    assert.equal(detenido, true);
    assert.equal(get('dialogo-eliminar-trabajador').open, true);
    assert.equal(get('cancelar-eliminar-trabajador').focos, 1);
    assert.equal(get('si-eliminar-trabajador').disabled, false);
});

test('cancelar cierra sin enviar y devuelve el foco al botón Eliminar', () => {
    const get = entorno();
    get('abrir-eliminar-trabajador').eventos.click({preventDefault() {}});
    get('cancelar-eliminar-trabajador').eventos.click();
    assert.equal(get('dialogo-eliminar-trabajador').open, false);
    assert.equal(get('abrir-eliminar-trabajador').focos, 1);
    assert.equal(get('si-eliminar-trabajador').disabled, false);
});

test('confirmar permite el POST del formulario y bloquea un segundo envío', () => {
    const get = entorno();
    let detenidos = 0;
    const enviar = () => get('confirmar-eliminar-trabajador').eventos.submit({preventDefault() { detenidos++; }});
    enviar();
    assert.equal(detenidos, 0);
    assert.equal(get('si-eliminar-trabajador').disabled, true);
    enviar();
    assert.equal(detenidos, 1);
});

test('sin dialog compatible conserva la confirmación POST del servidor', () => {
    const get = entorno({dialogoCompatible: false});
    assert.equal(get('abrir-eliminar-trabajador').eventos.click, undefined);
    assert.doesNotThrow(() => entorno({formularioExiste: false}));
});
