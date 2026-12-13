# Informe Fase 12 — Tareas, incidencias y transferencias

## Alcance ejecutado

Se implementó el módulo administrativo integrado en `/administrador/tareas-incidencias/`, con consulta, creación, filtros backend, paginación de 50, indicadores, calendario, seguimiento de incidencias, cambios de estado, asignación múltiple, historial, exportación privada y transferencia explícita de responsabilidad.

Se reutilizaron `TareaLaboral`, `AsignacionTareaLaboral`, `HistorialTareaLaboral`, `IncidenciaLaboral`, `SeguimientoIncidencia` y `HistorialIncidencia`. El modelo aditivo `TransferenciaResponsabilidad` conserva anterior, nuevo, cuadrilla, huerto, motivo, estado y asignaciones.

## Seguridad

Las vistas requieren cuenta autenticada, activa y rol efectivo Administrador. Las escrituras son POST y pasan por transacción y auditoría obligatoria. No hay eliminación permanente. Estados terminales son inmutables. Transferencias requieren Jefe activo, responsable formal actual, registro abierto, confirmación y motivo; una solicitud repetida es idempotente.

## Integridad protegida

No se modificaron QR, asistencia automática, producción, `guardar_produccion`, planillas, precios históricos, inventario, `guardar_offline`, IndexedDB ni Service Worker. La transferencia no cambia trabajadores, progreso, fechas, estado ni asignaciones.

## Pruebas

Se creó `pagina/tests_administrador_fase12.py` con 9 pruebas de acceso, creación idempotente, aislamiento de trabajadores, incidencias, estados terminales, transferencia, rollback de auditoría, exportaciones y no eliminación. La validación final descubrió 642 pruebas, aprobó 591, mantuvo 51 fallos y tuvo 0 errores; los 51 identificadores coinciden con el inventario histórico y no se atribuye ninguno a esta fase.

## Limitaciones

SQLite no acredita concurrencia ni comportamiento MongoDB Atlas. La carga de trabajadores del formulario administrativo requiere una consulta dinámica posterior; el backend rechaza cualquier ID fuera de la cuadrilla. La verificación visual con navegador y la prueba Atlas quedan pendientes.
