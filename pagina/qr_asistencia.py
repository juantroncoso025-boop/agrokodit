"""Validación del QR y marcación con hora del servidor y autorización vigente."""
import uuid

from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from .acceso import trabajadores_visibles
from .asistencias_atlas import guardar_con_historial
from .models import Asistencia, MarcacionQR, Trabajador
from .roles import puede
from .transacciones import obtener_bloqueado, transaction


SALT_QR = 'agrokodit.trabajador.qr.v1'
SALT_CONFIRMACION = 'agrokodit.asistencia.confirmacion.v1'


class ConflictoMarcacion(Exception):
    pass


def codigo_trabajador(trabajador):
    return signing.Signer(salt=SALT_QR).sign('AGROKODIT1:' + trabajador.qr_uuid.hex)


def exigir_escaneo(usuario):
    if not puede(usuario, 'pagina.add_asistencia'):
        raise PermissionDenied('No tienes permiso para registrar asistencias.')


def uuid_firmado(codigo):
    try:
        contenido = signing.Signer(salt=SALT_QR).unsign(codigo)
        prefijo, valor = contenido.split(':')
        if prefijo != 'AGROKODIT1':
            raise ValueError
        return uuid.UUID(hex=valor)
    except (signing.BadSignature, ValueError, TypeError, AttributeError):
        raise ValidationError('El código QR no es válido, está revocado o el trabajador está inactivo.') from None


def resolver_codigo(usuario, codigo, *, permiso='pagina.add_asistencia', trabajadores=None):
    if not puede(usuario, permiso):
        raise PermissionDenied
    clave = uuid_firmado(codigo)
    visibles = trabajadores if trabajadores is not None else trabajadores_visibles(usuario)
    trabajador = visibles.filter(qr_uuid=clave, qr_activo=True, activo=True).first()
    if trabajador is None:
        raise ValidationError('El código QR no es válido, está revocado o el trabajador está inactivo.')
    return trabajador


def confirmar_identificacion(usuario, trabajador):
    return signing.dumps({'usuario': str(usuario.pk), 'trabajador': str(trabajador.pk), 'qr': str(trabajador.qr_uuid)}, salt=SALT_CONFIRMACION)


@transaction.atomic
def marcar(usuario, codigo, confirmacion, accion, solicitud):
    exigir_escaneo(usuario)
    trabajador = resolver_codigo(usuario, codigo)
    anterior = MarcacionQR.objects.filter(pk=solicitud).first()
    if anterior:
        if (anterior.usuario_id != usuario.pk or anterior.trabajador_id != trabajador.pk
                or anterior.qr_uuid != trabajador.qr_uuid or anterior.accion != accion):
            raise ConflictoMarcacion('La solicitud ya corresponde a otra marcación.')
        return anterior.asistencia
    try:
        datos = signing.loads(confirmacion, salt=SALT_CONFIRMACION, max_age=120)
        if datos != {'usuario': str(usuario.pk), 'trabajador': str(trabajador.pk), 'qr': str(trabajador.qr_uuid)}:
            raise ValueError
    except (signing.BadSignature, ValueError, TypeError):
        raise ValidationError('La identificación venció o cambió. Escanea de nuevo y verifica la identidad.') from None
    if accion not in ('entrada', 'salida'):
        raise ValidationError('Selecciona entrada o salida.')
    # El mismo documento se bloquea al revocar/renovar o registrar una marcación.
    trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=trabajador.pk)
    if not Trabajador.objects.filter(pk=trabajador.pk, qr_uuid=datos['qr'], qr_activo=True, activo=True).update(qr_uuid=trabajador.qr_uuid):
        raise ValidationError('El código fue revocado. Escanea el código vigente.')
    ahora = timezone.localtime()
    hora = ahora.time().replace(microsecond=0)
    registro = Asistencia.objects.filter(trabajador=trabajador, fecha=ahora.date()).first()
    antes = obtener_bloqueado(Asistencia.objects.all(), pk=registro.pk) if registro else None
    if accion == 'entrada':
        if registro is not None:
            raise ConflictoMarcacion('Ya existe una asistencia para esta jornada. Revisa el registro antes de corregirlo.')
        registro = Asistencia(trabajador=trabajador, fecha=ahora.date(), entrada=hora, estado='presente', registrada_por=usuario)
    else:
        if registro is None or registro.estado not in ('presente', 'atrasado') or not registro.entrada:
            raise ConflictoMarcacion('No se puede registrar una salida sin una entrada válida para esta jornada.')
        if registro.salida is not None:
            raise ConflictoMarcacion('La salida de esta jornada ya fue registrada.')
        registro.salida = hora
        registro.validada = False
        registro.validada_por = None
    registro.full_clean()
    guardar_con_historial(registro, usuario, antes, 'qr_' + accion)
    MarcacionQR.objects.create(id=solicitud, asistencia=registro, usuario=usuario, trabajador=trabajador,
                              qr_uuid=trabajador.qr_uuid, accion=accion)
    return registro
