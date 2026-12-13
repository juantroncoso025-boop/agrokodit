(() => {
    const panel = document.querySelector('[data-capachos-url]');
    if (!panel) return;
    const parametros = new URLSearchParams(window.location.search);
    const filas = panel.querySelector('[data-capachos-filas]');
    const actualizar = async () => {
        try {
            const respuesta = await fetch(`${panel.dataset.capachosUrl}?${parametros}`, {credentials: 'same-origin', cache: 'no-store'});
            if (!respuesta.ok) return;
            const datos = await respuesta.json();
            panel.querySelector('[data-capachos-hoy]').textContent = datos.hoy;
            panel.querySelector('[data-capachos-ayer]').textContent = datos.ayer;
            panel.querySelector('[data-capachos-total]').textContent = datos.total;
            filas.replaceChildren();
            if (!datos.entregas.length) {
                const fila = document.createElement('tr');
                const celda = document.createElement('td');
                celda.colSpan = 3; celda.textContent = 'No hay entregas de capachos para estos filtros.';
                fila.appendChild(celda); filas.appendChild(fila); return;
            }
            for (const entrega of datos.entregas) {
                const fila = document.createElement('tr');
                for (const valor of [entrega.fecha, entrega.hora, entrega.cantidad]) {
                    const celda = document.createElement('td'); celda.textContent = valor; fila.appendChild(celda);
                }
                filas.appendChild(fila);
            }
        } catch (_) { /* La vista conserva los datos ya cargados si la red falla. */ }
    };
    window.setInterval(actualizar, 10000);
})();
