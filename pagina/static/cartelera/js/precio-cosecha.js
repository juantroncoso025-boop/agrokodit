(() => {
    const app = document.getElementById('aplicacion-qr');
    if (!app?.dataset.precio) return;
    const variedad = document.getElementById('id_variedad');
    const kilos = document.getElementById('id_kilos');
    const precio = document.getElementById('precio-kilo-cosecha');
    const valor = document.getElementById('valor-produccion-cosecha');
    let solicitud = 0, timer;
    const consultar = async () => {
        const actual = ++solicitud;
        delete app.dataset.resumenPrecio;
        if (!variedad.value) {
            precio.textContent = 'Selecciona una variedad';
            valor.textContent = 'Ingresa la variedad y los kilos';
            return;
        }
        precio.textContent = 'Consultando precio…';
        valor.textContent = 'Consultando valor…';
        const parametros = new URLSearchParams({variedad: variedad.value, kilos: kilos.value});
        try {
            const respuesta = await fetch(`${app.dataset.precio}?${parametros}`, {
                credentials: 'same-origin', cache: 'no-store', headers: {'Accept': 'application/json'},
            });
            if (actual !== solicitud) return;
            if (respuesta.redirected || !respuesta.ok || !respuesta.headers.get('Content-Type')?.includes('application/json')) {
                throw new Error('No se pudo consultar el precio. Revisa la sesión y los kilos e inténtalo de nuevo.');
            }
            const datos = await respuesta.json();
            if (actual !== solicitud) return;
            precio.textContent = datos.precio_texto;
            valor.textContent = datos.valor_texto;
            app.dataset.resumenPrecio = `Precio por kilo: ${datos.precio_texto}\nValor de producción: ${datos.valor_texto}\nNo corresponde al sueldo del trabajador.`;
        } catch (error) {
            if (actual !== solicitud) return;
            precio.textContent = 'No se pudo consultar el precio';
            valor.textContent = error.message || 'Comprueba la conexión e inténtalo de nuevo.';
        }
    };
    variedad.addEventListener('change', consultar);
    kilos.addEventListener('input', () => {
        ++solicitud;
        delete app.dataset.resumenPrecio;
        valor.textContent = 'Actualizando valor…';
        clearTimeout(timer);
        timer = setTimeout(consultar, 250);
    });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) consultar(); });
    consultar();
})();
