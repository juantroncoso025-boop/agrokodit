"""Reportes generales del Administrador, construidos sobre fuentes persistidas."""
import csv
import json
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .fechas import filtrar_datetime_por_fechas
from .models import (
    Asistencia, AuditoriaAccion, BodegaInventario, ContratoLaboral, Cosecha,
    Cuadrilla, DocumentoTrabajador, EntregaCapacho, ExistenciaInventario,
    HistorialAsignacion, HistorialPrecioFruta, IncidenciaLaboral, MovimientoInventario,
    Planilla, PrecioFruta, PrecioFrutaVigencia, ProductoInventario, RecepcionBodega,
    TarifaProduccion, TareaLaboral, Trabajador, TransferenciaResponsabilidad,
    VariedadManzana,
)
from .roles import ADMINISTRADOR, obtener_rol, puede


REPORTES = {
    'resumen': 'Resumen general', 'trabajadores': 'Trabajadores', 'asistencia': 'Asistencia',
    'cosechas': 'Cosechas', 'produccion': 'Producción', 'planillas': 'Planillas',
    'bodega': 'Bodega e inventario', 'estructura': 'Huertos y cuadrillas',
    'precios': 'Precios y tarifas', 'tareas': 'Tareas laborales', 'incidencias': 'Incidencias',
    'rrhh': 'Recursos Humanos', 'exportaciones': 'Historial de exportaciones',
}
FORMATOS = {'csv', 'xlsx', 'pdf'}
MAX_FILAS = 5000


def _exigir_admin(user):
    if not user.is_authenticated or not user.is_active or obtener_rol(user) != ADMINISTRADOR or not puede(user, 'pagina.consultar_reportes_generales'):
        raise PermissionDenied


def _rango(params):
    permitidos = {'reporte', 'formato', 'desde', 'hasta', 'periodo', 'trabajador', 'rut', 'huerto', 'cuadrilla', 'planillera', 'estado', 'categoria', 'prioridad', 'variedad', 'planilla', 'q', 'page'}
    if set(params) - permitidos or any(len(vals) != 1 for _, vals in params.lists()):
        raise Http404
    hoy = timezone.localdate()
    periodo = params.get('periodo', '')
    try:
        desde = date.fromisoformat(params['desde']) if params.get('desde') else hoy
        hasta = date.fromisoformat(params['hasta']) if params.get('hasta') else hoy
    except ValueError:
        raise Http404
    if periodo == 'dia': desde = hasta = hoy
    elif periodo == 'semana': desde, hasta = hoy - timedelta(days=hoy.weekday()), hoy
    elif periodo == 'mes': desde, hasta = hoy.replace(day=1), hoy
    elif periodo not in ('', 'dia', 'semana', 'mes'):
        raise Http404
    if desde > hasta or (hasta - desde).days > 366:
        raise Http404
    return desde, hasta


def _trabajador_filter(qs, params, relation='trabajador'):
    if params.get('trabajador'):
        try: qs = qs.filter(**{relation + '_id': int(params['trabajador'])})
        except ValueError: raise Http404
    if params.get('rut'):
        qs = qs.filter(**{relation + '__rut__iexact': params['rut'].strip()})
    if params.get('q'):
        q = params['q'].strip()
        qs = qs.filter(Q(**{relation + '__primer_nombre__icontains': q}) | Q(**{relation + '__primer_apellido__icontains': q}) | Q(**{relation + '__rut__icontains': q}))
    return qs


def _filtrar(qs, params):
    if params.get('huerto'):
        qs = qs.filter(Q(huerto__nombre__icontains=params['huerto']) | Q(huerto__codigo__icontains=params['huerto']))
    if params.get('cuadrilla'):
        try: qs = qs.filter(cuadrilla_id=int(params['cuadrilla']))
        except ValueError: raise Http404
    return qs


