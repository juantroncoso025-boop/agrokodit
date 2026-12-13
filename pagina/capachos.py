"""Registro idempotente de entregas de capachos mediante el QR del cosechero."""
import hashlib
import json
import re
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from pymongo.errors import PyMongoError

from .operaciones import contexto
from .qr_asistencia import codigo_trabajador, uuid_firmado
from .identificadores import de_base
from .transacciones import obtener_bloqueado, transaction
from .models import Asistencia, Cosecha, EntregaCapacho, OperacionOffline, Planilla, Trabajador
from .acceso import ficha_personal, padron_planillera
from .asistencias_atlas import guardar_con_historial as guardar_asistencia_con_historial
from .cosechas import guardar_con_historial
from .fechas import filtrar_datetime_por_fechas, limites_dia_local
from .roles import COSECHERO, PLANILLERO, ADMINISTRADOR, obtener_rol, puede


PERMISO = 'pagina.registrar_capacho_qr'
SALT_CONFIRMACION = 'agrokodit.capachos.confirmacion.v1'


class ConflictoSolicitud(Exception):
    pass


def exigir_registro(usuario):
    if not puede(usuario, PERMISO) or obtener_rol(usuario) not in (PLANILLERO, ADMINISTRADOR):
        raise PermissionDenied


def cosecheros_visibles(usuario):
    huerto = (getattr(ficha_personal(usuario), 'huerto_asignado', '') or '').strip()
    asignados = Trabajador.objects.filter(
        rol_laboral=Trabajador.RolLaboral.COSECHADOR, activo=True, qr_activo=True,
    )
    if obtener_rol(usuario) == PLANILLERO:
        return padron_planillera(usuario, huerto).filter(qr_activo=True)
    return asignados.filter(Q(huerto_asignado='') | Q(huerto_asignado__iexact=huerto)) if huerto else asignados.filter(huerto_asignado='')


def resumen_cosechero(trabajador):
    inicio, fin = limites_dia_local(timezone.localdate())
    entregas = EntregaCapacho.objects.filter(trabajador=trabajador)
    total_hoy = entregas.filter(registrada_en__gte=inicio, registrada_en__lt=fin).aggregate(total=Sum('cantidad'))['total'] or 0
    ultimo = entregas.order_by('-registrada_en').first()
    asistencia = Asistencia.objects.filter(trabajador=trabajador, fecha=timezone.localdate()).first()
    return {
        'huerto': trabajador.huerto_asignado or 'Sin huerto asignado',
        'capachos_hoy': total_hoy,
        'ultimo_registro': timezone.localtime(ultimo.registrada_en).strftime('%H:%M:%S') if ultimo else 'Sin registros',
        'estado_asistencia': asistencia.get_estado_display() if asistencia else 'Sin asistencia registrada',
    }


def actualizar_asistencia_por_capacho(usuario, trabajador, registrada_en, entrega=None, origen='automatico_produccion'):
    """Marca presente solo después de confirmar una entrega de capachos."""
    fecha = timezone.localdate(registrada_en)
    asistencia = Asistencia.objects.select_for_update().filter(
        trabajador=trabajador, fecha=fecha,
    ).first()
    if asistencia is not None and asistencia.estado != 'ausente':
        # Presente, atrasado y permiso conservan su información original.
        return asistencia
    if asistencia is not None and asistencia.actualizada_por_id:
        return asistencia
    anterior = asistencia
    if asistencia is None:
        asistencia = Asistencia(
            trabajador=trabajador, fecha=fecha, estado='presente',
            entrada=timezone.localtime(registrada_en).time().replace(microsecond=0),
            registrada_por=usuario, origen=origen,
        )
    else:
        asistencia.estado = 'presente'
        asistencia.entrada = timezone.localtime(registrada_en).time().replace(microsecond=0)
        asistencia.salida = None
        asistencia.validada = False
        asistencia.validada_por = None
    return guardar_asistencia_con_historial(
        asistencia, usuario, anterior, 'capacho_presente',
        origen=origen, origen_produccion=entrega,
    )


def trabajador_planillero(usuario):
    if obtener_rol(usuario) != PLANILLERO:
        return None
    return Trabajador.objects.filter(
        usuario=usuario, activo=True,
        rol_laboral=Trabajador.RolLaboral.PLANILLERO,
    ).first()


