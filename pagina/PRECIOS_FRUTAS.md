# Precios de frutas y valor de producción

El administrador abre **Panel → Precios de frutas**, selecciona la variedad, ingresa el **precio por kilo en CLP** y pulsa **Guardar precio**. La tabla permite **Editar precio** y **Ver historial**. La fecha y el responsable se registran automáticamente. Solo el administrador puede escribir precios y agregar variedades.

Se incluyen Manzana Gala, Fuji, Granny Smith, Pink Lady y Red Delicious. El catálogo inicial no contiene precios. Una variedad sin precio muestra **Precio pendiente de configuración**. El administrador puede agregar otras variedades sin asignarles un precio. No se admiten precios negativos, campos obligatorios vacíos ni más de dos decimales. Un cero ingresado expresamente se distingue de un precio pendiente.

El encargado de producción puede consultar los precios y registrar una cosecha mediante QR:

1. Escanear el QR personal y verificar al cosechador.
2. Seleccionar la variedad e ingresar los kilos, predio, huerto y cuartel.
3. Consultar el precio vigente y el valor de producción estimado.
4. Revisar la confirmación y guardar.

El servidor toma el precio vigente al guardar y conserva su importe y referencia al historial en la cosecha. Por ejemplo, 100 kg a $350 CLP/kg generan **$35.000 CLP de valor de producción**. Esto **no es el sueldo del trabajador**. La tarifa laboral y el reporte Ganancias permanecen separados y no reciben automáticamente precios de producción.

El historial del administrador conserva precio anterior, precio nuevo, variedad, fecha y responsable. Modificar el catálogo afecta solo a cosechas nuevas. Una corrección de kilos conserva el precio usado originalmente. Los registros antiguos y los que tenían precio pendiente no se revalorizan automáticamente.

El cosechador conserva el acceso a sus kilos y registros. Los importes de producción se muestran al administrador y al encargado autorizado. Los demás roles conservan sus accesos operativos existentes y no pueden modificar el catálogo.

## Datos y comprobaciones

- Base oficial: `agrokodit`, con la conexión existente. Nuevas colecciones: `pagina_variedadmanzana` y `pagina_historialpreciofruta`; se reutiliza `pagina_preciofruta`.
- SQLite: migraciones `0014_cosecha_precio_kilo_produccion_and_more` y `0015_variedades_iniciales`.
- Atlas: migraciones `0010_precios_produccion` y `0011_variedades_iniciales`.
- No se modifican contraseñas, roles ni registros anteriores. Las variedades iniciales no tienen precio.
- Pruebas: `python manage.py test pagina --settings=config.settings_sqlite` y `node --test tests/precio-cosecha.test.cjs tests/asistencia-qr.test.cjs`.
- Las pruebas de escrituras en Atlas utilizan una base temporal aislada. `scripts/verificar_variedades_oficial.py` verifica la base oficial en modo lectura contra las huellas previas.
