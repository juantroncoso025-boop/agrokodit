# Informe Fase 6 — Documentación laboral

Fecha: 2026-12-10  
Alcance: exclusivamente Documentación de Recursos Humanos. No se inició Fase 7.

## Funcionalidades implementadas

- Panel independiente `/recursos-humanos/documentacion/`.
- Expedientes documentales por trabajador.
- Carga de PDF, JPG, JPEG y PNG.
- Categorías iniciales: identificación, contratos, anexos, certificados, capacitaciones, seguridad laboral, vacaciones, permisos y licencias médicas.
- Categorías personalizadas.
- Requisitos documentales administrativos configurables por rol laboral.
- Búsqueda por RUT, nombre, apellido, categoría, estado, huerto y cuadrilla.
- Fechas de emisión y vencimiento.
- Estados pendiente, vigente, próximo a vencer, vencido y archivado.
- Umbral configurable `DOCUMENTACION_PROXIMO_DIAS`, inicialmente 30 días.
- Versiones documentales conservando el archivo anterior.
- Archivado lógico con motivo obligatorio; no existe eliminación permanente.
- Historial y auditoría obligatoria para alta, versionado, archivado, categorías, requisitos, descargas y fallos.
- Integración de contratos y anexos existentes mediante sus archivos privados originales, sin duplicar archivos.
- Integración administrativa de licencias mediante relación opcional con `LicenciaLaboral`; exige categoría médica y no solicita diagnósticos.
- Los documentos vencidos o pendientes no bloquean trabajadores, asistencia, producción, QR ni Planillera.

## Modelos y migraciones

Modelos agregados en `pagina/models.py`:

- `CategoriaDocumento`.
- `DocumentoTrabajador`.
- `RequisitoDocumental`.
- `HistorialDocumento`.

`DocumentoTrabajador` se relaciona con `Trabajador`, `ContratoLaboral`, `AnexoContrato` y `LicenciaLaboral`. Conserva hash SHA-256, MIME, tamaño, fechas, versiones, estado de archivo y responsable.

Migraciones aditivas:

- `0031_categoriadocumento_documentotrabajador_and_more.py`.
- `0032_documentotrabajador_licencia.py`.

No se eliminaron campos ni se ejecutaron migraciones sobre datos reales.

## Seguridad documental

- Se reutiliza `PrivateDocumentStorage` de la Fase 4.
- No se generan URLs públicas ni se exponen rutas de almacenamiento.
- Todas las consultas, cargas, archivados y descargas exigen backend autenticado con rol Administrador o Recursos Humanos y `pagina.gestionar_documentacion`.
- Se validan extensión, nombre seguro, MIME declarado, tamaño, firma PDF y contenido real de imágenes mediante verificación PIL.
- Se rechazan ejecutables disfrazados, rutas manipuladas, archivos vacíos, corruptos y duplicados por hash para trabajador/categoría.
- Las descargas usan `Cache-Control: no-store, private` y se auditan con metadatos mínimos.
- Los archivos médicos no se guardan en IndexedDB, localStorage, service worker ni cachés offline.
- Los fallos de auditoría revierten la operación y eliminan el archivo nuevo para evitar huérfanos.
- Las versiones anteriores se conservan con relación `version_anterior`.
- El archivado solo cambia estado; conserva archivo e historial.

## Permisos y restricciones

Se agregó únicamente `pagina.gestionar_documentacion` a Administrador y Recursos Humanos. No se ampliaron permisos de otros roles.

Recursos Humanos mantiene sus restricciones: no crea cuentas, no cambia roles/permisos, no valida asistencia, no modifica producción/precios/bodega, no gestiona planillas, no accede a auditoría administrativa global y no modifica QR.

La automatización aprobada de asistencia de Cosechero y Planillera se conserva sin cambios funcionales: primer capacho QR/lista para Cosechero, primer capacho QR o diez capachos válidos para Planillera, idempotencia offline y rollback de auditoría.

## Archivos creados o modificados

- `pagina/models.py`.
- `pagina/roles.py`.
- `pagina/documentacion.py`.
- `pagina/urls.py`.
- `pagina/templates/pagina/recursos_humanos.html`.
- `pagina/templates/pagina/recursos_humanos_documentacion.html`.
- `pagina/templates/pagina/recursos_humanos_documento_form.html`.
- `pagina/static/cartelera/css/recursos-humanos-documentacion.css`.
- `pagina/migrations/0031_categoriadocumento_documentotrabajador_and_more.py`.
- `pagina/migrations/0032_documentotrabajador_licencia.py`.
- `pagina/tests_recursos_humanos_documentacion.py`.

## Resultados de pruebas

Ejecutadas en SQLite aislada con documentos ficticios:

| Validación | Resultado |
|---|---:|
| `manage.py check` | APROBADA |
| `makemigrations --check --dry-run` | APROBADA |
| Pruebas nuevas de Documentación | 11/11 |
| Regresiones anteriores, incluidas las 10 de asistencia automática | 175/175 |
| Lote final combinado | **186/186** |
| Diagnósticos Pylance en archivos modificados | Sin errores |

Los mensajes `Fallo de auditoría` del lote son simulaciones intencionales y verifican que no quedan documentos, historial ni operaciones parciales.

MongoDB Atlas continúa bloqueado por timeout de DNS/SRV. No se sustituyó Atlas; todas las pruebas de esta fase usaron base aislada SQLite. Playwright no se ejecutó porque no había una página de navegador compartida.

## Configuración de almacenamiento para producción

Configurar `CONTRATOS_DOCUMENTOS_ROOT` en una ubicación privada fuera del árbol público servido por el servidor web. Mantener `PrivateDocumentStorage` sin `base_url` público y permitir descargas únicamente mediante las vistas protegidas. Configurar `DOCUMENTACION_MAX_BYTES` y `DOCUMENTACION_PROXIMO_DIAS` según la política operativa. Restringir permisos de lectura del directorio al proceso de la aplicación y aplicar copias de respaldo cifradas.

## Limitaciones y pendientes

- La gestión documental general fuera del expediente laboral no forma parte de esta fase.
- No se implementó firma electrónica.
- No se implementaron saldos legales ni decisiones automáticas sobre vencimientos.
- La validación contra Atlas y la interfaz Playwright quedan pendientes de un entorno con DNS y navegador compartido.

## Prueba manual

1. Ingresar con una cuenta de Recursos Humanos en una base de pruebas.
2. Abrir Recursos Humanos → Documentación.
3. Subir un PDF ficticio y comprobar descarga protegida, hash y estado.
4. Intentar subir un ejecutable, PDF corrupto, imagen inválida y duplicado.
5. Crear una nueva versión y comprobar que la anterior permanece disponible en historial.
6. Archivar con motivo y comprobar que el archivo no se elimina.
7. Crear una categoría y un requisito documental.
8. Registrar una licencia administrativa y asociar un documento de categoría médica.
9. Probar filtros por RUT, categoría, estado, huerto y cuadrilla.
10. Simular fallo de auditoría y comprobar rollback completo.

La Fase 6 queda finalizada exclusivamente en Documentación. No se inició la Fase 7.
