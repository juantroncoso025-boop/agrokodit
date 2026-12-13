"""Consultas administrativas de auditoria, historial y configuracion.

Este modulo es estrictamente de lectura. AuditoriaAccion sigue siendo la fuente
de eventos administrativos; los historiales de dominio se proyectan con un
identificador estable y no se copian a otra tabla.
"""
import csv
import json
from datetime import date, datetime, time
from io import StringIO

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .models import (
    AuditoriaAccion, HistorialAsignacion, HistorialAsistencia,
    HistorialContrato, HistorialCosecha, HistorialDocumento,
    HistorialIncidencia, HistorialJornadaLaboral, HistorialPrecioFruta,
    HistorialTareaLaboral, HistorialTrabajador,
)
from .roles import ADMINISTRADOR, obtener_rol, puede

MAX_FILAS = 5000
SENSIBLES = ('password', 'hash', 'token', 'secret', 'credencial', 'diagnost',
             'documento', 'archivo', 'remuner', 'qr', 'clave_privada',
             'connection', 'ruta_privada')
MODULOS = ('usuarios', 'trabajadores', 'asistencia', 'cosechas', 'produccion',
           'planillas', 'bodega', 'inventario', 'huertos', 'cuadrillas',
           'precios', 'tareas', 'incidencias', 'rrhh', 'reportes',
           'configuracion', 'auditoria', 'historial')


def _exigir(usuario, permiso):
    if obtener_rol(usuario) != ADMINISTRADOR or not puede(usuario, permiso):
        raise PermissionDenied


def _seguro(valor):
    if isinstance(valor, dict):
        return {str(k): _seguro(v) for k, v in valor.items()
                if not any(p in str(k).lower() for p in SENSIBLES)}
    if isinstance(valor, (list, tuple)):
        return [_seguro(v) for v in valor]
    if isinstance(valor, (datetime, date, time)):
        return valor.isoformat()
    if isinstance(valor, str) and any(p in valor.lower() for p in SENSIBLES):
        return '[REDACTADO]'
    return valor


def _texto(valor):
    valor = _seguro(valor)
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False, sort_keys=True)
    if valor in (None, ''):
        return '—'
    if isinstance(valor, datetime):
        return timezone.localtime(valor).strftime('%d/%m/%Y %H:%M:%S')
    return str(valor)


def _fecha(valor, nombre):
    if not valor:
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError as error:
        raise ValidationError(f'{nombre} no es una fecha valida.') from error


def _filtros(request):
    desde = _fecha(request.GET.get('desde'), 'desde')
    hasta = _fecha(request.GET.get('hasta'), 'hasta')
    if desde and hasta and desde > hasta:
        raise ValidationError('El intervalo de fechas no es valido.')
    modulo = (request.GET.get('modulo') or '').strip()
    if modulo and modulo not in MODULOS:
        raise ValidationError('Modulo no autorizado.')
    page = request.GET.get('page', '1')
    if not page.isdigit() or int(page) < 1:
        raise ValidationError('La pagina no es valida.')
    return desde, hasta, modulo


def _auditoria_rows(request):
    desde, hasta, modulo = _filtros(request)
    qs = AuditoriaAccion.objects.select_related('usuario').order_by('-fecha', '-pk')
    if desde:
        qs = qs.filter(fecha__date__gte=desde)
    if hasta:
        qs = qs.filter(fecha__date__lte=hasta)
    if modulo:
        qs = qs.filter(modulo=modulo)
    if request.GET.get('accion'):
        qs = qs.filter(accion=request.GET['accion'][:80])
    if request.GET.get('usuario'):
        qs = qs.filter(usuario_id=request.GET['usuario']) if request.GET['usuario'].isdigit() else qs.none()
    if request.GET.get('perfil'):
        qs = qs.filter(rol=request.GET['perfil'][:80])
    if request.GET.get('trabajador'):
        term = request.GET['trabajador'][:240]
        qs = qs.filter(trabajador_nombre__icontains=term)
    if request.GET.get('registro'):
        qs = qs.filter(registro_id=request.GET['registro'][:80])
    if request.GET.get('q'):
        term = request.GET['q'][:240]
        qs = qs.filter(trabajador_nombre__icontains=term) | qs.filter(accion__icontains=term)
    if qs.count() > MAX_FILAS:
        raise ValidationError('La consulta supera el maximo de 5.000 registros; refine los filtros.')
    rows = []
    for event in qs:
        anteriores = _seguro(event.valores_anteriores or {})
        nuevos = _seguro(event.valores_nuevos or {})
        rows.append({
            'id': event.pk, 'fecha': event.fecha, 'usuario': event.usuario.get_username(),
            'perfil': event.rol, 'modulo': event.modulo, 'accion': event.accion,
            'registro': event.registro_id or '—', 'trabajador': event.trabajador_nombre or '—',
            'rut': event.rut or '—', 'motivo': _texto(nuevos.get('motivo') or anteriores.get('motivo')),
            'origen': _texto(nuevos.get('origen') or anteriores.get('origen')),
            'resultado': _texto(nuevos.get('resultado') or 'registrado'),
            'antes': anteriores, 'despues': nuevos,
        })
    return rows