def actualizar_asistencia_planillera(usuario, registrada_en, entrega=None, origen='automatico_produccion'):
    planillera = trabajador_planillero(usuario)
    if planillera is None:
        return None
    fecha = timezone.localdate(registrada_en)
    asistencia = Asistencia.objects.select_for_update().filter(
        trabajador=planillera, fecha=fecha,
    ).first()
    if asistencia is not None and (asistencia.estado != 'ausente' or asistencia.actualizada_por_id):
        return asistencia
    anterior = asistencia
    if asistencia is None:
        asistencia = Asistencia(
            trabajador=planillera, fecha=fecha, estado='presente',
            entrada=timezone.localtime(registrada_en).time().replace(microsecond=0),
            registrada_por=usuario, origen=origen,
        )
    else:
        asistencia.estado = 'presente'
        asistencia.entrada = timezone.localtime(registrada_en).time().replace(microsecond=0)
        asistencia.validada = False
        asistencia.validada_por = None
    return guardar_asistencia_con_historial(
        asistencia, usuario, anterior, 'produccion_planillera_presente',
        origen=origen, origen_produccion=entrega,
    )


def resolver_cosechero(usuario, codigo):
    exigir_registro(usuario)
    try:
        clave = uuid_firmado(codigo.strip())
    except (AttributeError, ValidationError):
        raise ValidationError('Formato o firma del QR incorrectos.', code='formato') from None
    trabajador = Trabajador.objects.filter(qr_uuid=clave).first()
    if trabajador is None:
        raise ValidationError('QR no encontrado.', code='desconocido')
    if not trabajador.qr_activo:
        raise ValidationError('El QR está revocado.', code='revocado')
    if not trabajador.activo:
        raise ValidationError('El trabajador está inactivo.', code='inactivo')
    if not cosecheros_visibles(usuario).filter(pk=trabajador.pk).exists():
        raise ValidationError('El cosechero no está asignado a esta planillera. Revisa el huerto y la jornada.', code='no_asignado')
    return trabajador


def confirmar_identificacion(usuario, trabajador):
    return signing.dumps(
        {'usuario': str(usuario.pk), 'trabajador': str(trabajador.pk), 'qr': str(trabajador.qr_uuid)},
        salt=SALT_CONFIRMACION,
    )


def leer_solicitud(request):
    if request.content_type != 'application/json' or len(request.body) > 2000:
        raise ValueError
    datos = json.loads(request.body)
    campos = {'codigo', 'confirmacion', 'solicitud', 'identidad_confirmada', 'cantidad'}
    permitidos = campos | {'kilos', 'bins', 'registrada_en', 'planilla'}
    if not isinstance(datos, dict) or not campos.issubset(datos) or set(datos) - permitidos:
        raise ValueError
    return datos


def _cantidad(valor):
    if not isinstance(valor, str) or not re.fullmatch(r'[1-9][0-9]*', valor):
        raise ValidationError('La cantidad de capachos debe ser un entero mayor que cero.')
    cantidad = int(valor)
    if cantidad > 100000:
        raise ValidationError('La cantidad de capachos supera el máximo permitido por entrega.')
    return cantidad


def _cantidad_opcional(valor, etiqueta, maximo=100000):
    if valor in (None, ''):
        return 0
    if not isinstance(valor, str) or not re.fullmatch(r'[0-9]+', valor):
        raise ValidationError(f'Los {etiqueta} deben ser un número entero.')
    cantidad = int(valor)
    if cantidad > maximo:
        raise ValidationError(f'La cantidad de {etiqueta} supera el máximo permitido.')
    return cantidad


def _kilos(valor):
    if valor in (None, ''):
        return Decimal('0')
    try:
        kilos = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('Los kilos deben ser un número válido.') from None
    if kilos < 0 or kilos > Decimal('1000000') or kilos.as_tuple().exponent < -2:
        raise ValidationError('Los kilos deben ser positivos y tener como máximo dos decimales.')
    return kilos


