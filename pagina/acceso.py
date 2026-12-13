from django.core.exceptions import PermissionDenied
from django.db.models import Q

from .models import Asistencia, Cosecha, Cuadrilla, Planilla, Trabajador
from .roles import (ADMINISTRADOR, GERENCIA, COSECHERO, ENCARGADO_ASISTENCIA, ENCARGADO_BODEGA,
                    ENCARGADO_COSECHA, ENCARGADO_PRODUCCION, JEFE_CUADRILLA,
                    OPERARIO_AGRICOLA, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR,
                    SUPERVISOR_CAMPO, obtener_rol, puede)

ROLES_SUPERVISION = (SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA)
ROLES_CONSULTA_PRODUCCION = (SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA,
                             ENCARGADO_COSECHA, ENCARGADO_PRODUCCION)


def ofrece_modo_offline(usuario):
    # Preferencia de navegación de esta cuenta; no cambia sus permisos.
    return not (usuario.is_authenticated and usuario.get_username() == '22222222-2')


def ficha_personal(usuario):
    if not usuario.is_authenticated or not usuario.is_active or obtener_rol(usuario) == 'Sin rol':
        return None
    vinculada = Trabajador.objects.filter(usuario_id=usuario.pk).first()
    if vinculada is not None:
        return vinculada
    # Los cargos con acceso de gestión conservan su ficha por el mismo RUT,
    # sin alterar la asociación exclusiva de cuentas Cosechero del modelo.
    return Trabajador.objects.filter(rut=usuario.get_username(), usuario__isnull=True).first()


def puede_asignar_rol_laboral(usuario, trabajador):
    accion = 'change' if trabajador.pk else 'add'
    return (
        obtener_rol(usuario) == ADMINISTRADOR
        and puede(usuario, f'pagina.{accion}_trabajador')
        and trabajador.usuario_id != usuario.pk
        and trabajador.rut != usuario.get_username()
    )


def es_encargado_produccion(usuario):
    if obtener_rol(usuario) == ENCARGADO_PRODUCCION:
        return True
    if obtener_rol(usuario) != SUPERVISOR:
        return False
    ficha = ficha_personal(usuario)
    return ficha is not None and ficha.activo and ficha.rol_laboral == Trabajador.RolLaboral.ENCARGADO_PRODUCCION


def puede_registrar_cosecha_qr(usuario):
    # La Planillera usa el flujo de capachos; el QR de cosecha genérico queda
    # reservado al administrador para no duplicar funciones en su panel.
    return puede(usuario, 'pagina.registrar_cosecha_qr') and obtener_rol(usuario) == ADMINISTRADOR


def padron_planillera(usuario, huerto):
    activos = Trabajador.objects.filter(activo=True, rol_laboral=Trabajador.RolLaboral.COSECHADOR)
    if not huerto:
        return activos.none()
    # La asignación individual prevalece sobre la compartida por huerto.
    mismo_huerto = Q(huerto_asignado__iexact=huerto)
    return activos.filter(
        Q(planillera=usuario) & (mismo_huerto | Q(huerto_asignado='')) |
        Q(planillera__isnull=True) & mismo_huerto
    )


def trabajadores_cosecha_visibles(usuario):
    if puede_registrar_cosecha_qr(usuario) and es_encargado_produccion(usuario):
        return Trabajador.objects.select_related('usuario', 'supervisor').filter(rol_laboral=Trabajador.RolLaboral.COSECHADOR)
    return trabajadores_visibles(usuario)


def puede_gestionar_bodega(usuario):
    if not puede(usuario, 'pagina.gestionar_bodega'):
        return False
    if obtener_rol(usuario) == ADMINISTRADOR:
        return True
    ficha = ficha_personal(usuario)
    return ficha is not None and ficha.activo and ficha.rol_laboral == Trabajador.RolLaboral.ENCARGADO_BODEGA


def puede_consultar_precios(usuario):
    return obtener_rol(usuario) == ADMINISTRADOR or es_encargado_produccion(usuario)


def cuadrillas_jefe(usuario):
    if not usuario.is_authenticated or not usuario.is_active or obtener_rol(usuario) != JEFE_CUADRILLA:
        return Cuadrilla.objects.none()
    return Cuadrilla.objects.filter(activo=True, responsable=usuario)


