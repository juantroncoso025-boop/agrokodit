"""Panel ejecutivo y reportes de Gerencia.

Todas las operaciones de este módulo son consultas GET. Las fuentes de
capachos, producción, asistencia e inventario permanecen separadas y las
exportaciones se auditan antes de entregar el archivo.
"""
import csv
import json
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .fechas import filtrar_datetime_por_fechas, limites_dia_local
from .models import (
    AsignacionHorario, Asistencia, BodegaInventario, ContratoLaboral, Cosecha, Cuadrilla,
    EntregaCapacho, ExistenciaInventario, Huerto, IncidenciaLaboral,
    MovimientoInventario, Planilla, PrecioFruta, PrecioFrutaVigencia,
    RecepcionBodega, TareaLaboral, Trabajador, VacacionLaboral, PermisoLaboral,
    LicenciaLaboral, VariedadManzana,
)
from .roles import GERENCIA, obtener_rol, puede, roles_requeridos

MAX_FILAS = 5000
FORMATOS = {'csv', 'xlsx', 'pdf'}


def _exigir_gerencia(user):
    if obtener_rol(user) != GERENCIA or not puede(user, 'pagina.view_trabajador'):
        raise PermissionDenied


def _filtros(params):
    hoy = timezone.localdate()
    periodo = params.get('periodo', 'dia')
    if periodo == 'dia':
        desde = hasta = hoy
    elif periodo == 'semana':
        desde, hasta = hoy - timedelta(days=hoy.weekday()), hoy
    elif periodo == 'mes':
        desde, hasta = hoy.replace(day=1), hoy
    elif periodo == 'personalizado':
        try:
            desde = date.fromisoformat(params.get('desde', ''))
            hasta = date.fromisoformat(params.get('hasta', ''))
        except ValueError as error:
            raise Http404('El intervalo de fechas no es válido.') from error
    else:
        raise Http404('Período no autorizado.')
    if desde > hasta or (hasta - desde).days > 366:
        raise Http404('El intervalo de fechas no es válido.')
    for key in ('huerto', 'cuadrilla', 'variedad'):
        valor = params.get(key)
        if valor:
            try:
                int(valor)
            except ValueError as error:
                raise Http404(f'Filtro {key} no válido.') from error
    return desde, hasta


def _scope(params):
    trabajadores = Trabajador.objects.select_related('huerto', 'cuadrilla', 'planillera').all()
    if params.get('huerto'):
        trabajadores = trabajadores.filter(huerto_id=params['huerto'])
    if params.get('cuadrilla'):
        trabajadores = trabajadores.filter(cuadrilla_id=params['cuadrilla'])
    return trabajadores.distinct()


def _query_data(params):
    desde, hasta = _filtros(params)
    trabajadores = _scope(params)
    ids = trabajadores.values('pk')
    asistencia = Asistencia.objects.select_related('trabajador').filter(
        fecha__range=(desde, hasta), trabajador_id__in=ids,
    )
    cosechas = Cosecha.objects.select_related('trabajador', 'planilla', 'variedad').filter(
        planilla__fecha__range=(desde, hasta), trabajador_id__in=ids,
    )
    entregas = filtrar_datetime_por_fechas(
        EntregaCapacho.objects.select_related('trabajador', 'planilla').filter(trabajador_id__in=ids),
        'registrada_en', desde, hasta,
    )
    if params.get('variedad'):
        cosechas = cosechas.filter(variedad_id=params['variedad'])
    planillas = Planilla.objects.select_related('creada_por').filter(fecha__range=(desde, hasta))
    if params.get('huerto'):
        huerto = Huerto.objects.filter(pk=params['huerto']).values_list('nombre', flat=True).first()
        if huerto:
            planillas = planillas.filter(huerto__iexact=huerto)
    if params.get('cuadrilla'):
        planillas = planillas.filter(trabajadores__cuadrilla_id=params['cuadrilla']).distinct()
    recepciones = filtrar_datetime_por_fechas(RecepcionBodega.objects.all(), 'fecha', desde, hasta)
    tareas = TareaLaboral.objects.filter(fecha_limite__range=(desde, hasta))
    incidencias = filtrar_datetime_por_fechas(IncidenciaLaboral.objects.all(), 'fecha_acontecimiento', desde, hasta)
    return desde, hasta, trabajadores, asistencia, cosechas, entregas, planillas, recepciones, tareas, incidencias


