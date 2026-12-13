"""Códigos de cosecha y captura con el QR personal del trabajador."""
from io import BytesIO
import hashlib
import json
import uuid

from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
import qrcode
from qrcode.image.svg import SvgPathFillImage
from pymongo.errors import PyMongoError

from .acceso import puede_consultar_precios, puede_editar, puede_registrar_cosecha_qr, registros_visibles, trabajadores_cosecha_visibles
from .cosechas import guardar_con_historial
from .dinero import pesos
from .forms import CosechaQRForm
from .identificadores import JsonResponse, de_base, publico
from .models import Cosecha, OperacionOffline, Planilla, Trabajador
from .operaciones import contexto
from .qr_asistencia import resolver_codigo
from .qr_views import leer_solicitud
from .roles import puede
from .transacciones import obtener_bloqueado, transaction


PERMISO = 'pagina.registrar_cosecha_qr'
SALT = 'agrokodit.cosecha.qr.v1'
SALT_CONFIRMACION = 'agrokodit.cosecha.confirmacion.v1'


def exigir_escaneo(usuario):
    if not puede_registrar_cosecha_qr(usuario):
        raise PermissionDenied


def resolver_cosechador(usuario, codigo):
    trabajador = resolver_codigo(usuario, codigo, permiso=PERMISO, trabajadores=trabajadores_cosecha_visibles(usuario))
    if trabajador.rol_laboral != Trabajador.RolLaboral.COSECHADOR:
        raise ValidationError('El código debe corresponder a un trabajador con rol Cosechador.')
    return trabajador


def codigo_cosecha(cosecha):
    return signing.Signer(salt=SALT).sign('AGROCOSECHA1:' + str(publico(cosecha.pk)))


def confirmacion_trabajador(usuario, trabajador):
    return {'usuario': str(usuario.pk), 'trabajador': str(trabajador.pk), 'qr': str(trabajador.qr_uuid)}


def resolver_cosecha(usuario, codigo):
    try:
        contenido = signing.Signer(salt=SALT).unsign(codigo)
        prefijo, clave = contenido.split(':')
        if prefijo != 'AGROCOSECHA1':
            raise ValueError
        pk = de_base(clave)
        cosecha = registros_visibles(usuario, Cosecha).filter(pk=pk).first()
    except (signing.BadSignature, ValueError, TypeError):
        raise ValidationError('El código QR de cosecha no es válido.') from None
    if cosecha is None:
        raise ValidationError('La cosecha no está disponible para tu cuenta.')
    return cosecha


@login_required
@require_GET
@never_cache
def ficha(request, pk):
    if not puede(request.user, 'pagina.view_cosecha'):
        raise PermissionDenied
    cosecha = get_object_or_404(registros_visibles(request.user, Cosecha), pk=pk)
    datos = contexto(request.user)
    movimientos = list(cosecha.historial.select_related('responsable').all())
    if not puede_consultar_precios(request.user):
        for movimiento in movimientos:
            movimiento.cambios = {campo: valor for campo, valor in movimiento.cambios.items()
                                  if campo not in {'precio_kilo_produccion', 'valor_produccion', 'version_precio_id'}}
    datos.update(cosecha=cosecha, ganancia=pesos(cosecha.ganancia),
                 movimientos=movimientos,
                 editar=reverse('editar_modulo', args=['cosechas', cosecha.pk]) if puede_editar(request.user, cosecha) else None)
    return render(request, 'pagina/ficha_cosecha.html', datos)


