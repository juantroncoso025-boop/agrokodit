"""Reportes e historial operativo del Jefe de cuadrilla.

Este módulo es deliberadamente de lectura: cada consulta parte de las
cuadrillas cuyo responsable actual es el usuario autenticado y no acepta un
trabajador o cuadrilla como autoridad enviada por el navegador.
"""
import csv
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import StringIO

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .acceso import cuadrillas_jefe, ficha_personal
from .auditoria import registrar_accion_segura
from .fechas import filtrar_datetime_por_fechas, limites_dia_local
from .exportaciones import exportar_tabla
from .jefe import inicios_acreditados
from .models import (Asistencia, AsignacionTareaLaboral, AuditoriaAccion,
                     Cosecha, EntregaCapacho, HistorialAsignacion,
                     HistorialAsistencia, HistorialCosecha, HistorialIncidencia,
                     HistorialTareaLaboral, IncidenciaLaboral, SeguimientoIncidencia,
                     TareaLaboral, Trabajador, AsignacionHorario,
                     VacacionLaboral, PermisoLaboral, LicenciaLaboral)
from .jornadas import DIAS_SEMANA
from .roles import JEFE_CUADRILLA, obtener_rol, puede

TIPOS = {
    'trabajadores': 'Trabajadores', 'asistencia': 'Asistencia',
    'ausencias': 'Ausencias registradas', 'retrasos': 'Retrasos',
    'produccion': 'Producción', 'rendimiento': 'Rendimiento individual y grupal',
    'tareas': 'Tareas laborales', 'cumplimiento': 'Cumplimiento de tareas',
    'incidencias': 'Incidencias', 'resolucion_incidencias': 'Resolución y seguimiento de incidencias',
    'resumen_cuadrillas': 'Resumen operativo de cuadrillas', 'mi_asistencia': 'Mi asistencia',
}
FORMULAS = {
    'porcentaje_asistencia': '100 × (presentes + retrasos) / jornadas programadas con evidencia, excluyendo descansos, vacaciones, permisos y licencias; si el denominador es cero: N/D.',
    'cumplimiento': '100 × tareas completadas / tareas no canceladas; si el denominador es cero se muestra N/D.',
    'rendimiento': 'kilos / trabajador autorizado con producción; Decimal, sin sumar tarifas ni remuneraciones.',
}
PARAMETROS = {'tipo', 'desde', 'hasta', 'periodo', 'huerto', 'cuadrilla', 'trabajador', 'rut', 'nombre', 'cargo',
              'planillera', 'asistencia', 'origen', 'categoria', 'estado', 'prioridad', 'modulo', 'accion', 'responsable', 'page', 'formato'}


def _exigir(request, permiso):
    if obtener_rol(request.user) != JEFE_CUADRILLA or not puede(request.user, 'pagina.' + permiso):
        raise PermissionDenied
    if not all(puede(request.user, 'pagina.' + p) for p in ('view_trabajador', 'view_asistencia', 'view_cosecha')):
        raise PermissionDenied


def _fechas(request):
    hoy = timezone.localdate()
    periodo = request.GET.get('periodo')
    if periodo == 'dia': inicio = fin = hoy
    elif periodo == 'semana': inicio, fin = hoy - timedelta(days=hoy.weekday()), hoy
    elif periodo == 'mes': inicio, fin = hoy.replace(day=1), hoy
    else:
        try:
            inicio = date.fromisoformat(request.GET.get('desde', hoy.isoformat()))
            fin = date.fromisoformat(request.GET.get('hasta', hoy.isoformat()))
        except ValueError:
            raise Http404 from None
    if fin < inicio: inicio, fin = fin, inicio
    limite = getattr(settings, 'REPORTES_MAX_DIAS', 366)
    if (fin - inicio).days > limite: fin = inicio + timedelta(days=limite)
    return inicio, fin


def _scope(request):
    cuadrillas = list(cuadrillas_jefe(request.user).select_related('huerto'))
    seleccion = request.GET.get('cuadrilla', '')
    if seleccion and not any(str(c.pk) == seleccion for c in cuadrillas): raise Http404
    cuadrillas = [c for c in cuadrillas if not seleccion or str(c.pk) == seleccion]
    personas = list(Trabajador.objects.filter(cuadrilla__in=cuadrillas).select_related('cuadrilla', 'huerto', 'planillera'))
    evidencia = inicios_acreditados(personas, cuadrillas)
    return cuadrillas, personas, evidencia


