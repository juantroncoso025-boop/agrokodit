(() => {
    const preparar = () => {
        for (const boton of document.querySelectorAll('[data-alternar-contrasena]')) {
            if (boton.dataset.contrasenaLista) continue;
            const id = boton.getAttribute('aria-controls');
            const campo = id ? document.getElementById(id) : null;
            if (!campo || campo.type !== 'password') continue;
            boton.dataset.contrasenaLista = 'true';
            boton.addEventListener('click', () => {
                const visible = campo.type === 'text';
                campo.type = visible ? 'password' : 'text';
                boton.setAttribute('aria-pressed', String(!visible));
                boton.textContent = visible ? 'Mostrar contraseña' : 'Ocultar contraseña';
                campo.focus({ preventScroll: true });
            });
        }
    };

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', preparar, { once: true });
    else preparar();
})();