def _datos(tipo, params, desde, hasta):
    """Returns (columns, rows, indicators, chart, formula_notes)."""
    indicadores = []
    chart = {'labels': [], 'values': []}
    if tipo == 'trabajadores':
        qs = Trabajador.objects.select_related('usuario', 'huerto', 'cuadrilla', 'planillera').order_by('primer_apellido', 'primer_nombre', 'pk')
        if params.get('estado') in ('activo', 'inactivo'): qs = qs.filter(activo=params['estado'] == 'activo')
        if params.get('q'): qs = qs.filter(Q(primer_nombre__icontains=params['q']) | Q(primer_apellido__icontains=params['q']) | Q(rut__icontains=params['q']))
        rows = [(x.nombre_completo, x.rut, x.get_rol_laboral_display(), getattr(x.huerto, 'nombre', '') or 'Sin asignación', getattr(x.cuadrilla, 'nombre', '') or 'Sin asignación', getattr(x.planillera, 'username', '') or 'Sin planillera', 'Activo' if x.activo else 'Inactivo', 'Sí' if x.usuario_id else 'No') for x in qs[:MAX_FILAS + 1]]
        cols = ('Trabajador', 'RUT', 'Cargo laboral', 'Huerto', 'Cuadrilla', 'Planillera', 'Estado laboral', 'Cuenta vinculada')
        indicadores = [('Total', Trabajador.objects.count(), 'fichas'), ('Activos', Trabajador.objects.filter(activo=True).count(), 'fichas'), ('Sin asignación', Trabajador.objects.filter(activo=True, cuadrilla__isnull=True).count(), 'fichas')]
        chart = {'labels': ['Activos', 'Inactivos'], 'values': [Trabajador.objects.filter(activo=True).count(), Trabajador.objects.filter(activo=False).count()]}
    elif tipo in ('asistencia',):
        qs = Asistencia.objects.select_related('trabajador').filter(fecha__range=(desde, hasta)).order_by('-fecha', 'trabajador__primer_apellido', 'pk')
        qs = _trabajador_filter(qs, params)
        rows = [(x.fecha, x.trabajador.nombre_completo, x.trabajador.rut, x.get_estado_display(), x.origen, x.entrada or '', x.salida or '', x.horas_trabajadas or 'N/D', 'Validada' if x.validada else 'Pendiente') for x in qs[:MAX_FILAS + 1]]
        cols = ('Fecha', 'Trabajador', 'RUT', 'Estado', 'Origen', 'Entrada', 'Salida', 'Horas acreditadas', 'Validación')
        indicadores = [('Registros', qs.count(), 'asistencias'), ('Presentes', qs.filter(estado='presente').count(), 'registros'), ('Retrasos', qs.filter(estado='atrasado').count(), 'registros'), ('Ausencias registradas', qs.filter(estado='ausente').count(), 'registros'), ('Sin registro', 'N/D', 'denominador de jornada no acreditado')]
        chart = {'labels': ['Presente', 'Atrasado', 'Ausente', 'Permiso'], 'values': [qs.filter(estado=x).count() for x in ('presente', 'atrasado', 'ausente', 'permiso')]}
    elif tipo in ('cosechas', 'produccion'):
        qs = Cosecha.objects.select_related('trabajador', 'planilla', 'variedad').filter(planilla__fecha__range=(desde, hasta)).order_by('-planilla__fecha', '-pk')
        qs = _trabajador_filter(qs, params)
        rows = [(x.planilla.fecha, x.trabajador.nombre_completo, x.trabajador.rut, x.variedad.nombre if x.variedad else x.fruta, x.kilos, x.bins, x.cajas, x.planilla.cuartel, x.estado) for x in qs[:MAX_FILAS + 1]]
        cols = ('Fecha', 'Trabajador', 'RUT', 'Variedad', 'Kilos', 'Bines', 'Cajas', 'Planilla', 'Estado')
        kilos = (qs.aggregate(v=Sum('kilos'))['v'] or Decimal('0')).quantize(Decimal('0.01'))
        capachos = filtrar_datetime_por_fechas(EntregaCapacho.objects.all(), 'registrada_en', desde, hasta)
        indicadores = [('Kilos', kilos, 'kg; fuente Cosecha'), ('Bines', qs.aggregate(v=Sum('bins'))['v'] or 0, 'bines; fuente Cosecha'), ('Capachos', capachos.aggregate(v=Sum('cantidad'))['v'] or 0, 'unidades físicas; fuente EntregaCapacho')]
        chart = {'labels': ['Kilos', 'Bines'], 'values': [str(kilos), qs.aggregate(v=Sum('bins'))['v'] or 0]}
    elif tipo == 'planillas':
        qs = Planilla.objects.filter(fecha__range=(desde, hasta)).select_related('creada_por').prefetch_related('trabajadores').order_by('-fecha', '-pk')
        rows = [(x.fecha, x.cuartel, x.huerto, x.creada_por.username, 'Cerrada' if x.cerrada else 'Abierta', x.trabajadores.count(), x.cosechas.count(), x.entregas_capachos.count()) for x in qs[:MAX_FILAS + 1]]
        cols = ('Fecha', 'Cuartel', 'Huerto', 'Planillera/cuenta', 'Estado', 'Trabajadores', 'Cosechas', 'Entregas capacho')
        indicadores = [('Abiertas', qs.filter(cerrada=False).count(), 'planillas'), ('Cerradas', qs.filter(cerrada=True).count(), 'planillas')]
        chart = {'labels': ['Abiertas', 'Cerradas'], 'values': [qs.filter(cerrada=False).count(), qs.filter(cerrada=True).count()]}
    elif tipo == 'bodega':
        qs = ExistenciaInventario.objects.filter(inicializado=True).select_related('producto', 'bodega', 'producto__unidad').order_by('producto__nombre')
        rows = [(x.bodega.nombre, x.producto.codigo, x.producto.nombre, x.producto.unidad.nombre, x.cantidad, 'Bajo' if x.cantidad <= x.producto.stock_minimo else 'Normal') for x in qs[:MAX_FILAS + 1]]
        cols = ('Bodega', 'Código', 'Producto', 'Unidad', 'Cantidad confirmada', 'Estado')
        indicadores = [('Existencias confirmadas', qs.count(), 'saldos inicializados; no incluye recepciones históricas'), ('Inventario sin inicializar', ExistenciaInventario.objects.filter(inicializado=False).count(), 'saldos')]
        chart = {'labels': ['Inicializado', 'No inicializado'], 'values': [qs.count(), ExistenciaInventario.objects.filter(inicializado=False).count()]}
    elif tipo == 'estructura':
        qs = Trabajador.objects.select_related('huerto', 'cuadrilla').order_by('primer_apellido', 'primer_nombre')
        rows = [(x.nombre_completo, x.huerto.nombre if x.huerto else 'Sin asignación', x.cuadrilla.nombre if x.cuadrilla else 'Sin asignación', x.cuadrilla.responsable.username if x.cuadrilla and x.cuadrilla.responsable else 'Sin responsable') for x in qs[:MAX_FILAS + 1]]
        cols = ('Trabajador', 'Huerto actual', 'Cuadrilla actual', 'Responsable actual')
        indicadores = [('Huertos activos', qs.filter(huerto__activo=True).values('huerto_id').distinct().count(), 'huertos'), ('Cuadrillas activas', qs.filter(cuadrilla__activo=True).values('cuadrilla_id').distinct().count(), 'cuadrillas'), ('Sin asignación', qs.filter(cuadrilla__isnull=True).count(), 'fichas')]
        chart = {'labels': ['Asignados', 'Sin asignación'], 'values': [qs.filter(cuadrilla__isnull=False).count(), qs.filter(cuadrilla__isnull=True).count()]}
    elif tipo == 'precios':
        qs = PrecioFrutaVigencia.objects.select_related('variedad', 'responsable').order_by('-desde', '-pk')
        rows = [(x.variedad.nombre if x.variedad else '', x.unidad, x.moneda, x.valor, x.desde, x.hasta or '', x.responsable.username) for x in qs[:MAX_FILAS + 1]]
        cols = ('Variedad', 'Unidad', 'Moneda', 'Valor configurado', 'Desde', 'Hasta', 'Responsable')
        indicadores = [('Vigencias', qs.count(), 'registros; no son remuneraciones pagadas'), ('Historial de precios', HistorialPrecioFruta.objects.count(), 'versiones')]
        chart = {'labels': ['Vigentes', 'Históricos'], 'values': [qs.count(), HistorialPrecioFruta.objects.count()]}
    elif tipo == 'tareas':
        qs = TareaLaboral.objects.select_related('cuadrilla', 'jefe_responsable').filter(fecha_limite__range=(desde, hasta)).order_by('fecha_limite', '-pk')
        rows = [(x.titulo, x.estado, x.prioridad, x.fecha_limite, x.cuadrilla.nombre, x.jefe_responsable.username, 'Sí' if x.estado == 'completada' and x.fecha_finalizacion_real and x.fecha_finalizacion_real.date() <= x.fecha_limite else 'N/D') for x in qs[:MAX_FILAS + 1]]
        cols = ('Tarea', 'Estado', 'Prioridad', 'Límite', 'Cuadrilla', 'Responsable', 'Dentro del plazo')
        indicadores = [('Pendientes', qs.filter(estado='pendiente').count(), 'tareas'), ('Completadas', qs.filter(estado='completada').count(), 'tareas'), ('Cumplimiento', 'N/D', 'denominador documentado solo con tareas finalizadas')]
        chart = {'labels': ['Pendientes', 'En progreso', 'Completadas', 'Canceladas'], 'values': [qs.filter(estado=x).count() for x in ('pendiente', 'en_progreso', 'completada', 'cancelada')]}
    elif tipo == 'incidencias':
        qs = filtrar_datetime_por_fechas(
            IncidenciaLaboral.objects.select_related('cuadrilla', 'jefe_responsable'),
            'fecha_acontecimiento', desde, hasta,
        ).order_by('-fecha_acontecimiento', '-pk')
        rows = [(x.titulo, x.categoria, x.prioridad, x.estado, x.cuadrilla.nombre, x.jefe_responsable.username, (x.fecha_resolucion - x.fecha_registro).total_seconds() / 3600 if x.fecha_resolucion else 'N/D') for x in qs[:MAX_FILAS + 1]]
        cols = ('Incidencia', 'Categoría', 'Prioridad', 'Estado', 'Cuadrilla', 'Responsable', 'Horas resolución')
        indicadores = [('Abiertas', qs.filter(estado__in=('pendiente', 'en_revision')).count(), 'incidencias'), ('Urgentes', qs.filter(prioridad='urgente', estado__in=('pendiente', 'en_revision')).count(), 'incidencias')]
        chart = {'labels': ['Pendientes', 'En revisión', 'Resueltas', 'Canceladas'], 'values': [qs.filter(estado=x).count() for x in ('pendiente', 'en_revision', 'resuelta', 'cancelada')]}
    elif tipo == 'rrhh':
        trabajadores = Trabajador.objects.all()
        rows = [('Contratos vigentes', ContratoLaboral.objects.filter(estado='vigente').count()), ('Contratos próximos', ContratoLaboral.objects.filter(estado='proximo').count()), ('Trabajadores sin contrato vigente', trabajadores.exclude(pk__in=ContratoLaboral.objects.filter(estado='vigente').values('trabajador_id')).count()), ('Documentos registrados', DocumentoTrabajador.objects.count())]
        cols = ('Indicador RR. HH.', 'Cantidad')
        indicadores = [('Contratos vigentes', ContratoLaboral.objects.filter(estado='vigente').count(), 'contratos'), ('Documentos registrados', DocumentoTrabajador.objects.count(), 'documentos; sin contenido privado')]
        chart = {'labels': [x[0] for x in rows], 'values': [x[1] for x in rows]}
    elif tipo == 'exportaciones':
        qs = AuditoriaAccion.objects.filter(modulo='reportes_generales').select_related('usuario').order_by('-fecha', '-pk')
        rows = [(x.fecha, x.usuario.username, x.accion, x.valores_nuevos.get('reporte', ''), x.valores_nuevos.get('formato', ''), x.valores_nuevos.get('registros', 0)) for x in qs[:MAX_FILAS + 1]]
        cols = ('Fecha', 'Usuario', 'Acción', 'Reporte', 'Formato', 'Registros')
        indicadores = [('Exportaciones auditadas', qs.count(), 'eventos; contenido no almacenado')]
        chart = {'labels': ['Exportaciones'], 'values': [qs.count()]}
    else:
        cols = ('Indicador', 'Valor', 'Fuente/unidad'); rows = [(k, v, u) for k, v, u in _resumen(desde, hasta)]; indicadores = rows; chart = {'labels': [x[0] for x in rows], 'values': [str(x[1]) for x in rows]}
    return cols, rows, indicadores, chart