def _filtrar_personas(request, personas):
    valor = (request.GET.get('trabajador') or '').strip()
    if valor:
        personas = [p for p in personas if str(p.pk) == valor or p.rut == valor]
    texto = ' '.join((request.GET.get('nombre') or '').split()).casefold()
    if texto: personas = [p for p in personas if texto in p.nombre_completo.casefold()]
    if request.GET.get('rut'): personas = [p for p in personas if request.GET['rut'] in p.rut]
    if request.GET.get('cargo'): personas = [p for p in personas if p.rol_laboral == request.GET['cargo']]
    if request.GET.get('planillera'): personas = [p for p in personas if p.planillera_id and request.GET['planillera'].casefold() in p.planillera.get_username().casefold()]
    return personas


def _prod(persona_ids, inicio, fin, evidencia=None):
    cosechas = Cosecha.objects.filter(trabajador_id__in=persona_ids, planilla__fecha__range=(inicio, fin)).select_related('trabajador', 'planilla')
    entregas = filtrar_datetime_por_fechas(
        EntregaCapacho.objects.filter(trabajador_id__in=persona_ids).select_related('trabajador'),
        'registrada_en', inicio, fin,
    )
    datos = {pk: {'kilos': Decimal('0.00'), 'bines': 0, 'capachos': 0} for pk in persona_ids}
    for x in cosechas:
        if evidencia:
            marca = evidencia.get(x.trabajador_id)
            registrada = getattr(x, 'registrada_en', None)
            if marca and registrada and registrada < marca:
                continue
            if marca and not registrada and marca.date() > x.planilla.fecha:
                continue
        datos[x.trabajador_id]['kilos'] += x.kilos or Decimal('0.00'); datos[x.trabajador_id]['bines'] += x.bins or 0
    for x in entregas:
        if evidencia and evidencia.get(x.trabajador_id) and x.registrada_en < evidencia[x.trabajador_id]:
            continue
        datos[x.trabajador_id]['capachos'] += x.cantidad
    return datos, cosechas, entregas


def _jornadas_autorizadas(personas, evidencia, inicio, fin):
    """Devuelve jornadas programadas y clasificadas por evidencia laboral.

    La pertenencia formal se limita a la marca histórica que acredita al
    trabajador para la cuadrilla actual. El calendario se obtiene de los
    horarios asignados; días de descanso y ausencias justificadas quedan fuera
    del denominador, pero conservan una clasificación explícita para la UI.
    """
    hoy = timezone.localdate()
    fin_real = min(fin, hoy)
    if inicio > fin_real:
        return {}, {'no_laborables': 0, 'justificadas': 0, 'sin_informacion': 0}
    horarios = {p.pk: list(AsignacionHorario.objects.filter(
        trabajador=p, desde__lte=fin_real,
    ).filter(Q(hasta__isnull=True) | Q(hasta__gte=inicio)).select_related('horario')) for p in personas}
    vacaciones = set(VacacionLaboral.objects.filter(
        trabajador_id__in=evidencia, activa=True, desde__lte=fin_real, hasta__gte=inicio,
    ).values_list('trabajador_id', 'desde', 'hasta'))
    inicio_dt, fin_dt = limites_dia_local(inicio)[0], limites_dia_local(fin_real)[1]
    permisos = set(PermisoLaboral.objects.filter(
        trabajador_id__in=evidencia, estado='registrado', desde__lt=fin_dt, hasta__gte=inicio_dt,
    ).values_list('trabajador_id', 'desde', 'hasta'))
    licencias = set(LicenciaLaboral.objects.filter(
        trabajador_id__in=evidencia, estado='registrada', desde__lte=fin_real, hasta__gte=inicio,
    ).values_list('trabajador_id', 'desde', 'hasta'))

    def dentro(dia, rangos, trabajador_id):
        def fecha(valor):
            return valor.date() if hasattr(valor, 'date') else valor
        return any(pk == trabajador_id and fecha(desde) <= dia <= fecha(hasta) for pk, desde, hasta in rangos)

    jornadas = {}
    clasificacion = {'no_laborables': 0, 'justificadas': 0, 'sin_informacion': 0}
    cursor = inicio
    while cursor <= fin_real:
        dia_semana = DIAS_SEMANA[cursor.weekday()]
        for trabajador in personas:
            marca = evidencia.get(trabajador.pk)
            if marca is None or cursor < marca.date():
                clasificacion['sin_informacion'] += 1
                continue
            asignacion = next((a for a in horarios.get(trabajador.pk, [])
                               if a.desde <= cursor and (not a.hasta or a.hasta >= cursor)), None)
            programada = bool(asignacion and asignacion.horario.activo and
                              dia_semana in (asignacion.horario.dias_trabajo or []))
            clave = (trabajador.pk, cursor)
            if not programada:
                clasificacion['no_laborables'] += 1
                continue
            if dentro(cursor, vacaciones, trabajador.pk) or dentro(cursor, permisos, trabajador.pk) or dentro(cursor, licencias, trabajador.pk):
                clasificacion['justificadas'] += 1
                jornadas[clave] = 'justificada'
                continue
            jornadas[clave] = 'programada'
        cursor += timedelta(days=1)
    return jornadas, clasificacion


