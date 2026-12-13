(() => {
    const app = document.querySelector('.offline-app');
    if (!app) return;
    const store = globalThis.AgroOfflineStore;
    const nombres = globalThis.AgroNombresTrabajador;
    const $ = id => document.getElementById(id);
    const titles = {trabajadores: 'Trabajadores', asistencias: 'Asistencia', cosechas: 'Cosechas', planillas: 'Planillas', capachos: 'Capachos'};
    const form = $('registro-offline');
    let state = null, module = 'trabajadores', editing = null, busy = false, installPrompt = null;
    const status = text => { $('estado-offline').textContent = text; };
    const usable = () => state && !state.bloqueado;
    const today = () => {
        const parts = new Intl.DateTimeFormat('en', {timeZone: 'America/Santiago', year: 'numeric', month: '2-digit', day: '2-digit'}).formatToParts(new Date());
        const part = type => parts.find(item => item.type === type).value;
        return `${part('year')}-${part('month')}-${part('day')}`;
    };
    const uuid = () => {
        if (crypto.randomUUID) return crypto.randomUUID();
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
        const hex = [...bytes].map(value => value.toString(16).padStart(2, '0')).join('');
        return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
    };
    const node = (tag, text, className) => {
        const result = document.createElement(tag);
        if (text !== undefined) result.textContent = text;
        if (className) result.className = className;
        return result;
    };
    const errorMessage = data => {
        const fields = Object.entries(data.campos || {}).flatMap(([name, errors]) => errors.map(error => `${name === '__all__' ? 'Registro' : name}: ${error.message}`));
        return [data.error, ...fields].filter(Boolean).join('\n');
    };
    const api = async (url, options = {}) => {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 15000);
        try {
            const response = await fetch(url, {...options, credentials: 'same-origin', cache: 'no-store', signal: controller.signal});
            const data = await response.json().catch(() => ({error: response.status === 403 ? 'La sesión o sus permisos cambiaron. Inicia sesión y vuelve a intentarlo.' : 'El servidor no respondió con datos válidos.'}));
            if (!response.ok) {
                const error = new Error(errorMessage(data));
                error.status = response.status;
                throw error;
            }
            return data;
        } finally { clearTimeout(timeout); }
    };
    const setBusy = value => {
        busy = value;
        $('preparar-offline').disabled = value;
        $('sincronizar-offline').disabled = value || !usable() || !(state?.pendientes?.length);
        $('nuevo-offline').disabled = value;
        $('borrar-offline').disabled = value;
        form.querySelector('[type=submit]').disabled = value;
    };
    const requireOwner = (current, owner) => {
        if (!current || current.bloqueado || current.snapshot.usuario.id !== owner) throw new Error('La cuenta del dispositivo cambió. Vuelve a abrir esta pantalla.');
    };
    const allRows = selected => [
        ...state.snapshot.registros[selected].map(row => ({...row, pendiente: false})),
        ...state.pendientes.filter(item => item.modulo === selected).map(item => ({id: `local:${item.id}`, datos: item.datos, valores: item.valores, etiqueta: item.etiqueta, activo: item.datos.activo !== false, cerrada: false, pendiente: true})),
    ];
    const fillOptions = (field, options, blank = 'Selecciona una opción') => {
        field.replaceChildren(new Option(blank, ''));
        for (const option of options) field.add(new Option(option.label, String(option.value)));
    };
    const workerOptions = () => {
        const downloaded = state.snapshot.opciones.trabajadores.map(item => ({value: item.id, label: `${nombres.completo(item)} (${item.rut})`}));
        const pending = allRows('trabajadores').filter(row => row.pendiente && row.activo).map(row => ({value: row.id, label: row.etiqueta}));
        return [...downloaded, ...pending];
    };
    const render = () => {
        $('trabajo-offline').hidden = !usable();
        $('borrar-offline').hidden = !state;
        $('sincronizar-offline').disabled = busy || !usable() || !(state?.pendientes?.length);
        if (!state) {
            $('perfil-offline').textContent = '';
            return;
        }
        if (state.bloqueado) {
            $('perfil-offline').textContent = 'Los datos locales están bloqueados. Inicia sesión con la cuenta que preparó este dispositivo para recuperarlos.';
            form.hidden = true;
            return;
        }
        const snapshot = state.snapshot;
        $('perfil-offline').textContent = `${snapshot.usuario.nombre} · ${snapshot.usuario.rol} · Última descarga: ${new Date(snapshot.descargado).toLocaleString('es-CL')} · ${state.pendientes.length} pendiente(s)`;
        const available = Object.keys(titles).filter(key => snapshot.permisos[key].ver || snapshot.permisos[key].crear);
        if (!available.includes(module)) module = available[0];
        for (const button of app.querySelectorAll('[data-modulo]')) {
            button.hidden = !available.includes(button.dataset.modulo);
            if (button.dataset.modulo === module) button.setAttribute('aria-current', 'page');
            else button.removeAttribute('aria-current');
        }
        $('titulo-registros').textContent = titles[module] || 'No hay módulos disponibles para esta cuenta';
        $('nuevo-offline').hidden = !module || !snapshot.permisos[module].crear;
        if (form.dataset.modulo !== module || !module || !snapshot.permisos[module].crear) form.hidden = true;
        $('filtrar-rol-offline').hidden = $('etiqueta-filtrar-rol').hidden = module !== 'trabajadores';
        $('columnas-offline').replaceChildren();
        $('filas-offline').replaceChildren();
        if (module) {
            const columns = [...snapshot.columnas[module], 'Estado local'];
            const heading = node('tr');
            for (const title of columns) { const th = node('th', title); th.scope = 'col'; heading.append(th); }
            $('columnas-offline').append(heading);
            const query = $('buscar-offline').value.trim().toLocaleLowerCase('es');
            const role = $('filtrar-rol-offline').value;
            const rows = allRows(module).filter(row => {
                if (module === 'trabajadores' && role && row.datos.rol_laboral !== (role === 'sin_asignar' ? '' : role)) return false;
                const texto = row.valores.join(' ').toLocaleLowerCase('es');
                return query.split(/\s+/).every(palabra => texto.includes(palabra));
            });
            for (const row of rows) {
                const tr = node('tr');
                for (const value of row.valores) tr.append(node('td', value));
                tr.append(node('td', row.pendiente ? 'Pendiente de sincronizar' : 'Sincronizado', row.pendiente ? 'estado-pendiente' : ''));
                $('filas-offline').append(tr);
            }
            if (!rows.length) {
                const tr = node('tr'), td = node('td', 'No hay registros descargados o pendientes para estos filtros.');
                td.colSpan = columns.length; tr.append(td); $('filas-offline').append(tr);
            }
        }
        $('lista-pendientes').replaceChildren();
        for (const item of state.pendientes) {
            const li = node('li');
            li.append(node('strong', `${titles[item.modulo]} · ${item.etiqueta}`));
            li.append(node('p', item.error || 'Guardado en este dispositivo. Pendiente de enviar.'));
            if (item.corregible) {
                const correct = node('button', 'Corregir', 'boton salir'); correct.type = 'button';
                correct.disabled = busy;
                correct.addEventListener('click', () => { module = item.modulo; render(); openForm(item); });
                li.append(correct);
            }
            const discard = node('button', 'Descartar pendiente', 'boton salir'); discard.type = 'button';
            discard.disabled = busy;
            discard.addEventListener('click', () => discardPending(item).catch(error => status(error.message)));
            li.append(discard);
            $('lista-pendientes').append(li);
        }
        if (!state.pendientes.length) $('lista-pendientes').append(node('li', 'No hay registros pendientes.'));
    };
    const openForm = item => {
        if (!usable() || busy || !state.snapshot.permisos[module].crear) return;
        editing = item ? item.id : null;
        form.dataset.modulo = module;
        $('campos-offline').replaceChildren($( `form-${module}` ).content.cloneNode(true));
        $('titulo-formulario-offline').textContent = `${item ? 'Corregir' : 'Registrar'} · ${titles[module]}`;
        $('error-formulario-offline').textContent = '';
        const fields = form.elements;
        if (fields.fecha) { fields.fecha.value = today(); fields.fecha.max = today(); }
        if (fields.fecha_ingreso) fields.fecha_ingreso.value = today();
        if (fields.supervisor) fillOptions(fields.supervisor, state.snapshot.opciones.supervisores.map(user => ({value: user.id, label: user.username})), 'Sin asignar');
        if (fields.trabajador) fillOptions(fields.trabajador, workerOptions(), 'Selecciona un trabajador');
        if (fields.planilla) fillOptions(fields.planilla, allRows('planillas').filter(row => !row.cerrada).map(row => ({value: row.id, label: row.etiqueta})), 'Selecciona una planilla');
        if (fields.rol_laboral && !state.snapshot.asigna_rol) form.querySelector('[data-campo-rol]').remove();
        if (item) {
            const data = module === 'trabajadores' ? {...item.datos, ...nombres.adaptar(item.datos)} : item.datos;
            for (const [key, value] of Object.entries(data)) {
                const field = fields[key];
                if (!field) continue;
                if (field.tagName === 'SELECT' && ![...field.options].some(option => option.value === String(value))) {
                    field.add(new Option(item.referencias?.[key] || 'Referencia pendiente', String(value)));
                }
                if (field.type === 'checkbox') field.checked = Boolean(value);
                else field.value = value;
            }
        }
        form.hidden = false;
        form.scrollIntoView({block: 'start', behavior: 'smooth'});
    };
    const normalizeRut = value => {
        const text = value.trim().toUpperCase();
        if (!/^(?:\d{1,8}|\d{1,2}(?:\.\d{3}){1,2})-?[\dK]$/.test(text)) throw new Error('Ingresa un RUT válido, por ejemplo 12345678-5.');
        const raw = text.replace(/[.-]/g, '');
        const number = String(Number(raw.slice(0, -1))), digit = raw.slice(-1);
        let sum = 0;
        [...number].reverse().forEach((value, index) => { sum += Number(value) * (2 + index % 6); });
        const check = 11 - sum % 11;
        if (number === '0' || digit !== (check === 11 ? '0' : check === 10 ? 'K' : String(check))) throw new Error('El dígito verificador del RUT no es correcto.');
        return `${number}-${digit}`;
    };
    const validate = data => {
        if (module === 'trabajadores') {
            data.rut = normalizeRut(data.rut);
            if (data.rol_laboral && data.rut === state.snapshot.usuario.nombre) throw new Error('No puedes asignarte ni cambiar tu propio rol laboral.');
            if (allRows(module).some(row => row.id !== `local:${editing}` && row.datos.rut === data.rut)) throw new Error('Ya existe un trabajador con ese RUT en el dispositivo.');
        }
        if (data.fecha && data.fecha > today()) throw new Error('La fecha no puede ser futura.');
        if (module === 'asistencias') {
            if (data.estado === 'presente' && !data.entrada) throw new Error('Indica la hora de entrada.');
            if (data.estado !== 'presente' && (data.entrada || data.salida)) throw new Error('Una ausencia o permiso no debe contener horas trabajadas.');
            if (data.salida && (!data.entrada || data.salida < data.entrada)) throw new Error('La salida debe ser posterior o igual a la entrada.');
            if (allRows(module).some(row => row.id !== `local:${editing}` && String(row.datos.trabajador) === String(data.trabajador) && row.datos.fecha === data.fecha)) throw new Error('Ya hay asistencia para este trabajador y fecha en el dispositivo.');
        }
        if (module === 'cosechas' && ![data.cajas, data.bins, data.kilos].some(value => Number(value) > 0)) throw new Error('Registra al menos una caja, un bin o una cantidad de kilos positiva.');
        if (module === 'capachos' && ![data.cantidad, data.kilos, data.bins].some(value => Number(value) > 0)) throw new Error('Registra al menos capachos, kilos o bines positivos.');
        if (module === 'planillas' && allRows(module).some(row => row.id !== `local:${editing}` && row.datos.fecha === data.fecha && row.datos.cuartel === data.cuartel)) throw new Error('Ya hay una planilla para ese cuartel y fecha.');
    };
    const displayRow = data => {
        const selected = name => form.elements[name]?.selectedOptions?.[0]?.textContent || 'Sin asignar';
        if (module === 'trabajadores') return [data.rut, nombres.completo(data), data.rol_laboral ? selected('rol_laboral') : 'Sin asignar', selected('supervisor'), data.activo ? 'Activo' : 'Inactivo'];
        if (module === 'asistencias') return [data.fecha, selected('trabajador'), selected('estado'), data.entrada || '—', data.salida || '—', 'Pendiente'];
        if (module === 'planillas') return [data.fecha, data.cuartel, 'Abierta'];
        const planilla = allRows('planillas').find(row => String(row.id) === String(data.planilla));
        if (module === 'capachos') return [data.registrada_en?.slice(0, 10) || today(), selected('trabajador'), planilla?.datos.cuartel || selected('planilla'), data.cantidad, data.bins, data.kilos];
        return [planilla?.datos.fecha || '', selected('trabajador'), planilla?.datos.cuartel || selected('planilla'), data.cajas, data.bins, data.kilos];
    };
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (!usable() || busy) return;
        if (form.dataset.modulo !== module || !state.snapshot.permisos[module].crear) {
            status('Los permisos o el módulo cambiaron. Abre el formulario nuevamente.');
            return;
        }
        setBusy(true);
        const owner = state.snapshot.usuario.id;
        try {
            const data = Object.fromEntries([...new FormData(form)].map(([key, value]) => [key, value.trim()]));
            if (form.elements.activo) data.activo = form.elements.activo.checked;
            validate(data);
            const values = displayRow(data);
            const label = module === 'trabajadores' ? `${nombres.completo(data)} (${data.rut})` : module === 'planillas' ? `${data.fecha} · ${data.cuartel}` : values.slice(0, 3).join(' · ');
            const refs = {};
            for (const key of ['trabajador', 'planilla']) if (form.elements[key]) refs[key] = form.elements[key].selectedOptions[0]?.textContent;
            if (module === 'capachos') data.registrada_en = data.registrada_en || new Date().toISOString();
            const item = {id: editing || uuid(), modulo: module, datos: data, valores: values, etiqueta: label, referencias: refs, creado: new Date().toISOString()};
            state = await store.update(current => {
                requireOwner(current, owner);
                if (editing) {
                    const previous = current.pendientes.find(entry => entry.id === editing);
                    if (!previous?.corregible) throw new Error('Este registro cambió en otra pestaña. Actualiza la pantalla.');
                    current.pendientes = current.pendientes.map(entry => entry.id === editing ? item : entry);
                } else current.pendientes.push(item);
                return current;
            });
            form.hidden = true; editing = null;
            render(); status('Registro guardado en este dispositivo. Falta sincronizarlo con AgroKODIT.');
        } catch (error) { $('error-formulario-offline').textContent = error.message; }
        finally { setBusy(false); render(); }
    });
    const snapshot = async () => {
        const remote = await api(app.dataset.descargar);
        const {csrf, ...data} = remote;
        let mismatch = false;
        state = await store.update(current => {
            if (current && current.snapshot.usuario.id !== data.usuario.id) {
                current.bloqueado = true;
                mismatch = true;
                return current;
            }
            return {...current, snapshot: data, pendientes: current?.pendientes || [], bloqueado: false};
        });
        if (mismatch) throw new Error('Este dispositivo está preparado para otra cuenta. Cierra esta sesión o borra los datos locales antes de preparar otra cuenta.');
        return csrf;
    };
    const sessionFailure = async error => {
        if (error.status === 401 || error.status === 403) {
            state = await store.update(current => { if (current) current.bloqueado = true; return current; });
        }
    };
    $('preparar-offline').addEventListener('click', async () => {
        if (busy) return;
        setBusy(true); status('Descargando los datos y preparando el acceso sin conexión…');
        try {
            if (!window.isSecureContext || !window.agroOfflineReady) throw new Error('Abre AgroKODIT mediante HTTPS para preparar este celular. En el computador también funciona en localhost.');
            await window.agroOfflineReady;
            await snapshot();
            if (navigator.storage?.persist) await navigator.storage.persist().catch(() => false);
            form.hidden = true;
            status('Dispositivo preparado. Ya puedes consultar y registrar sin conexión. Instala AgroKODIT o añádelo a la pantalla de inicio.');
        } catch (error) {
            await sessionFailure(error);
            status(error.message || 'No se pudo preparar el dispositivo. Revisa la conexión.');
        } finally { setBusy(false); render(); }
    });
    const synchronize = async () => {
        if (busy || !usable()) return;
        setBusy(true); status('Sincronizando los registros pendientes…');
        let sent = 0, failures = 0;
        try {
            const csrf = await snapshot();
            const owner = state.snapshot.usuario.id;
            const pending = [...state.pendientes];
            for (const item of pending) {
                try {
                    const result = await api(app.dataset.sincronizar, {
                        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
                        body: JSON.stringify({id: item.id, modulo: item.modulo, datos: item.datos}),
                    });
                    state = await store.update(current => {
                        requireOwner(current, owner);
                        current.pendientes = current.pendientes.filter(entry => entry.id !== item.id);
                        const rows = current.snapshot.registros[item.modulo];
                        current.snapshot.registros[item.modulo] = [...rows.filter(row => row.id !== result.registro.id), result.registro];
                        if (item.modulo === 'trabajadores' && result.registro.activo) {
                            const data = result.registro.datos;
                            current.snapshot.opciones.trabajadores = [
                                ...current.snapshot.opciones.trabajadores.filter(row => row.id !== result.registro.id),
                                {id: result.registro.id, rut: data.rut, ...nombres.adaptar(data)},
                            ];
                        }
                        return current;
                    });
                    sent++;
                } catch (error) {
                    if (error.status === 401) throw error;
                    state = await store.update(current => {
                        requireOwner(current, owner);
                        const queued = current.pendientes.find(entry => entry.id === item.id);
                        if (queued) { queued.error = error.message || 'No se pudo enviar. Se conservará para reintentar.'; queued.corregible = error.status === 400; }
                        return current;
                    });
                    failures++;
                    if (!error.status || error.status >= 500) throw error;
                }
            }
            // Mantener la copia recién confirmada si la conexión cae al actualizar.
            try { await snapshot(); } catch (error) { await sessionFailure(error); }
            status(`${sent} registro(s) sincronizado(s). ${state?.pendientes.length || 0} pendiente(s) en el dispositivo.${failures ? ' Revisa los registros que requieren atención.' : ''}`);
        } catch (error) {
            await sessionFailure(error);
            status(`${sent} registro(s) sincronizado(s). ${error.message || 'Se perdió la conexión.'} Los demás pendientes siguen guardados en este dispositivo.`);
        } finally { setBusy(false); render(); }
    };
    const iniciarSincronizacion = () => {
        if (navigator.locks) navigator.locks.request('agrokodit-sincronizar', {ifAvailable: true}, lock => lock ? synchronize() : status('La sincronización ya está abierta en otra pestaña.'));
        else synchronize();
    };
    $('sincronizar-offline').addEventListener('click', iniciarSincronizacion);
    const discardPending = async item => {
        if (busy || !usable()) return;
        const dependent = state.pendientes.some(entry => Object.values(entry.datos).includes(`local:${item.id}`));
        if (dependent) { status('Hay registros pendientes que dependen de este trabajador o planilla. Corrígelos o descártalos primero.'); return; }
        if (!window.confirm('¿Descartar este pendiente del dispositivo? Si un envío anterior ya llegó al servidor, ese registro no se eliminará.')) return;
        const owner = state.snapshot.usuario.id;
        state = await store.update(current => {
            requireOwner(current, owner);
            if (current.pendientes.some(entry => Object.values(entry.datos).includes(`local:${item.id}`))) throw new Error('Otro registro depende de este pendiente.');
            current.pendientes = current.pendientes.filter(entry => entry.id !== item.id);
            return current;
        });
        form.hidden = true; render(); status('Pendiente descartado del dispositivo.');
    };
    $('borrar-offline').addEventListener('click', async () => {
        if (busy || !window.confirm('¿Borrar todos los datos locales de AgroKODIT? Se perderán los pendientes que no hayas sincronizado. Los datos del servidor se conservan.')) return;
        try { await store.forget(); state = null; form.hidden = true; render(); status('Datos locales borrados.'); }
        catch (error) { status(error.message || 'No se pudieron borrar los datos locales.'); }
    });
    for (const button of app.querySelectorAll('[data-modulo]')) button.addEventListener('click', () => { if (busy) return; module = button.dataset.modulo; form.hidden = true; render(); });
    $('nuevo-offline').addEventListener('click', () => openForm(null));
    $('cancelar-offline').addEventListener('click', () => { form.hidden = true; editing = null; });
    $('buscar-offline').addEventListener('input', () => usable() && render());
    $('filtrar-rol-offline').addEventListener('change', () => usable() && render());
    window.addEventListener('beforeinstallprompt', event => { event.preventDefault(); installPrompt = event; $('instalar-offline').hidden = false; });
    $('instalar-offline').addEventListener('click', async () => { if (installPrompt) { await installPrompt.prompt(); installPrompt = null; $('instalar-offline').hidden = true; } });
    window.addEventListener('offline', () => status('Sin conexión. Puedes seguir trabajando con los datos del dispositivo. Los nuevos registros quedarán pendientes.'));
    window.addEventListener('online', () => status('La conexión del dispositivo volvió. Pulsa «Sincronizar pendientes» para enviar los registros.'));
    window.addEventListener('online', () => iniciarSincronizacion());
    document.addEventListener('visibilitychange', async () => {
        if (!document.hidden && !busy) {
            try { state = await store.read(); render(); } catch (error) { status(error.message); }
        }
    });
    (async () => {
        try {
            if (!('indexedDB' in window)) throw new Error('Este navegador no permite guardar datos sin conexión.');
            state = await store.read();
            // Si hay servidor, revalidar la identidad antes de mostrar una copia
            // de otra sesión; sin servidor se usa solo el perfil ya preparado.
            if (navigator.onLine && state) {
                try {
                    const remote = await api(app.dataset.descargar);
                    if (remote.usuario.id !== state.snapshot.usuario.id) { await store.account(remote.usuario.id); state = await store.read(); }
                    else {
                        const {csrf, ...data} = remote;
                        state = await store.update(current => current && current.snapshot.usuario.id === data.usuario.id ? {...current, snapshot: data, bloqueado: false} : current);
                    }
                } catch (error) { await sessionFailure(error); }
            }
            render();
            status(state ? (state.bloqueado ? 'Inicia sesión con la misma cuenta para desbloquear los datos locales.' : 'Datos del dispositivo disponibles. Los registros nuevos quedarán pendientes hasta sincronizarlos.') : 'Con conexión, inicia sesión y pulsa «Preparar / actualizar este dispositivo».');
        } catch (error) { status(error.message || 'No se pudo abrir el almacenamiento local.'); }
    })();
})();