@transaction.atomic
def guardar_produccion(usuario, trabajador, *, capachos, cajas=0, kilos, bins, registrada_en, planilla=None, observaciones='', origen='manual'):
    """Guarda una entrega de producción en una sola transacción."""
    if not any((capachos, cajas, kilos, bins)):
        raise ValidationError('Ingresa al menos capachos, kilos o bines.')
    if planilla is None and (cajas or kilos or bins or capachos) and obtener_rol(usuario) == PLANILLERO:
        huerto = (getattr(ficha_personal(usuario), 'huerto_asignado', '') or '').strip()
        if not huerto:
            raise ValidationError('La planillera necesita un huerto asignado para registrar kilos o bines.')
        planilla = Planilla.objects.filter(
            fecha=timezone.localdate(registrada_en), creada_por=usuario, huerto=huerto,
        ).first()
        if planilla is None:
            raise ValidationError('Primero debes iniciar la jornada para crear la planilla de hoy.')
    if planilla is not None and planilla.cerrada:
        raise ValidationError('La planilla correspondiente está cerrada.')

    entrega = None
    total_antes = EntregaCapacho.objects.filter(
        trabajador=trabajador,
        registrada_en__gte=limites_dia_local(timezone.localdate(registrada_en))[0],
        registrada_en__lt=limites_dia_local(timezone.localdate(registrada_en))[1],
    ).aggregate(total=Sum('cantidad'))['total'] or 0
    if capachos:
        entrega = EntregaCapacho.objects.create(
            trabajador=trabajador, cantidad=capachos, registrada_en=registrada_en,
            registrada_por=usuario, planilla=planilla,
        )
        origen_asistencia = 'offline' if origen == 'offline' else 'automatico_produccion'
        actualizar_asistencia_por_capacho(usuario, trabajador, registrada_en, entrega=entrega, origen=origen_asistencia)
        if obtener_rol(usuario) == PLANILLERO and ((origen in ('qr', 'offline') and total_antes == 0) or total_antes + capachos >= 10):
            actualizar_asistencia_planillera(usuario, registrada_en, entrega=entrega, origen=origen_asistencia)
    cosecha = None
    if kilos or bins:
        if planilla is None:
            raise ValidationError('No se pudo resolver la planilla diaria.')
        cosecha = guardar_con_historial(Cosecha(
            trabajador=trabajador, planilla=planilla, cajas=cajas, bins=bins, kilos=kilos,
            fruta='Manzana', huerto=planilla.huerto or '', observaciones=observaciones,
            registrada_en=registrada_en,
        ), usuario, accion='planillera_entrega')
    if planilla is not None:
        planilla.trabajadores.add(trabajador)
    from .auditoria import registrar_accion_segura
    registrar_accion_segura(
        usuario, 'registrar_produccion', 'produccion', cosecha or entrega,
        nuevos={'capachos': capachos, 'cajas': cajas, 'kilos': str(kilos), 'bins': bins},
    )
    total = EntregaCapacho.objects.filter(
        trabajador=trabajador, registrada_en__gte=limites_dia_local(timezone.localdate(registrada_en))[0],
        registrada_en__lt=limites_dia_local(timezone.localdate(registrada_en))[1],
    ).aggregate(total=Sum('cantidad'))['total'] or 0
    return {
        'mensaje': 'Producción registrada correctamente', 'trabajador': trabajador.nombre_completo,
        'rut': trabajador.rut, 'capachos': capachos, 'cajas': cajas, 'kilos': str(kilos), 'bines': bins,
        'fecha': timezone.localtime(registrada_en).strftime('%d/%m/%Y'),
        'hora': timezone.localtime(registrada_en).strftime('%H:%M:%S'), 'total_dia': total,
        'entrega': str(entrega.pk) if entrega else None, 'cosecha': str(cosecha.pk) if cosecha else None,
    }


