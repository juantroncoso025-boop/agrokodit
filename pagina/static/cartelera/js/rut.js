(() => {
    const formatear = (valor, permitirAdmin) => {
        const texto = valor.trim();
        // Permite escribir la cuenta admin existente sin que la mascara la borre.
        if (permitirAdmin && 'admin'.startsWith(texto.toLowerCase())) return texto.toLowerCase();
        const compacto = texto.toUpperCase().replace(/[^0-9K]/g, '').slice(0, 9);
        if (compacto.length < 2) return compacto;
        const numero = compacto.slice(0, -1).replace(/K/g, '');
        const digito = compacto.slice(-1);
        return numero ? `${numero}-${digito}` : digito;
    };

    const preparar = () => {
        for (const campo of document.querySelectorAll('[data-rut]')) {
            if (campo.dataset.rutListo) continue;
            campo.dataset.rutListo = 'true';
            const actualizar = (evento) => {
                if (evento && evento.isComposing) return;
                const anterior = campo.value;
                const posicion = campo.selectionStart;
                const nuevo = formatear(anterior, campo.dataset.permitirAdmin === 'true');
                if (anterior === nuevo) return;
                campo.value = nuevo;
                if (document.activeElement !== campo || posicion === null) return;
                const cantidad = anterior.slice(0, posicion).replace(/[^0-9K]/gi, '').length;
                let destino = 0;
                let vistos = 0;
                if (posicion === anterior.length) destino = nuevo.length;
                else {
                    for (let indice = 0; indice < nuevo.length && vistos < cantidad; indice += 1) {
                        if (/[0-9K]/.test(nuevo[indice])) vistos += 1;
                        destino = indice + 1;
                    }
                }
                campo.setSelectionRange(destino, destino);
            };
            campo.addEventListener('input', actualizar);
            campo.addEventListener('change', actualizar);
            campo.addEventListener('blur', actualizar);
            campo.addEventListener('compositionend', actualizar);
            if (campo.form) campo.form.addEventListener('submit', actualizar);
            actualizar();
        }
    };

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', preparar, { once: true });
    else preparar();
})();
