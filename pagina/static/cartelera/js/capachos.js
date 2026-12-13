(() => {
    const app = document.getElementById('aplicacion-capachos');
    if (!app) return;
    const $ = id => document.getElementById(id);
    const form = $('form-capachos');
    const estado = mensaje => { $('estado-capachos').textContent = mensaje; };
    let scanner = null, scanning = false, busy = false;
    let codigo = '', confirmacion = '', trabajadorNombre = '', solicitud = null, entregaOriginal = null;
    const trabajadoresOffline = JSON.parse(document.getElementById('cosecheros-capachos')?.textContent || '[]');
    const listaTrabajadores = $('lista-cosecheros-capachos');
    const buscarTrabajador = $('buscar-cosechero-capachos');
    const renderTrabajadores = () => {
        const consulta = (buscarTrabajador.value || '').trim().toLocaleLowerCase('es-CL');
        listaTrabajadores.replaceChildren();
        const encontrados = trabajadoresOffline.filter(item => `${item.nombre} ${item.rut}`.toLocaleLowerCase('es-CL').includes(consulta));
        if (!encontrados.length) { const vacio = document.createElement('p'); vacio.textContent = 'No hay cosecheros asignados para esta búsqueda.'; listaTrabajadores.append(vacio); return; }
        for (const trabajador of encontrados) {
            const boton = document.createElement('button'); boton.type = 'button'; boton.className = 'boton boton-trabajador-capachos';
            boton.textContent = `${trabajador.nombre} · ${trabajador.rut}`;
            boton.addEventListener('click', () => identificar(trabajador.codigo));
            listaTrabajadores.append(boton);
        }
    };
    buscarTrabajador.addEventListener('input', renderTrabajadores);
    const readState = async () => (await AgroOfflineStore.read()) || {capachos: []};
    const saveState = change => AgroOfflineStore.update(current => change(current || {capachos: []}));
    const filas = state => {
        const tbody = $('filas-capachos'); tbody.replaceChildren();
        const entries = state.capachos || [];
        if (!entries.length) { const row = document.createElement('tr'); row.innerHTML = '<td colspan="7">No hay registros en este dispositivo.</td>'; tbody.append(row); return; }
        for (const item of entries.slice().reverse()) {
            const row = document.createElement('tr');
            [item.trabajadorNombre, item.cantidad || 0, item.kilos || 0, item.bins || 0, new Date(item.registrada_en).toLocaleString('es-CL'), item.estado === 'error' ? `Error: ${item.error || 'Requiere atención'}` : item.estado === 'guardado' ? 'Guardado' : item.estado === 'sincronizando' ? 'Sincronizando' : 'Pendiente'].forEach(value => { const cell = document.createElement('td'); cell.textContent = value; row.append(cell); });
            const cell = document.createElement('td');
            if (item.estado === 'pendiente' || item.estado === 'error') { const button = document.createElement('button'); button.type = 'button'; button.className = 'boton'; button.textContent = 'Reintentar'; button.addEventListener('click', () => sincronizar()); cell.append(button); } else cell.textContent = '—';
            row.append(cell); tbody.append(row);
        }
    };
    const refrescarFilas = () => readState().then(filas).catch(() => {});
    const cola = async item => { await saveState(state => { state.capachos ||= []; state.capachos.push(item); return state; }); await refrescarFilas(); };

    const detener = async () => {
        if (scanner && scanning) {
            await scanner.stop();
            scanning = false;
        }
        $('cerrar-camara-capachos').hidden = true;
    };
    const bloquear = valor => {
        busy = valor;
        $('abrir-camara-capachos').disabled = valor || !form.hidden;
        $('archivo-capachos').disabled = valor || !form.hidden;
        for (const campo of form.elements) campo.disabled = valor;
    };
    const api = async (url, datos) => {
        let respuesta;
        try {
            respuesta = await fetch(url, {
                method: 'POST', credentials: 'same-origin', cache: 'no-store',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value},
                body: JSON.stringify(datos),
            });
        } catch (_) {
            const error = new Error('No hay conexión con AgroKODIT.');
            error.network = true;
            throw error;
        }
        if (respuesta.redirected) throw new Error('La sesión expiró. Vuelve a ingresar.');
        const cuerpo = await respuesta.json().catch(() => null);
        if (!cuerpo && respuesta.ok) throw new Error('Respuesta inesperada del servidor.');
        if (!respuesta.ok || cuerpo?.error) {
            const mensaje = respuesta.status === 401 || respuesta.status === 403
                ? 'No tienes permiso para registrar capachos o tu sesión expiró.'
                : cuerpo?.error || `El servidor respondió con error ${respuesta.status}.`;
            const error = new Error(mensaje);
            error.status = respuesta.status;
            error.kind = respuesta.status === 401 || respuesta.status === 403 ? 'permission' :
                respuesta.status >= 500 ? 'server' : 'validation';
            throw error;
        }
        return cuerpo;
    };
    const obtenerTrabajadoresOffline = async () => {
        const state = await readState();
        return trabajadoresOffline.filter(persona => state?.cosecheros?.some(item => item.codigo === persona.codigo));
    };
    const identificar = async texto => {
        texto = texto.trim();
        if (busy || !form.hidden) return;
        bloquear(true);
        try {
            await detener();
            estado('Comprobando el QR en AgroKODIT...');
            let persona;
            try { persona = await api(app.dataset.identificar, {codigo: texto}); }
            catch (error) {
                if (!error.network) throw error;
                const trabajadores = await obtenerTrabajadoresOffline();
                const local = trabajadores.find(item => item.codigo === texto.trim());
                if (!local) throw new Error('No se pudo validar este QR sin conexión. No se asociará a otra persona.');
                persona = {nombre: local.nombre, rut: local.rut, huerto: local.huerto || 'Sin huerto asignado', capachos_hoy: local.capachos_hoy || 0, estado_asistencia: local.estado_asistencia || 'Sin asistencia registrada', ultimo_registro: local.ultimo_registro || 'Sin registros', confirmacion: ''};
                estado('QR validado con los datos cargados previamente. Quedará pendiente de confirmación del servidor.');
            }
            codigo = texto; confirmacion = persona.confirmacion;
            trabajadorNombre = persona.nombre;
            $('nombre-cosechero-capachos').textContent = persona.nombre;
            $('rut-cosechero-capachos').textContent = persona.rut ? `RUT: ${persona.rut}` : '';
            $('huerto-cosechero-capachos').textContent = `Huerto: ${persona.huerto || 'Sin huerto asignado'}`;
            $('total-capachos-cosechero').textContent = `Capachos registrados hoy: ${persona.capachos_hoy || 0}`;
            $('estado-asistencia-cosechero').textContent = `Asistencia: ${persona.estado_asistencia || 'Sin asistencia registrada'}`;
            $('ultimo-registro-capachos').textContent = `Último registro de producción: ${persona.ultimo_registro || 'Sin registros'}`;
            $('cantidad-capachos').value = '1';
            $('resultado-capachos').hidden = true;
            form.hidden = false;
            estado('Cosechero identificado. Ingresa la cantidad de capachos.');
            $('cantidad-capachos').focus();
        } catch (error) { estado(error.message || 'No se pudo identificar el QR.'); }
        finally { bloquear(false); }
    };
    $('abrir-camara-capachos').addEventListener('click', async () => {
        if (busy || scanning || !form.hidden) return;
        if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
            estado('La cámara no está disponible. Usa HTTPS o localhost, o selecciona una imagen QR.'); return;
        }
        if (typeof Html5Qrcode === 'undefined') { estado('No se pudo cargar el escáner. Actualiza la página.'); return; }
        bloquear(true);
        try {
            scanner ||= new Html5Qrcode('camara-capachos', {formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE], verbose: false});
            await scanner.start({facingMode: 'environment'}, {fps: 8}, texto => identificar(texto), () => {});
            scanning = true; $('cerrar-camara-capachos').hidden = false;
            estado('Apunta la cámara al QR del cosechero.');
        } catch (_) { estado('No se pudo abrir la cámara. Revisa el permiso del navegador o selecciona una imagen QR.'); }
        finally { bloquear(false); }
    });
    $('cerrar-camara-capachos').addEventListener('click', () => detener().then(() => estado('Cámara cerrada.')));
    $('archivo-capachos').addEventListener('change', async event => {
        const archivo = event.target.files[0];
        if (!archivo || busy || !form.hidden) return;
        bloquear(true);
        try {
            scanner ||= new Html5Qrcode('camara-capachos', {formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE], verbose: false});
            const texto = await scanner.scanFile(archivo, false);
            bloquear(false);
            await identificar(texto);
        } catch (_) { estado('No se pudo leer el QR de la imagen.'); }
        finally { bloquear(false); event.target.value = ''; }
    });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const cantidad = $('cantidad-capachos').value;
        const kilos = $('kilos-capachos').value;
        const bins = $('bines-capachos').value;
        if (!form.reportValidity() || (![cantidad, kilos, bins].some(valor => valor && Number(valor) > 0))) {
            estado('Ingresa al menos capachos, kilos o bines.'); return;
        }
        bloquear(true); solicitud ||= crypto.randomUUID();
        entregaOriginal ||= new Date().toISOString();
        const envio = {codigo, confirmacion, solicitud, identidad_confirmada: true, cantidad, kilos, bins, registrada_en: entregaOriginal};
        if ($('planilla-capachos').value) envio.planilla = $('planilla-capachos').value;
        try {
            if (!envio.confirmacion) envio.confirmacion = (await api(app.dataset.identificar, {codigo})).confirmacion;
            const resultado = await api(app.dataset.registrar, envio);
            await cargarResumen();
            await cola({id: solicitud, ...envio, trabajadorNombre, estado: 'guardado', error: ''});
            form.hidden = true; $('resultado-capachos').hidden = false;
            $('detalle-resultado-capachos').textContent = `${resultado.trabajador}: entrega confirmada. Total diario: ${resultado.total_dia} capachos (${resultado.fecha} ${resultado.hora}).`;
            solicitud = null; entregaOriginal = null; estado(resultado.mensaje); await refrescarFilas();
        } catch (error) {
            if (error.network) {
                await cola({id: solicitud, ...envio, trabajadorNombre, estado: 'pendiente', error: 'Sin conexión: pendiente de enviar.'});
                form.hidden = true; $('resultado-capachos').hidden = false; $('detalle-resultado-capachos').textContent = `${trabajadorNombre}: ${cantidad} capachos conservados en este dispositivo.`; estado('Pendiente guardado. Se sincronizará al volver la conexión.'); solicitud = null; entregaOriginal = null;
            } else estado(error.message || 'No se pudo guardar la entrega.');
        }
        finally { bloquear(false); }
    });
    $('cancelar-capachos').addEventListener('click', () => { form.hidden = true; solicitud = null; entregaOriginal = null; estado('Listo para escanear otro trabajador.'); bloquear(false); });
    $('otro-capacho').addEventListener('click', () => { $('resultado-capachos').hidden = true; estado('Listo para escanear otro cosechero.'); $('abrir-camara-capachos').click(); });
    document.addEventListener('visibilitychange', () => { if (document.hidden) detener().catch(() => {}); });
    window.addEventListener('pagehide', () => { detener().catch(() => {}); });
    const sincronizar = async () => {
        if (busy || !navigator.onLine) { estado('Sin conexión. Los pendientes permanecen guardados.'); return; }
        bloquear(true);
        try {
            const state = await readState();
            for (const item of state.capachos || []) {
                if (item.estado === 'guardado') continue;
                await saveState(current => { const found = current.capachos.find(row => row.id === item.id); if (found) found.estado = 'sincronizando'; return current; }); await refrescarFilas();
                try {
                    const confirmada = await api(app.dataset.identificar, {codigo: item.codigo});
                    const payload = {codigo: item.codigo, confirmacion: confirmada.confirmacion,
                        solicitud: item.solicitud || item.id, identidad_confirmada: true,
                        cantidad: item.cantidad, kilos: item.kilos || '', bins: item.bins || '',
                        registrada_en: item.registrada_en};
                    if (item.planilla) payload.planilla = item.planilla;
                    await api(app.dataset.registrar, payload);
                    await cargarResumen();
                    await saveState(current => { const found = current.capachos.find(row => row.id === item.id); if (found) { found.estado = 'guardado'; found.error = ''; } return current; });
                }
                catch (error) {
                    await saveState(current => { const found = current.capachos.find(row => row.id === item.id); if (found) { found.estado = error.network ? 'pendiente' : 'error'; found.error = error.message; } return current; });
                    if (error.network) break;
                }
            }
            await refrescarFilas(); estado('Sincronización de pendientes finalizada.');
        } finally { bloquear(false); }
    };
    $('sincronizar-capachos').addEventListener('click', sincronizar);
    window.addEventListener('online', sincronizar);
    refrescarFilas();
    renderTrabajadores();
    saveState(state => ({...(state || {}), cosecheros: trabajadoresOffline, capachos: state?.capachos || []})).catch(() => {});

    const fechaResumen = $('fecha-resumen-planillera');
    const fechaLocal = () => { const ahora = new Date(); const offset = ahora.getTimezoneOffset() * 60000; return new Date(ahora - offset).toISOString().slice(0, 10); };
    fechaResumen.value = fechaLocal();
    const cargarResumen = async () => {
        try {
            const respuesta = await fetch(`${app.dataset.resumen}?fecha=${encodeURIComponent(fechaResumen.value)}`, {credentials: 'same-origin', cache: 'no-store'});
            if (!respuesta.ok) return;
            const datos = await respuesta.json();
            const tbody = $('filas-resumen-planillera'); tbody.replaceChildren();
            if (!datos.filas.length) { const fila = document.createElement('tr'); fila.innerHTML = '<td colspan="6">No hay producción registrada para esta fecha.</td>'; tbody.append(fila); }
            for (const item of datos.filas) {
                const fila = document.createElement('tr');
                [item.nombre, item.rut, item.capachos, item.kilos, item.bines, item.entregas.map(entrega => `${entrega.hora}: ${entrega.capachos} cap., ${entrega.kilos} kg, ${entrega.bines} bines`).join(' · ')].forEach(valor => { const celda = document.createElement('td'); celda.textContent = valor; fila.append(celda); });
                tbody.append(fila);
            }
            $('total-capachos-planillera').textContent = datos.totales.capachos;
            $('total-kilos-planillera').textContent = datos.totales.kilos;
            $('total-bines-planillera').textContent = datos.totales.bines;
        } catch (_) { /* Mantener el último resumen visible si la red falla. */ }
    };
    fechaResumen.addEventListener('change', cargarResumen);
    cargarResumen();
})();
