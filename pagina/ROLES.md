# Roles y permisos de AgroKODIT

Se conserva Django 3.2, la autenticación existente por RUT y la base de datos ya configurada. No se integra MongoDB, no se cambia `config/settings.py` y no se crean cuentas de ejemplo. Se añadieron tablas a la base existente mediante migraciones para respaldar las operaciones protegidas.

## Alcance de cada rol

| Función | Administrador | Supervisor / Capataz | Cosechero | Planillero | Recursos Humanos |
| --- | --- | --- | --- | --- | --- |
| Usuarios, roles y permisos | Crear, editar, desactivar y asignar | Sin acceso | Sin acceso | Sin acceso | Sin acceso |
| Trabajadores | Registrar y editar | Consultar asignados | Sin listado general | Consultar para identificar la producción | Registrar y editar |
| Asistencia | Registrar, editar, consultar y validar | Consultar y validar asignados | Consultar propia | Sin acceso | Registrar, editar y consultar |
| Cosechas | Registrar, editar y consultar | Consultar asignados | Consultar propias | Registrar, consultar y corregir propias abiertas | Sin acceso |
| Planillas | Registrar, editar, cerrar y reabrir | Consultar con producción asignada | Sin listado general | Registrar, consultar y editar propias abiertas | Sin acceso |
| Producción diaria y reporte CSV | Toda | Trabajadores asignados | Personal | Toda | Sin acceso |
| Reporte de asistencia CSV | Todos | Sin acceso | Sin acceso | Sin acceso | Todos |
| Historial del trabajador | Todos | Sin acceso | Sin acceso | Sin acceso | Todos |

Los roles utilizan grupos y permisos de Django. Una cuenta con varios roles incompatibles, sin rol o inactiva no puede abrir las operaciones. El superusuario existente conserva acceso de Administrador.

## Asignación de roles

1. Ingresa con la cuenta `admin` existente.
2. Abre **Usuarios y roles**.
3. Crea o edita la cuenta; las cuentas nuevas usan un RUT válido. Para desactivarla, desmarca **Activo**.
4. Selecciona una cuenta en el listado y usa **Acciones → Asignar rol**.

Las acciones asignan un solo rol, actualizan el acceso de staff y registran el cambio en el historial administrativo. Solamente un Administrador con permiso para cambiar usuarios puede ejecutarlas. También se protegen los formularios y rutas del administrador de Django, aunque otra cuenta tenga por error la marca de staff o permisos directos sobre usuarios y grupos.

No se puede degradar a un superusuario ni retirar el propio acceso de Administrador mediante esas acciones. Los roles anteriores **Jefe de cuadrilla** y **Trabajador** se migran a **Supervisor** y **Cosechero** conservando sus miembros.

## Vínculos y límites sobre registros

- Para que un Cosechero consulte datos personales, su ficha de trabajador debe estar vinculada a su cuenta y ambos deben tener el mismo RUT.
- El Supervisor se asigna desde la ficha del trabajador. Solo consulta y valida información de esas fichas.
- El Planillero puede consultar planillas, pero solo editar las que creó y estén abiertas. Puede corregir sus propias cosechas mientras la planilla esté abierta.
- Una planilla cerrada no admite registros ni correcciones de cosecha. El Administrador puede reabrirla desde Planillas.
- Editar una asistencia retira su validación anterior para que deba revisarse nuevamente.
- Los cambios en fichas de trabajadores generan un historial con fecha y responsable. Registrar un trabajador no crea una cuenta de usuario.
- Los reportes y las exportaciones CSV aplican los mismos filtros de propiedad y asignación que las pantallas. La producción muestra la jornada actual de forma predeterminada; se pueden elegir otras fechas.
- El total de cajas, bins y kilos se presenta por separado: no se supone una conversión entre unidades.

## Rutas

- `/panel/`: dirige al panel del rol reconocido.
- `/administrador/`, `/supervisor/`, `/cosechero/`, `/planillero/`, `/recursos-humanos/`: paneles protegidos.
- `/gestion/trabajadores/`, `/gestion/asistencias/`, `/gestion/cosechas/`, `/gestion/planillas/`: consultas y registros.
- `/reportes/produccion/` y `/reportes/asistencia/`: filtros y descarga CSV.

Se mantienen `/jefe-cuadrilla/` y `/trabajador/` por compatibilidad. No se exponen como roles nuevos.

## Verificación

```powershell
python manage.py migrate
python manage.py check
python manage.py test pagina
python manage.py runserver
```

Las pruebas usan exclusivamente la base efímera en memoria del ejecutor de Django. No dejan usuarios ni registros de muestra en la base real. Cubren autenticación por RUT, los cinco roles, GET y POST no autorizados, identificación de registros ajenos, permisos manipulados, CSRF, CSV y validaciones de datos.

## Archivos de la implementación

- `pagina/roles.py`: roles, matriz de permisos y asignación autorizada.
- `pagina/acceso.py`: filtros de registros por persona, supervisor y propietario.
- `pagina/models.py`: trabajadores, asistencias, cosechas, planillas e historial.
- `pagina/forms.py`: formularios existentes de RUT y nuevos formularios operativos con controles de permisos.
- `pagina/operaciones.py`: listados, formularios, validaciones, reportes y exportación.
- `pagina/views.py` y `pagina/urls.py`: inicio de sesión, paneles y rutas.
- `pagina/admin.py`: gestión de usuarios y grupos exclusiva del Administrador.
- `pagina/apps.py`: sincronización de grupos y permisos después de migrar; no crea usuarios.
- `pagina/migrations/0002_registros_agricolas.py` y `0003_cinco_roles.py`: nuevas tablas y actualización de los roles anteriores.
- `pagina/templates/pagina/`: se reutilizan la base, el inicio y los paneles existentes; se añaden paneles de Planillero y Recursos Humanos y plantillas compartidas para registros e historial.
- `pagina/static/cartelera/css/estilos.css`: estilos de tablas y formularios nuevos, manteniendo colores, temas e imágenes actuales.
- `pagina/tests.py` y `pagina/tests_permisos.py`: pruebas existentes y regresiones de autorización.

La estructura de carpetas y los JavaScript del diseño, animación de portada, tema claro/oscuro, navegación y RUT se conservan.
