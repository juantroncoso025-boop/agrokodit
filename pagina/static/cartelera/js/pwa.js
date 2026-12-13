(() => {
    const script = document.currentScript;
    if ('serviceWorker' in navigator && window.isSecureContext) {
        window.agroOfflineReady = navigator.serviceWorker.register(script.dataset.worker, {scope: '/', updateViaCache: 'none'})
            .then(() => navigator.serviceWorker.ready);
        window.agroOfflineReady.catch(() => {});
        // La página pública guardada no conoce la identidad de la sesión.
        // Solo los documentos del servidor pueden actualizar esta preferencia.
        if (!document.body.hasAttribute('data-aplicacion-offline')) {
            const preferencia = {tipo: 'agrokodit-navegacion', soloOnline: document.body.dataset.soloOnline === 'true'};
            const informar = registration => (navigator.serviceWorker.controller || registration?.active)?.postMessage(preferencia);
            window.agroOfflineReady.then(informar).catch(() => {});
            navigator.serviceWorker.addEventListener?.('controllerchange', () => informar());
        }
    }
    const store = globalThis.AgroOfflineStore;
    if (!store || !('indexedDB' in window)) return;
    // El documento público sin conexión conserva su perfil local. En páginas
    // del servidor, cambiar de cuenta o cerrar sesión bloquea los datos previos.
    if (!document.body.hasAttribute('data-aplicacion-offline')) {
        store.account(document.body.dataset.usuarioActual).catch(() => {});
    }
    document.addEventListener('submit', async event => {
        const form = event.target;
        if (new URL(form.action).pathname !== '/logout/') return;
        event.preventDefault();
        try { await store.account(''); }
        finally { HTMLFormElement.prototype.submit.call(form); }
    });
})();
