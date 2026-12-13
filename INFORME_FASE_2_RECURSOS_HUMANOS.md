# Informe Fase 2 — Recursos Humanos: Asistencia

Fecha de ejecución: 2026-12-09.

## Alcance

Se implementó exclusivamente el módulo de **Asistencia** de Recursos Humanos. No se iniciaron las fases 3 a 8, no se modificaron datos reales, códigos QR, permisos generales ni los módulos de producción, bodega, contratos o asignaciones estructuradas.

## Funcionalidades implementadas

- Panel específico en `/recursos-humanos/asistencia/`.
- Indicadores reales por fecha: presentes, ausentes, retrasos, trabajadores sin registro, jornadas sin salida y total del alcance autorizado.
- Consulta con filtros por RUT/nombre/apellido, fechas, estado, rol laboral, huerto, supervisor/cuadrilla y planillera.
- Registro manual con validación de fechas, estados, horarios, trabajadores visibles y duplicados.
- Corrección con motivo obligatorio.
- Historial append-only de asistencia con responsable, fecha/hora, valores anteriores, valores nuevos y motivo.
- Reinicio de la validación oficial al corregir una asistencia validada.
- Calendario individual mensual con colores para presente, ausente, retraso y sin registro.
- Acceso a historial desde el panel, consulta y calendario.
- Flujo QR existente conservado: cámara, imagen, QR permanente, entrada/salida explícitas, prevención de duplicados por solicitud y rechazo de QR inválidos, revocados, inactivos o fuera del alcance.
- El flujo QR ahora muestra nombre, RUT y estado de asistencia del día antes de confirmar; no cambia, renueva ni revoca códigos.

## Seguridad y trazabilidad

- Las nuevas vistas exigen rol Recursos Humanos y el permiso específico correspondiente en backend.
- Recursos Humanos no puede validar asistencias, crear cuentas, cambiar grupos/permisos, eliminar historial, modificar producción, iniciar/cerrar planillas, acceder a bodega ni consultar la auditoría administrativa global.
- Una corrección o alta de asistencia se ejecuta dentro de una transacción. Si falla la auditoría obligatoria, la operación principal y su historial se revierten.
- Los errores de auditoría obligatoria se registran en logs del servidor sin incluir el detalle de la excepción potencialmente sensible y se relanzan.
- El motivo de la corrección se conserva tanto en `HistorialAsistencia` como en los valores nuevos de la auditoría de negocio.
- Los reintentos QR con la misma solicitud son idempotentes y no crean duplicados. Volver a identificar el QR no registra por sí solo una salida: la salida exige selección explícita y una entrada válida.

## Archivos creados o modificados

### Creados

- `pagina/recursos_humanos_asistencia.py`
- `pagina/templates/pagina/recursos_humanos_asistencia.html`
- `pagina/templates/pagina/recursos_humanos_asistencia_consulta.html`
- `pagina/templates/pagina/recursos_humanos_asistencia_form.html`
- `pagina/templates/pagina/recursos_humanos_asistencia_calendario.html`
- `pagina/static/cartelera/css/recursos-humanos-asistencia.css`
- `pagina/tests_recursos_humanos_asistencia.py`

### Modificados

- `pagina/urls.py`: rutas específicas del módulo.
- `pagina/templates/pagina/recursos_humanos.html`: enlaces del módulo Asistencia al panel nuevo.
- `pagina/asistencias_atlas.py`: motivo opcional en historial/auditoría, sin cambiar el contrato de las llamadas existentes.
- `pagina/qr_views.py`: estado actual y RUT en la respuesta de identificación QR.
- `pagina/templates/pagina/escanear_qr.html`: información visible de estado.
- `pagina/static/cartelera/js/asistencia-qr.js`: presentación del estado antes de confirmar.

## Migraciones y permisos

No se requirieron migraciones: el motivo se conserva dentro del JSON existente de `HistorialAsistencia`. No se agregaron permisos ni se ampliaron permisos de ningún rol.

## Pruebas ejecutadas

| Ejecución | Resultado |
|---|---|
| `manage.py check` | APROBADA, sin problemas |
| `pagina.tests_recursos_humanos` — Fase 1 | 15/15 aprobadas |
| `pagina.tests_recursos_humanos_asistencia` — Fase 2 | 23/23 aprobadas |
| Regresión aprobada de Fase 1: offline, Planillera/Cosechas, capachos y roles laborales | 56/56 aprobadas |
| Pruebas focalizadas de auditoría: asistencia, ficha, precios y QR | 7/7 aprobadas |

Las pruebas de auditoría incluyen fallo intencional; el mensaje sanitizado aparece en el log y la transacción se revierte.

## Errores y limitaciones

- MongoDB Atlas no se validó contra el servicio real porque el entorno continúa con la limitación DNS/SRV documentada previamente. Las pruebas aisladas usan la base de pruebas local y no sustituyen Atlas de producción.
- No se ejecutó Playwright porque no había una página del navegador compartida con la sesión. La compatibilidad responsive se dejó implementada mediante CSS adaptable, pero no se declara una prueba de interfaz aprobada.
- Una ejecución adicional de suites históricas no incluidas en la regresión autorizada mostró fallos 403 en flujos de QR de cosecha y expectativas antiguas de permisos/panel. No se corrigieron porque la Fase 2 no autoriza modificar esas pruebas históricas ni ampliar permisos.
- No se intentó corregir ninguna de las 50 pruebas históricas.

## Prueba manual

1. Iniciar el entorno de pruebas y autenticar una cuenta de Recursos Humanos.
2. Abrir `/recursos-humanos/` y seleccionar **Asistencia**.
3. En el panel, cambiar la fecha y comprobar que los seis indicadores reflejan datos persistidos.
4. Usar **Registrar manualmente**, elegir trabajador, fecha, estado y horas coherentes.
5. Intentar repetir trabajador/fecha: debe rechazarse y conservarse un único registro.
6. Abrir **Consultar asistencia**, probar filtros y acceder al calendario individual.
7. Corregir un registro con motivo; comprobar historial, responsable, valores anterior/nuevo y reinicio de validación.
8. Abrir **Escanear QR**, identificar un QR permanente y confirmar explícitamente entrada o salida. Un segundo escaneo no debe crear otra entrada ni alternar la acción automáticamente.
9. Probar una URL directa de validación, producción, bodega, permisos o auditoría administrativa: debe denegarse.

## Estado de cierre

La Fase 2 queda finalizada exclusivamente en el alcance de Asistencia. La Fase 3 permanece pendiente de autorización explícita.
