"""Pago por cosecha según cantidades y tarifas registradas, sin duplicar importes."""
import csv
from decimal import Decimal

from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .acceso import puede_editar, registros_visibles
from .dinero import pesos
from .forms import FiltroGananciasForm
from .models import Cosecha
from .operaciones import celda_csv, contexto
from .roles import GERENCIA, JEFE_CUADRILLA, obtener_rol, permiso_requerido, puede


@permiso_requerido('pagina.reporte_produccion')
@require_GET
@never_cache
def reporte(request):
    if obtener_rol(request.user) == GERENCIA:
        raise PermissionDenied
    if obtener_rol(request.user) == JEFE_CUADRILLA:
        raise PermissionDenied
    parametros = request.GET.copy()
    if 'desde' not in parametros and 'hasta' not in parametros:
        hoy = timezone.localdate()
        parametros['desde'] = hoy.replace(day=1).isoformat()
        parametros['hasta'] = hoy.isoformat()
    filtro = FiltroGananciasForm(parametros, actor=request.user)
    datos = contexto(request.user)
    if not filtro.is_valid():
        datos.update({'titulo': 'Filtros de ganancias', 'formulario': filtro,
                      'volver': reverse('ganancias'), 'es_filtro': True})
        return render(request, 'pagina/formulario_registro.html', datos, status=400)
    cosechas = registros_visibles(request.user, Cosecha)
    for campo, operador in (('desde', 'gte'), ('hasta', 'lte')):
        if filtro.cleaned_data[campo]:
            cosechas = cosechas.filter(**{f'planilla__fecha__{operador}': filtro.cleaned_data[campo]})
    if filtro.cleaned_data['trabajador']:
        cosechas = cosechas.filter(trabajador=filtro.cleaned_data['trabajador'])
    if filtro.cleaned_data['fruta']:
        cosechas = cosechas.filter(fruta__icontains=filtro.cleaned_data['fruta'])
    if request.GET.get('formato') == 'csv':
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="ganancias.csv"'
        respuesta.write('\ufeff')
        escritor = csv.writer(respuesta)
        escritor.writerow(('Fecha', 'RUT', 'Trabajador', 'Fruta', 'Cantidad pagada', 'Unidad', 'Tarifa (CLP)', 'Ganancia (CLP)'))
        for cosecha in cosechas.iterator():
            escritor.writerow([celda_csv(valor) for valor in (
                cosecha.planilla.fecha, cosecha.trabajador.rut, cosecha.trabajador.nombre_completo,
                cosecha.fruta or 'Sin indicar', cosecha.cantidad_pago, cosecha.get_unidad_pago_display(),
                cosecha.tarifa if cosecha.tarifa is not None else 'Sin tarifa',
                cosecha.ganancia if cosecha.ganancia is not None else 'Sin tarifa',
            )])
        return respuesta
    # Sumar cada pago redondeado permite conciliar el total con las filas y el CSV.
    total, sin_tarifa, grupos = Decimal('0'), 0, {}
    for cosecha in cosechas.iterator():
        grupo = grupos.setdefault(cosecha.trabajador_id, {
            'trabajador': cosecha.trabajador, 'total': Decimal('0'), 'sin_tarifa': 0,
        })
        ganancia = cosecha.ganancia
        if ganancia is None:
            sin_tarifa += 1
            grupo['sin_tarifa'] += 1
        else:
            total += ganancia
            grupo['total'] += ganancia
    pagina = Paginator(cosechas, 40).get_page(request.GET.get('page'))
    filas = [{
        'cosecha': cosecha,
        'editar': reverse('editar_modulo', args=['cosechas', cosecha.pk]) if puede_editar(request.user, cosecha) else None,
    } for cosecha in pagina.object_list]
    parametros.pop('page', None)
    parametros.pop('formato', None)
    descarga = parametros.copy()
    descarga['formato'] = 'csv'
    datos.update({
        'filtro': filtro, 'filas': filas, 'pagina': pagina, 'total_ganancias': total,
        'resumen': [('Pago calculado (CLP)', pesos(total)), ('Cosechas sin tarifa', sin_tarifa), ('Trabajadores', len(grupos))],
        'por_trabajador': sorted(grupos.values(), key=lambda grupo: grupo['trabajador'].nombre_completo.casefold()),
        'sin_tarifa': sin_tarifa, 'parametros': parametros.urlencode(), 'exportar': '?' + descarga.urlencode(),
        'crear': reverse('crear_modulo', args=['cosechas']) if puede(request.user, 'pagina.add_cosecha') else None,
    })
    return render(request, 'pagina/ganancias.html', datos)