def _history_row(prefix, obj, usuario, fecha, modulo, accion, trabajador='', antes=None, despues=None, motivo=''):
    return {'id': f'{prefix}:{obj.pk}', 'fecha': fecha, 'usuario': usuario.get_username() if usuario else '—',
            'modulo': modulo, 'accion': accion, 'trabajador': trabajador or '—',
            'registro': str(getattr(obj, 'pk', '')), 'antes': _seguro(antes or {}),
            'despues': _seguro(despues or {}), 'motivo': _texto(motivo), 'origen': 'historial',
            'resultado': 'registrado'}


def _historial_rows(request):
    desde, hasta, modulo = _filtros(request)
    rows = []
    audit = _auditoria_rows(request)
    for row in audit:
        rows.append({k: row.get(k, '—') for k in ('id', 'fecha', 'usuario', 'modulo', 'accion', 'trabajador', 'registro', 'antes', 'despues', 'motivo', 'origen', 'resultado')})
    # Proyecciones de las fuentes originales, sin modificar ni duplicar sus filas.
    fuentes = [
        ('trabajador', HistorialTrabajador, 'trabajador', 'trabajadores'),
        ('asistencia', HistorialAsistencia, 'asistencia__trabajador', 'asistencia'),
        ('asignacion', HistorialAsignacion, 'trabajador', 'asignaciones'),
        ('contrato', HistorialContrato, 'contrato__trabajador', 'contratos'),
        ('jornada', HistorialJornadaLaboral, 'trabajador', 'jornadas'),
        ('documento', HistorialDocumento, 'documento__trabajador', 'documentacion'),
        ('cosecha', HistorialCosecha, 'cosecha__trabajador', 'produccion'),
        ('precio', HistorialPrecioFruta, None, 'precios'),
        ('tarea', HistorialTareaLaboral, None, 'tareas'),
        ('incidencia', HistorialIncidencia, None, 'incidencias'),
    ]
    for prefix, model, trabajador_path, nombre in fuentes:
        if modulo and modulo not in (nombre, 'rrhh'):
            continue
        qs = model.objects.all().order_by('-fecha', '-pk')[:MAX_FILAS]
        for obj in qs:
            trabajador = None
            if trabajador_path:
                trabajador = obj
                for parte in trabajador_path.split('__'):
                    trabajador = getattr(trabajador, parte, None)
                trabajador = getattr(trabajador, 'nombre_completo', '')
            usuario = getattr(obj, 'responsable', None) or getattr(obj, 'usuario', None) or getattr(obj, 'usuario_responsable', None)
            fecha = getattr(obj, 'fecha', None) or getattr(obj, 'creada_en', None)
            rows.append(_history_row(prefix, obj, usuario, fecha, nombre, getattr(obj, 'accion', obj.__class__.__name__), trabajador, getattr(obj, 'valores_anteriores', None), getattr(obj, 'valores_nuevos', None), getattr(obj, 'motivo', '')))
    rows.sort(key=lambda x: (x['fecha'] or timezone.make_aware(datetime.min), str(x['id'])), reverse=True)
    if desde:
        rows = [x for x in rows if x['fecha'] and timezone.localtime(x['fecha']).date() >= desde]
    if hasta:
        rows = [x for x in rows if x['fecha'] and timezone.localtime(x['fecha']).date() <= hasta]
    if request.GET.get('trabajador'):
        term = request.GET['trabajador'].lower()
        rows = [x for x in rows if term in x['trabajador'].lower()]
    if len(rows) > MAX_FILAS:
        raise ValidationError('La consulta supera el maximo de 5.000 registros; refine los filtros.')
    return rows


