# Informe Fase 4 — Recursos Humanos: Contratos

Fecha de cierre: 2026-12-10.

## Funcionalidades implementadas

- Panel específico en `/recursos-humanos/contratos/`.
- Indicadores reales de contratos vigentes, pendientes, próximos a vencer, vencidos, finalizados y trabajadores activos sin contrato.
- Umbral configurable de próximos vencimientos: `CONTRATOS_PROXIMO_DIAS`, inicialmente 30 días.
- Registro y consulta de contratos.
- Búsqueda por RUT, nombre y apellido.
- Filtros por tipo, estado calculado, cargo, huerto, fecha de inicio, fecha de término y próximos vencimientos.
- Contratos indefinidos, a plazo fijo y por obra o faena.
- Validación de fechas y requisitos por tipo.
- Prevención de identificadores duplicados y contratos superpuestos.
- Corrección con motivo obligatorio.
- Finalización explícita con fecha, motivo y observaciones.
- Registro de anexos sin reemplazar contratos ni documentos anteriores.
- Historial contractual append-only.
- Detección de trabajadores activos sin contrato.
- No se implementaron liquidaciones, remuneraciones calculadas ni firma electrónica.

## Modelos y relaciones

- `ContratoLaboral`: se relaciona con `Trabajador`, `Huerto` y el usuario responsable.
- `AnexoContrato`: se relaciona con `ContratoLaboral` y conserva sus documentos y responsables.
- `HistorialContrato`: conserva creación, correcciones, finalizaciones y anexos.
- La remuneración usa `DecimalField(max_digits=14, decimal_places=2)`.
- Los contratos no modifican grupos, permisos, cargos laborales, cuentas, QR, asignaciones, asistencia o producción.

## Seguridad documental

- Los documentos se almacenan mediante `PrivateDocumentStorage` en una ubicación privada sin URL pública.
- Las descargas pasan por una vista protegida exclusiva para Administrador y Recursos Humanos.
- Se valida extensión, nombre seguro, tamaño máximo, `Content-Type` y encabezado real `%PDF-`.
- Las respuestas de descarga se marcan como `no-store` y `private`.
- Los documentos y remuneraciones no se incluyen en logs de error ni en la auditoría global.
- No se usan URLs públicas, caché offline, service worker ni almacenamiento local para estos PDF.
- La carga de un PDF no se presenta como firma electrónica legal.
- Si falla la auditoría después de guardar un archivo, la transacción se revierte y el archivo nuevo se elimina para evitar huérfanos.
- Un documento firmado existente no puede ser reemplazado silenciosamente desde la edición; se debe registrar un anexo.

## Permisos

Se agregó únicamente `pagina.gestionar_contratos` a Recursos Humanos y Administrador. Cosechero, Planillera, supervisores y demás roles no pueden consultar contratos ni descargar documentos mediante URL directa o POST manipulado.

Recursos Humanos mantiene sus restricciones anteriores: no crea cuentas, no cambia roles/permisos, no valida asistencia, no modifica producción/precios/bodega, no inicia/cierra jornadas de cosecha y no consulta la auditoría administrativa global.

## Migración

Se creó [0028_contratolaboral_anexocontrato_historialcontrato.py](./pagina/migrations/0028_contratolaboral_anexocontrato_historialcontrato.py).

La migración es aditiva y no destructiva: crea las tres tablas sin alterar modelos o datos existentes. Se ejecutó en las bases de prueba aisladas creadas por Django. `makemigrations --check --dry-run` informó **No changes detected**.

No se ejecutaron migraciones sobre datos reales.

## Auditoría y consistencia

- Creación, corrección, finalización y anexos generan historial y auditoría obligatoria.
- La auditoría global recibe solo metadatos contractuales mínimos: identificador, estado y presencia de documento.
- No se escriben remuneraciones ni contenido PDF en logs.
- Las operaciones principales y su historial están dentro de transacciones.
- El fallo simulado de auditoría revierte el contrato y su historial, y elimina el archivo nuevo cuando corresponde.
- Los historiales no tienen endpoints de eliminación para Recursos Humanos.

## Integración con fases anteriores

- Los contratos se relacionan con trabajadores y huertos estructurados existentes.
- No se modificaron asistencia, QR permanente, capachos, kilos, bines, producción, jornadas de cosecha, asignaciones ni modo offline.
- El vencimiento no desactiva trabajadores, cuentas o QR y no bloquea asistencia o producción.
- No se alteran asignaciones históricas si cambia el lugar de trabajo contractual.

## Archivos creados o modificados

### Creados

- `pagina/almacenamiento_privado.py`
- `pagina/contratos.py`
- `pagina/migrations/0028_contratolaboral_anexocontrato_historialcontrato.py`
- `pagina/templates/pagina/recursos_humanos_contratos.html`
- `pagina/templates/pagina/recursos_humanos_contrato_form.html`
- `pagina/templates/pagina/recursos_humanos_anexo_form.html`
- `pagina/templates/pagina/recursos_humanos_contrato_historial.html`
- `pagina/static/cartelera/css/recursos-humanos-contratos.css`
- `pagina/tests_recursos_humanos_contratos.py`

### Modificados

- `config/settings.py`
- `pagina/models.py`
- `pagina/roles.py`
- `pagina/urls.py`
- `pagina/templates/pagina/recursos_humanos.html`

## Pruebas ejecutadas

| Validación | Resultado |
|---|---:|
| `manage.py check` | Aprobada |
| `makemigrations --check --dry-run` | Sin cambios pendientes |
| Fase 1 Recursos Humanos | **15/15** |
| Fase 2 Recursos Humanos | **23/23** |
| Fase 3 Recursos Humanos | **26/26** |
| Regresión offline, Planillera/Cosechas, capachos y roles | **56/56** |
| Pruebas focalizadas de auditoría | **7/7** |
| Suite propia de contratos | **26/26** |

No se marcaron como aprobadas pruebas no ejecutadas.

## Errores y limitaciones

- MongoDB Atlas continúa bloqueado por resolución DNS/SRV en el entorno. Las pruebas se ejecutaron sobre SQLite aislado; SQLite no sustituye Atlas de producción.
- No se ejecutó Playwright porque no había una página del navegador compartida.
- No se modificaron las 50 pruebas históricas.
- El almacenamiento privado local requiere configuración equivalente de almacenamiento privado en el despliegue productivo; no se expone ningún `MEDIA_URL` público desde este módulo.

## Prueba manual

1. Iniciar el entorno de pruebas y autenticar una cuenta de Recursos Humanos.
2. Abrir `/recursos-humanos/` y entrar en **Contratos**.
3. Registrar un contrato indefinido, uno a plazo fijo y uno por obra o faena.
4. Probar fechas incompatibles, identificador duplicado y contrato superpuesto.
5. Verificar los seis indicadores y el listado de activos sin contrato.
6. Adjuntar un PDF válido y comprobar que la descarga pasa por la ruta protegida.
7. Intentar cargar un archivo no PDF o superar el tamaño máximo.
8. Corregir un contrato con y sin motivo; comprobar el historial.
9. Registrar un anexo y verificar que el documento anterior continúa disponible.
10. Finalizar un contrato y comprobar que la ficha, cuenta, QR, asistencia y producción permanecen activas.
11. Intentar acceder con Cosechero o Planillera a consultas y descargas contractuales: debe denegarse.

## Cierre

La Fase 4 queda finalizada exclusivamente en el módulo de Contratos. La Fase 5 requiere autorización explícita.
