# Informe Fase 2 — Panel principal del Administrador

## Alcance y resultado

Se implementó exclusivamente el panel de consulta y navegación del Administrador en `/administrador/`, integrado con la autorización centralizada existente. No se desarrollaron los módulos completos de Administrador, Gerencia, inventario ni transferencias administrativas.

Resultado de seguridad previo: no se identificó un bloqueo crítico. La ruta conserva autenticación, usuario activo, rol efectivo y permisos centralizados; los grupos múltiples, permisos directos, cargos laborales y `is_staff` no conceden por sí solos acceso. El superusuario técnico de Django conserva su comportamiento técnico existente y no se modificó globalmente.

## Comprobación de riesgos

- ADM-01/02/04/05: la vista usa `roles_requeridos(ADMINISTRADOR)` y no autoriza por cargo, grupo antiguo o permiso aislado.
- ADM-08: auditoría e historiales se muestran como consulta; no se agregaron operaciones de edición o eliminación.
- ADM-09: documentos privados no se incorporan al contexto del panel.
- ADM-10: las consultas de producción y capachos permanecen separadas; no se alteraron servicios protegidos.
- Planillas cerradas y operaciones protegidas siguen bajo sus validaciones existentes.
- Inventario general no está implementado: el panel muestra “No disponible”, no inventa stock ni movimientos.

## Implementación

La vista reutiliza modelos y consultas existentes y valida filtros en backend mediante `AdministradorPanelForm`:

- Período diario, semanal, mensual o intervalo personalizado.
- Huerto, cuadrilla y planillera, limitados a opciones activas/autorizadas.
- Conjunto filtrado común para tarjetas, gráficos y actividad reciente.
- Método GET únicamente; no se agregaron escrituras.
- Consultas agregadas y prefiltradas para evitar duplicar producción.

### Módulos del menú

Activos con rutas existentes: Usuarios y permisos, Trabajadores, Asistencia y validación, Cosechas, Producción, Planillas, Bodega e inventario (solo funciones existentes), Precios y tarifas, Reportes generales y Auditoría e historial.

Pendientes sin enlace activo: Huertos y cuadrillas, Tareas e incidencias y Configuración. No se generan enlaces 404/403 ficticios.

## Indicadores y fórmulas

- Trabajadores total/activos/inactivos: conteo del conjunto `Trabajador` filtrado.
- Presentes, retrasos y ausencias registradas: conteo de `Asistencia` por estado en el período.
- Sin registro: trabajadores filtrados sin asistencia en el período; no equivale a ausencia.
- Capachos: `SUM(EntregaCapacho.cantidad)`.
- Kilos y bines: `SUM(Cosecha.kilos)` y `SUM(Cosecha.bins)`, conservando `Decimal` para kilos.
- Planillas: conteo por estado abierta/cerrada.
- Recepciones: conteo de `RecepcionBodega`; no se transforma en stock.
- Huertos/cuadrillas activas: conteo de entidades activas.
- Tareas: conteo por `pendiente` y `en_progreso`.
- Incidencias urgentes: conteo de prioridad urgente excluyendo resueltas/canceladas.

Los gráficos usan las mismas consultas filtradas: producción diaria/semanal, capachos/kilos por huerto, asistencia por estado, producción por cuadrilla, planillas por estado y estados de tareas/incidencias. No se usan datos ficticios ni servicios externos.

## Archivos modificados

- `pagina/views.py`: panel, filtros, indicadores, gráficos, actividad y módulos.
- `pagina/forms.py`: formulario de filtros del panel.
- `pagina/templates/pagina/administrador.html`: interfaz, tarjetas, tablas, estados vacíos y gráficos locales.
- `pagina/static/cartelera/css/administrador.css`: diseño adaptable y tema visual.
- `pagina/tests_administrador_fase2.py`: pruebas de autorización, filtros, indicadores, privacidad y ausencia de escrituras.

No hubo migraciones ni cambios de datos.

## Pruebas

- `manage.py check`: aprobado, sin problemas.
- `makemigrations --check --dry-run`: aprobado, sin cambios.
- RR. HH. e integraciones: 213/213.
- Bodega: 5/5.
- Jefe e integración: 67/67.
- Etapa 2 + Etapa 3 + Fase 2: 28/28.
- Fase 2 Administrador: 11/11.
- Suite general final: 518 pruebas, 467 aprobadas, 51 fallos, 0 errores.

La referencia era 507/456/51/0. Las 11 pruebas nuevas explican el aumento a 518. Los tres errores observados en la primera ejecución fueron corregidos: faltaban valores de contexto usados por pruebas antiguas y el menú no preservaba el enlace QR de compatibilidad. La suite final conserva 51 fallos y no presenta errores. Los fallos corresponden a identificadores ya incluidos en `INVENTARIO_FALLOS_REESTRUCTURACION.txt`; no se modificaron expectativas ni se corrigieron fallos históricos indiscriminadamente.

## Limitaciones y verificación manual

Quedan fuera de esta fase el inventario completo, configuración, tareas/incidencias administrativas, Gerencia, Atlas, QR físico y validación visual en navegador. No hubo páginas de navegador compartidas; por ello la prueba visual queda pendiente.

Para verificar manualmente: iniciar el entorno demo con una cuenta Administrador, abrir `/administrador/`, probar cada período y filtro, comprobar que las tarjetas y gráficos cambien conjuntamente, abrir solo enlaces activos y verificar que perfiles no autorizados reciban denegación. Confirmar que no aparecen precios privados, credenciales, documentos, QR de terceros ni stock inventado.

