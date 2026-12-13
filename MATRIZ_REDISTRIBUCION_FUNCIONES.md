# Matriz de redistribución de funciones

No se ejecuta ninguna redistribución en Etapa 1.

| Perfil retirado | Funciones observadas | Destino propuesto | Dependencias | Riesgo/decisión pendiente |
|---|---|---|---|---|
| Encargado de cosecha | Consulta de cosecha, planilla y reportes de producción | Planillera operativa; Administrador general | Cosecha, Planilla, EntregaCapacho, exportadores | Validar límites por huerto y no duplicar capachos |
| Encargado de asistencia | Consulta/corrección de asistencia e historial | RR. HH.; Administrador para validación general | Asistencia, HistorialAsistencia, jornadas, auditoría | Mantener automática QR/offline e idempotencia |
| Encargado de producción | Producción, reportes y funciones de supervisión | Planillera, Jefe, Administrador, Gerencia consulta | Cosecha, Planilla, Cuadrilla, Reportes | Separar cargo laboral de acceso y evitar precios privados |
| Encargado de bodega | Recepciones, existencias y movimientos | Administrador; Gerencia consulta | RecepcionBodega, MovimientoFinanciero, Bodega | No conceder escritura a Gerencia |
| Supervisor de campo | Consulta de trabajadores/producción por supervisor | Jefe de cuadrilla; Administrador general | Cuadrilla, responsable actual, HistorialAsignacion | No usar relación supervisor antigua como autorización |
| Operario agrícola | Cargo laboral y registros operativos personales | Sin conversión automática; caso pendiente | Trabajador.RolLaboral, usuario/RUT, historial | Revisar cuenta manualmente; no convertir a Cosechero |

## Funciones actuales por destino

- **Cosechero:** asistencia personal, QR propio, producción propia e historial autorizado.
- **Planillera:** trabajadores asignados, asistencia, cosechas, capachos, kilos/bines, planillas, jornadas, asistencia personal y offline.
- **Recursos Humanos:** los ocho módulos ya desarrollados y sus permisos específicos.
- **Jefe:** los ocho módulos ya desarrollados, con aislamiento formal de cuadrilla.
- **Administrador:** funciones generales completas, parciales o inexistentes deben auditarse antes de implementación.
- **Gerencia:** panel ejecutivo, indicadores, reportes, exportaciones e historial de consulta, aún sin perfil centralizado comprobado.

La transferencia administrativa de tareas e incidencias abiertas permanece pendiente y requiere diseño de responsable anterior/nuevo, auditoría y conservación del historial.
# Addendum Etapa 2 — centralización aplicada

La redistribución sigue siendo una planificación, no una migración de cuentas:

| Perfil antiguo | Destinos preparados | Estado |
|---|---|---|
| Encargado de cosecha | Planillera / Administrador | Compatibilidad conservada |
| Encargado de asistencia | Recursos Humanos / Administrador | Compatibilidad conservada |
| Encargado de producción | Planillera / Jefe de cuadrilla / Administrador / Gerencia | Sin elevación automática |
| Encargado de bodega | Administrador / Gerencia | Consulta de Gerencia aún limitada |
| Supervisor de campo | Jefe de cuadrilla / Administrador | Sin sustitución de responsable |
| Supervisor | Jefe de cuadrilla / Administrador según alcance | Revisión manual pendiente |
| Operario agrícola | Sin perfil definitivo; conserva cargo y registros | No se convierte automáticamente |

No se transfirieron escrituras a Gerencia ni se alteraron servicios protegidos.
## Addendum de validación final de Etapa 2

La corrección final no redistribuye funciones ni amplía permisos. El error QR era del fixture en modo demo: se verificó la colección mock con sincronización activada, conservando la protección de revisión y la idempotencia. El error CSRF era de configuración del context processor y no altera las funciones redistribuidas.
## Addendum Etapa 3 — integración de perfiles desarrollados

- Cosechero conserva sólo consulta personal, QR permanente propio, producción propia e historial; no registra ni modifica asistencia o producción.
- Planillera concentra asistencia operativa, cosechas, capachos, kilos, bines, planillas y offline dentro de su padrón autorizado. No recibe Bodega, inventario, precios, validación, tareas, incidencias ni usuarios.
- Recursos Humanos conserva Trabajadores, Asistencia, Asignaciones, Contratos, Jornadas, Documentación, Reportes e Historial; no recibe validación, producción, Bodega ni auditoría global.
- Jefe conserva sus ocho módulos y gestiona sólo tareas/incidencias de cuadrillas formales activas. No modifica asistencia/producción ni transfiere tareas o incidencias abiertas.
- La redistribución de Administrador y Gerencia queda futura; no se implementaron sus etapas.
### Fase 6 — cosechas administrativas

La consulta y corrección administrativa reutiliza `Cosecha`, `EntregaCapacho`, `Planilla` y `guardar_con_historial`. La gestión de capachos no se redistribuye: continúa exclusivamente por el flujo operativo QR/Planillera para preservar la asistencia automática. No se crean servicios paralelos ni se alteran QR, precios históricos u offline.
