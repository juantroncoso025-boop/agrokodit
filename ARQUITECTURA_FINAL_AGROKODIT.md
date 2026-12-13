# Arquitectura final AgroKODIT

AgroKODIT es una aplicación Django con `pagina` como dominio operativo, SQLite para pruebas aisladas y backend MongoDB Atlas opcional mediante `config.atlas`. La autorización central se resuelve con grupos de perfil, permisos específicos y alcance de objeto.

Capas principales: modelos y migraciones; servicios de acceso, asignaciones, auditoría, transacciones y exportaciones; vistas por perfil; plantillas y JavaScript local; QR/offline conservados.

Relaciones nuevas: `Collera -> Huerto, Cuadrilla, Trabajador x2`; `HistorialCollera -> Collera`; `LaborAgricola -> Huerto, Cuadrilla, Collera opcional, TareaLaboral opcional`; `AsignacionLaborAgricola -> LaborAgricola, Trabajador`.

Las escrituras administrativas son POST y transaccionales. Los historiales usan PROTECT y no se eliminan.