def _decimal(value):
    return (value or Decimal('0')).quantize(Decimal('0.01'))


def _jornadas_acreditadas(trabajadores, asistencia, desde, hasta):
    """Calcula asistencia sólo sobre jornadas laborales formalmente programadas.

    Los registros fuera de una jornada acreditada no alteran el denominador.
    Vacaciones, permisos y licencias se excluyen; una jornada programada sin
    registro permanece diferenciada de una ausencia registrada.
    """
    personas = list(trabajadores)
    ids = [persona.pk for persona in personas]
    horarios = list(AsignacionHorario.objects.select_related('horario').filter(
        trabajador_id__in=ids, desde__lte=hasta,
    ).filter(Q(hasta__isnull=True) | Q(hasta__gte=desde)))
    vacaciones = list(VacacionLaboral.objects.filter(
        trabajador_id__in=ids, activa=True, desde__lte=hasta, hasta__gte=desde,
    ))
    _, fin_exclusivo = limites_dia_local(hasta)
    inicio, _ = limites_dia_local(desde)
    permisos = list(PermisoLaboral.objects.filter(
        trabajador_id__in=ids, estado='registrado', desde__lt=fin_exclusivo, hasta__gte=inicio,
    ))
    licencias = list(LicenciaLaboral.objects.filter(
        trabajador_id__in=ids, estado='registrada', desde__lte=hasta, hasta__gte=desde,
    ))
    by_key = {(registro.trabajador_id, registro.fecha): registro for registro in asistencia}
    dias = ('lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo')
    programadas = []
    for persona in personas:
        asignaciones = [a for a in horarios if a.trabajador_id == persona.pk]
        for offset in range((hasta - desde).days + 1):
            fecha = desde + timedelta(days=offset)
            asignacion = next((a for a in asignaciones if a.desde <= fecha and (not a.hasta or a.hasta >= fecha)
                               and a.horario.activo and dias[fecha.weekday()] in (a.horario.dias_trabajo or [])), None)
            if not asignacion:
                continue
            if any(v.trabajador_id == persona.pk and v.desde <= fecha <= v.hasta for v in vacaciones):
                continue
            if any(p.trabajador_id == persona.pk and p.desde.date() <= fecha <= p.hasta.date() for p in permisos):
                continue
            if any(l.trabajador_id == persona.pk and l.desde <= fecha <= l.hasta for l in licencias):
                continue
            programadas.append((persona.pk, fecha))
    registros = [by_key[key] for key in programadas if key in by_key]
    presentes = sum(registro.estado == 'presente' for registro in registros)
    atrasados = sum(registro.estado == 'atrasado' for registro in registros)
    ausentes = sum(registro.estado == 'ausente' for registro in registros)
    return {
        'denominador': len(programadas),
        'presentes': presentes,
        'atrasados': atrasados,
        'ausentes': ausentes,
        'sin_registro': max(0, len(programadas) - len(registros)),
        'registros': registros,
    }


