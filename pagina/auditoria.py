"""Auditoria inmutable basada en el usuario autenticado del servidor."""
import logging
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone

from .models import AuditoriaAccion, Trabajador
from .operaciones import contexto
from .roles import ADMINISTRADOR, obtener_rol


logger = logging.getLogger(__name__)


def _texto(valor):
    return '' if valor is None else str(valor)


def registrar_accion(usuario, accion, modulo, registro=None, anteriores=None, nuevos=None):
    if not usuario or not usuario.is_authenticated:
        raise PermissionDenied('La auditoria requiere un usuario autenticado.')
    trabajador = None
    if isinstance(registro, Trabajador):
        trabajador = registro
    elif registro is not None:
        trabajador = getattr(registro, 'trabajador', None)
    responsable = getattr(registro, 'responsable', None) if registro is not None else None
    return AuditoriaAccion.objects.create(
        usuario=usuario,
        rol=obtener_rol(usuario),
        trabajador_nombre=trabajador.nombre_completo if trabajador else '',
        rut=trabajador.rut if trabajador else '',
        accion=accion,
        modulo=modulo,
        registro_id=_texto(getattr(registro, 'pk', '')),
        huerto=_texto(getattr(registro, 'huerto', '') or getattr(getattr(registro, 'planilla', None), 'huerto', '')),
        cuadrilla=_texto(getattr(getattr(trabajador, 'supervisor', None), 'get_full_name', lambda: '')() if trabajador else ''),
        valores_anteriores=anteriores or {},
        valores_nuevos=nuevos or {},
        fecha=timezone.now(),
    )


def registrar_accion_segura(*args, obligatoria=True, **kwargs):
    """Registra auditoría obligatoria o tolerante, sin ocultar el fallo."""
    try:
        # La operación llamadora aporta la transacción principal. No se crea
        # un savepoint interno que pueda ocultar la pérdida de auditoría.
        return registrar_accion(*args, **kwargs)
    except Exception as error:
        accion = args[1] if len(args) > 1 else kwargs.get('accion', 'desconocida')
        modulo = args[2] if len(args) > 2 else kwargs.get('modulo', 'desconocido')
        # No se registra el mensaje: drivers y validadores pueden incluir
        # credenciales u otros datos sensibles.
        logger.error(
            'Fallo de auditoría: accion=%s modulo=%s tipo=%s obligatoria=%s',
            accion, modulo, type(error).__name__, obligatoria,
        )
        if obligatoria:
            raise
        return None


def historial(request):
    if obtener_rol(request.user) != ADMINISTRADOR:
        raise PermissionDenied
    registros = AuditoriaAccion.objects.select_related('usuario')
    datos = contexto(request.user)
    datos['pagina'] = Paginator(registros, 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/auditoria.html', datos)
