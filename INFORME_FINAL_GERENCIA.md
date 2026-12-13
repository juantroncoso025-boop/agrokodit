# AGROKODIT — Informe final de Gerencia

## Estado de la Etapa 5

Gerencia quedó implementada como perfil de consulta ejecutiva con rutas propias, backend autorizado, filtros, gráficos locales y exportaciones auditadas. No se inició la integración definitiva posterior de los seis perfiles, colleras, labores agrícolas ni despliegue.

## Rutas

- `/gerencia/`: panel ejecutivo.
- `/gerencia/reportes/`: reportes ejecutivos paginados y exportables.

Ambas rutas son GET, requieren usuario activo, rol efectivo `Gerencia` y permiso de consulta de trabajador. No existen rutas de escritura de Gerencia.

## Funcionalidades implementadas

- Indicadores de trabajadores activos/inactivos, asistencia, producción, capachos, planillas, inventario, tareas e incidencias.
- Asistencia diaria, semanal, mensual y personalizada mediante filtros de fecha; presente/atrasado se calcula sobre registros de asistencia acreditados y se diferencia de ausencia y sin registro.
- Producción diaria, semanal y mensual; `EntregaCapacho.cantidad` se mantiene separado de `Cosecha.kilos` y `Cosecha.bins`.
- Comparación por huerto, cuadrilla y variedad cuando corresponde.
- Existencias sólo desde `ExistenciaInventario.inicializado=True`; se informa por separado inventario no inicializado y stock bajo.
- Valorización sólo cuando `Cosecha.valor_produccion` está acreditado; no se presenta como sueldo, ingreso o utilidad.
- Reportes de trabajadores, asistencia, producción/cosechas, huertos/cuadrillas, planillas, inventario, precios vigentes/históricos, tareas e incidencias.
- Paginación de 50 filas y máximo de 5.000 filas por consulta/exportación.
- Exportaciones PDF, XLSX y CSV mediante el exportador existente; CSV protege fórmulas y todas las descargas registran auditoría antes de entregar el archivo.

## Seguridad

Gerencia no puede crear/modificar trabajadores, validar asistencia, registrar producción, modificar planillas, mover inventario, cambiar precios, gestionar tareas/incidencias, configurar el sistema ni consultar documentos privados o QR ajenos. Se comprobó denegación con URL directa, usuario inactivo y grupos múltiples. No se modificó la política de superusuarios ni el protocolo offline.

## Pruebas

- `manage.py check`: OK, 0 problemas.
- `makemigrations --check --dry-run`: OK, sin cambios.
- Pruebas específicas [pagina/tests_gerencia.py](C:/Users/Juan/Desktop/agrokodit/pagina/tests_gerencia.py): **8/8 OK**.
- Suite final: **669 pruebas, 618 aprobadas, 51 fallos, 0 errores**, duración **682,711 s**.

El aumento desde la referencia 661 corresponde a las ocho pruebas nuevas. Los 51 fallos coinciden con los identificadores históricos del inventario; se clasifican individualmente en [INVENTARIO_FALLOS_AGROKODIT.txt](C:/Users/Juan/Desktop/agrokodit/INVENTARIO_FALLOS_AGROKODIT.txt). No se eliminaron pruebas ni se cambiaron expectativas históricas.

## Limitaciones

- No hubo navegador compartido; no se generaron capturas visuales ni se declara validación visual.
- No se probó Atlas real, QR físico ni sincronización con dispositivos reales.
- No se encontró un modelo/flujo operativo real de colleras o labores agrícolas; sólo referencias textuales públicas.
- La preparación de despliegue y la integración definitiva quedan pendientes.

## Archivos modificados en esta etapa

- [pagina/gerencia.py](C:/Users/Juan/Desktop/agrokodit/pagina/gerencia.py)
- [pagina/urls.py](C:/Users/Juan/Desktop/agrokodit/pagina/urls.py)
- [pagina/operaciones.py](C:/Users/Juan/Desktop/agrokodit/pagina/operaciones.py)
- [pagina/tests_gerencia.py](C:/Users/Juan/Desktop/agrokodit/pagina/tests_gerencia.py)
- [pagina/templates/pagina/gerencia.html](C:/Users/Juan/Desktop/agrokodit/pagina/templates/pagina/gerencia.html)
- [pagina/templates/pagina/gerencia_reportes.html](C:/Users/Juan/Desktop/agrokodit/pagina/templates/pagina/gerencia_reportes.html)

No hubo migraciones ni cambios en Atlas.
