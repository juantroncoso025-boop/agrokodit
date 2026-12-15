"""Consulta y analisis productivo del Administrador.

Este modulo no registra capachos ni llama a los flujos de produccion u offline.
Las fuentes permanecen separadas: EntregaCapacho para capachos y Cosecha para
kilos/bines. Las horas solo se toman de Asistencia con entrada y salida reales.
"""
import csv
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import StringIO

from django import forms
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .fechas import filtrar_datetime_por_fechas
from .models import (Asistencia, Cosecha, Cuadrilla, EntregaCapacho,
                     HistorialCosecha, Huerto, Planilla, Trabajador,
                     VariedadManzana)
from .roles import ADMINISTRADOR, obtener_rol, puede
from .transacciones import transaction


def _exigir_admin(usuario, permiso='pagina.view_cosecha'):
    if obtener_rol(usuario) != ADMINISTRADOR or not puede(usuario, permiso):
        raise PermissionDenied


class FiltroProduccionForm(forms.Form):
    periodo = forms.ChoiceField(required=False, choices=(('', 'Intervalo'), ('dia', 'Día'), ('semana', 'Semana'), ('mes', 'Mes')))
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    trabajador = forms.ModelChoiceField(required=False, queryset=Trabajador.objects.none())
    rut = forms.CharField(required=False, max_length=20)
    buscar = forms.CharField(required=False, max_length=120, label='Nombre o apellido')
    huerto = forms.CharField(required=False, max_length=120)
    cuadrilla = forms.ModelChoiceField(required=False, queryset=Cuadrilla.objects.none())
    planillera = forms.CharField(required=False, max_length=120)
    variedad = forms.ModelChoiceField(required=False, queryset=VariedadManzana.objects.all())
    planilla = forms.CharField(required=False, max_length=80)
    estado_planilla = forms.ChoiceField(required=False, choices=(('', 'Todas'), ('abierta', 'Abiertas'), ('cerrada', 'Cerradas')))
    origen = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('manual', 'Manual'), ('qr', 'QR')))
    estado_laboral = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('activo', 'Activo'), ('inactivo', 'Inactivo')))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = Trabajador.objects.order_by('primer_apellido', 'primer_nombre')
        self.fields['cuadrilla'].queryset = Cuadrilla.objects.order_by('nombre')

    def clean(self):
        datos = super().clean()
        if datos.get('desde') and datos.get('hasta') and datos['desde'] > datos['hasta']:
            raise forms.ValidationError('El inicio no puede ser posterior al término.')
        return datos


def _fechas(datos):
    hoy = timezone.localdate()
    referencia = datos.get('hasta') or datos.get('desde') or hoy
    if datos.get('periodo') == 'dia':
        return referencia, referencia
    if datos.get('periodo') == 'semana':
        inicio = referencia - timedelta(days=referencia.weekday())
        return inicio, inicio + timedelta(days=6)
    if datos.get('periodo') == 'mes':
        inicio = referencia.replace(day=1)
        siguiente = (inicio.replace(day=28) + timedelta(days=4)).replace(day=1)
        return inicio, siguiente - timedelta(days=1)
    return datos.get('desde') or hoy, datos.get('hasta') or datos.get('desde') or hoy


def _periodo_anterior(desde, hasta):
    dias = (hasta - desde).days + 1
    anterior_hasta = desde - timedelta(days=1)
    return anterior_hasta - timedelta(days=dias - 1), anterior_hasta


def _query(datos, desde, hasta):
    qs = Cosecha.objects.select_related('trabajador', 'trabajador__cuadrilla', 'planilla', 'variedad', 'registrada_por').filter(planilla__fecha__range=(desde, hasta))
    if datos.get('trabajador'):
        qs = qs.filter(trabajador=datos['trabajador'])
    if datos.get('rut'):
        qs = qs.filter(trabajador__rut__icontains=datos['rut'].strip())
    if datos.get('buscar'):
        texto = datos['buscar'].strip()
        qs = qs.filter(Q(trabajador__primer_nombre__icontains=texto) | Q(trabajador__segundo_nombre__icontains=texto) | Q(trabajador__primer_apellido__icontains=texto) | Q(trabajador__segundo_apellido__icontains=texto))
    if datos.get('huerto'):
        texto = datos['huerto'].strip()
        qs = qs.filter(Q(huerto__icontains=texto) | Q(planilla__huerto__icontains=texto))
    if datos.get('cuadrilla'):
        qs = qs.filter(trabajador__cuadrilla=datos['cuadrilla'])
    if datos.get('planillera'):
        qs = qs.filter(planilla__creada_por__username__icontains=datos['planillera'].strip())
    if datos.get('variedad'):
        qs = qs.filter(variedad=datos['variedad'])
    if datos.get('planilla'):
        try:
            qs = qs.filter(planilla_id=datos['planilla'])
        except (TypeError, ValueError):
            return qs.none()
    if datos.get('estado_planilla') == 'abierta':
        qs = qs.filter(planilla__cerrada=False)
    elif datos.get('estado_planilla') == 'cerrada':
        qs = qs.filter(planilla__cerrada=True)
    if datos.get('origen'):
        qs = qs.filter(origen=datos['origen'])
    if datos.get('estado_laboral'):
        qs = qs.filter(trabajador__activo=datos['estado_laboral'] == 'activo')
    return qs.order_by('planilla__fecha', 'trabajador__primer_apellido', 'pk')


