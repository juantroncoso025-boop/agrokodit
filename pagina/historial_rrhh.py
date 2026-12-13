"""Consulta unificada de solo lectura de los historiales laborales existentes."""
import csv
import json
from datetime import date, datetime, time, timedelta
from io import StringIO
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from .acceso import trabajadores_visibles
from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .models import (AuditoriaAccion, HistorialAsistencia, HistorialAsignacion,
                     HistorialContrato, HistorialDocumento, HistorialJornadaLaboral,
                     HistorialTrabajador, Trabajador)
from .roles import ADMINISTRADOR, RECURSOS_HUMANOS, obtener_rol, puede

MODULOS = ('trabajadores', 'asistencia', 'asignaciones', 'contratos', 'jornadas_laborales', 'vacaciones_permisos', 'licencias', 'documentacion', 'reportes')
ORIGENES = ('manual', 'automatico_produccion', 'qr_asistencia', 'offline')
SENSIBLES = {'remuneracion', 'remuneraciones', 'documento', 'documentos', 'archivo', 'archivos', 'diagnostico', 'diagnosticos', 'token', 'password', 'credencial', 'credenciales'}

def exigir_historial(usuario):
    if obtener_rol(usuario) not in (ADMINISTRADOR, RECURSOS_HUMANOS) or not puede(usuario, 'pagina.consultar_historial_rrhh'):
        raise PermissionDenied

def _seguro(valor):
    if isinstance(valor, dict):
        return {k: _seguro(v) for k, v in valor.items() if str(k).lower() not in SENSIBLES}
    if isinstance(valor, (list, tuple)):
        return [_seguro(v) for v in valor]
    if isinstance(valor, (datetime, date, time)):
        return valor.isoformat()
    return valor

def _texto(valor):
    if valor in (None, ''):
        return '—'
    if isinstance(valor, (dict, list)):
        return json.dumps(_seguro(valor), ensure_ascii=False, sort_keys=True)
    if isinstance(valor, datetime):
        return valor.strftime('%d/%m/%Y %H:%M:%S')
    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')
    if isinstance(valor, time):
        return valor.strftime('%H:%M:%S')
    return str(valor)

def _evento(pk, trabajador, fecha, modulo, accion, responsable, antes=None, despues=None, motivo='', origen='manual', referencia=''):
    return {'id': pk, 'trabajador_id': trabajador.pk if trabajador else '', 'trabajador': trabajador.nombre_completo if trabajador else '—', 'rut': trabajador.rut if trabajador else '—', 'fecha': fecha, 'modulo': modulo, 'accion': accion, 'responsable': responsable.get_username() if responsable else '—', 'rol_responsable': obtener_rol(responsable) if responsable else '—', 'antes': _seguro(antes or {}), 'despues': _seguro(despues or {}), 'motivo': _texto(motivo), 'origen': origen or 'manual', 'referencia': referencia}

def _trabajadores_filtrados(request):
    qs = trabajadores_visibles(request.user).select_related('huerto', 'cuadrilla', 'planillera')
    buscar = (request.GET.get('buscar') or '').strip()
    if buscar:
        qs = qs.filter(Q(rut__icontains=buscar) | Q(primer_nombre__icontains=buscar) | Q(segundo_nombre__icontains=buscar) | Q(primer_apellido__icontains=buscar) | Q(segundo_apellido__icontains=buscar))
    if request.GET.get('trabajador'):
        qs = qs.filter(pk=request.GET['trabajador'])
    if request.GET.get('rol_laboral'):
        qs = qs.filter(rol_laboral=request.GET['rol_laboral'])
    if request.GET.get('huerto'):
        qs = qs.filter(Q(huerto__nombre__icontains=request.GET['huerto']) | Q(huerto_asignado__icontains=request.GET['huerto']))
    if request.GET.get('cuadrilla'):
        qs = qs.filter(cuadrilla__nombre__icontains=request.GET['cuadrilla'])
    if request.GET.get('planillera'):
        qs = qs.filter(planillera__username__icontains=request.GET['planillera'])
    return qs

