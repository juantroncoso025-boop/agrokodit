(() => {
    const app = document.getElementById('aplicacion-qr');
    if (!app) return;
    const $ = id => document.getElementById(id);
    const form = $('confirmar-qr');
    const esCosecha = app.dataset.modo === 'cosecha';
    let scanner = null, scanning = false, busy = false, codigo = '', confirmacion = '', pendiente = null;
    const estado = mensaje => { $('estado-qr').textContent = mensaje; };
    const controles = ocupado => {
        busy = ocupado;
        $('abrir-camara').disabled = ocupado || Boolean(pendiente);
        $('archivo-qr').disabled = ocupado || Boolean(pendiente);
        for (const boton of form.querySelectorAll('button')) boton.disabled = ocupado || Boolean(pendiente);
        if (esCosecha) for (const campo of form.querySelectorAll('input:not([name="csrfmiddlewaretoken"]), select, textarea')) campo.disabled = ocupado || Boolean(pendiente);
        $('reintentar-qr').disabled = ocupado;
    };
    const api = async (url, datos) => {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 20000);
        try {
            const respuesta = await fetch(url, {method: 'POST', credentials: 'same-origin', cache: 'no-store',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value},
                body: JSON.stringify(datos), signal: controller.signal});
            if (respuesta.redirected) {
                const error = new Error('La sesión cambió. Vuelve a iniciar sesión para continuar.');
                error.status = 401;
                throw error;
            }
            if (!respuesta.headers.get('Content-Type')?.includes('application/json')) {
                const error = new Error(respuesta.status >= 500 ? 'El servidor no confirmó el envío. Reintenta la misma solicitud.' : 'La sesión cambió. Vuelve a iniciar sesión para continuar.');
                error.status = respuesta.status >= 500 ? respuesta.status : 401;
                throw error;
            }
            let datosRespuesta;
            try { datosRespuesta = await respuesta.json(); }
            catch (_) {
                const error = new Error('La respuesta quedó incompleta. Reintenta la misma solicitud.');
                error.status = 503;
                throw error;
            }
            if (!respuesta.ok || datosRespuesta.error) {
                const error = new Error(datosRespuesta.error || 'No se pudo completar la solicitud.');
                error.status = respuesta.status;
                throw error;
            }
            return datosRespuesta;
        } finally { clearTimeout(timeout); }
    };
    const cerrar = async () => {
        if (scanner && scanning) {
            await scanner.stop();
            scanning = false;
        }
        $('cerrar-camara').hidden = true;
    };
    const identificar = async texto => {
        if (busy || pendiente) return;
        controles(true);
        try {
            await cerrar();
            form.hidden = true;
            $('resultado-qr').hidden = true;
            estado('Comprobando el código en AgroKODIT…');
            const persona = await api(app.dataset.identificar, {codigo: texto});
            if (esCosecha && persona.tipo === 'cosecha') {
                window.location.assign(persona.url);
                return;
            }
            codigo = texto; confirmacion = persona.confirmacion;
            $('nombre-trabajador-qr').textContent = persona.nombre;
            $('rol-trabajador-qr').textContent = persona.rol;
            $('estado-trabajador-qr').textContent = `RUT: ${persona.rut} · Estado de hoy: ${persona.estado_asistencia}${persona.entrada ? ` · Entrada: ${persona.entrada}` : ''}${persona.salida ? ` · Salida: ${persona.salida}` : ''}`;
            if (esCosecha) $('rut-trabajador-qr').textContent = `RUT: ${persona.rut}`;
            $('identidad-qr').checked = false;
            form.hidden = false;
            estado(esCosecha ? 'Verifica la identidad del cosechador y completa los datos de su cosecha.' : 'Verifica la identidad del trabajador y selecciona entrada o salida.');
        } catch (error) { estado(error.message || 'No se pudo identificar el código.'); }
        finally { controles(false); }
    };
    $('abrir-camara').addEventListener('click', async () => {
        if (busy || pendiente || scanning) return;
        if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
            estado('La cámara no está disponible. Usa HTTPS o localhost y un navegador compatible; también puedes seleccionar una imagen.');
            return;
        }
        if (typeof Html5Qrcode === 'undefined') { estado('No se pudo cargar el escáner. Actualiza la página.'); return; }
        controles(true);
        try {
            scanner ||= new Html5Qrcode('camara-qr', {formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE], verbose: false});
            form.hidden = true;
            await scanner.start({facingMode: 'environment'}, {fps: 8}, texto => {
                if (!busy && !pendiente) identificar(texto);
            }, () => {});
            scanning = true;
            $('cerrar-camara').hidden = false;
            estado('Apunta la cámara al código QR del trabajador.');
        } catch (error) {
            estado('No se pudo abrir la cámara. Revisa el permiso del navegador y que otra aplicación no la esté usando. Puedes seleccionar una imagen del QR.');
        } finally { controles(false); }
    });
    $('cerrar-camara').addEventListener('click', () => cerrar().then(() => estado('Cámara cerrada.')));
    $('archivo-qr').addEventListener('change', async event => {
        const archivo = event.target.files[0];
        if (!archivo || busy || pendiente) return;
        controles(true);
        try {
            await cerrar();
            scanner ||= new Html5Qrcode('camara-qr', {formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE], verbose: false});
            const texto = await scanner.scanFile(archivo, false);
            controles(false);
            await identificar(texto);
        } catch (_) { estado('No se pudo leer un QR en esa imagen. Selecciona una imagen nítida del código.'); }
        finally { controles(false); event.target.value = ''; }
    });
    const enviar = async () => {
        if (!pendiente || busy) return;
        controles(true);
        try {
            const resultado = await api(app.dataset.registrar, pendiente);
            pendiente = null;
            form.hidden = true;
            $('reintentar-qr').hidden = true;
            $('resultado-qr').hidden = false;
            if (esCosecha) {
                $('detalle-resultado-qr').textContent = `${resultado.trabajador} · ${resultado.fecha} · ${resultado.hora} (Chile) · ${resultado.cuartel} · ${resultado.kilos} kilos · ${resultado.estado} · ${resultado.almacenamiento}`;
                if (resultado.valor_texto) $('detalle-resultado-qr').textContent += ` · ${resultado.variedad} · Precio por kilo: ${resultado.precio_texto} · Valor de producción: ${resultado.valor_texto} (no corresponde al sueldo)`;
                $('ver-cosecha-qr').href = resultado.url;
            } else {
                $('detalle-resultado-qr').textContent = `${resultado.fecha} · Entrada: ${resultado.entrada} · Salida: ${resultado.salida || '—'} · Horario de Chile · ${resultado.atlas}`;
            }
            estado(resultado.mensaje);
        } catch (error) {
            // Conservar el UUID y la acción si pudo llegar al servidor: nunca alternar entrada/salida al reintentar.
            if (error.status && error.status < 500) pendiente = null;
            $('reintentar-qr').hidden = !pendiente;
            estado(error.message || (esCosecha ? 'No se pudo confirmar la conexión. Reintenta la misma cosecha.' : 'No se pudo confirmar la conexión. Reintenta la misma marcación.'));
        } finally { controles(false); }
    };
    form.addEventListener('submit', event => {
        event.preventDefault();
        if (busy || pendiente || !form.reportValidity()) return;
        pendiente = {codigo, confirmacion, solicitud: crypto.randomUUID(), identidad_confirmada: true};
        if (esCosecha) {
            pendiente.cosecha = {};
            for (const campo of form.querySelectorAll('[name]')) {
                if (campo.name !== 'csrfmiddlewaretoken') pendiente.cosecha[campo.name] = campo.value;
            }
            const datos = pendiente.cosecha;
            const seleccion = form.querySelector('[name="variedad"]');
            const variedad = seleccion?.selectedOptions?.[0]?.textContent || datos.fruta || 'la variedad seleccionada';
            $('resumen-confirmacion-cosecha').textContent = `${$('nombre-trabajador-qr').textContent}\n${datos.kilos} kilos de ${variedad}\nFecha: ${datos.fecha}\nPredio: ${datos.predio}\nHuerto: ${datos.huerto}\nCuartel: ${datos.cuartel}\nObservaciones: ${datos.observaciones || 'Sin observaciones'}`;
            if (app.dataset.precio) $('resumen-confirmacion-cosecha').textContent += `\n${app.dataset.resumenPrecio || 'El precio vigente y el valor de producción se confirmarán al guardar.'}`;
            controles(false);
            $('confirmacion-cosecha').showModal();
            return;
        } else pendiente.accion = event.submitter.value;
        enviar();
    });
    if (esCosecha) {
        const cancelar = () => { pendiente = null; $('confirmacion-cosecha').close(); controles(false); };
        $('cancelar-cosecha').addEventListener('click', cancelar);
        $('confirmacion-cosecha').addEventListener('cancel', cancelar);
        $('guardar-cosecha-confirmada').addEventListener('click', () => {
            $('confirmacion-cosecha').close();
            enviar();
        });
    }
    $('reintentar-qr').addEventListener('click', enviar);
    $('escanear-otro').addEventListener('click', () => { $('resultado-qr').hidden = true; $('abrir-camara').click(); });
    document.addEventListener('visibilitychange', () => { if (document.hidden) cerrar().catch(() => {}); });
    window.addEventListener('pagehide', () => { cerrar().catch(() => {}); });
    if (new URLSearchParams(window.location.search).get('iniciar') === '1') $('abrir-camara').click();
})();
