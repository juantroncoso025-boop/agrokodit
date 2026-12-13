(function (root) {
    const campos = ['primer_nombre', 'segundo_nombre', 'primer_apellido', 'segundo_apellido'];
    const adaptar = datos => ({
        primer_nombre: datos.primer_nombre ?? datos.nombres ?? '',
        segundo_nombre: datos.segundo_nombre ?? '',
        primer_apellido: datos.primer_apellido ?? datos.apellidos ?? '',
        segundo_apellido: datos.segundo_apellido ?? '',
    });
    const completo = datos => {
        const nombres = adaptar(datos);
        return campos.map(campo => nombres[campo].trim()).filter(Boolean).join(' ');
    };
    root.AgroNombresTrabajador = {adaptar, completo};
    if (typeof module !== 'undefined' && module.exports) module.exports = root.AgroNombresTrabajador;
})(globalThis);
