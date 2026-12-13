(() => {
    const panel = document.getElementById('cierre-jornada-planillero');
    const form = document.getElementById('form-finalizar-jornada');
    const aviso = document.getElementById('pendientes-locales-jornada');
    const boton = document.getElementById('finalizar-jornada');
    if (!panel || !form || !aviso || !boton || !globalThis.AgroOfflineStore) return;

    const pendientes = state => (state?.capachos || []).filter(item => {
        if (!['pendiente', 'sincronizando', 'error'].includes(item.estado)) return false;
        const planilla = item.planilla || item.datos?.planilla;
        // Un envío sin planilla explícita se resuelve en el servidor usando la
        // jornada activa; se bloquea conservadoramente para evitar cerrarla.
        return !planilla || String(planilla) === String(panel.dataset.planilla);
    });
    const revisar = async () => {
        try {
            const cantidad = pendientes(await AgroOfflineStore.read()).length;
            if (!cantidad) return;
            aviso.hidden = false;
            aviso.textContent = `Hay ${cantidad} entrega(s) pendiente(s) en este dispositivo. Sincronízalas antes de finalizar.`;
            const enlace = document.createElement('a');
            enlace.href = panel.dataset.capachosUrl;
            enlace.className = 'boton';
            enlace.textContent = 'Ir a sincronizar';
            aviso.append(' ', enlace);
            boton.disabled = true;
        } catch (_) {
            aviso.hidden = false;
            aviso.textContent = 'No se pudo verificar el almacenamiento local. Sincroniza antes de finalizar.';
            boton.disabled = true;
        }
    };
    form.addEventListener('submit', async event => {
        const cantidad = pendientes(await AgroOfflineStore.read()).length;
        if (cantidad) {
            event.preventDefault();
            revisar();
        }
    });
    revisar();
})();
