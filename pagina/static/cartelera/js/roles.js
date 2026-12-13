(() => {
    const buscador = document.querySelector('.buscador-panel');
    if (!buscador) return;
    const campo = document.querySelector('#buscar-funciones');
    const resultado = document.querySelector('#resultado-busqueda');
    const sinResultados = document.querySelector('.sin-resultados');
    const secciones = [...document.querySelectorAll('.modulo-panel')];
    const enlaces = [...document.querySelectorAll('.indice-panel a')];
    const normalizar = (texto) => texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const textos = new Map(secciones.map((seccion) => [seccion, normalizar(seccion.textContent)]));
    const filtrar = () => {
        const consulta = normalizar(campo.value.trim());
        let visibles = 0;
        for (const seccion of secciones) {
            seccion.hidden = !textos.get(seccion).includes(consulta);
            if (!seccion.hidden) visibles += 1;
        }
        for (const enlace of enlaces) {
            const destino = document.getElementById(enlace.hash.slice(1));
            enlace.hidden = destino ? destino.hidden : false;
        }
        resultado.textContent = consulta ? `${visibles} de ${secciones.length} secciones coinciden.` : '';
        sinResultados.hidden = visibles > 0;
    };
    buscador.hidden = false;
    campo.addEventListener('input', filtrar);
    campo.addEventListener('search', filtrar);
    filtrar();
})();
