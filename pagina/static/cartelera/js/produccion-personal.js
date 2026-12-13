(() => {
    const panel = document.querySelector('[data-produccion-url]');
    if (!panel) return;

    const render = (dias) => {
        const contenedor = panel.querySelector('[data-produccion-dias]');
        contenedor.replaceChildren();
        if (!dias.length) {
            const vacio = document.createElement('p');
            vacio.className = 'sin-produccion-personal';
            vacio.textContent = 'No tienes producción registrada para esta fecha';
            contenedor.appendChild(vacio);
            return;
        }
        for (const dia of dias) {
            const articulo = document.createElement('article');
            articulo.className = 'dia-produccion';
            const encabezado = document.createElement('div');
            encabezado.className = 'dia-produccion-cabecera';
            const titulo = document.createElement('h3');
            titulo.textContent = dia.fecha;
            const total = document.createElement('strong');
            total.textContent = `${dia.kilos} kg · ${dia.bins} bines`;
            encabezado.append(titulo, total);
            const lista = document.createElement('ul');
            for (const entrega of dia.entregas) {
                const fila = document.createElement('li');
                const hora = document.createElement('time');
                hora.textContent = entrega.hora;
                const cajas = document.createElement('span');
                cajas.textContent = `${entrega.kilos} kg · ${entrega.bins} bines`;
                fila.append(hora, cajas);
                lista.appendChild(fila);
            }
            articulo.append(encabezado, lista);
            contenedor.appendChild(articulo);
        }
    };

    const actualizar = async () => {
        try {
            const parametros = new URLSearchParams(window.location.search);
            const respuesta = await fetch(`${panel.dataset.produccionUrl}?${parametros}`, {
                credentials: 'same-origin', cache: 'no-store',
            });
            if (!respuesta.ok) return;
            const datos = await respuesta.json();
            panel.querySelector('[data-produccion-hoy]').textContent = datos.hoy;
            panel.querySelector('[data-produccion-ayer]').textContent = datos.ayer;
            panel.querySelector('[data-produccion-total]').textContent = datos.total;
            panel.querySelector('[data-produccion-kilos-hoy]').textContent = datos.kilos_hoy;
            panel.querySelector('[data-produccion-kilos-ayer]').textContent = datos.kilos_ayer;
            panel.querySelector('[data-produccion-kilos-total]').textContent = datos.kilos_total;
            panel.querySelector('[data-produccion-bins-hoy]').textContent = datos.bins_hoy;
            panel.querySelector('[data-produccion-bins-ayer]').textContent = datos.bins_ayer;
            panel.querySelector('[data-produccion-bins-total]').textContent = datos.bins_total;
            render(datos.dias);
        } catch (_) { /* La vista conserva los datos cargados si la red falla. */ }
    };

    window.setInterval(actualizar, 10000);
})();
