from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied, ValidationError
from .transacciones import transaction
from django.shortcuts import render

ADMINISTRADOR = 'Administrador'
GERENCIA = 'Gerencia'
SUPERVISOR = 'Supervisor'
SUPERVISOR_CAMPO = 'Supervisor de campo'
JEFE_CUADRILLA = 'Jefe de cuadrilla'
COSECHERO = 'Cosechero'
PLANILLERO = 'Planillero'
RECURSOS_HUMANOS = 'Recursos Humanos'
ENCARGADO_COSECHA = 'Encargado de cosecha'
ENCARGADO_PRODUCCION = 'Encargado de producción'
ENCARGADO_ASISTENCIA = 'Encargado de asistencia'
ENCARGADO_BODEGA = 'Encargado de bodega'
OPERARIO_AGRICOLA = 'Operario agrícola'
PERFILES_DEFINITIVOS = (COSECHERO, PLANILLERO, RECURSOS_HUMANOS, JEFE_CUADRILLA,
                        ADMINISTRADOR, GERENCIA)
ROLES_ANTIGUOS = (SUPERVISOR, SUPERVISOR_CAMPO, ENCARGADO_COSECHA, ENCARGADO_PRODUCCION,
                  ENCARGADO_ASISTENCIA, ENCARGADO_BODEGA, OPERARIO_AGRICOLA)
# Los grupos antiguos permanecen como compatibilidad transitoria. No son perfiles
# definitivos y sus permisos no se combinan con los de otro grupo. `ROLES` conserva
# el contrato histórico de doce nombres; el registro autorizado agrega Gerencia.
# Los grupos antiguos permanecen para compatibilidad de datos históricos. Sus
# permisos no se combinan con los perfiles definitivos ni se usan en la demo.
ROLES = (ADMINISTRADOR, SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA, COSECHERO,
         PLANILLERO, RECURSOS_HUMANOS, ENCARGADO_COSECHA, ENCARGADO_PRODUCCION,
         ENCARGADO_ASISTENCIA, ENCARGADO_BODEGA, OPERARIO_AGRICOLA)
ROLES_AUTORIZADOS = tuple(dict.fromkeys((*ROLES, GERENCIA)))
ROLES_COMPATIBILIDAD = ROLES_ANTIGUOS
PANEL_POR_ROL = {
    ADMINISTRADOR: 'panel_administrador', GERENCIA: 'panel_gerencia',
    SUPERVISOR: 'panel_supervisor', SUPERVISOR_CAMPO: 'panel_supervisor',
    JEFE_CUADRILLA: 'panel_jefe', ENCARGADO_COSECHA: 'panel_gestion',
    ENCARGADO_PRODUCCION: 'panel_gestion', ENCARGADO_ASISTENCIA: 'panel_gestion',
    ENCARGADO_BODEGA: 'panel_gestion', OPERARIO_AGRICOLA: 'panel_trabajador',
    COSECHERO: 'panel_cosechero', PLANILLERO: 'panel_planillero',
    RECURSOS_HUMANOS: 'panel_recursos_humanos',
}
TRABAJADOR = COSECHERO
ALIAS_ROLES = {'Trabajador': COSECHERO}


def permisos(*codigos):
    return {f'pagina.{codigo}' for codigo in codigos}


PERMISOS_ROL = {
    ADMINISTRADOR: permisos(*(
        f'{accion}_{modelo}' for modelo in ('trabajador', 'asistencia', 'cosecha', 'planilla', 'historialtrabajador')
        for accion in ('add', 'change', 'view', 'delete')
    )) | permisos('validar_asistencia', 'reporte_asistencia', 'reporte_produccion', 'ver_historial_trabajador', 'registrar_capacho_qr', 'view_auditoriaaccion', 'gestionar_asignaciones', 'gestionar_contratos', 'gestionar_jornadas', 'gestionar_documentacion', 'gestionar_reportes', 'consultar_historial_rrhh')
    | permisos('gestionar_tareas_laborales', 'gestionar_incidencias_laborales', 'gestionar_transferencias_responsabilidad', 'consultar_reportes_generales', 'consultar_auditoria_administrador', 'consultar_historial_centralizado', 'consultar_configuracion_sistema', 'gestionar_colleras', 'consultar_colleras', 'gestionar_labores_agricolas', 'consultar_labores_agricolas')
    | {f'auth.{accion}_{modelo}' for modelo in ('user', 'group') for accion in ('add', 'change', 'view', 'delete')},
    SUPERVISOR: permisos('view_trabajador', 'view_asistencia', 'validar_asistencia', 'view_cosecha', 'view_planilla', 'reporte_produccion', 'reporte_asistencia'),
    SUPERVISOR_CAMPO: permisos('view_trabajador', 'view_asistencia', 'view_cosecha', 'view_planilla', 'reporte_produccion', 'reporte_asistencia'),
    JEFE_CUADRILLA: permisos('view_trabajador', 'view_asistencia', 'view_cosecha', 'view_planilla', 'reporte_produccion', 'reporte_asistencia', 'consultar_asistencia_personal', 'consultar_reportes_jefe', 'consultar_historial_jefe', 'gestionar_tareas_laborales', 'gestionar_incidencias_laborales', 'consultar_colleras', 'gestionar_labores_agricolas', 'consultar_labores_agricolas'),
    COSECHERO: permisos('view_asistencia', 'view_cosecha', 'consultar_colleras', 'consultar_labores_agricolas'),
    PLANILLERO: permisos('view_trabajador', 'view_asistencia', 'view_cosecha', 'add_cosecha', 'change_cosecha', 'view_planilla', 'add_planilla', 'change_planilla', 'reporte_produccion', 'registrar_capacho_qr', 'consultar_colleras', 'consultar_labores_agricolas'),
    RECURSOS_HUMANOS: permisos('view_trabajador', 'add_trabajador', 'change_trabajador', 'view_asistencia', 'add_asistencia', 'change_asistencia', 'reporte_asistencia', 'ver_historial_trabajador', 'gestionar_asignaciones', 'gestionar_contratos', 'gestionar_jornadas', 'gestionar_documentacion', 'gestionar_reportes', 'consultar_historial_rrhh', 'gestionar_colleras', 'consultar_colleras', 'consultar_labores_agricolas'),
    GERENCIA: permisos('view_trabajador', 'view_asistencia', 'view_cosecha', 'view_planilla', 'reporte_asistencia', 'reporte_produccion', 'view_auditoriaaccion', 'consultar_colleras', 'consultar_labores_agricolas'),
    ENCARGADO_COSECHA: permisos('view_trabajador', 'view_cosecha', 'view_planilla', 'reporte_produccion'),
    ENCARGADO_PRODUCCION: permisos('view_trabajador', 'view_cosecha', 'view_planilla', 'reporte_produccion'),
    ENCARGADO_ASISTENCIA: permisos('view_trabajador', 'view_asistencia', 'reporte_asistencia', 'ver_historial_trabajador'),
    ENCARGADO_BODEGA: permisos('view_trabajador', 'view_cosecha', 'reporte_produccion', 'gestionar_bodega'),
    OPERARIO_AGRICOLA: permisos('view_asistencia', 'view_cosecha'),
}