@transaction.atomic
def guardar(usuario, datos):
    exigir_registro(usuario)
    if datos['identidad_confirmada'] is not True:
        raise ValidationError('Confirma la identidad del cosechero antes de registrar.')
    try:
        solicitud = uuid.UUID(datos['solicitud'])
    except (ValueError, TypeError, AttributeError):
        raise ValidationError('La solicitud no es válida.') from None
    cantidad = _cantidad_opcional(datos.get('cantidad'), 'capachos')
    kilos = _kilos(datos.get('kilos'))
    bins = _cantidad_opcional(datos.get('bins'), 'bines')
    trabajador = resolver_cosechero(usuario, datos['codigo'])
    try:
        confirmacion = signing.loads(datos['confirmacion'], salt=SALT_CONFIRMACION, max_age=300)
        if confirmacion != {'usuario': str(usuario.pk), 'trabajador': str(trabajador.pk), 'qr': str(trabajador.qr_uuid)}:
            raise ValueError
    except (signing.BadSignature, ValueError, TypeError):
        raise ValidationError('La identificación venció o cambió. Escanea nuevamente el QR.') from None

    huella = hashlib.sha256(json.dumps({k: v for k, v in datos.items() if k != 'confirmacion'}, sort_keys=True).encode()).hexdigest()
    operacion = OperacionOffline.objects.select_for_update().filter(pk=solicitud).first()
    if operacion is not None:
        anterior = hashlib.sha256(json.dumps(datos, sort_keys=True).encode()).hexdigest()
        if operacion.usuario_id != usuario.pk or operacion.modulo != 'capachos_qr' or operacion.huella not in (huella, anterior):
            raise ConflictoSolicitud('La solicitud ya corresponde a otro registro.')
        return operacion.resultado

    trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=trabajador.pk)
    if (not trabajador.activo or not trabajador.qr_activo
            or str(trabajador.qr_uuid) != confirmacion['qr']
            or trabajador.rol_laboral != Trabajador.RolLaboral.COSECHADOR):
        raise ValidationError('El QR fue revocado o el cosechero está inactivo.')

    ahora = timezone.now()
    registrada_en = ahora
    if datos.get('registrada_en'):
        try:
            registrada_en = timezone.datetime.fromisoformat(datos['registrada_en'].replace('Z', '+00:00'))
            if timezone.is_naive(registrada_en):
                registrada_en = timezone.make_aware(registrada_en)
        except (TypeError, ValueError):
            raise ValidationError('La fecha y hora original de la entrega no son válidas.') from None
        if registrada_en > ahora + timedelta(minutes=2):
            raise ValidationError('La fecha y hora no pueden estar en el futuro.')
    planilla = None
    if datos.get('planilla'):
        planilla = Planilla.objects.filter(
            pk=datos['planilla'], creada_por=usuario, fecha=timezone.localdate(registrada_en), cerrada=False,
        ).first()
        if planilla is None or not planilla.trabajadores.filter(pk=trabajador.pk).exists():
            raise ValidationError('La planilla no existe, está cerrada o el trabajador no está asignado a ella.')
    if planilla is None:
        from .acceso import ficha_personal
        huerto = (getattr(ficha_personal(usuario), 'huerto_asignado', '') or '').strip()
        if huerto:
            planilla = Planilla.objects.filter(
                fecha=timezone.localdate(registrada_en), creada_por=usuario, huerto=huerto, cerrada=False,
            ).first()
            if planilla is None:
                raise ValidationError('Primero debes iniciar la jornada para crear la planilla de hoy.')
            planilla.trabajadores.add(trabajador)
    resultado = guardar_produccion(
        usuario, trabajador, capachos=cantidad, kilos=kilos, bins=bins,
        registrada_en=registrada_en, planilla=planilla, origen='qr',
    )
    resultado['cantidad'] = cantidad
    resultado['almacenamiento'] = 'Guardada en Atlas' if getattr(settings, 'MONGODB_ACTIVO', False) else 'Registro local'
    OperacionOffline.objects.create(
        pk=solicitud, usuario=usuario, modulo='capachos_qr', huella=huella, resultado=resultado,
    )
    return resultado


