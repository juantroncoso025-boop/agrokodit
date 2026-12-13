# Matriz de seguridad - auditoria del Administrador

| Control | Implementacion | Estado |
|---|---|---|
| Rol y permiso especifico | `obtener_rol` + `puede` en backend | Implementado |
| Usuario inactivo | `obtener_rol` devuelve Sin rol | Implementado |
| Campos permitidos | Proyeccion explicita de AuditoriaAccion | Implementado |
| JSON anidado | Sanitizacion recursiva y lista de sensibles | Implementado |
| Historial inmutable | GET, sin endpoints de edicion/eliminacion | Implementado |
| Exportacion privada | PDF/XLSX/CSV, no-store, maximo 5.000 | Implementado |
| Auditoria de exportacion | `registrar_accion_segura` antes de entregar | Implementado |
| Ciclo de auditoria | Exportacion usa instantanea previa | Implementado |
| Atlas y secretos | No se exponen ni se afirma conexion | Implementado |
| Concurrencia Atlas | Requiere entorno Atlas | Pendiente |