# El acceso QR requiere además un perfil de encargado de producción o permiso
# existente de creación. No otorga edición general a los supervisores.
for _rol_qr in (ADMINISTRADOR, PLANILLERO):
    PERMISOS_ROL[_rol_qr] |= permisos('registrar_cosecha_qr')

for _rol_bodega in (ADMINISTRADOR, ENCARGADO_BODEGA):
    PERMISOS_ROL[_rol_bodega] |= permisos('gestionar_bodega')


def obtener_rol(usuario):
    if not usuario.is_authenticated or not usuario.is_active:
        return 'Sin rol'
    if usuario.is_superuser:
        return ADMINISTRADOR
    nombres = usuario.groups.filter(name__in=(*ROLES_AUTORIZADOS, *ALIAS_ROLES)).values_list('name', flat=True)
    encontrados = {ALIAS_ROLES.get(nombre, nombre) for nombre in nombres}
    return encontrados.pop() if len(encontrados) == 1 else 'Sin rol'


def panel_de_rol(rol):
    """Devuelve el panel central para un rol, incluidos los legados."""
    return PANEL_POR_ROL.get(rol)


def puede(usuario, permiso):
    rol = obtener_rol(usuario)
    return permiso in PERMISOS_ROL.get(rol, set()) and usuario.has_perm(permiso)


@transaction.atomic
def asignar_rol(usuario, rol, *, actor=None):
    if actor is None or obtener_rol(actor) != ADMINISTRADOR or not actor.has_perm('auth.change_user'):
        raise PermissionDenied('Solo el administrador puede asignar roles.')
    if rol not in ROLES_AUTORIZADOS:
        raise ValueError('El rol indicado no pertenece a AgroKODIT.')
    if usuario.is_superuser and rol != ADMINISTRADOR:
        raise ValueError('Un superusuario debe conservar el rol Administrador.')
    if usuario.pk == actor.pk and rol != ADMINISTRADOR:
        raise ValidationError('No puedes quitarte tu propio acceso de administrador.')
    rol_anterior = obtener_rol(usuario)
    grupo = Group.objects.get(name=rol)
    usuario.groups.remove(*Group.objects.filter(name__in=(*ROLES_AUTORIZADOS, *ALIAS_ROLES)))
    usuario.groups.add(grupo)
    usuario.is_staff = rol == ADMINISTRADOR
    usuario.save(update_fields=['is_staff'])
    for atributo in ('_perm_cache', '_group_perm_cache', '_user_perm_cache'):
        usuario.__dict__.pop(atributo, None)
    from .auditoria import registrar_accion_segura
    registrar_accion_segura(actor, 'asignar_rol', 'usuarios', usuario,
                     anteriores={'rol': rol_anterior}, nuevos={'rol': rol})


def sincronizar_roles(sender=None, using='default', **kwargs):
    # post_migrate crea permisos antes de este receptor; nunca crea usuarios.
    for nombre, codigos in PERMISOS_ROL.items():
        grupo, _ = Group.objects.using(using).get_or_create(name=nombre)
        disponibles = Permission.objects.using(using).select_related('content_type')
        grupo.permissions.set([p for p in disponibles if f'{p.content_type.app_label}.{p.codename}' in codigos])


def roles_requeridos(*permitidos):
    def decorar(vista):
        @login_required
        @wraps(vista)
        def protegida(request, *args, **kwargs):
            if obtener_rol(request.user) not in permitidos:
                return render(request, 'pagina/403.html', {'rol': obtener_rol(request.user)}, status=403)
            return vista(request, *args, **kwargs)
        return protegida
    return decorar


def permiso_requerido(permiso):
    def decorar(vista):
        @login_required
        @wraps(vista)
        def protegida(request, *args, **kwargs):
            if not puede(request.user, permiso):
                raise PermissionDenied
            return vista(request, *args, **kwargs)
        return protegida
    return decorar
