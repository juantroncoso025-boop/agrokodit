# Pendientes para la reestructuración a 6 perfiles

Documento preparatorio. No se ejecutó ninguna reestructuración, migración de grupos ni cambio de permisos en Fase 9.

## Perfiles objetivo y funciones a conservar

| Perfil objetivo | Funciones y dependencias que deben conservarse |
|---|---|
| Cosechero | Asistencia personal, QR permanente propio, registro/consulta de cosecha autorizada, modo offline y sincronización. |
| Planillera | Inicio/cierre de planillas, asignación de trabajadores, asistencia de trabajadores, capachos, kilos y bines. |
| Recursos Humanos | Trabajadores, contratos, documentación, jornadas/horarios, vacaciones, permisos, licencias, reportes e historial autorizados. |
| Jefe de cuadrilla | Mi cuadrilla, asistencia supervisada, producción atribuible, tareas, incidencias, Mi asistencia, Reportes e Historial. |
| Administrador | Configuración global, usuarios/roles, huertos/cuadrillas, precios administrados, inventario, auditoría y operaciones autorizadas. |
| Gerencia | Consultas y reportes ejecutivos expresamente autorizados, sin convertirlos en permiso de escritura o acceso a documentación privada. |

## Perfiles actuales que se retirarían

- **Encargado de cosecha:** mapear registro de capachos/cosechas y sus permisos de consulta, sin duplicar la autoridad del Cosechero o Planillera.
- **Encargado de asistencia:** mapear correcciones y consulta de asistencia hacia Planillera/RR. HH.; conservar auditoría y asistencia automática.
- **Encargado de producción:** mapear kilos/bines, producción y reportes hacia Planillera, Jefe o Gerencia según alcance, sin exponer tarifas.
- **Encargado de bodega:** conservar inventario y rutas de Bodega con permisos específicos; no mezclarlo con producción.
- **Supervisor de campo:** mapear supervisión formal de cuadrillas hacia Jefe de cuadrilla; no usar huerto textual o relaciones antiguas como autorización.
- **Operario agrícola:** revisar si corresponde a Cosechero u otra cuenta operativa; conservar identidad, QR, asistencia y límites personales.

## Dependencias técnicas a inventariar

- **Permisos y roles:** grupos definidos en `pagina/roles.py`, permisos `Meta` de modelos, middleware y decoradores de cada módulo.
- **Rutas:** `pagina/urls.py`, paneles por rol, rutas de QR, asistencia, planillas, producción, Bodega, RR. HH., Reportes e Historial.
- **Modelos:** `Trabajador`, `Cuadrilla`, `HistorialAsignacion`, `Asistencia`, `Planilla`, `Cosecha`, `EntregaCapacho`, `TareaLaboral`, `IncidenciaLaboral`, seguimientos, auditoría, horarios y asignaciones.
- **Servicios/exportadores:** `pagina/jefe.py`, `pagina/jefe_fase8.py`, acceso formal de cuadrillas, jornadas, auditoría y exportadores seguros.
- **Integraciones:** RR. HH. ↔ horarios/justificaciones; Planillera ↔ asistencia/planillas; Cosechero ↔ QR/offline; Jefe ↔ evidencia histórica/reportes.

## Riesgos y trabajo obligatorio antes de migrar

- Cambiar grupos puede ampliar acceso histórico o romper permisos de escritura autorizados.
- Un RUT no sustituye una cuenta autenticada ni una vinculación inequívoca.
- Debe conservarse la evidencia histórica de asignaciones y cambios de responsable.
- La transferencia administrativa de tareas e incidencias abiertas sigue pendiente y no debe inferirse de un cambio de perfil.
- Deben conservarse todos los registros históricos, auditorías, estados anteriores/nuevos y fuentes.
- La migración debe ser reversible, auditable y no destructiva; no modificar datos reales durante pruebas.

## Pruebas pendientes

- Validación contra MongoDB Atlas en entorno autorizado.
- Pruebas visuales y responsive en navegador compartido.
- Pruebas con QR físico y revocación/rotación real.
- Pruebas de asistencia automática de Cosechero y Planillera.
- Pruebas de sincronización offline y recuperación de conflictos.
- Matriz completa de permisos de los seis perfiles y regresión de las suites de roles.