def _csv_response(titulo, columnas, filas, nombre):
    out = StringIO(); writer = csv.writer(out)
    writer.writerow([titulo]); writer.writerow(columnas)
    for fila in filas:
        writer.writerow(("'" + str(x) if isinstance(x, str) and x[:1] in '=+-@' else x for x in fila))
    response = HttpResponse('\ufeff' + out.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{nombre}.csv"'
    response['Cache-Control'] = 'private, no-store'
    return response


def _export(request, rows, nombre, titulo, accion):
    formato = request.GET.get('formato')
    if formato not in ('csv', 'xlsx', 'pdf'):
        return None
    columnas = ('ID', 'Fecha', 'Usuario', 'Perfil', 'Modulo', 'Accion', 'Registro', 'Trabajador', 'Motivo', 'Origen', 'Resultado', 'Antes', 'Despues')
    keys = ('id', 'fecha', 'usuario', 'perfil', 'modulo', 'accion', 'registro', 'trabajador', 'motivo', 'origen', 'resultado', 'antes', 'despues')
    filas = [tuple(_texto(row.get(k)) for k in keys) for row in rows]
    # Este evento no se incorpora a la instantanea exportada, evitando ciclos.
    registrar_accion_segura(request.user, accion, 'auditoria' if nombre == 'auditoria' else 'historial', nuevos={'formato': formato, 'filas': len(filas)})
    if formato == 'csv':
        return _csv_response(titulo, columnas, filas, nombre)
    response = exportar_tabla(titulo, columnas, filas, formato, nombre, f'Filas autorizadas: {len(filas)}')
    response['Cache-Control'] = 'private, no-store'
    return response


@never_cache
@require_GET
def auditoria(request):
    _exigir(request.user, 'pagina.consultar_auditoria_administrador')
    try:
        rows = _auditoria_rows(request)
    except ValidationError as error:
        return render(request, 'pagina/administrador_auditoria.html', {'error': error.message, 'rows': [], 'modulos': MODULOS}, status=400)
    export = _export(request, rows, 'auditoria_administrador', 'Auditoria administrativa AgroKODIT', 'exportar_auditoria_administrador')
    if export:
        return export
    hoy = timezone.localdate()
    return render(request, 'pagina/administrador_auditoria.html', {'rows': Paginator(rows, 50).get_page(request.GET.get('page')), 'total': len(rows), 'hoy': hoy, 'modulos': MODULOS, 'actividad': _actividad(rows), 'error': ''})


def _actividad(rows):
    por_fecha = {}
    por_modulo = {}
    por_accion = {}
    for row in rows:
        fecha = timezone.localtime(row['fecha']).date().isoformat()
        por_fecha[fecha] = por_fecha.get(fecha, 0) + 1
        por_modulo[row['modulo']] = por_modulo.get(row['modulo'], 0) + 1
        por_accion[row['accion']] = por_accion.get(row['accion'], 0) + 1
    return {'fecha': por_fecha, 'modulo': por_modulo, 'accion': por_accion}


@never_cache
@require_GET
def exportar_auditoria(request):
    return auditoria(request)


@never_cache
@require_GET
def historial(request):
    _exigir(request.user, 'pagina.consultar_historial_centralizado')
    try:
        rows = _historial_rows(request)
    except ValidationError as error:
        return render(request, 'pagina/administrador_historial.html', {'error': error.message, 'rows': []}, status=400)
    export = _export(request, rows, 'historial_centralizado', 'Historial centralizado AgroKODIT', 'exportar_historial_centralizado')
    if export:
        return export
    return render(request, 'pagina/administrador_historial.html', {'rows': Paginator(rows, 50).get_page(request.GET.get('page')), 'total': len(rows), 'error': ''})


@never_cache
@require_GET
def exportar_historial(request):
    return historial(request)


@never_cache
@require_GET
def configuracion(request):
    _exigir(request.user, 'pagina.consultar_configuracion_sistema')
    modulos = {'Reportes generales': True, 'Auditoria': True, 'Historial centralizado': True, 'Configuracion': True}
    datos = {'nombre': 'AgroKODIT', 'version': 'Fase 14', 'zona_horaria': settings.TIME_ZONE, 'modulos': modulos,
             'base_datos': 'SQLite de pruebas' if 'sqlite' in settings.DATABASES['default']['ENGINE'] else 'Configurada; proveedor no expuesto',
             'atlas_verificado': False, 'solo_lectura': True,
             'bloqueadas': ('roles y permisos', 'seguridad', 'QR', 'asistencia automatica', 'offline', 'precios historicos', 'produccion', 'planillas cerradas', 'inventario historico')}
    return render(request, 'pagina/administrador_configuracion.html', datos)
