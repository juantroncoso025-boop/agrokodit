(() => {
    const app = document.getElementById('aplicacion-cosecha-planillera');
    if (!app) return;
    const input = document.getElementById('buscar-trabajador-cosecha');
    const list = document.getElementById('resultados-trabajadores-cosecha');
    const selected = document.getElementById('trabajador-seleccionado-cosecha');
    const field = document.getElementById('id_trabajador');
    const state = document.getElementById('estado-busqueda-cosecha');
    if (!input || !list || !selected || !field || !state) return;
    let timer = null, request = 0;
    const buscar = async () => {
        const q = input.value.trim(); list.replaceChildren();
        if (!q) { state.textContent = ''; return; }
        const current = ++request; state.textContent = 'Buscando…';
        try {
            const response = await fetch(`${app.dataset.buscar}?q=${encodeURIComponent(q)}`, {credentials: 'same-origin', cache: 'no-store'});
            const data = await response.json();
            if (current !== request) return;
            if (!response.ok) throw new Error(data.error || 'No se pudo buscar.');
            if (!data.trabajadores.length) { state.textContent = 'No hay coincidencias autorizadas para tu huerto.'; return; }
            state.textContent = `${data.trabajadores.length} coincidencia(s)`;
            data.trabajadores.forEach(persona => {
                const button = document.createElement('button'); button.type = 'button'; button.className = 'boton'; button.setAttribute('role', 'option');
                button.textContent = `${persona.nombre} · ${persona.rut}`;
                button.addEventListener('click', () => { field.replaceChildren(new Option(`${persona.nombre} · ${persona.rut}`, String(persona.id), true, true)); field.value = persona.id; selected.textContent = `Trabajador seleccionado: ${persona.nombre} · ${persona.rut}`; list.replaceChildren(); input.value = ''; state.textContent = ''; });
                list.append(button);
            });
        } catch (error) { state.textContent = error.message || 'No se pudo buscar.'; }
    };
    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(buscar, 180); });
    document.getElementById('form-cosecha-planillera')?.addEventListener('submit', event => { if (!field.value) { event.preventDefault(); selected.textContent = 'Selecciona un trabajador antes de guardar.'; input.focus(); } });
})();
