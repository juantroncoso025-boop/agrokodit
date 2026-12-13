(() => {
    const abrir = document.getElementById('abrir-eliminar-trabajador');
    const dialogo = document.getElementById('dialogo-eliminar-trabajador');
    if (!abrir || !dialogo || typeof dialogo.showModal !== 'function') return;
    abrir.addEventListener('click', evento => {
        evento.preventDefault();
        dialogo.showModal();
        document.getElementById('cancelar-eliminar-trabajador').focus();
    });
    document.getElementById('cancelar-eliminar-trabajador').addEventListener('click', () => dialogo.close());
    dialogo.addEventListener('close', () => abrir.focus());
    document.getElementById('confirmar-eliminar-trabajador').addEventListener('submit', evento => {
        const confirmar = document.getElementById('si-eliminar-trabajador');
        if (confirmar.disabled) { evento.preventDefault(); return; }
        confirmar.disabled = true;
        confirmar.textContent = 'Eliminando…';
    });
})();