def trabajadores_visibles(usuario):
    rol = obtener_rol(usuario)
    qs = Trabajador.objects.select_related('usuario', 'supervisor')
    if rol == JEFE_CUADRILLA:
        return qs.filter(cuadrilla__in=cuadrillas_jefe(usuario))
    if rol in (ADMINISTRADOR, GERENCIA, RECURSOS_HUMANOS):
        return qs
    if rol == PLANILLERO:
        ficha = ficha_personal(usuario)
        huerto = (getattr(ficha, 'huerto_asignado', '') or '').strip()
        autorizados = padron_planillera(usuario, huerto)
        return qs.filter(pk__in=autorizados.values('pk'))
    if rol in ROLES_SUPERVISION:
        return qs.filter(supervisor=usuario)
    if rol in (COSECHERO, OPERARIO_AGRICOLA):
        return qs.filter(usuario=usuario)
    if rol in (ENCARGADO_COSECHA, ENCARGADO_PRODUCCION, ENCARGADO_ASISTENCIA, ENCARGADO_BODEGA):
        ficha = ficha_personal(usuario)
        huerto = (getattr(ficha, 'huerto_asignado', '') or '').strip()
        return qs.filter(huerto_asignado__iexact=huerto) if huerto else qs.none()
    return qs.none()


def registros_visibles(usuario, modelo):
    rol = obtener_rol(usuario)
    if modelo == Trabajador:
        return trabajadores_visibles(usuario)
    if rol == JEFE_CUADRILLA:
        # Las consultas por evento pasan por la proyección histórica del jefe.
        return modelo.objects.none()
    if modelo == Asistencia:
        qs = Asistencia.objects.select_related('trabajador', 'validada_por')
        if rol in (ADMINISTRADOR, GERENCIA, RECURSOS_HUMANOS):
            return qs
        if rol == PLANILLERO:
            return qs.filter(trabajador__in=trabajadores_visibles(usuario))
        if rol in ROLES_SUPERVISION:
            return qs.filter(trabajador__supervisor=usuario)
        if rol in (COSECHERO, OPERARIO_AGRICOLA):
            return qs.filter(trabajador__usuario=usuario)
        if rol == ENCARGADO_ASISTENCIA:
            return qs.filter(trabajador__in=trabajadores_visibles(usuario))
        return qs.none()
    if modelo == Cosecha:
        qs = Cosecha.objects.select_related('trabajador', 'trabajador__supervisor', 'planilla', 'registrada_por')
        if rol in (ADMINISTRADOR, GERENCIA):
            return qs
        if rol == PLANILLERO:
            return qs.filter(registrada_por=usuario)
        if rol in ROLES_CONSULTA_PRODUCCION:
            if puede_registrar_cosecha_qr(usuario) and es_encargado_produccion(usuario):
                return qs.filter(Q(trabajador__rol_laboral=Trabajador.RolLaboral.COSECHADOR)
                                 | Q(trabajador__supervisor=usuario) | Q(registrada_por=usuario))
            return qs.filter(trabajador__supervisor=usuario)
        if rol in (COSECHERO, OPERARIO_AGRICOLA):
            return qs.filter(trabajador__usuario=usuario)
        if rol in (ENCARGADO_COSECHA, ENCARGADO_PRODUCCION):
            return qs.filter(trabajador__in=trabajadores_visibles(usuario))
        return qs.none()
    if modelo == Planilla:
        qs = Planilla.objects.select_related('creada_por')
        if rol in (ADMINISTRADOR, GERENCIA):
            return qs
        if rol == PLANILLERO:
            return qs.filter(creada_por=usuario)
        if rol in ROLES_CONSULTA_PRODUCCION:
            if es_encargado_produccion(usuario) and puede_registrar_cosecha_qr(usuario):
                return qs.filter(Q(cosechas__trabajador__rol_laboral=Trabajador.RolLaboral.COSECHADOR)
                                 | Q(cosechas__trabajador__supervisor=usuario)
                                 | Q(cosechas__registrada_por=usuario) | Q(creada_por=usuario)).distinct()
            return qs.filter(cosechas__trabajador__supervisor=usuario).distinct()
        if rol in (ENCARGADO_COSECHA, ENCARGADO_PRODUCCION):
            return qs.filter(cosechas__trabajador__in=trabajadores_visibles(usuario)).distinct()
        return qs.none()
    raise ValueError('Módulo desconocido')


def puede_editar(usuario, objeto):
    if not puede(usuario, f'pagina.change_{objeto._meta.model_name}'):
        return False
    if obtener_rol(usuario) == PLANILLERO:
        if isinstance(objeto, Cosecha):
            return objeto.registrada_por_id == usuario.pk and not objeto.planilla.cerrada
        if isinstance(objeto, Planilla):
            return objeto.creada_por_id == usuario.pk and not objeto.cerrada
    return True


def exigir_edicion(usuario, objeto):
    if not puede_editar(usuario, objeto):
        raise PermissionDenied