def _resumen(desde, hasta):
    asist = Asistencia.objects.filter(fecha__range=(desde, hasta))
    return [
        ('Trabajadores activos', Trabajador.objects.filter(activo=True).count(), 'fichas; período no aplica'),
        ('Trabajadores inactivos', Trabajador.objects.filter(activo=False).count(), 'fichas; período no aplica'),
        ('Asistencia efectiva', asist.filter(estado__in=('presente', 'atrasado')).count(), 'registros de Asistencia'),
        ('Ausencias registradas', asist.filter(estado='ausente').count(), 'registros; no incluye sin registro'),
        ('Retrasos', asist.filter(estado='atrasado').count(), 'registros'),
        ('Capachos', filtrar_datetime_por_fechas(EntregaCapacho.objects.all(), 'registrada_en', desde, hasta).aggregate(v=Sum('cantidad'))['v'] or 0, 'unidades; EntregaCapacho'),
        ('Kilos', (Cosecha.objects.filter(planilla__fecha__range=(desde, hasta)).aggregate(v=Sum('kilos'))['v'] or Decimal('0')).quantize(Decimal('0.01')), 'kg; Cosecha'),
        ('Bines', Cosecha.objects.filter(planilla__fecha__range=(desde, hasta)).aggregate(v=Sum('bins'))['v'] or 0, 'bines; Cosecha'),
        ('Planillas abiertas', Planilla.objects.filter(cerrada=False).count(), 'planillas'),
        ('Planillas cerradas', Planilla.objects.filter(cerrada=True).count(), 'planillas'),
        ('Recepciones confirmadas', filtrar_datetime_por_fechas(RecepcionBodega.objects.filter(estado='recibido'), 'fecha', desde, hasta).count(), 'recepciones'),
        ('Existencias confirmadas', ExistenciaInventario.objects.filter(inicializado=True).count(), 'saldos; sin stock ficticio'),
        ('Tareas pendientes', TareaLaboral.objects.filter(estado='pendiente').count(), 'tareas'),
        ('Incidencias abiertas', IncidenciaLaboral.objects.filter(estado__in=('pendiente', 'en_revision')).count(), 'incidencias'),
    ]


