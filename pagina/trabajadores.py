"""Eliminación explícita de fichas sin registros relacionados."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError
from django.db.models.deletion import ProtectedError, RestrictedError
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from pymongo.errors import PyMongoError

from .acceso import registros_visibles
from .identificadores import publico
from .models import Asistencia, Cosecha, HistorialTrabajador, MarcacionQR, OperacionOffline, Trabajador
from .roles import ADMINISTRADOR, obtener_rol, puede
from .transacciones import obtener_bloqueado, transaction


def puede_eliminar_trabajador(usuario):
    return obtener_rol(usuario) == ADMINISTRADOR and puede(usuario, 'pagina.delete_trabajador')


def tiene_registros(trabajador):
    # Las planillas se relacionan con el trabajador a través de sus cosechas.
    # La existencia de cualquier cosecha protege también esa relación.
    return (
        Asistencia.objects.filter(trabajador=trabajador).exists()
        or Cosecha.objects.filter(trabajador=trabajador).exists()
        or HistorialTrabajador.objects.filter(trabajador=trabajador).exists()
        or MarcacionQR.objects.filter(trabajador=trabajador).exists()
        or OperacionOffline.objects.filter(modulo='trabajadores', resultado__registro__id=publico(trabajador.pk)).exists()
        or OperacionOffline.objects.filter(modulo='trabajadores', resultado__registro__id=str(publico(trabajador.pk))).exists()
    )


def edicion_bloqueada(pk):
    return reverse('editar_modulo', args=['trabajadores', pk]) + '?eliminacion=bloqueada#id_activo'


class RegistroProtegido(Exception):
    pass


@login_required
@require_POST
@never_cache
def eliminar(request, pk):
    if not puede_eliminar_trabajador(request.user):
        raise PermissionDenied
    messages.warning(request, 'La eliminación permanente de trabajadores está bloqueada. Desactiva la ficha laboral con motivo y auditoría.')
    return redirect(edicion_bloqueada(pk))
    confirmacion = request.POST.get('confirmacion')
    if confirmacion not in ('revisar', 'eliminar'):
        return HttpResponseBadRequest('Confirma la eliminación del trabajador antes de continuar.')
    if confirmacion == 'revisar':
        # Alternativa para navegadores sin dialog o JavaScript. No se guarda
        # el formulario ni se toca el documento para bloquearlo.
        from .operaciones import contexto
        trabajador = get_object_or_404(registros_visibles(request.user, Trabajador), pk=pk)
        datos = contexto(request.user)
        datos.update(trabajador=trabajador, eliminar_trabajador_url=reverse('eliminar_trabajador', args=[pk]),
                     volver=reverse('editar_modulo', args=['trabajadores', pk]))
        return render(request, 'pagina/confirmar_eliminar_trabajador.html', datos)
    try:
        with transaction.atomic():
            trabajador = obtener_bloqueado(registros_visibles(request.user, Trabajador), pk=pk)
            if tiene_registros(trabajador):
                raise RegistroProtegido
            # Nunca se borran historiales para forzar la eliminación. PROTECT
            # conserva además cualquier referencia que aparezca al comprobarla.
            trabajador.delete()
    except Trabajador.DoesNotExist:
        raise Http404('El trabajador ya no existe.') from None
    except (RegistroProtegido, ProtectedError, RestrictedError):
        messages.warning(request, 'No se puede eliminar este trabajador porque tiene historial, asistencias, cosechas o planillas relacionadas. Puedes desactivarlo desde el campo «Activo».')
        return redirect(edicion_bloqueada(pk))
    except (DatabaseError, PyMongoError):
        messages.error(request, 'No se pudo confirmar la eliminación. Revisa el trabajador antes de volver a intentarlo.')
        return redirect('editar_modulo', modulo='trabajadores', pk=pk)
    messages.success(request, 'Trabajador eliminado correctamente.')
    return redirect('lista_modulo', modulo='trabajadores')
