from io import BytesIO
import json
import uuid

from django.contrib import messages
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
import qrcode
from qrcode.image.svg import SvgPathFillImage

from .acceso import ficha_personal, registros_visibles, trabajadores_visibles
from .asistencias_atlas import sincronizar_asistencia, sincronizar_pendientes
from .identificadores import JsonResponse
from .models import Asistencia, HistorialTrabajador, Trabajador
from .operaciones import contexto
from .qr_asistencia import codigo_trabajador, confirmar_identificacion, exigir_escaneo, marcar, resolver_codigo, ConflictoMarcacion
from .roles import ADMINISTRADOR, COSECHERO, obtener_rol, puede
from .transacciones import obtener_bloqueado, transaction


def ficha_visible(usuario, pk):
    personal = ficha_personal(usuario)
    if personal is not None and str(personal.pk) == str(pk):
        return personal
    trabajador = get_object_or_404(trabajadores_visibles(usuario), pk=pk)
    if not puede(usuario, 'pagina.view_trabajador') and trabajador.usuario_id != usuario.pk:
        raise PermissionDenied
    return trabajador


@login_required
@require_GET
@never_cache
def ficha(request, pk):
    trabajador = ficha_visible(request.user, pk)
    datos = contexto(request.user)
    datos.update(trabajador=trabajador,
                 gestiona_qr=obtener_rol(request.user) == ADMINISTRADOR)
    return render(request, 'pagina/ficha_trabajador.html', datos)


@login_required
@require_GET
@never_cache
def imagen(request, pk):
    trabajador = ficha_visible(request.user, pk)
    if not trabajador.qr_activo or not trabajador.activo:
        return HttpResponse('El código QR está revocado o el trabajador está inactivo.', status=410)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4, box_size=8)
    qr.add_data(codigo_trabajador(trabajador))
    qr.make(fit=True)
    salida = BytesIO()
    qr.make_image(image_factory=SvgPathFillImage).save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type='image/svg+xml')
    respuesta['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return respuesta


@login_required
@require_POST
@never_cache
def cambiar_qr(request, pk):
    if obtener_rol(request.user) != ADMINISTRADOR or not puede(request.user, 'pagina.change_trabajador'):
        raise PermissionDenied
    ficha_visible(request.user, pk)
    accion = request.POST.get('accion')
    if accion not in ('revocar', 'renovar'):
        return HttpResponse('Acción no válida.', status=400)
    with transaction.atomic():
        trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=pk)
        trabajador.qr_activo = accion == 'renovar'
        if accion == 'renovar':
            trabajador.qr_uuid = uuid.uuid4()
        trabajador.save(update_fields=['qr_uuid', 'qr_activo'])
        HistorialTrabajador.objects.create(
            trabajador=trabajador, responsable=request.user,
            descripcion='Código QR renovado' if accion == 'renovar' else 'Código QR revocado',
            cambios={'qr_activo': {'antes': '', 'despues': str(trabajador.qr_activo)}},
        )
    messages.success(request, 'Código QR renovado. El anterior dejó de funcionar.' if accion == 'renovar' else 'Código QR revocado.')
    return redirect('ficha_trabajador', pk=pk)


@login_required
@require_GET
@never_cache
def escaner(request):
    exigir_escaneo(request.user)
    return render(request, 'pagina/escanear_qr.html', contexto(request.user))


def leer_solicitud(request, campos):
    if request.content_type != 'application/json' or len(request.body) > 5000:
        raise ValueError
    datos = json.loads(request.body)
    if not isinstance(datos, dict) or set(datos) != set(campos):
        raise ValueError
    if not isinstance(datos['codigo'], str) or not 1 <= len(datos['codigo']) <= 200:
        raise ValueError
    return datos


