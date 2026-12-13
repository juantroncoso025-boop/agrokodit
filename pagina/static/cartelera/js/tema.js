(() => {
    const clave = 'agrokodit-tema';
    const esValido = (tema) => tema === 'claro' || tema === 'oscuro';
    let guardado = null;
    try { guardado = localStorage.getItem(clave); } catch (_) { /* La preferencia es opcional. */ }
    const prefiereOscuro = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;

    const aplicar = (tema) => {
        document.documentElement.dataset.tema = tema;
        const boton = document.getElementById('cambiar-tema');
        if (!boton) return;
        const oscuro = tema === 'oscuro';
        boton.setAttribute('aria-pressed', String(oscuro));
        boton.setAttribute('aria-label', oscuro ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro');
    };

    // Se aplica antes de cargar el CSS para evitar un destello del otro tema.
    aplicar(esValido(guardado) ? guardado : prefiereOscuro ? 'oscuro' : 'claro');

    const prepararBoton = () => {
        const boton = document.getElementById('cambiar-tema');
        if (!boton) return;
        aplicar(document.documentElement.dataset.tema);
        boton.hidden = false;
        boton.addEventListener('click', () => {
            const siguiente = document.documentElement.dataset.tema === 'oscuro' ? 'claro' : 'oscuro';
            aplicar(siguiente);
            try { localStorage.setItem(clave, siguiente); } catch (_) { /* El cambio funciona sin almacenamiento. */ }
        });
    };

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', prepararBoton, { once: true });
    else prepararBoton();

    window.addEventListener('storage', (evento) => {
        if (evento.key === clave && esValido(evento.newValue)) aplicar(evento.newValue);
    });
})();
