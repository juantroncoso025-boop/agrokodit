/* Una transacción guarda juntos los datos y la cola, incluso entre pestañas. */
globalThis.AgroOfflineStore = (() => {
    const open = () => new Promise((resolve, reject) => {
        const request = indexedDB.open('agrokodit-offline-v1', 1);
        request.onupgradeneeded = () => request.result.createObjectStore('estado');
        request.onerror = () => reject(request.error);
        request.onsuccess = () => resolve(request.result);
    });
    const transaction = async (write, change) => {
        const db = await open();
        return new Promise((resolve, reject) => {
            const tx = db.transaction('estado', write ? 'readwrite' : 'readonly');
            const store = tx.objectStore('estado');
            const request = store.get('actual');
            let result;
            request.onsuccess = () => {
                try {
                    result = request.result || null;
                    if (write) {
                        result = change(result);
                        if (result === null) store.delete('actual');
                        else store.put(result, 'actual');
                    }
                } catch (error) { tx.abort(); reject(error); }
            };
            tx.oncomplete = () => { db.close(); resolve(result); };
            tx.onabort = tx.onerror = () => { db.close(); reject(tx.error || new Error('No se pudo guardar en el dispositivo.')); };
        });
    };
    return {
        read: () => transaction(false),
        update: change => transaction(true, change),
        forget: () => transaction(true, () => null),
        account: id => transaction(true, state => {
            if (state) state.bloqueado = String(state.snapshot.usuario.id) !== String(id);
            return state;
        }),
    };
})();
