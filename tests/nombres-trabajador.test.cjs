const {test} = require('node:test');
const assert = require('node:assert/strict');
const {adaptar, completo} = require('../pagina/static/cartelera/js/nombres-trabajador.js');

test('forma el nombre completo con los cuatro campos y omite los opcionales vacios', () => {
    assert.equal(completo({primer_nombre: ' Ana ', segundo_nombre: 'María', primer_apellido: 'Pérez', segundo_apellido: 'Soto'}), 'Ana María Pérez Soto');
    assert.equal(completo({primer_nombre: 'Juan', primer_apellido: 'De la Cruz'}), 'Juan De la Cruz');
});

test('permite consultar y corregir copias anteriores sin modificar pendientes guardados', () => {
    const anterior = {nombres: 'María del Carmen', apellidos: 'De la Cruz Pérez'};
    assert.equal(completo(anterior), 'María del Carmen De la Cruz Pérez');
    assert.deepEqual(adaptar(anterior), {primer_nombre: 'María del Carmen', segundo_nombre: '', primer_apellido: 'De la Cruz Pérez', segundo_apellido: ''});
    assert.deepEqual(anterior, {nombres: 'María del Carmen', apellidos: 'De la Cruz Pérez'});
});

test('los campos nuevos prevalecen sobre los alias antiguos en la copia descargada', () => {
    assert.equal(completo({primer_nombre: 'Ana', segundo_nombre: 'María', primer_apellido: 'Pérez', segundo_apellido: '', nombres: 'Ana María', apellidos: 'Pérez'}), 'Ana María Pérez');
});