def _filas(request):
    inicio, fin = _fechas(request); cuadrillas, personas, evidencia = _scope(request)
    personas = _filtrar_personas(request, personas)
    ids = [p.pk for p in personas if p.pk in evidencia]
    tipo = request.GET.get('tipo', 'resumen_cuadrillas')
    if tipo not in TIPOS: raise Http404
    asistencias = Asistencia.objects.filter(trabajador_id__in=ids, fecha__range=(inicio, fin)).select_related('trabajador', 'registrada_por')
    if request.GET.get('asistencia'): asistencias = asistencias.filter(estado=request.GET['asistencia'])
    if request.GET.get('origen'): asistencias = asistencias.filter(origen=request.GET['origen'])
    tareas = TareaLaboral.objects.filter(jefe_responsable=request.user, cuadrilla__in=cuadrillas, fecha_limite__range=(inicio, fin)).select_related('cuadrilla')
    if request.GET.get('categoria'): tareas = tareas.filter(categoria=request.GET['categoria'])
    if request.GET.get('estado'): tareas = tareas.filter(estado=request.GET['estado'])
    if request.GET.get('prioridad'): tareas = tareas.filter(prioridad=request.GET['prioridad'])
    incidencias = filtrar_datetime_por_fechas(
        IncidenciaLaboral.objects.filter(jefe_responsable=request.user, cuadrilla__in=cuadrillas).select_related('trabajador', 'cuadrilla'),
        'fecha_acontecimiento', inicio, fin,
    )
    if request.GET.get('categoria'): incidencias = incidencias.filter(categoria=request.GET['categoria'])
    if request.GET.get('estado'): incidencias = incidencias.filter(estado=request.GET['estado'])
    if request.GET.get('prioridad'): incidencias = incidencias.filter(prioridad=request.GET['prioridad'])
    jornadas, clasificacion = _jornadas_autorizadas(personas, evidencia, inicio, fin)
    autorizadas = {clave for clave, estado in jornadas.items() if estado == 'programada'}
    asistencias_autorizadas = [a for a in asistencias if (a.trabajador_id, a.fecha) in autorizadas]
    asistencias = asistencias.filter(pk__in=[a.pk for a in asistencias_autorizadas])
    pmap, _, _ = _prod(ids, inicio, fin, evidencia)
    pby = {p.pk: p for p in personas}
    filas = []
    if tipo == 'trabajadores': filas = [(p.nombre_completo, p.rut, p.cuadrilla.nombre if p.cuadrilla else '', 'Activo' if p.activo else 'Inactivo') for p in personas if p.pk in evidencia]
    elif tipo in ('asistencia', 'ausencias', 'retrasos'):
        estados = {'ausencias': 'ausente', 'retrasos': 'atrasado'}
        qs = asistencias.filter(estado=estados[tipo]) if tipo in estados else asistencias
        filas = [(a.fecha, a.trabajador.nombre_completo, a.trabajador.rut, a.get_estado_display(), a.get_origen_display()) for a in qs.order_by('-fecha', 'trabajador__primer_apellido', 'pk')]
    elif tipo == 'produccion': filas = [(pby[pk].nombre_completo, pby[pk].cuadrilla.nombre if pby[pk].cuadrilla else '', v['capachos'], v['kilos'], v['bines']) for pk, v in pmap.items()]
    elif tipo in ('rendimiento', 'resumen_cuadrillas'):
        filas = [(pby[pk].nombre_completo, pby[pk].cuadrilla.nombre if pby[pk].cuadrilla else '', v['kilos'], v['capachos'], v['bines']) for pk, v in pmap.items()]
    elif tipo in ('tareas', 'cumplimiento'):
        qs = tareas
        if tipo == 'cumplimiento': filas = [(t.titulo, str(t.cuadrilla), t.get_estado_display(), t.fecha_limite, t.porcentaje_avance) for t in qs]
        else: filas = [(t.titulo, str(t.cuadrilla), t.get_categoria_display(), t.get_estado_display(), t.get_prioridad_display(), t.fecha_limite, t.porcentaje_avance) for t in qs]
    elif tipo in ('incidencias', 'resolucion_incidencias'):
        filas = [(i.titulo, str(i.cuadrilla), i.trabajador.nombre_completo if i.trabajador else '', i.get_categoria_display(), i.get_prioridad_display(), i.get_estado_display(), i.fecha_resolucion) for i in incidencias]
    elif tipo == 'mi_asistencia':
        ficha = ficha_personal(request.user)
        qs = Asistencia.objects.filter(trabajador=ficha, fecha__range=(inicio, fin)) if ficha else Asistencia.objects.none()
        filas = [(a.fecha, ficha.nombre_completo if ficha else '', a.get_estado_display(), a.get_origen_display()) for a in qs]
    indicadores = {
        'trabajadores_activos': sum(p.activo for p in personas if p.pk in evidencia), 'trabajadores_inactivos': sum(not p.activo for p in personas if p.pk in evidencia),
        'presentes': asistencias.filter(estado='presente').count(), 'ausentes': asistencias.filter(estado='ausente').count(), 'retrasos': asistencias.filter(estado='atrasado').count(),
        'kilos': sum((v['kilos'] for v in pmap.values()), Decimal('0.00')), 'capachos': sum(v['capachos'] for v in pmap.values()), 'bines': sum(v['bines'] for v in pmap.values()),
        'tareas_pendientes': tareas.filter(estado='pendiente').count(), 'tareas_en_progreso': tareas.filter(estado='en_progreso').count(), 'tareas_completadas': tareas.filter(estado='completada').count(), 'tareas_canceladas': tareas.filter(estado='cancelada').count(),
        'incidencias_pendientes': incidencias.filter(estado='pendiente').count(), 'incidencias_en_revision': incidencias.filter(estado='en_revision').count(), 'incidencias_resueltas': incidencias.filter(estado='resuelta').count(), 'incidencias_canceladas': incidencias.filter(estado='cancelada').count(), 'incidencias_urgentes': incidencias.filter(prioridad='urgente').count(),
    }
    registrados = asistencias.values('trabajador_id', 'fecha').count(); denominador = sum(v == 'programada' for v in jornadas.values())
    indicadores['dias_sin_registro'] = max(0, denominador - registrados); indicadores['denominador_asistencia'] = denominador
    indicadores['dias_no_laborables'] = clasificacion['no_laborables']; indicadores['ausencias_justificadas'] = clasificacion['justificadas']; indicadores['falta_informacion'] = clasificacion['sin_informacion']
    indicadores['porcentaje_asistencia'] = (round(Decimal(indicadores['presentes'] + indicadores['retrasos']) * Decimal('100') / Decimal(denominador), 2) if denominador else 'N/D')
    columnas = {'trabajadores': ('Trabajador','RUT','Cuadrilla','Estado'), 'asistencia': ('Fecha','Trabajador','RUT','Estado','Origen'), 'ausencias': ('Fecha','Trabajador','RUT','Estado','Origen'), 'retrasos': ('Fecha','Trabajador','RUT','Estado','Origen'), 'produccion': ('Trabajador','Cuadrilla','Capachos','Kilos','Bines'), 'rendimiento': ('Trabajador','Cuadrilla','Kilos','Capachos','Bines'), 'resumen_cuadrillas': ('Trabajador','Cuadrilla','Kilos','Capachos','Bines'), 'tareas': ('Tarea','Cuadrilla','Categoría','Estado','Prioridad','Vencimiento','Avance'), 'cumplimiento': ('Tarea','Cuadrilla','Estado','Vencimiento','Avance'), 'incidencias': ('Incidencia','Cuadrilla','Trabajador','Categoría','Prioridad','Estado','Resolución'), 'resolucion_incidencias': ('Incidencia','Cuadrilla','Trabajador','Categoría','Prioridad','Estado','Resolución'), 'mi_asistencia': ('Fecha','Trabajador','Estado','Origen')}[tipo]
    por_cuadrilla = {}
    por_trabajador = {}
    for pk, valor in pmap.items():
        nombre = pby[pk].nombre_completo; cuadrilla = pby[pk].cuadrilla.nombre if pby[pk].cuadrilla else 'Sin cuadrilla'
        por_trabajador[nombre] = valor
        por_cuadrilla.setdefault(cuadrilla, {'kilos': Decimal('0.00'), 'capachos': 0, 'bines': 0})
        for campo in ('kilos', 'capachos', 'bines'): por_cuadrilla[cuadrilla][campo] += valor[campo]
    diarios = list(asistencias.values('fecha').annotate(total=Count('pk')).order_by('fecha'))
    semanales = {}
    mensuales = {}
    for item in diarios:
        semana = item['fecha'] - timedelta(days=item['fecha'].weekday()); semanales[str(semana)] = semanales.get(str(semana), 0) + item['total']
        mes = item['fecha'].strftime('%Y-%m'); mensuales[mes] = mensuales.get(mes, 0) + item['total']
    graficos = {'asistencia_diaria': diarios, 'asistencia_semanal': semanales, 'asistencia_mensual': mensuales,
                'produccion_diaria': [{'fecha': str(inicio), 'kilos': str(indicadores['kilos'])}],
                'produccion_semanal': [{'periodo': str(inicio), 'kilos': str(indicadores['kilos'])}],
                'produccion_mensual': [{'periodo': inicio.strftime('%Y-%m'), 'kilos': str(indicadores['kilos'])}],
                'capachos_trabajador': {n: v['capachos'] for n, v in por_trabajador.items()},
                'kilos_trabajador': {n: str(v['kilos']) for n, v in por_trabajador.items()},
                'produccion_cuadrilla': {n: {k: str(v[k]) for k in ('kilos', 'capachos', 'bines')} for n, v in por_cuadrilla.items()},
                'tareas_estado': list(tareas.values('estado').annotate(total=Count('pk'))),
                'cumplimiento_tareas': list(tareas.values('cuadrilla__nombre').annotate(total=Count('pk'), avance=Sum('porcentaje_avance'))),
                'incidencias_categoria': list(incidencias.values('categoria').annotate(total=Count('pk'))),
                'incidencias_prioridad_estado': list(incidencias.values('prioridad', 'estado').annotate(total=Count('pk')))}
    return {'inicio': inicio, 'fin': fin, 'tipo': tipo, 'titulo': TIPOS[tipo], 'cuadrillas': cuadrillas, 'personas': personas, 'filas': filas, 'columnas': columnas, 'indicadores': indicadores, 'formulas': FORMULAS, 'graficos': json.dumps(graficos, default=str), 'grafico_asistencia': diarios, 'grafico_tareas': list(tareas.values('estado').annotate(total=Count('pk'))), 'grafico_incidencias': list(incidencias.values('categoria').annotate(total=Count('pk')))}