def _capachos(registros, desde, hasta):
    return filtrar_datetime_por_fechas(
        EntregaCapacho.objects.select_related('trabajador', 'planilla').filter(
            planilla__cosechas__in=registros,
        ).distinct(),
        'registrada_en', desde, hasta,
    )


def _horas(registros):
    fechas = registros.values_list('planilla__fecha', flat=True).distinct()
    trabajadores = registros.values_list('trabajador_id', flat=True).distinct()
    asistencias = Asistencia.objects.filter(trabajador_id__in=trabajadores, fecha__in=fechas).select_related('trabajador')
    return {(a.trabajador_id, a.fecha): a.horas_trabajadas for a in asistencias if a.horas_trabajadas and a.horas_trabajadas > 0}


def _resumen(registros, capachos, horas):
    kilos = _suma_mongodb_compatible(registros, 'kilos', Decimal('0.00'))
    bins = _suma_mongodb_compatible(registros, 'bins', 0)
    trabajadores = registros.values_list('trabajador_id', flat=True).distinct()
    jornadas = registros.values('planilla__fecha').distinct().count()
    horas_total = sum((valor for valor in horas.values()), Decimal('0.00'))
    capachos_total = _suma_mongodb_compatible(capachos, 'cantidad', 0)
    personas = len(set(trabajadores))
    promedio = lambda valor: (Decimal(valor) / Decimal(personas)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if personas else None
    return {
        'capachos': capachos_total, 'kilos': kilos, 'bins': bins,
        'trabajadores': personas, 'huertos': registros.values('huerto', 'planilla__huerto').distinct().count(),
        'cuadrillas': registros.values('trabajador__cuadrilla_id').exclude(trabajador__cuadrilla_id=None).distinct().count(),
        'planilleras': registros.values('planilla__creada_por_id').distinct().count(),
        'variedades': registros.values('variedad_id').exclude(variedad_id=None).distinct().count(),
        'jornadas': jornadas, 'promedio_capachos': promedio(capachos_total),
        'promedio_kilos': promedio(kilos), 'promedio_bins': promedio(bins),
        'promedio_jornada': (kilos / Decimal(jornadas)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if jornadas else None,
        'horas': horas_total, 'cobertura_horas': len(horas),
        'capachos_hora': (Decimal(capachos_total) / horas_total).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if horas_total else None,
        'kilos_hora': (kilos / horas_total).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if horas_total else None,
        'bins_hora': (Decimal(bins) / horas_total).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if horas_total else None,
    }


def _suma_mongodb_compatible(queryset, campo, vacio):
    """Devuelve una suma sin asumir una clave inexistente en MongoDB vacío.

    django-mongodb-backend 5.2.4 puede omitir el alias cuando el pipeline
    agregado no contiene documentos; SQLite devuelve el alias con ``None``.
    La existencia se comprueba solo en el caso ambiguo, de modo que un
    resultado no vacío sin alias siga siendo un error visible.
    """
    resultado = queryset.aggregate(valor=Sum(campo))
    if 'valor' in resultado:
        return vacio if resultado['valor'] is None else resultado['valor']
    if not queryset.exists():
        return vacio
    raise RuntimeError(f'La agregación de {campo} no devolvió el alias esperado.')


def _comparar(actual, anterior):
    datos = {}
    for campo in ('capachos', 'kilos', 'bins'):
        valor, previo = actual[campo], anterior[campo]
        diferencia = valor - previo
        datos[campo] = {'actual': valor, 'anterior': previo, 'diferencia': diferencia,
                        'porcentaje': (diferencia * Decimal('100') / previo).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if previo else None}
    return datos


@never_cache
@require_GET
def panel(request):
    _exigir_admin(request.user)
    formulario = FiltroProduccionForm(request.GET or None)
    if request.GET and not formulario.is_valid():
        return render(request, 'pagina/administrador_produccion.html', {'formulario': formulario, 'error_filtros': True})
    datos = formulario.cleaned_data if formulario.is_bound else {}
    desde, hasta = _fechas(datos)
    if desde > hasta or (hasta - desde).days > 366 or desde > timezone.localdate():
        raise Http404('El intervalo solicitado no es válido.')
    registros = _query(datos, desde, hasta)
    capachos = _capachos(registros, desde, hasta)
    resumen = _resumen(registros, capachos, _horas(registros))
    anterior_desde, anterior_hasta = _periodo_anterior(desde, hasta)
    anterior_registros = _query({}, anterior_desde, anterior_hasta)
    anterior = _resumen(anterior_registros, _capachos(anterior_registros, anterior_desde, anterior_hasta), _horas(anterior_registros))
    filas = []
    for fila in registros.values('planilla__fecha').annotate(kilos=Sum('kilos'), bins=Sum('bins')).order_by('planilla__fecha'):
        filas.append(fila)
    parametros = request.GET.copy(); parametros.pop('page', None)
    contexto = dict(formulario=formulario, desde=desde, hasta=hasta, resumen=resumen, comparacion=_comparar(resumen, anterior),
                    pagina=Paginator(registros, 50).get_page(request.GET.get('page')), capachos=capachos[:50],
                    produccion_por_dia=filas, parametros=parametros.urlencode(), url_panel=reverse('panel_administrador'))
    return render(request, 'pagina/administrador_produccion_f7.html', contexto)


@never_cache
@require_GET
def trabajador(request, pk):
    _exigir_admin(request.user)
    objeto = get_object_or_404(Trabajador.objects.select_related('cuadrilla', 'huerto'), pk=pk)
    registros = Cosecha.objects.select_related('planilla', 'variedad').filter(trabajador=objeto).order_by('-planilla__fecha', '-pk')
    capachos = _suma_mongodb_compatible(EntregaCapacho.objects.filter(trabajador=objeto), 'cantidad', 0)
    horas = _horas(registros)
    resumen = _resumen(registros, EntregaCapacho.objects.filter(trabajador=objeto), horas)
    return render(request, 'pagina/administrador_produccion_trabajador_f7.html', dict(trabajador=objeto, resumen=resumen,
        registros=Paginator(registros, 50).get_page(request.GET.get('page')), historial=HistorialCosecha.objects.filter(cosecha__trabajador=objeto).select_related('responsable'), capachos=capachos))


@never_cache
@require_GET
def reporte(request):
    _exigir_admin(request.user, 'pagina.reporte_produccion')
    formulario = FiltroProduccionForm(request.GET or None)
    if not formulario.is_valid():
        raise Http404('Filtros no válidos.')
    datos = formulario.cleaned_data
    desde, hasta = _fechas(datos)
    if (hasta - desde).days > 366:
        raise PermissionDenied('El intervalo de exportación es demasiado amplio.')
    registros = _query(datos, desde, hasta)
    filas = list(registros[:5001])
    if len(filas) > 5000:
        raise PermissionDenied('El límite de exportación es 5000 registros.')
    columnas = ('Trabajador', 'RUT', 'Fecha', 'Planilla', 'Huerto', 'Cuadrilla', 'Variedad', 'Cajas', 'Bines', 'Kilos', 'Origen', 'Estado')
    valores = [(c.trabajador.nombre_completo, c.trabajador.rut, c.planilla.fecha, c.planilla.cuartel,
                c.huerto or c.planilla.huerto, c.trabajador.cuadrilla.nombre if c.trabajador.cuadrilla else 'Sin atribución acreditada',
                c.variedad.nombre if c.variedad else c.fruta, c.cajas, c.bins, c.kilos, c.get_origen_display(), c.get_estado_display()) for c in filas]
    formato = request.GET.get('formato', 'csv')
    filtro = f'Período: {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}'
    if formato in ('pdf', 'xlsx'):
        respuesta = exportar_tabla('Reporte administrativo de producción', columnas, valores, formato, 'produccion_administrador', filtro)
    elif formato == 'csv':
        salida = StringIO(newline=''); escritor = csv.writer(salida); escritor.writerow(('Reporte administrativo de producción',)); escritor.writerow((filtro,)); escritor.writerow(columnas)
        for fila in valores:
            escritor.writerow([("'" + str(valor) if str(valor).lstrip().startswith(('=', '+', '-', '@')) else valor) for valor in fila])
        respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="produccion_administrador.csv"'
    else:
        raise Http404('Formato no disponible.')
    with transaction.atomic():
        registrar_accion_segura(request.user, 'exportar_produccion_admin', 'produccion', None,
                                nuevos={'desde': str(desde), 'hasta': str(hasta), 'cantidad': len(filas), 'formato': formato})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta
