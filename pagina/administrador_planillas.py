"""Consulta administrativa de planillas y control seguro de cierre.

Este módulo es deliberadamente de consulta. El cierre desde Administración queda
bloqueado mientras no exista evidencia servidor-side de que no hay operaciones
offline pendientes en el dispositivo de la Planillera. El cierre operativo sigue
siendo el servicio existente de ``planillero_cosechas``.
"""
import csv
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django import forms
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .models import (Cosecha, EntregaCapacho, OperacionOffline, Planilla,
                     RecepcionBodega, Trabajador, VariedadManzana)
from .roles import ADMINISTRADOR, obtener_rol, puede
from .transacciones import transaction


def _exigir_admin(usuario, permiso='pagina.view_planilla'):
    if obtener_rol(usuario) != ADMINISTRADOR or not puede(usuario, permiso):
        raise PermissionDenied


class FiltroPlanillaForm(forms.Form):
    periodo = forms.ChoiceField(required=False, choices=(('', 'Intervalo'), ('dia', 'Día'), ('semana', 'Semana'), ('mes', 'Mes')))
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    planilla = forms.CharField(required=False, max_length=80)
    estado = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('abierta', 'Abiertas'), ('cerrada', 'Cerradas')))
    huerto = forms.CharField(required=False, max_length=120)
    cuadrilla = forms.CharField(required=False, max_length=120)
    planillera = forms.CharField(required=False, max_length=120)
    trabajador = forms.CharField(required=False, max_length=120)
    rut = forms.CharField(required=False, max_length=20)
    variedad = forms.ModelChoiceField(required=False, queryset=VariedadManzana.objects.all())
    inconsistencias = forms.ChoiceField(required=False, choices=(('', 'Todas'), ('si', 'Con inconsistencias')))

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


def _tiene_inconsistencia(planilla):
    asociados = set(planilla.trabajadores.values_list('pk', flat=True))
    cosechas = list(planilla.cosechas.values('trabajador_id', 'cajas', 'bins', 'kilos'))
    entregas = list(planilla.entregas_capachos.values('trabajador_id', 'cosecha_id', 'cantidad'))
    if any(row['trabajador_id'] not in asociados for row in cosechas + entregas):
        return True
    if any(row['cosecha_id'] is None for row in entregas):
        return True
    if any((row['cajas'] or 0) == 0 and (row['bins'] or 0) == 0 and (row['kilos'] or Decimal('0')) == 0 for row in cosechas):
        return True
    if planilla.jornada_finalizada_en and planilla.jornada_finalizada_en < planilla.jornada_iniciada_en:
        return True
    return False


def _query(datos):
    desde, hasta = _fechas(datos)
    if desde > hasta or (hasta - desde).days > 366 or desde > timezone.localdate():
        raise Http404('El intervalo solicitado no es válido.')
    qs = Planilla.objects.select_related('creada_por').prefetch_related('trabajadores').filter(fecha__range=(desde, hasta))
    if datos.get('planilla'):
        try:
            qs = qs.filter(pk=int(datos['planilla']))
        except (ValueError, TypeError):
            return desde, hasta, qs.none()
    if datos.get('estado') == 'abierta':
        qs = qs.filter(cerrada=False)
    elif datos.get('estado') == 'cerrada':
        qs = qs.filter(cerrada=True)
    if datos.get('huerto'):
        qs = qs.filter(huerto__icontains=datos['huerto'].strip())
    if datos.get('cuadrilla'):
        qs = qs.filter(Q(trabajadores__cuadrilla__nombre__icontains=datos['cuadrilla'].strip()) | Q(cosechas__trabajador__cuadrilla__nombre__icontains=datos['cuadrilla'].strip()))
    if datos.get('planillera'):
        qs = qs.filter(Q(creada_por__username__icontains=datos['planillera'].strip()) | Q(creada_por__first_name__icontains=datos['planillera'].strip()) | Q(creada_por__last_name__icontains=datos['planillera'].strip()))
    if datos.get('trabajador'):
        texto = datos['trabajador'].strip()
        qs = qs.filter(Q(trabajadores__primer_nombre__icontains=texto) | Q(trabajadores__primer_apellido__icontains=texto) | Q(cosechas__trabajador__primer_nombre__icontains=texto) | Q(cosechas__trabajador__primer_apellido__icontains=texto))
    if datos.get('rut'):
        qs = qs.filter(Q(trabajadores__rut__icontains=datos['rut'].strip()) | Q(cosechas__trabajador__rut__icontains=datos['rut'].strip()))
    if datos.get('variedad'):
        qs = qs.filter(cosechas__variedad=datos['variedad'])
    qs = qs.distinct().order_by('-fecha', '-pk')
    if datos.get('inconsistencias') == 'si':
        qs = [planilla for planilla in qs if _tiene_inconsistencia(planilla)]
    return desde, hasta, qs


