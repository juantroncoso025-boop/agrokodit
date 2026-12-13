(() => {
    const dialogo = document.getElementById('modal-login');
    if (!dialogo || typeof dialogo.showModal !== 'function') return;

    let origen = null;
    for (const enlace of document.querySelectorAll('[data-abrir-login]')) {
        enlace.addEventListener('click', (evento) => {
            if (evento.button !== 0 || evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) return;
            evento.preventDefault();
            origen = enlace;
            if (!dialogo.open) dialogo.showModal();
            dialogo.querySelector('[name="username"]').focus();
            document.body.classList.add('login-abierto');
        });
    }

    dialogo.querySelector('[data-cerrar-login]').addEventListener('click', () => dialogo.close());
    dialogo.addEventListener('click', (evento) => {
        if (evento.target !== dialogo) return;
        const limites = dialogo.getBoundingClientRect();
        if (evento.clientX < limites.left || evento.clientX > limites.right ||
            evento.clientY < limites.top || evento.clientY > limites.bottom) dialogo.close();
    });
    // Escape cierra el dialogo de forma nativa y dispara este mismo evento.
    dialogo.addEventListener('close', () => {
        document.body.classList.remove('login-abierto');
        dialogo.querySelector('[name="password"]').value = '';
        if (origen) origen.focus();
    });
})();