def _dashboard(params):
    (desde, hasta, trabajadores, asistencia, cosechas, entregas, planillas,
     recepciones, tareas, incidencias) = _query_data(params)
    asistencia_acreditada = _jornadas_acreditadas(trabajadores, asistencia, desde, hasta)
    total_asistencia = asistencia_acreditada['denominador']
    efectivos = asistencia_acreditada['presentes'] + asistencia_acreditada['atrasados']
    porcentaje = (Decimal(efectivos * 100) / Decimal(total_asistencia)).quantize(Decimal('0.01')) if total_asistencia else None
    horas = sum((registro.horas_trabajadas or Decimal('0') for registro in asistencia_acreditada['registros']), Decimal('0')).quantize(Decimal('0.01'))
    kilos = _decimal(cosechas.aggregate(total=Sum('kilos'))['total'])
    bins = cosechas.aggregate(total=Sum('bins'))['total'] or 0
    capachos = entregas.aggregate(total=Sum('cantidad'))['total'] or 0
    valor = cosechas.filter(valor_produccion__isnull=False).aggregate(total=Sum('valor_produccion'))['total']
    existencia = ExistenciaInventario.objects.filter(inicializado=True).aggregate(total=Sum('cantidad'))['total']
    sin_inicializar = ExistenciaInventario.objects.filter(inicializado=False).count()
    bajo = ExistenciaInventario.objects.filter(inicializado=True, cantidad__lte=F('producto__stock_minimo')).count()
    dias = list(cosechas.values('planilla__fecha').annotate(kilos=Sum('kilos'), bins=Sum('bins')).order_by('planilla__fecha'))
    semanal = {}
    mensual = {}
    for fila in dias:
        fecha = fila['planilla__fecha']
        semana = fecha - timedelta(days=fecha.weekday())
        semanal.setdefault(semana, {'label': semana.isoformat(), 'kilos': Decimal('0'), 'bins': 0})
        semanal[semana]['kilos'] += fila['kilos'] or Decimal('0')
        semanal[semana]['bins'] += fila['bins'] or 0
        mes = fecha.replace(day=1)
        mensual.setdefault(mes, {'label': mes.isoformat(), 'kilos': Decimal('0'), 'bins': 0})
        mensual[mes]['kilos'] += fila['kilos'] or Decimal('0')
        mensual[mes]['bins'] += fila['bins'] or 0
    estado_tareas = list(tareas.values('estado').annotate(total=Count('pk')).order_by('estado'))
    estado_incidencias = list(incidencias.values('estado').annotate(total=Count('pk')).order_by('estado'))
    return {
        'desde': desde, 'hasta': hasta, 'trabajadores_total': trabajadores.count(),
        'trabajadores_activos': trabajadores.filter(activo=True).count(),
        'trabajadores_inactivos': trabajadores.filter(activo=False).count(),
        'presentes': asistencia_acreditada['presentes'],
        'atrasados': asistencia_acreditada['atrasados'],
        'ausentes': asistencia_acreditada['ausentes'],
        'sin_registro': asistencia_acreditada['sin_registro'],
        'porcentaje_asistencia': porcentaje, 'horas_acreditadas': horas,
        'kilos': kilos, 'bins': bins, 'capachos': capachos,
        'valor_produccion': _decimal(valor) if valor is not None else None,
        'huertos_activos': Huerto.objects.filter(activo=True).count(),
        'cuadrillas_activas': Cuadrilla.objects.filter(activo=True).count(),
        'planillas_abiertas': planillas.filter(cerrada=False).count(),
        'planillas_cerradas': planillas.filter(cerrada=True).count(),
        'recepciones': recepciones.count(),
        'existencia_confirmada': _decimal(existencia) if existencia is not None else None,
        'inventario_sin_inicializar': sin_inicializar, 'stock_bajo': bajo,
        'tareas_pendientes': tareas.filter(estado=TareaLaboral.Estado.PENDIENTE).count(),
        'tareas_progreso': tareas.filter(estado=TareaLaboral.Estado.EN_PROGRESO).count(),
        'tareas_completadas': tareas.filter(estado=TareaLaboral.Estado.COMPLETADA).count(),
        'incidencias_pendientes': incidencias.filter(estado__in=(IncidenciaLaboral.Estado.PENDIENTE, IncidenciaLaboral.Estado.EN_REVISION)).count(),
        'incidencias_urgentes': incidencias.filter(prioridad=IncidenciaLaboral.Prioridad.URGENTE, estado__in=(IncidenciaLaboral.Estado.PENDIENTE, IncidenciaLaboral.Estado.EN_REVISION)).count(),
        'dias_produccion': dias, 'semanas_produccion': list(semanal.values()), 'meses_produccion': list(mensual.values()),
        'estados_tareas': estado_tareas, 'estados_incidencias': estado_incidencias,
        'produccion_huertos': list(cosechas.values('huerto').annotate(kilos=Sum('kilos')).order_by('huerto')),
        'produccion_cuadrillas': list(cosechas.values('trabajador__cuadrilla__nombre').annotate(kilos=Sum('kilos')).order_by('trabajador__cuadrilla__nombre')),
        'asistencia_estados': [{'estado': estado, 'total': sum(registro.estado == estado for registro in asistencia_acreditada['registros'])}
                              for estado in ('presente', 'atrasado', 'ausente')],
        'variedades': VariedadManzana.objects.order_by('nombre'),
        'huertos': Huerto.objects.filter(activo=True).order_by('nombre'),
        'cuadrillas': Cuadrilla.objects.filter(activo=True).order_by('nombre'),
    }