def _filtro(datos): return '%s a %s; reporte=%s; cuadrilla=%s' % (datos['inicio'], datos['fin'], datos['tipo'], ','.join(str(c.pk) for c in datos['cuadrillas']) or 'ninguna')


@never_cache
@require_GET
def reportes(request):
    if set(request.GET) - PARAMETROS: raise Http404
    _exigir(request, 'consultar_reportes_jefe')
    datos = _filas(request)
    if request.GET.get('formato'):
        formato = request.GET['formato']
        if formato not in ('csv', 'xlsx', 'pdf') or len(datos['filas']) > getattr(settings, 'REPORTES_MAX_EXPORT', 5000): raise Http404
        filtro = _filtro(datos)
        registrar_accion_segura(request.user, 'exportar_reporte_jefe', 'reportes_jefe', nuevos={'tipo': datos['tipo'], 'formato': formato, 'filtros': filtro, 'filas': len(datos['filas'])})
        if formato == 'csv':
            out = StringIO(); writer = csv.writer(out); writer.writerow([datos['titulo'], timezone.localtime().isoformat()]); writer.writerow(datos['columnas'])
            for row in datos['filas']: writer.writerow(["'" + str(v) if isinstance(v, str) and v[:1] in '=+-@' else v for v in row])
            response = HttpResponse('\ufeff' + out.getvalue(), content_type='text/csv; charset=utf-8'); response['Content-Disposition'] = 'attachment; filename="reporte_jefe.csv"'
        else: response = exportar_tabla(datos['titulo'], datos['columnas'], datos['filas'], formato, 'reporte_jefe', filtro)
        response['Cache-Control'] = 'no-store, private'; return response
    datos['pagina'] = Paginator(datos['filas'], 50).get_page(request.GET.get('page')); datos['rol'] = JEFE_CUADRILLA; datos['tipos'] = TIPOS
    return render(request, 'pagina/jefe_reportes.html', datos)