def _contexto(**extra):
    datos = {'rol': ADMINISTRADOR, 'url_panel': reverse('panel_administrador')}
    datos.update(extra)
    return datos


def _resumen(planillas):
    ids = [p.pk for p in planillas] if isinstance(planillas, list) else list(planillas.values_list('pk', flat=True))
    cosechas = Cosecha.objects.filter(planilla_id__in=ids)
    entregas = EntregaCapacho.objects.filter(planilla_id__in=ids)
    return {
        'total': len(ids),
        'abiertas': sum(not p.cerrada for p in planillas) if isinstance(planillas, list) else planillas.filter(cerrada=False).count(),
        'cerradas': sum(p.cerrada for p in planillas) if isinstance(planillas, list) else planillas.filter(cerrada=True).count(),
        'inconsistencias': sum(_tiene_inconsistencia(p) for p in planillas) if isinstance(planillas, list) else None,
        'planilleras': len({p.creada_por_id for p in planillas}),
        'trabajadores': cosechas.values('trabajador_id').distinct().count(),
        'capachos': entregas.aggregate(total=Sum('cantidad'))['total'] or 0,
        'kilos': cosechas.aggregate(total=Sum('kilos'))['total'] or Decimal('0.00'),
        'bins': cosechas.aggregate(total=Sum('bins'))['total'] or 0,
        'huertos': len({p.huerto for p in planillas if p.huerto}),
        'cuadrillas': cosechas.values('trabajador__cuadrilla_id').exclude(trabajador__cuadrilla_id=None).distinct().count(),
    }


@never_cache
@require_GET
def panel(request):
    _exigir_admin(request.user)
    formulario = FiltroPlanillaForm(request.GET or None)
    if request.GET and not formulario.is_valid():
        return render(request, 'pagina/administrador_planillas.html', _contexto(formulario=formulario, error_filtros=True))
    datos = formulario.cleaned_data if formulario.is_bound else {}
    desde, hasta, resultados = _query(datos)
    planillas = list(resultados) if not isinstance(resultados, list) else resultados
    for planilla in planillas:
        planilla.inconsistencia = _tiene_inconsistencia(planilla)
    resumen = _resumen(planillas)
    return render(request, 'pagina/administrador_planillas.html', _contexto(
        formulario=formulario, desde=desde, hasta=hasta, resumen=resumen,
        pagina=Paginator(planillas, 50).get_page(request.GET.get('page')),
        parametros=request.GET.copy(), planillas=planillas,
    ))


@never_cache
@require_GET
def detalle(request, pk):
    _exigir_admin(request.user)
    planilla = get_object_or_404(Planilla.objects.select_related('creada_por').prefetch_related('trabajadores'), pk=pk)
    cosechas = list(planilla.cosechas.select_related('trabajador', 'variedad').order_by('trabajador__primer_apellido', 'pk'))
    capachos = list(planilla.entregas_capachos.select_related('trabajador', 'cosecha').order_by('-registrada_en'))
    recepciones = list(RecepcionBodega.objects.filter(cosecha__planilla=planilla).select_related('cosecha'))
    return render(request, 'pagina/administrador_planilla_detalle.html', _contexto(
        planilla=planilla, cosechas=cosechas, capachos=capachos, recepciones=recepciones,
        trabajadores=list(planilla.trabajadores.all()), inconsistencias=_tiene_inconsistencia(planilla),
        total_kilos=sum((c.kilos for c in cosechas), Decimal('0.00')),
        total_bins=sum((c.bins for c in cosechas), 0), total_capachos=sum((c.cantidad for c in capachos), 0),
        operaciones_recibidas=OperacionOffline.objects.filter(modulo__icontains='planillero').count(),
    ))


@never_cache
@require_GET
def reporte(request):
    _exigir_admin(request.user, 'pagina.view_planilla')
    formulario = FiltroPlanillaForm(request.GET or None)
    if not formulario.is_valid():
        raise Http404('Filtros no válidos.')
    desde, hasta, resultados = _query(formulario.cleaned_data)
    planillas = list(resultados) if not isinstance(resultados, list) else resultados
    if len(planillas) > 5000:
        raise PermissionDenied('El límite de exportación es 5000 planillas.')
    columnas = ('Identificador', 'Fecha', 'Estado', 'Planillera', 'Huerto', 'Trabajadores', 'Capachos', 'Kilos', 'Bines', 'Inconsistencia')
    capachos_por_planilla = dict(EntregaCapacho.objects.filter(planilla_id__in=[p.pk for p in planillas]).values('planilla_id').annotate(total=Sum('cantidad')).values_list('planilla_id', 'total'))
    produccion_por_planilla = {fila['planilla_id']: fila for fila in Cosecha.objects.filter(planilla_id__in=[p.pk for p in planillas]).values('planilla_id').annotate(kilos=Sum('kilos'), bins=Sum('bins'))}
    valores = []
    for p in planillas:
        produccion = produccion_por_planilla.get(p.pk, {})
        valores.append((p.pk, p.fecha, 'Cerrada' if p.cerrada else 'Abierta', p.creada_por.get_username(), p.huerto,
                        p.trabajadores.count(), capachos_por_planilla.get(p.pk, 0),
                        produccion.get('kilos') or Decimal('0.00'), produccion.get('bins') or 0,
                        'Sí' if _tiene_inconsistencia(p) else 'No'))
    formato = request.GET.get('formato', 'csv')
    filtro = f'Período: {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}'
    if formato in ('pdf', 'xlsx'):
        respuesta = exportar_tabla('Reporte administrativo de planillas', columnas, valores, formato, 'planillas_administrador', filtro)
    elif formato == 'csv':
        salida = StringIO(newline=''); escritor = csv.writer(salida)
        escritor.writerow(('Reporte administrativo de planillas',)); escritor.writerow((filtro,)); escritor.writerow(columnas)
        for fila in valores:
            escritor.writerow([("'" + str(valor) if str(valor).lstrip().startswith(('=', '+', '-', '@')) else valor) for valor in fila])
        respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="planillas_administrador.csv"'
    else:
        raise Http404('Formato no disponible.')
    with transaction.atomic():
        registrar_accion_segura(request.user, 'exportar_planillas_admin', 'planilla', None,
                                nuevos={'desde': str(desde), 'hasta': str(hasta), 'cantidad': len(planillas), 'formato': formato})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta


@never_cache
@require_POST
def cierre_bloqueado(request, pk):
    _exigir_admin(request.user, 'pagina.change_planilla')
    get_object_or_404(Planilla, pk=pk)
    raise PermissionDenied('El cierre administrativo permanece bloqueado: el servidor no puede acreditar operaciones offline pendientes de otros dispositivos.')
