# Informe Fase 14 - Auditoria, historial y configuracion

## Implementacion

Se implementaron las rutas `/administrador/auditoria/`, `/administrador/historial/` y `/administrador/configuracion/`. Las dos primeras consultan `AuditoriaAccion` y los historiales de dominio existentes, sin crear una tabla paralela ni permitir escrituras. La configuracion es informativa y verificable; no edita `settings.py` ni archivos del servidor.

La auditoria incluye usuario responsable, rol, modulo, accion, registro, trabajador afectado, valores autorizados, motivo, origen y resultado cuando existe evidencia. Las estructuras JSON se sanitizan recursivamente mediante una lista cerrada de campos sensibles.

## Seguridad

Cada ruta exige usuario autenticado, activo, rol unico Administrador y permiso especifico. Gerencia y los otros perfiles no reciben acceso. Las consultas validan fechas, modulo, pagina e identificadores; se ordenan de forma estable, paginan a 50 y rechazan mas de 5.000 registros.

Las exportaciones PDF, XLSX y CSV reutilizan `exportar_tabla` o el exportador CSV formula-safe, aplican `private, no-store` y auditan antes de entregar. Un fallo de auditoria impide la respuesta. No se exportan contrasenas, hashes, tokens, credenciales Atlas, claves privadas, QR, diagnosticos, documentos privados, remuneraciones ni rutas privadas.

## Configuracion

Se muestran nombre, version de fase, zona horaria, estado de modulos y estado tecnico no sensible. Atlas se presenta como No verificado porque esta fase no realiza una comprobacion real. Los parametros protegidos (roles, seguridad, QR, asistencia automatica, offline, precios, produccion, planillas e inventario) no tienen controles de edicion. Las opciones editables quedan bloqueadas hasta contar con persistencia cerrada, validacion, motivo, auditoria y rollback.

## Pruebas

La suite focal `pagina.tests_administrador_fase14.py` contiene 7 pruebas y aprobo 7/7. `manage.py check` no reporta problemas y `makemigrations --check --dry-run` no detecta cambios despues de aplicar la migracion 0045.

La suite general final se ejecuto despues de la ultima modificacion funcional: **656 pruebas, 604 aprobadas, 52 fallos y 0 errores** (656.906 segundos). La referencia de Fase 13 era 649/598/51/0. El incremento de siete pruebas corresponde a Fase 14 y el incremento de un fallo corresponde al identificador historico `pagina.tests_administrador_fase2.AdministradorFase2Tests.test_menu_tiene_modulos_disponibles_y_pendientes_sin_enlaces`: su expectativa de configuracion no implementada quedo obsoleta al habilitar la nueva ruta de consulta. No se elimino ni se redujo cobertura.

## Pendientes y limitaciones

Queda pendiente la validacion visual porque no hay navegador compartido, la comprobacion real de Atlas, la concurrencia Atlas, la cobertura de operaciones offline en dispositivo y la conciliacion de atribucion historica que no este presente en las fuentes SQLite. Los 51 fallos historicos no se corrigen indiscriminadamente. Fase 15 y Gerencia no se iniciaron.
