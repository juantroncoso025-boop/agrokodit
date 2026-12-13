"""Copia durable y versionada de las asistencias en la colección de Atlas."""
from django.conf import settings
from django.db.models import F
from django.utils import timezone
from pymongo.errors import DuplicateKeyError

from config.atlas import base_de_datos
from .models import Asistencia, HistorialAsistencia
from .transacciones import transaction


CAMPOS_AUDITADOS = ('trabajador_id', 'fecha', 'estado', 'entrada', 'salida', 'observaciones', 'origen', 'origen_produccion_id', 'validada', 'validada_por_id')


def estado_registro(objeto):
    return {campo: str(getattr(objeto, campo) or '') for campo in CAMPOS_AUDITADOS}


def guardar_con_historial(objeto, usuario, anterior=None, accion='manual', motivo=None, origen=None, origen_produccion=None):
    if origen is not None:
        objeto.origen = origen
    if origen_produccion is not None:
        objeto.origen_produccion_id = str(getattr(origen_produccion, 'pk', origen_produccion))
    antes = estado_registro(anterior) if anterior else {}
    despues = estado_registro(objeto)
    objeto.actualizada_por = usuario
    objeto.actualizada_en = timezone.now()
    objeto.revision = anterior.revision + 1 if anterior else 1
    if getattr(settings, 'MONGODB_ACTIVO', False):
        objeto.revision_atlas = objeto.revision
        objeto.sincronizada_en = objeto.actualizada_en
        objeto.error_atlas = ''
    objeto.save()
    cambios = {campo: {'antes': antes.get(campo, ''), 'despues': valor}
               for campo, valor in despues.items() if antes.get(campo) != valor}
    if motivo:
        cambios['motivo'] = {'antes': '', 'despues': str(motivo).strip()}
    HistorialAsistencia.objects.create(
        asistencia=objeto, responsable=usuario, accion=accion,
        revision=objeto.revision,
        cambios=cambios,
    )
    from .auditoria import registrar_accion_segura
    nuevos = dict(despues)
    if motivo:
        nuevos['motivo'] = str(motivo).strip()
    registrar_accion_segura(
        usuario, accion, 'asistencia', objeto,
        anteriores=antes, nuevos=nuevos,
    )
    if not getattr(settings, 'MONGODB_ACTIVO', False) and getattr(settings, 'SINCRONIZAR_ASISTENCIAS_ATLAS', True):
        transaction.on_commit(lambda: sincronizar_asistencia(objeto.pk))
    return objeto


def documento_asistencia(objeto):
    historial = [{
        'usuario_id': str(cambio.responsable_id), 'fecha': cambio.fecha,
        'accion': cambio.accion, 'cambios': cambio.cambios,
        'revision': cambio.revision,
    } for cambio in objeto.historial.filter(revision__lte=objeto.revision).order_by('fecha', 'pk')]
    return {
        '_id': str(objeto.atlas_id), 'trabajador_id': str(objeto.trabajador_id),
        'fecha': objeto.fecha.isoformat(), 'entrada': objeto.entrada.isoformat() if objeto.entrada else None,
        'salida': objeto.salida.isoformat() if objeto.salida else None, 'estado': objeto.estado,
        'registrada_por_id': str(objeto.registrada_por_id),
        'actualizada_por_id': str(objeto.actualizada_por_id or objeto.registrada_por_id),
        'actualizada_en': objeto.actualizada_en, 'zona_horaria': 'America/Santiago',
        'validada': objeto.validada, 'validada_por_id': str(objeto.validada_por_id) if objeto.validada_por_id else None,
        'observaciones': objeto.observaciones, 'origen': objeto.origen,
        'origen_produccion_id': objeto.origen_produccion_id, 'revision': objeto.revision, 'historial': historial,
    }


def coleccion_asistencias():
    coleccion = base_de_datos()['asistencias']
    coleccion.create_index([('trabajador_id', 1), ('fecha', 1)], unique=True, name='trabajador_jornada_unica')
    return coleccion


def sincronizar_asistencia(pk):
    """Un fallo conserva la revisión pendiente; reintentar no duplica documentos."""
    objeto = Asistencia.objects.get(pk=pk)
    if getattr(settings, 'MONGODB_ACTIVO', False):
        Asistencia.objects.filter(pk=pk).update(revision_atlas=F('revision'), sincronizada_en=timezone.now(), error_atlas='')
        return True
    version = objeto.revision
    if objeto.revision_atlas >= version:
        return True
    try:
        documento = documento_asistencia(objeto)
        coleccion = coleccion_asistencias()
        try:
            coleccion.update_one(
                {'_id': documento['_id'], 'revision': {'$lte': version}},
                {'$set': {clave: valor for clave, valor in documento.items() if clave != '_id'}}, upsert=True,
            )
        except DuplicateKeyError:
            # Otra sincronización pudo confirmar una revisión más reciente.
            remoto = coleccion.find_one({'_id': documento['_id']}, {'revision': 1})
            if not remoto or remoto.get('revision', 0) < version:
                raise
        Asistencia.objects.filter(pk=pk, revision=version).update(
            revision_atlas=version, sincronizada_en=timezone.now(), error_atlas='',
        )
        return True
    except Exception:
        # Nunca almacenar mensajes del driver: podrían incluir credenciales.
        Asistencia.objects.filter(pk=pk).update(error_atlas='No se pudo confirmar el guardado en Atlas. Reintenta la sincronización.')
        return False


def sincronizar_pendientes():
    confirmados = fallidos = 0
    for pk in Asistencia.objects.filter(revision__gt=F('revision_atlas')).values_list('pk', flat=True).iterator():
        if sincronizar_asistencia(pk):
            confirmados += 1
        else:
            fallidos += 1
    return confirmados, fallidos