@transaction.atomic
def guardar_offline(usuario, solicitud):
    """Confirma una entrega creada con un trabajador previamente descargado.

    La identidad se vuelve a resolver en el servidor por ID y ámbito de la
    planillera; el dispositivo nunca puede inventar ni ampliar su padrón.
    """
    exigir_registro(usuario)
    try:
        identificador = uuid.UUID(solicitud['id'])
        datos = solicitud['datos']
        trabajador_id = de_base(datos['trabajador'])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValidationError('La entrega offline no es válida.') from None
    if not isinstance(datos, dict) or set(datos) - {'trabajador', 'planilla', 'cantidad', 'kilos', 'bins', 'registrada_en'}:
        raise ValidationError('La entrega offline contiene campos no permitidos.')
    huella = hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    anterior = OperacionOffline.objects.select_for_update().filter(pk=identificador).first()
    if anterior is not None:
        if anterior.usuario_id != usuario.pk or anterior.modulo != 'capachos' or anterior.huella != huella:
            raise ConflictoSolicitud('La solicitud ya corresponde a otro registro.')
        resultado = dict(anterior.resultado)
        resultado['nuevo'] = False
        return resultado
    trabajador = cosecheros_visibles(usuario).filter(pk=trabajador_id).first()
    if trabajador is None:
        raise ValidationError('El cosechero no está asignado o ya no está autorizado.')
    cantidad = _cantidad_opcional(datos.get('cantidad'), 'capachos')
    kilos = _kilos(datos.get('kilos'))
    bins = _cantidad_opcional(datos.get('bins'), 'bines')
    try:
        registrada_en = timezone.datetime.fromisoformat(str(datos['registrada_en']).replace('Z', '+00:00'))
        if timezone.is_naive(registrada_en):
            registrada_en = timezone.make_aware(registrada_en)
    except (KeyError, TypeError, ValueError):
        raise ValidationError('La fecha y hora original no son válidas.') from None
    if registrada_en > timezone.now() + timedelta(minutes=2):
        raise ValidationError('La fecha y hora no pueden estar en el futuro.')
    planilla = None
    if datos.get('planilla'):
        try:
            planilla_id = de_base(datos['planilla'])
        except (TypeError, ValueError):
            raise ValidationError('La planilla offline no es válida.') from None
        planilla = Planilla.objects.filter(pk=planilla_id, creada_por=usuario,
                                           fecha=timezone.localdate(registrada_en), cerrada=False).first()
        if planilla is None or not planilla.trabajadores.filter(pk=trabajador.pk).exists():
            raise ValidationError('La planilla no existe, está cerrada o el trabajador no está asignado.')
    resultado = guardar_produccion(usuario, trabajador, capachos=cantidad, kilos=kilos, bins=bins,
                                   registrada_en=registrada_en, planilla=planilla, origen='offline')
    resultado['operacion'] = str(identificador)
    resultado['planilla'] = str(planilla.pk) if planilla is not None else ''
    resultado['nuevo'] = True
    OperacionOffline.objects.create(pk=identificador, usuario=usuario, modulo='capachos',
                                    huella=huella, resultado=resultado)
    return resultado


@login_required
@require_GET
@never_cache
def escanear(request):
    exigir_registro(request.user)
    datos = contexto(request.user)
    datos['cosecheros_offline'] = [
        {'id': str(trabajador.pk), 'nombre': trabajador.nombre_completo, 'rut': trabajador.rut,
         'codigo': codigo_trabajador(trabajador), **resumen_cosechero(trabajador)}
        for trabajador in cosecheros_visibles(request.user).only(
            'pk', 'qr_uuid', 'primer_nombre', 'segundo_nombre',
            'primer_apellido', 'segundo_apellido', 'rut')
    ]
    datos['planillas_capachos'] = list(Planilla.objects.filter(
        creada_por=request.user, fecha=timezone.localdate(), cerrada=False,
    ).order_by('-pk')[:30])
    return render(request, 'pagina/escanear_capachos.html', datos)


