const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

// Adaptador controlado de IndexedDB: el commit se dispara manualmente para
// comprobar que un request exitoso aun no se anuncia como guardado durable.
function storage() {
    let saved, fail = false;
    const commits = [];
    const db = {
        close() {},
        transaction() {
            let next = structuredClone(saved), aborted = false;
            const tx = {
                abort() { aborted = true; tx.onabort?.(); },
                objectStore() {
                    return {
                        get() {
                            const request = {};
                            queueMicrotask(() => {
                                request.result = structuredClone(saved);
                                request.onsuccess();
                                commits.push(() => {
                                    if (aborted) return;
                                    if (fail) { tx.error = new Error('disco lleno'); tx.onabort(); }
                                    else { saved = next; tx.oncomplete(); }
                                });
                            });
                            return request;
                        },
                        put(value) { next = structuredClone(value); },
                        delete() { next = undefined; },
                    };
                },
            };
            return tx;
        },
    };
    const context = vm.createContext({indexedDB: {open() {
        const request = {};
        queueMicrotask(() => { request.result = db; request.onsuccess(); });
        return request;
    }}});
    vm.runInContext(fs.readFileSync('pagina/static/cartelera/js/offline-store.js', 'utf8'), context);
    return {
        api: context.AgroOfflineStore,
        async commit() { await new Promise(resolve => setImmediate(resolve)); assert.ok(commits.length); commits.shift()(); },
        get saved() { return saved; },
        failNext() { fail = true; },
    };
}

test('espera el commit antes de confirmar que un pendiente esta guardado', async () => {
    const local = storage();
    let finished = false;
    const promise = local.api.update(() => ({snapshot: {usuario: {id: 1}}, pendientes: [{id: 'registro'}]})).then(result => { finished = true; return result; });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(finished, false);
    assert.equal(local.saved, undefined);
    await local.commit();
    assert.equal((await promise).pendientes.length, 1);
    assert.equal(finished, true);
});

test('un fallo de almacenamiento no confirma ni sustituye el estado anterior', async () => {
    const local = storage();
    const initial = local.api.update(() => ({pendientes: [{id: 'anterior'}]})); await local.commit(); await initial;
    local.failNext();
    const failed = local.api.update(() => ({pendientes: []}));
    const rejection = assert.rejects(failed, /disco lleno/);
    await local.commit(); await rejection;
    assert.equal(local.saved.pendientes[0].id, 'anterior');
});

test('cambiar de cuenta y cerrar sesion bloquean sin eliminar pendientes', async () => {
    const local = storage();
    const initial = local.api.update(() => ({snapshot: {usuario: {id: 1}}, pendientes: [{id: 'pendiente'}]})); await local.commit(); await initial;
    for (const account of [2, '']) {
        const update = local.api.account(account); await local.commit(); await update;
        assert.equal(local.saved.bloqueado, true);
        assert.equal(local.saved.pendientes.length, 1);
    }
    const sameAccount = local.api.account('1'); await local.commit(); await sameAccount;
    assert.equal(local.saved.bloqueado, false);
    assert.equal(local.saved.pendientes[0].id, 'pendiente');
});

test('solo un borrado explicito elimina la copia local', async () => {
    const local = storage();
    const initial = local.api.update(() => ({pendientes: [{id: 'pendiente'}]})); await local.commit(); await initial;
    const clear = local.api.forget(); await local.commit(); await clear;
    assert.equal(local.saved, undefined);
    const read = local.api.read(); await local.commit(); assert.equal(await read, null);
});