def _eventos(request, trabajador_id=None):
    inicio, fin = _fechas(request); cuadrillas, personas, evidencia = _scope(request); ids = [p.pk for p in personas if p.pk in evidencia]
    if trabajador_id is not None and trabajador_id not in ids: raise Http404
    if trabajador_id: ids = [trabajador_id]
    eventos = []
    for h in filtrar_datetime_por_fechas(HistorialAsistencia.objects.filter(asistencia__trabajador_id__in=ids).select_related('asistencia__trabajador', 'responsable'), 'fecha', inicio, fin):
        eventos.append((h.fecha, 'Asistencia', h.accion, h.asistencia.trabajador, h.responsable, h.cambios, h.cambios, h.asistencia.origen))
    for h in filtrar_datetime_por_fechas(HistorialCosecha.objects.filter(cosecha__trabajador_id__in=ids).select_related('cosecha__trabajador', 'responsable'), 'fecha', inicio, fin):
        eventos.append((h.fecha, 'Producción', h.accion, h.cosecha.trabajador, h.responsable, {}, h.cambios, h.cosecha.origen))
    for h in filtrar_datetime_por_fechas(HistorialAsignacion.objects.filter(trabajador_id__in=ids).select_related('trabajador', 'usuario_responsable'), 'fecha', inicio, fin):
        eventos.append((h.fecha, 'Asignaciones', 'cambio_asignacion', h.trabajador, h.usuario_responsable, h.asignacion_anterior, h.asignacion_nueva, 'manual'))
    for h in filtrar_datetime_por_fechas(HistorialTareaLaboral.objects.filter(tarea__cuadrilla__in=cuadrillas).select_related('tarea__cuadrilla', 'usuario'), 'fecha', inicio, fin):
        eventos.append((h.fecha, 'Tareas', h.accion, None, h.usuario, h.valores_anteriores, h.valores_nuevos, 'manual'))
    for h in filtrar_datetime_por_fechas(HistorialIncidencia.objects.filter(incidencia__cuadrilla__in=cuadrillas).select_related('incidencia__trabajador', 'usuario'), 'fecha', inicio, fin):
        if h.incidencia.trabajador_id and h.incidencia.trabajador_id not in ids: continue
        eventos.append((h.fecha, 'Incidencias', h.accion, h.incidencia.trabajador, h.usuario, h.valores_anteriores, h.valores_nuevos, 'manual'))
    eventos.sort(key=lambda x: (x[0], getattr(x[3], 'pk', 0)), reverse=True)
    return inicio, fin, cuadrillas, eventos


@never_cache
@require_GET
def historial(request):
    if set(request.GET) - PARAMETROS: raise Http404
    _exigir(request, 'consultar_historial_jefe'); inicio, fin, cuadrillas, eventos = _eventos(request, None)
    datos = {'inicio': inicio, 'fin': fin, 'cuadrillas': cuadrillas, 'pagina': Paginator(eventos, 50).get_page(request.GET.get('page')), 'rol': JEFE_CUADRILLA}
    return render(request, 'pagina/jefe_historial.html', datos)


@never_cache
@require_GET
def historial_trabajador(request, pk):
    _exigir(request, 'consultar_historial_jefe'); inicio, fin, cuadrillas, eventos = _eventos(request, pk)
    trabajador = get_object_or_404(Trabajador, pk=pk)
    return render(request, 'pagina/jefe_historial_individual.html', {'inicio': inicio, 'fin': fin, 'cuadrillas': cuadrillas, 'trabajador': trabajador, 'pagina': Paginator(eventos, 50).get_page(request.GET.get('page')), 'rol': JEFE_CUADRILLA})