def _eventos(request):
    ids = _trabajadores_filtrados(request).values_list('pk', flat=True)
    limite = getattr(settings, 'HISTORIAL_MAX_EVENTOS', 5000)
    eventos = []
    for x in HistorialTrabajador.objects.filter(trabajador_id__in=ids).select_related('trabajador', 'responsable')[:limite]:
        eventos.append(_evento(f'trabajador:{x.pk}', x.trabajador, x.fecha, 'trabajadores', x.descripcion, x.responsable, despues=x.cambios))
    for x in HistorialAsistencia.objects.filter(asistencia__trabajador_id__in=ids).select_related('asistencia__trabajador', 'responsable')[:limite]:
        cambios = x.cambios or {}; antes = {k: v.get('antes') for k, v in cambios.items() if isinstance(v, dict)}; despues = {k: v.get('despues') for k, v in cambios.items() if isinstance(v, dict)}
        motivo = cambios.get('motivo', {}).get('despues', '') if isinstance(cambios.get('motivo'), dict) else ''
        eventos.append(_evento(f'asistencia:{x.pk}', x.asistencia.trabajador, x.fecha, 'asistencia', x.accion, x.responsable, antes, despues, motivo, x.asistencia.origen, x.asistencia.origen_produccion_id))
    for x in HistorialAsignacion.objects.filter(trabajador_id__in=ids).select_related('trabajador', 'usuario_responsable')[:limite]:
        eventos.append(_evento(f'asignacion:{x.pk}', x.trabajador, x.fecha, 'asignaciones', 'cambiar_asignacion', x.usuario_responsable, x.asignacion_anterior, x.asignacion_nueva, x.motivo))
    for x in HistorialContrato.objects.filter(contrato__trabajador_id__in=ids).select_related('contrato__trabajador', 'responsable')[:limite]:
        cambios = x.cambios or {}; eventos.append(_evento(f'contrato:{x.pk}', x.contrato.trabajador, x.fecha, 'contratos', x.accion, x.responsable, cambios.get('antes'), cambios.get('despues'), x.motivo))
    for x in HistorialJornadaLaboral.objects.filter(Q(trabajador_id__in=ids) | Q(trabajador__isnull=True)).select_related('trabajador', 'responsable')[:limite]:
        eventos.append(_evento(f'jornada:{x.pk}', x.trabajador, x.fecha, 'jornadas_laborales', x.accion, x.responsable, x.valores_anteriores, x.valores_nuevos, x.motivo))
    for x in HistorialDocumento.objects.filter(documento__trabajador_id__in=ids).select_related('documento__trabajador', 'responsable')[:limite]:
        cambios = x.cambios or {}; eventos.append(_evento(f'documento:{x.pk}', x.documento.trabajador, x.fecha, 'documentacion', x.accion, x.responsable, cambios.get('antes'), cambios.get('despues'), x.motivo))
    for x in AuditoriaAccion.objects.filter(modulo='reportes', usuario=request.user).select_related('usuario')[:limite]:
        eventos.append(_evento(f'auditoria:{x.pk}', None, x.fecha, 'reportes', x.accion, x.usuario, x.valores_anteriores, x.valores_nuevos))
    return _filtrar(request, eventos)

def _filtrar(request, eventos):
    texto = (request.GET.get('buscar') or '').strip().lower()
    if texto:
        eventos = [e for e in eventos if texto in f"{e['rut']} {e['trabajador']}".lower()]
    for clave in ('modulo', 'accion', 'origen'):
        if request.GET.get(clave):
            eventos = [e for e in eventos if e[clave] == request.GET[clave]]
    if request.GET.get('responsable'):
        eventos = [e for e in eventos if request.GET['responsable'].lower() in e['responsable'].lower()]
    if request.GET.get('desde'):
        eventos = [e for e in eventos if e['fecha'].date().isoformat() >= request.GET['desde']]
    if request.GET.get('hasta'):
        eventos = [e for e in eventos if e['fecha'].date().isoformat() <= request.GET['hasta']]
    if request.GET.get('trabajador'):
        eventos = [e for e in eventos if str(e['trabajador_id']) == request.GET['trabajador']]
    return sorted(eventos, key=lambda e: (e['fecha'], str(e['id'])), reverse=True)

def _exportar(request, eventos):
    formato = request.GET.get('formato')
    if formato not in ('csv', 'xlsx', 'pdf'):
        return None
    registrar_accion_segura(request.user, 'exportar_historial_rrhh', 'historial', nuevos={'formato': formato, 'filas': len(eventos)})
    columnas = ('ID evento', 'Fecha', 'Trabajador', 'RUT', 'Módulo', 'Acción', 'Responsable', 'Rol responsable', 'Origen', 'Referencia', 'Antes', 'Después', 'Motivo')
    claves = ('id', 'fecha', 'trabajador', 'rut', 'modulo', 'accion', 'responsable', 'rol_responsable', 'origen', 'referencia', 'antes', 'despues', 'motivo')
    filas = [tuple(_texto(e[k]) for k in claves) for e in eventos]
    if formato == 'csv':
        salida = StringIO(); escritor = csv.writer(salida); escritor.writerow(['Historial laboral AgroKODIT', timezone.localtime().strftime('%d/%m/%Y %H:%M'), request.user.get_username()]); escritor.writerow(columnas)
        for fila in filas:
            escritor.writerow(("'" + str(v)) if isinstance(v, str) and v[:1] in '=+-@' else _texto(v) for v in fila)
        respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8'); respuesta['Content-Disposition'] = 'attachment; filename="historial_rrhh.csv"'
    else:
        respuesta = exportar_tabla('Historial laboral AgroKODIT', columnas, filas, formato, 'historial_rrhh', f'Filas autorizadas: {len(filas)}')
    respuesta['Cache-Control'] = 'no-store, private'
    return respuesta

@never_cache
def panel(request):
    exigir_historial(request.user); eventos = _eventos(request); exportacion = _exportar(request, eventos)
    if exportacion:
        return exportacion
    pagina = Paginator(eventos, 50).get_page(request.GET.get('page'))
    reciente = timezone.now() - timedelta(days=30)
    actividad = {modulo: sum(e['fecha'] >= reciente and e['modulo'] == modulo for e in eventos) for modulo in MODULOS}
    return render(request, 'pagina/recursos_humanos_historial.html', {'eventos': pagina, 'total_eventos': len(eventos), 'modulos': MODULOS, 'origenes': ORIGENES, 'actividad_reciente': sum(actividad.values()), 'actividad_modulos': actividad, 'rol': obtener_rol(request.user)})

@never_cache
def individual(request, pk):
    exigir_historial(request.user); trabajador = get_object_or_404(trabajadores_visibles(request.user), pk=pk)
    consulta = request.GET.copy(); consulta['trabajador'] = str(trabajador.pk); request.GET = consulta
    eventos = _eventos(request); pagina = Paginator(eventos, 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/recursos_humanos_historial_individual.html', {'trabajador': trabajador, 'eventos': pagina, 'total_eventos': len(eventos), 'rol': obtener_rol(request.user)})
