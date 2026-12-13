(function () {
    const dialogo = document.getElementById('detalle-asistencia');
    if (!dialogo) return;
    const cargando = document.getElementById('calendario-cargando');
    if (cargando) cargando.hidden = true;
    const titulo = document.getElementById('detalle-titulo');
    const estado = document.getElementById('detalle-estado');
    const entrada = document.getElementById('detalle-entrada');
    const observaciones = document.getElementById('detalle-observaciones');
    const entradaContenedor = document.getElementById('detalle-entrada-contenedor');
    const observacionesContenedor = document.getElementById('detalle-observaciones-contenedor');
    document.querySelectorAll('.dia:not(.vacio)').forEach((dia) => dia.addEventListener('click', () => {
        titulo.textContent = dia.dataset.fecha;
        estado.textContent = dia.dataset.estado;
        entrada.textContent = dia.dataset.entrada || 'No informado';
        observaciones.textContent = dia.dataset.observaciones || 'No hay observaciones.';
        entradaContenedor.hidden = !dia.dataset.entrada;
        observacionesContenedor.hidden = !dia.dataset.observaciones;
        if (typeof dialogo.showModal === 'function') dialogo.showModal();
        else dialogo.setAttribute('open', '');
    }));
    document.querySelector('[data-cerrar-detalle]').addEventListener('click', () => dialogo.close());
    dialogo.addEventListener('click', (evento) => { if (evento.target === dialogo) dialogo.close(); });
}());
