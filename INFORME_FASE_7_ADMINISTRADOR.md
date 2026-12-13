# Informe Fase 7 — Gestión y análisis de producción

## Implementación

Se incorporó `/administrador/produccion/` como módulo administrativo de consulta y análisis, junto con consulta individual y exportación privada. Reutiliza `Cosecha`, `EntregaCapacho`, `Planilla`, `Trabajador`, `Huerto`, `Cuadrilla`, `VariedadManzana`, `Asistencia`, `HistorialCosecha` y el exportador/auditoría existentes.

El conjunto filtrado único alimenta tabla, indicadores, gráfico diario y exportación. Hay paginación de 50, límites de intervalo de 366 días y exportación de 5.000 registros. No se habilitó el registro administrativo de capachos.

## Fórmulas y evidencia

- Capachos: `SUM(EntregaCapacho.cantidad)`.
- Kilos: `SUM(Cosecha.kilos)`; bines: `SUM(Cosecha.bins)`.
- Promedios por trabajador: total de cada unidad dividido por trabajadores con producción; si el denominador es cero, N/D.
- Producción promedio por jornada: kilos / fechas de planilla con producción.
- Horas: solo `Asistencia.horas_trabajadas` con estado Presente/Atrasado, entrada y salida válidas. No se usan horarios programados.
- Productividad: capachos, kilos o bines / horas reales acreditadas. Si no hay horas, N/D.
- Comparativas: período equivalente anterior; porcentaje solo si el período anterior es distinto de cero.

Las atribuciones se muestran como acreditadas solo cuando existen campos productivos/relaciones actuales; no se reconstruyen asignaciones históricas ausentes. Los registros sin evidencia se rotulan “Sin atribución acreditada” y permanecen en el total general.

## Fallos de regresión

Los 18 fallos reproducidos son exactamente 4 de `tests_qr_asistencia` y 14 de `tests_qr_cosechas`. `config.settings_demo` y `config.settings_sqlite` generaron el mismo resultado de 109 pruebas y 18 fallos. Los fixtures usan `Supervisor` y otros perfiles antiguos; la autorización vigente reserva el QR de cosecha genérico al Administrador y conserva la separación QR/Planillera. Se clasifican como compatibilidad/expectativas históricas, no como motivo para ampliar permisos. No se modificaron esos flujos protegidos ni se eliminaron pruebas.

## Reglas protegidas

No se modificaron `guardar_produccion()`, `guardar_offline()`, `OperacionOffline`, Service Worker, IndexedDB, QR permanentes, precios históricos, asistencia automática ni planillas cerradas. Las consultas, gráficos y reportes no crean registros.

## Seguridad y permisos

Solo Administrador activo con permiso efectivo accede al módulo. Se rechazan los otros perfiles; no se usan cargo laboral, grupos antiguos o permisos directos para elevar acceso. Exportaciones PDF/XLSX/CSV son privadas, no-store, protegidas contra fórmulas y bloqueadas si falla la auditoría. No incluyen precios, remuneraciones, documentos ni datos médicos.

## Archivos

Implementación: `pagina/administrador_produccion.py`, rutas en `pagina/urls.py`, menú en `pagina/views.py`, plantillas `administrador_produccion_f7.html` y `administrador_produccion_trabajador_f7.html`, pruebas `pagina/tests_administrador_fase7.py`. Se actualizaron matrices e inventario.

## Limitaciones

La evidencia actual de jornadas nocturnas con salida posterior no es computable porque el modelo valida `salida >= entrada`; por tanto se informa N/D en esos casos. El catálogo de variedades no posee estado activo y la gestión descriptiva permanece en su servicio existente. No se desarrollaron Bodega, Gerencia ni Fase 8. No hubo navegador compartido para prueba visual.

## Resultado final verificable

`manage.py test` descubrió **574 pruebas: 523 aprobadas, 51 fallos y 0 errores**. Las 10 nuevas de Fase 7 aprobaron. El conteo de fallos coincide con la referencia de Fase 6 (51); no se corrigieron indiscriminadamente ni se inició Fase 8.
