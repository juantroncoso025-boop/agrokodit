(() => {
    const cabecera = document.querySelector('.cabecera-agrokodit');
    const menu = cabecera?.querySelector('.nav-menu');
    if (!menu) return;
    const control = menu.querySelector('summary');
    const cerrar = (devolverFoco = false) => {
        if (!menu.open) return;
        menu.open = false;
        if (devolverFoco) control.focus();
    };
    cabecera.addEventListener('keydown', (evento) => {
        if (evento.key === 'Escape' && menu.open) {
            evento.preventDefault();
            cerrar(true);
        }
    });
    document.addEventListener('click', (evento) => {
        if (!menu.contains(evento.target)) cerrar();
    });
    menu.querySelector('.nav-enlaces').addEventListener('click', (evento) => {
        if (evento.target.closest('a')) cerrar(true);
    });
})();

(() => {
    const cabecera = document.querySelector('.cabecera-agrokodit');
    const secciones = [...document.querySelectorAll('[data-seccion]')]
        .map((enlace) => ({ enlace, seccion: document.getElementById(enlace.dataset.seccion) }))
        .filter(({ seccion }) => seccion);
    if (!cabecera || !secciones.length) return;

    let actual = null;
    let pendiente = false;
    const actualizar = () => {
        pendiente = false;
        const limite = cabecera.getBoundingClientRect().bottom + 40;
        let visible = secciones[0];
        for (const elemento of secciones) {
            if (elemento.seccion.getBoundingClientRect().top <= limite) visible = elemento;
        }
        if (visible === actual) return;
        actual = visible;
        for (const { enlace } of secciones) {
            const activo = enlace === visible.enlace;
            enlace.classList.toggle('seccion-activa', activo);
            if (activo) enlace.setAttribute('aria-current', 'location');
            else enlace.removeAttribute('aria-current');
        }
    };

    const programar = () => {
        if (pendiente) return;
        pendiente = true;
        window.requestAnimationFrame(actualizar);
    };

    for (const { enlace, seccion } of secciones) {
        // El resaltado también puede observar enlaces a una página independiente.
        if (enlace.hash !== `#${seccion.id}`) continue;
        enlace.addEventListener('click', (evento) => {
            if (evento.button !== 0 || evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) return;
            evento.preventDefault();
            const top = seccion.getBoundingClientRect().top + window.scrollY - cabecera.getBoundingClientRect().height - 12;
            const reducirMovimiento = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            window.scrollTo({ top: Math.max(0, top), behavior: reducirMovimiento ? 'instant' : 'smooth' });
            window.history.replaceState(null, '', enlace.hash);
            programar();
        });
    }

    window.addEventListener('scroll', programar, { passive: true });
    window.addEventListener('resize', programar, { passive: true });
    window.addEventListener('pageshow', programar);
    window.addEventListener('load', programar);
    actualizar();
})();