@login_required
@require_GET
@never_cache
def imagen(request, pk):
    if not puede(request.user, 'pagina.view_cosecha'):
        raise PermissionDenied
    cosecha = get_object_or_404(registros_visibles(request.user, Cosecha), pk=pk)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4, box_size=8)
    qr.add_data(codigo_cosecha(cosecha))
    qr.make(fit=True)
    salida = BytesIO()
    qr.make_image(image_factory=SvgPathFillImage).save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type='image/svg+xml')
    respuesta['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return respuesta


@login_required
@require_GET
@never_cache
def escaner(request):
    exigir_escaneo(request.user)
    datos = contexto(request.user)
    datos.update(formulario=CosechaQRForm(actor=request.user), hora_registro=timezone.localtime(),
                 responsable=request.user.get_full_name() or request.user.get_username())
    return render(request, 'pagina/escanear_cosecha.html', datos)


@login_required
@require_POST
@never_cache
def identificar(request):
    exigir_escaneo(request.user)
    try:
        datos = leer_solicitud(request, ('codigo',))
        if datos['codigo'].startswith('AGROCOSECHA1:'):
            cosecha = resolver_cosecha(request.user, datos['codigo'])
            return JsonResponse({'tipo': 'cosecha', 'url': reverse('ficha_cosecha', args=[cosecha.pk])})
        trabajador = resolver_cosechador(request.user, datos['codigo'])
        return JsonResponse({
            'tipo': 'trabajador', 'nombre': trabajador.nombre_completo,
            'rut': trabajador.rut,
            'rol': trabajador.get_rol_laboral_display() or 'Sin asignar',
            'confirmacion': signing.dumps(confirmacion_trabajador(request.user, trabajador), salt=SALT_CONFIRMACION),
        })
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Envía un código QR válido.'}, status=400)
    except (DatabaseError, PyMongoError):
        return JsonResponse({'error': 'No se pudo consultar el código. Comprueba la conexión e inténtalo de nuevo.'}, status=503)


class ConflictoSolicitud(Exception):
    pass


@transaction.atomic
def guardar(usuario, datos):
    exigir_escaneo(usuario)
    solicitud = uuid.UUID(datos['solicitud'])
    if datos['identidad_confirmada'] is not True or not isinstance(datos['cosecha'], dict):
        raise ValueError
    if set(datos['cosecha']) != set(CosechaQRForm.Meta.fields):
        raise ValueError
    if any(not isinstance(valor, str) for valor in datos['cosecha'].values()):
        raise ValueError
    trabajador = resolver_cosechador(usuario, datos['codigo'])
    huella = hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    operacion, nueva = OperacionOffline.objects.get_or_create(
        pk=solicitud, defaults={'usuario': usuario, 'modulo': 'cosecha_qr', 'huella': huella},
    )
    if not nueva:
        if operacion.usuario_id != usuario.pk or operacion.modulo != 'cosecha_qr' or operacion.huella != huella:
            raise ConflictoSolicitud('La solicitud ya corresponde a otro registro.')
        return operacion.resultado
    try:
        confirmacion = signing.loads(datos['confirmacion'], salt=SALT_CONFIRMACION, max_age=300)
        if confirmacion != confirmacion_trabajador(usuario, trabajador):
            raise ValueError
    except (signing.BadSignature, ValueError, TypeError):
        raise ValidationError('La identificación venció o cambió. Escanea de nuevo y verifica la identidad.') from None
    trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=trabajador.pk)
    if (not trabajador.activo or not trabajador.qr_activo or str(trabajador.qr_uuid) != confirmacion['qr']
            or not trabajadores_cosecha_visibles(usuario).filter(pk=trabajador.pk).exists()
            or trabajador.rol_laboral != Trabajador.RolLaboral.COSECHADOR):
        raise ValidationError('El código fue revocado o el trabajador está inactivo. Escanea el código vigente.')
    valores = datos['cosecha'].copy()
    formulario = CosechaQRForm(valores, actor=usuario, instance=Cosecha(trabajador=trabajador))
    if not formulario.is_valid():
        errores = ' '.join(f'{campo}: {" ".join(mensajes)}' for campo, mensajes in formulario.errors.items())
        raise ValidationError(errores)
    planilla, _ = Planilla.objects.get_or_create(
        fecha=formulario.cleaned_data['fecha'], cuartel=formulario.cleaned_data['cuartel'],
        defaults={'creada_por': usuario},
    )
    planilla = obtener_bloqueado(Planilla.objects.all(), pk=planilla.pk)
    if planilla.cerrada:
        raise ValidationError('La planilla fue cerrada y ya no admite cosechas.')
    cosecha = formulario.save(commit=False)
    cosecha.fruta = cosecha.variedad.nombre
    cosecha.planilla = planilla
    cosecha.origen = 'qr'
    guardar_con_historial(cosecha, usuario, accion='qr_crear')
    resultado = {
        'mensaje': 'Cosecha registrada correctamente', 'fecha': planilla.fecha.isoformat(),
        'trabajador': trabajador.nombre_completo, 'cuartel': planilla.cuartel,
        'cajas': cosecha.cajas, 'bins': cosecha.bins, 'kilos': str(cosecha.kilos),
        'hora': timezone.localtime(cosecha.registrada_en).strftime('%H:%M:%S'),
        'estado': cosecha.get_estado_display(),
        'almacenamiento': 'Guardada en Atlas' if getattr(settings, 'MONGODB_ACTIVO', False) else 'Registro local',
        'url': reverse('ficha_cosecha', args=[cosecha.pk]),
    }
    if puede_consultar_precios(usuario):
        resultado.update(variedad=cosecha.fruta,
                         precio_kilo= str(cosecha.precio_kilo_produccion) if cosecha.precio_kilo_produccion is not None else None,
                         precio_texto=pesos(cosecha.precio_kilo_produccion) if cosecha.precio_kilo_produccion is not None else 'Precio pendiente de configuración',
                         valor_produccion=str(cosecha.valor_produccion) if cosecha.valor_produccion is not None else None,
                         valor_texto=pesos(cosecha.valor_produccion) if cosecha.valor_produccion is not None else 'Precio pendiente de configuración')
    operacion.resultado = resultado
    operacion.save(update_fields=['resultado'])
    return resultado


@login_required
@require_POST
@never_cache
def registrar(request):
    exigir_escaneo(request.user)
    try:
        datos = leer_solicitud(request, ('codigo', 'confirmacion', 'solicitud', 'identidad_confirmada', 'cosecha'))
        return JsonResponse(guardar(request.user, datos))
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except ConflictoSolicitud as error:
        return JsonResponse({'error': str(error)}, status=409)
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'Verifica la identidad y completa los datos de la cosecha.'}, status=400)
    except (IntegrityError, DatabaseError, PyMongoError):
        return JsonResponse({'error': 'No se pudo confirmar el registro. Reintenta el mismo envío.'}, status=503)
