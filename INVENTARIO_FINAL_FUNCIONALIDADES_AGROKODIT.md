# Inventario final de funcionalidades AgroKODIT

## Etapa 6 implementada

- Colleras agrícolas con dos trabajadores activos, cuadrilla/huerto, responsable, motivo, estado e historial inmutable.
- Regla de exclusión de pertenencia simultánea a dos colleras activas.
- Labores agrícolas catalogadas, con avance, estado, fechas, cuadrilla, collera opcional y asignaciones.
- Integración opcional con `TareaLaboral`, sin crear efectos automáticos en asistencia, producción o inventario.
- Rutas: `/colleras/` y `/labores-agricolas/`, con alcance backend y auditoría obligatoria.
- Configuración de despliegue aislada en `config/settings_production.py`, `Procfile`, `render.yaml` y `requirements.txt`.

## Etapa 6 no verificada

- Cámara QR física, desconexión real de red, Atlas aislado autorizado y capturas de navegador: pendientes por falta de entorno compartido.

## Implementadas y verificadas

- Seis perfiles centralizados y paneles separados.
- Cosechero, Planillera, Recursos Humanos y Jefe de cuadrilla con sus módulos aprobados.
- Administrador con 13 módulos y consulta de configuración protegida.
- Gerencia con panel ejecutivo y reportes de consulta.
- Asistencia automática protegida para Cosechero y Planillera.
- QR permanentes y sus controles de alcance/revocación.
- Producción Decimal, capachos separados y precios históricos.
- Planillas, bodega/inventario, huertos/cuadrillas, tareas/incidencias, auditoría e historial.
- Exportaciones privadas con auditoría obligatoria y protección contra fórmulas.

## Verificadas sólo en SQLite/pruebas

- Autorización backend, denegación por URL, usuarios inactivos, grupos múltiples y POST bloqueado de Gerencia.
- Indicadores con datos de prueba y filtros por período, huerto, cuadrilla y variedad.
- Paginación de 50 filas y límite de 5.000.
- Rollback lógico ante fallo de auditoría de exportación.

## Bloqueadas o no disponibles

- Escritura desde Gerencia.
- Documentos privados, contratos individuales, remuneraciones, credenciales, QR ajenos y auditoría global para Gerencia.
- Stock inicial ficticio o equivalencias entre capachos/kilos/bines.
- Publicación HTTPS y conexión Atlas real durante esta etapa.
- Capturas visuales reales por ausencia de navegador compartido.
- Flujo operativo de colleras y labores agrícolas: implementado en `pagina/colleras_labores.py`, con modelos `Collera`, `ColleraIntegrante`, `LaborAgricola` y asignaciones auditadas. Queda pendiente la validación con cámara QR física, navegador compartido, desconexión real y Atlas aislado.

## Pendientes

- Integración definitiva de los seis perfiles.
- Pruebas en navegador, dispositivo offline y QR físico.
- Revisión de los 51 fallos históricos sin corregirlos indiscriminadamente.
- Preparación y publicación de despliegue, previa autorización.