@login_required
@require_POST
@never_cache
def identificar(request):
    exigir_escaneo(request.user)
    try:
        datos = leer_solicitud(request, ('codigo',))
        trabajador = resolver_codigo(request.user, datos['codigo'])
        asistencia = Asistencia.objects.filter(trabajador=trabajador, fecha=timezone.localdate()).first()
        return JsonResponse({'nombre': trabajador.nombre_completo, 'rol': trabajador.get_rol_laboral_display() or 'Sin asignar',
                             'rut': trabajador.rut,
                             'estado_asistencia': asistencia.get_estado_display() if asistencia else 'Sin registro',
                             'entrada': asistencia.entrada.isoformat() if asistencia and asistencia.entrada else None,
                             'salida': asistencia.salida.isoformat() if asistencia and asistencia.salida else None,
                             'confirmacion': confirmar_identificacion(request.user, trabajador)})
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Envía un código QR válido.'}, status=400)


@login_required
@require_POST
@never_cache
def registrar(request):
    exigir_escaneo(request.user)
    try:
        datos = leer_solicitud(request, ('codigo', 'confirmacion', 'accion', 'solicitud', 'identidad_confirmada'))
        if datos['identidad_confirmada'] is not True or not isinstance(datos['confirmacion'], str) or not isinstance(datos['accion'], str):
            raise ValueError
        solicitud = uuid.UUID(datos['solicitud'])
        asistencia = marcar(request.user, datos['codigo'], datos['confirmacion'], datos['accion'], solicitud)
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except ConflictoMarcacion as error:
        return JsonResponse({'error': str(error)}, status=409)
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'Verifica la identidad y selecciona entrada o salida con una solicitud válida.'}, status=400)
    except IntegrityError:
        return JsonResponse({'error': 'La jornada ya tiene una marcación. Reintenta la misma solicitud para comprobarla.'}, status=409)
    except DatabaseError:
        return JsonResponse({'error': 'No se pudo confirmar la marcación. Reintenta la misma solicitud.'}, status=503)
    modo_prueba = (getattr(settings, 'CUENTAS_PRUEBA_PERMITIDAS', False)
                   and getattr(settings, 'ATLAS_DESHABILITADO', False))
    if not modo_prueba and not sincronizar_asistencia(asistencia.pk):
        return JsonResponse({'error': 'La marcación se conservó en AgroKODIT, pero Atlas no confirmó el guardado. Pulsa reintentar para enviarla sin duplicarla.', 'pendiente_atlas': True}, status=503)
    asistencia.refresh_from_db()
    return JsonResponse({'mensaje': 'Asistencia registrada correctamente', 'fecha': asistencia.fecha.isoformat(),
                         'entrada': asistencia.entrada.isoformat(), 'salida': asistencia.salida.isoformat() if asistencia.salida else None,
                         'estado': asistencia.estado, 'atlas': asistencia.estado_atlas, 'modo_prueba': modo_prueba})


@login_required
@require_POST
def reintentar_atlas(request):
    exigir_escaneo(request.user)
    if getattr(settings, 'CUENTAS_PRUEBA_PERMITIDAS', False) and getattr(settings, 'ATLAS_DESHABILITADO', False):
        messages.info(request, 'Las asistencias de este entorno se guardan como pruebas locales.')
        return redirect('lista_modulo', modulo='asistencias')
    confirmadas, pendientes = sincronizar_pendientes()
    if pendientes:
        messages.warning(request, f'{confirmadas} enviadas a Atlas. {pendientes} siguen pendientes; los datos se conservan.')
    else:
        messages.success(request, f'{confirmadas} asistencias enviadas a Atlas.')
    return redirect('lista_modulo', modulo='asistencias')


@login_required
@require_GET
@never_cache
def historial(request, pk):
    if obtener_rol(request.user) == COSECHERO or not puede(request.user, 'pagina.view_asistencia'):
        raise PermissionDenied
    asistencia = get_object_or_404(registros_visibles(request.user, Asistencia), pk=pk)
    datos = contexto(request.user)
    datos.update(asistencia=asistencia, movimientos=asistencia.historial.select_related('responsable').all())
    return render(request, 'pagina/historial_asistencia.html', datos)