def _filas(tipo, params, datos):
    desde, hasta = datos['desde'], datos['hasta']
    _, _, trabajadores, asistencia, cosechas, entregas, planillas, recepciones, tareas, incidencias = _query_data(params)
    if tipo == 'trabajadores':
        columnas = ('Trabajador', 'Cargo', 'Huerto', 'Cuadrilla', 'Estado')
        filas = [(x.nombre_completo, x.get_rol_laboral_display(), x.huerto.nombre if x.huerto else 'Sin asignación', x.cuadrilla.nombre if x.cuadrilla else 'Sin asignación', 'Activo' if x.activo else 'Inactivo') for x in trabajadores.order_by('primer_apellido', 'primer_nombre', 'pk')]
    elif tipo == 'asistencia':
        columnas = ('Fecha', 'Trabajador', 'Estado', 'Origen', 'Horas acreditadas')
        filas = [(x.fecha, x.trabajador.nombre_completo, x.get_estado_display(), x.get_origen_display(), x.horas_trabajadas if x.horas_trabajadas is not None else 'N/D') for x in asistencia.order_by('-fecha', 'trabajador__primer_apellido')]
    elif tipo in ('produccion', 'cosechas'):
        columnas = ('Fecha', 'Trabajador', 'Variedad', 'Kilos', 'Bines', 'Capachos')
        capachos_por_cosecha = dict(entregas.filter(cosecha_id__isnull=False).values('cosecha_id').annotate(total=Sum('cantidad')).values_list('cosecha_id', 'total'))
        filas = [(x.planilla.fecha, x.trabajador.nombre_completo, x.variedad.nombre if x.variedad else x.fruta or 'N/D', x.kilos, x.bins, capachos_por_cosecha.get(x.pk, 0)) for x in cosechas.order_by('-planilla__fecha', '-pk')]
    elif tipo == 'planillas':
        columnas = ('Fecha', 'Cuartel', 'Huerto', 'Responsable', 'Estado')
        filas = [(x.fecha, x.cuartel, x.huerto, x.creada_por.username, 'Cerrada' if x.cerrada else 'Abierta') for x in planillas.order_by('-fecha', '-pk')]
    elif tipo == 'estructura':
        columnas = ('Trabajador', 'Huerto', 'Cuadrilla', 'Estado de huerto', 'Estado de cuadrilla')
        filas = [(x.nombre_completo, x.huerto.nombre if x.huerto else 'Sin asignación', x.cuadrilla.nombre if x.cuadrilla else 'Sin asignación', 'Activo' if x.huerto and x.huerto.activo else 'N/D', 'Activo' if x.cuadrilla and x.cuadrilla.activo else 'N/D') for x in trabajadores.order_by('primer_apellido', 'primer_nombre', 'pk')]
    elif tipo == 'inventario':
        columnas = ('Bodega', 'Producto', 'Cantidad confirmada', 'Estado')
        qs = ExistenciaInventario.objects.filter(inicializado=True).select_related('bodega', 'producto').order_by('producto__nombre')
        filas = [(x.bodega.nombre, x.producto.nombre, x.cantidad, 'Bajo' if x.cantidad <= x.producto.stock_minimo else 'Normal') for x in qs]
    elif tipo == 'precios':
        columnas = ('Variedad/fruta', 'Tipo', 'Unidad', 'Moneda', 'Valor', 'Desde', 'Hasta')
        qs = PrecioFrutaVigencia.objects.select_related('variedad').order_by('-desde', '-pk')
        actuales = PrecioFruta.objects.order_by('fruta', 'unidad_pago')
        filas = [(x.fruta, 'Vigente', x.unidad_pago, 'CLP', x.precio, 'Actual', 'Vigente') for x in actuales]
        filas += [(x.variedad.nombre, 'Vigencia histórica', x.unidad, x.moneda, x.valor, x.desde, x.hasta or 'Vigente') for x in qs]
    elif tipo == 'tareas':
        columnas = ('Tarea', 'Estado', 'Prioridad', 'Límite', 'Cuadrilla')
        filas = [(x.titulo, x.get_estado_display(), x.get_prioridad_display(), x.fecha_limite, x.cuadrilla.nombre) for x in tareas.order_by('fecha_limite', '-pk')]
    elif tipo == 'incidencias':
        columnas = ('Incidencia', 'Categoría', 'Prioridad', 'Estado', 'Cuadrilla')
        filas = [(x.titulo, x.get_categoria_display(), x.get_prioridad_display(), x.get_estado_display(), x.cuadrilla.nombre) for x in incidencias.order_by('-fecha_acontecimiento', '-pk')]
    else:
        columnas = ('Indicador', 'Valor', 'Unidad')
        filas = [('Trabajadores activos', datos['trabajadores_activos'], 'fichas'), ('Asistencia', datos['porcentaje_asistencia'] if datos['porcentaje_asistencia'] is not None else 'N/D', '% sobre registros con estado'), ('Capachos', datos['capachos'], 'EntregaCapacho'), ('Kilos', datos['kilos'], 'Cosecha'), ('Bines', datos['bins'], 'Cosecha'), ('Existencias', datos['existencia_confirmada'] if datos['existencia_confirmada'] is not None else 'N/D', 'saldos inicializados')]
    return columnas, filas