@login_required
@require_GET
@never_cache
def resumen_planillera(request):
    exigir_registro(request.user)
    fecha = parse_date(request.GET.get('fecha', '')) or timezone.localdate()
    trabajadores = list(cosecheros_visibles(request.user).order_by(
        'primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre',
    ))
    ids = [trabajador.pk for trabajador in trabajadores]
    cosechas = Cosecha.objects.filter(trabajador_id__in=ids, planilla__fecha=fecha).order_by('registrada_en', 'pk')
    inicio, fin = limites_dia_local(fecha)
    capachos = EntregaCapacho.objects.filter(trabajador_id__in=ids).filter(
        Q(planilla__fecha=fecha) | Q(planilla__isnull=True, registrada_en__gte=inicio, registrada_en__lt=fin),
    ).order_by('registrada_en', 'pk')
    filas = {trabajador.pk: {'nombre': trabajador.nombre_completo, 'rut': trabajador.rut,
                             'capachos': 0, 'kilos': Decimal('0'), 'bines': 0, 'entregas': []}
             for trabajador in trabajadores}
    for cosecha in cosechas:
        fila = filas[cosecha.trabajador_id]
        fila['kilos'] += cosecha.kilos
        fila['bines'] += cosecha.bins
        hora = timezone.localtime(cosecha.registrada_en).strftime('%H:%M:%S') if cosecha.registrada_en else 'Sin hora'
        fila['entregas'].append({'hora': hora,
                                 'capachos': 0, 'kilos': str(cosecha.kilos), 'bines': cosecha.bins})
    for entrega in capachos:
        fila = filas[entrega.trabajador_id]
        fila['capachos'] += entrega.cantidad
        fila['entregas'].append({'hora': timezone.localtime(entrega.registrada_en).strftime('%H:%M:%S'),
                                 'capachos': entrega.cantidad, 'kilos': '0', 'bines': 0})
    filas = [fila for fila in filas.values() if fila['entregas']]
    for fila in filas:
        fila['kilos'] = str(fila['kilos'])
    return JsonResponse({
        'fecha': fecha.isoformat(), 'filas': filas,
        'totales': {'capachos': sum(f['capachos'] for f in filas),
                    'kilos': str(sum((Decimal(f['kilos']) for f in filas), Decimal('0'))),
                    'bines': sum(f['bines'] for f in filas)},
    })


@login_required
@require_POST
@never_cache
def identificar(request):
    try:
        exigir_registro(request.user)
        datos = json.loads(request.body)
        if not isinstance(datos, dict) or set(datos) != {'codigo'} or not isinstance(datos['codigo'], str):
            raise ValueError
        trabajador = resolver_cosechero(request.user, datos['codigo'])
        return JsonResponse({'nombre': trabajador.nombre_completo, 'rut': trabajador.rut,
                             **resumen_cosechero(trabajador),
                             'confirmacion': confirmar_identificacion(request.user, trabajador)})
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'El QR no es válido.'}, status=400)
    except PermissionDenied:
        raise
    except (DatabaseError, PyMongoError):
        return JsonResponse({'error': 'El servidor no pudo consultar MongoDB. Inténtalo nuevamente.'}, status=503)


@login_required
@require_POST
@never_cache
def registrar(request):
    try:
        return JsonResponse(guardar(request.user, leer_solicitud(request)))
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except ConflictoSolicitud as error:
        return JsonResponse({'error': str(error)}, status=409)
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'La solicitud de capachos no es válida.'}, status=400)
    except (IntegrityError, DatabaseError, PyMongoError):
        return JsonResponse({'error': 'El servidor no pudo guardar la entrega en MongoDB. Conserva la solicitud y reintenta.'}, status=503)


@login_required
@require_GET
@never_cache
def resumen_personal(request):
    if obtener_rol(request.user) != COSECHERO:
        raise PermissionDenied
    trabajador = ficha_personal(request.user)
    if trabajador is None:
        return JsonResponse({'total': 0, 'hoy': 0, 'entregas': []})
    entregas = EntregaCapacho.objects.filter(trabajador=trabajador)
    desde, hasta = parse_date(request.GET.get('desde', '')), parse_date(request.GET.get('hasta', ''))
    entregas = filtrar_datetime_por_fechas(entregas, 'registrada_en', desde, hasta)
    inicio_hoy, fin_hoy = limites_dia_local(timezone.localdate())
    inicio_ayer, fin_ayer = limites_dia_local(timezone.localdate() - timedelta(days=1))
    return JsonResponse({
        'total': entregas.aggregate(total=Sum('cantidad'))['total'] or 0,
        'hoy': entregas.filter(
            registrada_en__gte=inicio_hoy, registrada_en__lt=fin_hoy,
        ).aggregate(total=Sum('cantidad'))['total'] or 0,
        'ayer': entregas.filter(
            registrada_en__gte=inicio_ayer, registrada_en__lt=fin_ayer,
        ).aggregate(total=Sum('cantidad'))['total'] or 0,
        'entregas': [
            {
                'fecha': timezone.localtime(entrega.registrada_en).strftime('%d/%m/%Y'),
                'hora': timezone.localtime(entrega.registrada_en).strftime('%H:%M:%S'),
                'cantidad': entrega.cantidad,
            }
            for entrega in entregas.order_by('-registrada_en')[:100]
        ],
    })