def _csv_response(title, columns, rows, filename):
    out = StringIO(); writer = csv.writer(out); writer.writerow(columns)
    for row in rows:
        safe = []
        for value in row:
            text = '' if value is None else str(value)
            safe.append("'" + text if text.startswith(('=', '+', '-', '@')) else value)
        writer.writerow(safe)
    response = HttpResponse('\ufeff' + out.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}.csv"'
    return response


@never_cache
@require_GET
def panel(request):
    _exigir_admin(request.user)
    tipo = request.GET.get('reporte', 'resumen')
    if tipo not in REPORTES: raise Http404
    desde, hasta = _rango(request.GET)
    cols, rows, indicadores, chart = _datos(tipo, request.GET, desde, hasta)
    if len(rows) > MAX_FILAS: return render(request, 'pagina/administrador_reportes_generales.html', {'error': 'El resultado supera 5.000 registros; aplica filtros más específicos.', 'reportes': REPORTES.items(), 'reporte': tipo})
    pagina = Paginator(rows, 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/administrador_reportes_generales.html', {'reportes': REPORTES.items(), 'reporte': tipo, 'titulo_reporte': REPORTES[tipo], 'columnas': cols, 'filas': pagina, 'pagina': pagina, 'indicadores': indicadores, 'chart_json': json.dumps(chart, default=str), 'desde': desde, 'hasta': hasta, 'filtros': request.GET})


@never_cache
@require_GET
def exportar(request):
    _exigir_admin(request.user)
    tipo = request.GET.get('reporte', 'resumen'); formato = request.GET.get('formato', 'csv')
    if tipo not in REPORTES or formato not in FORMATOS: raise Http404
    desde, hasta = _rango(request.GET); cols, rows, _, _ = _datos(tipo, request.GET, desde, hasta)
    if len(rows) > MAX_FILAS: return HttpResponse('El resultado supera el límite exportable; aplica filtros más específicos.', status=400)
    filtros = f'Período: {desde} a {hasta}; reporte: {REPORTES[tipo]}'
    if formato == 'csv': response = _csv_response(REPORTES[tipo], cols, rows, f'reporte_general_{tipo}')
    else: response = exportar_tabla(REPORTES[tipo], cols, rows, formato, f'reporte_general_{tipo}', filtros)
    registrar_accion_segura(request.user, 'exportar_reporte_general', 'reportes_generales', nuevos={'reporte': tipo, 'formato': formato, 'desde': str(desde), 'hasta': str(hasta), 'registros': len(rows)})
    response['Cache-Control'] = 'private, no-store'
    return response