def _csv_response(titulo, columnas, filas, nombre):
    salida = StringIO()
    writer = csv.writer(salida)
    writer.writerow((titulo,))
    writer.writerow(columnas)
    for fila in filas:
        writer.writerow(("'" + str(valor) if isinstance(valor, str) and valor.startswith(('=', '+', '-', '@')) else valor for valor in fila))
    response = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{nombre}.csv"'
    return response


@never_cache
@roles_requeridos(GERENCIA)
@require_GET
def panel(request):
    _exigir_gerencia(request.user)
    try:
        datos = _dashboard(request.GET)
    except Http404:
        raise
    datos.update({'rol': GERENCIA, 'filtros': request.GET, 'reporte_tipos': REPORTES,
                  'reporte_url': 'gerencia_reportes', 'nombre_sesion': request.user.get_full_name() or request.user.username})
    return render(request, 'pagina/gerencia.html', datos)


REPORTES = {
    'resumen': 'Resumen ejecutivo', 'trabajadores': 'Trabajadores', 'asistencia': 'Asistencia',
    'produccion': 'Producción y cosechas', 'cosechas': 'Cosechas', 'planillas': 'Planillas', 'inventario': 'Bodega e inventario',
    'estructura': 'Huertos y cuadrillas',
    'precios': 'Análisis económico', 'tareas': 'Tareas', 'incidencias': 'Incidencias',
}


@never_cache
@roles_requeridos(GERENCIA)
@require_GET
def reportes(request):
    _exigir_gerencia(request.user)
    tipo = request.GET.get('reporte', 'resumen')
    if tipo not in REPORTES:
        raise Http404
    datos = _dashboard(request.GET)
    columnas, filas = _filas(tipo, request.GET, datos)
    if len(filas) > MAX_FILAS:
        return HttpResponse('La consulta supera el límite exportable.', status=400)
    formato = request.GET.get('formato')
    if formato:
        if formato not in FORMATOS:
            raise Http404
        registrar_accion_segura(request.user, 'exportar_reporte_gerencia', 'reportes_gerencia', nuevos={'reporte': tipo, 'formato': formato, 'registros': len(filas), 'desde': str(datos['desde']), 'hasta': str(datos['hasta'])})
        if formato == 'csv':
            response = _csv_response(REPORTES[tipo], columnas, filas, f'reporte_gerencia_{tipo}')
        else:
            response = exportar_tabla(REPORTES[tipo], columnas, filas, formato, f'reporte_gerencia_{tipo}', f'Período: {datos["desde"]} a {datos["hasta"]}')
        response['Cache-Control'] = 'private, no-store'
        return response
    pagina = Paginator(filas, 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/gerencia_reportes.html', {'rol': GERENCIA, 'reporte': tipo, 'reportes': REPORTES.items(), 'titulo_reporte': REPORTES[tipo], 'columnas': columnas, 'filas': pagina, 'datos': datos, 'filtros': request.GET})
