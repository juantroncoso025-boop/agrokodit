from datetime import date
from decimal import Decimal
import csv

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .auditoria import registrar_accion_segura
from .models import HistorialPrecioFruta, PrecioFruta, PrecioFrutaVigencia, TarifaProduccion, VariedadManzana
from .precios import guardar_precio
from .roles import ADMINISTRADOR, obtener_rol
from .transacciones import transaction
from .exportaciones import exportar_tabla


def exigir_administrador(user):
    if not user.is_authenticated or not user.is_active or obtener_rol(user) != ADMINISTRADOR:
        raise PermissionDenied


class PrecioVigenciaForm(forms.ModelForm):
    class Meta:
        model = PrecioFrutaVigencia
        fields = ('variedad', 'unidad', 'moneda', 'valor', 'desde', 'hasta', 'motivo')
        widgets = {'desde': forms.DateInput(attrs={'type': 'date'}), 'hasta': forms.DateInput(attrs={'type': 'date'}), 'motivo': forms.Textarea(attrs={'rows': 2})}

    def clean(self):
        data = super().clean()
        if data.get('unidad') != 'kilos':
            self.add_error('unidad', 'Los precios de fruta se gestionan únicamente por kilogramo.')
        if data.get('desde') and data['desde'] < date(2000, 1, 1):
            self.add_error('desde', 'La fecha de vigencia no es válida.')
        if data.get('valor') is not None and data['valor'] < Decimal('0'):
            self.add_error('valor', 'El valor no puede ser negativo.')
        return data


class TarifaForm(forms.ModelForm):
    class Meta:
        model = TarifaProduccion
        fields = ('unidad', 'moneda', 'valor', 'desde', 'hasta', 'motivo')
        widgets = {'desde': forms.DateInput(attrs={'type': 'date'}), 'hasta': forms.DateInput(attrs={'type': 'date'}), 'motivo': forms.Textarea(attrs={'rows': 2})}

    def clean(self):
        data = super().clean()
        if data.get('hasta') and data.get('desde') and data['hasta'] < data['desde']:
            self.add_error('hasta', 'La fecha final debe ser posterior o igual a la inicial.')
        return data


def _sin_superposicion(modelo, filtros, desde, hasta, excluir=None):
    qs = modelo.objects.filter(**filtros)
    if excluir:
        qs = qs.exclude(pk=excluir)
    for vigente in qs:
        termina = vigente.hasta or date.max
        nueva_termina = hasta or date.max
        if desde <= termina and vigente.desde <= nueva_termina:
            return False
    return True


@require_http_methods(['GET', 'POST'])
@never_cache
def panel(request):
    exigir_administrador(request.user)
    precio_form = PrecioVigenciaForm(request.POST or None, prefix='precio')
    tarifa_form = TarifaForm(request.POST or None, prefix='tarifa')
    if request.method == 'POST':
        tipo = request.POST.get('tipo')
        formulario = precio_form if tipo == 'precio' else tarifa_form
        if formulario.is_valid():
            datos = formulario.cleaned_data
            modelo = PrecioFrutaVigencia if tipo == 'precio' else TarifaProduccion
            filtros = {'variedad': datos['variedad'], 'unidad': datos['unidad']} if tipo == 'precio' else {'unidad': datos['unidad']}
            if not _sin_superposicion(modelo, filtros, datos['desde'], datos.get('hasta')):
                formulario.add_error(None, 'La vigencia se superpone con otra del mismo concepto.')
            else:
                try:
                    with transaction.atomic():
                        registro = formulario.save(commit=False)
                        registro.responsable = request.user
                        registro.full_clean(); registro.save()
                        if tipo == 'precio' and registro.desde <= date.today() and (not registro.hasta or registro.hasta >= date.today()):
                            # Solo el precio vigente actualiza el catálogo legacy usado
                            # por nuevas cosechas; nunca toca cosechas ya persistidas.
                            guardar_precio(registro.variedad, registro.valor, request.user)
                        registrar_accion_segura(request.user, 'crear_vigencia_economica', 'precios_tarifas', registro,
                                                nuevos={'tipo': tipo, 'unidad': registro.unidad, 'valor': str(registro.valor), 'desde': str(registro.desde), 'hasta': str(registro.hasta or '')})
                except (ValidationError, IntegrityError):
                    formulario.add_error(None, 'No se pudo guardar la vigencia.')
                else:
                    return redirect('administrador_precios_tarifas')
    variedades = VariedadManzana.objects.order_by('nombre')
    precios = PrecioFruta.objects.select_related('variedad', 'actualizada_por').order_by('fruta')
    vigencias = PrecioFrutaVigencia.objects.select_related('variedad', 'responsable').order_by('-desde', '-pk')[:100]
    tarifas = TarifaProduccion.objects.select_related('responsable').order_by('unidad', '-desde', '-pk')[:100]
    historial = HistorialPrecioFruta.objects.select_related('responsable', 'precio').order_by('-fecha', '-pk')[:100]
    return render(request, 'pagina/administrador_precios_tarifas.html', {'precio_form': precio_form, 'tarifa_form': tarifa_form, 'variedades': variedades, 'precios': precios, 'vigencias': vigencias, 'tarifas': tarifas, 'historial': historial, 'pendientes': variedades.exclude(pk__in=precios.values('variedad_id')), 'seccion_administrador_precios': True})


@require_GET
@never_cache
def reporte(request):
    exigir_administrador(request.user)
    tipo = request.GET.get('tipo', 'precios')
    if tipo == 'tarifas':
        filas = [(x.unidad, x.moneda, x.valor, x.desde, x.hasta or '', x.motivo) for x in TarifaProduccion.objects.order_by('-desde')[:5000]]
        columnas = ('Unidad', 'Moneda', 'Valor', 'Desde', 'Hasta', 'Motivo')
    elif tipo == 'historial':
        filas = [(x.fruta, x.precio_anterior or '', x.precio_nuevo, x.fecha, x.accion) for x in HistorialPrecioFruta.objects.order_by('-fecha')[:5000]]
        columnas = ('Variedad', 'Anterior', 'Nuevo', 'Fecha', 'Accion')
    else:
        filas = [(x.variedad.nombre, x.unidad, x.moneda, x.valor, x.desde, x.hasta or '', x.motivo) for x in PrecioFrutaVigencia.objects.select_related('variedad').order_by('-desde')[:5000]]
        columnas = ('Variedad', 'Unidad', 'Moneda', 'Valor', 'Desde', 'Hasta', 'Motivo')
    formato = request.GET.get('formato', 'csv')
    if formato == 'csv':
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = f'attachment; filename="precios_tarifas_{tipo}.csv"'
        respuesta.write('\ufeff'); escritor = csv.writer(respuesta); escritor.writerow(columnas); escritor.writerows(filas)
    elif formato in ('xlsx', 'pdf'):
        respuesta = exportar_tabla(f'Precios y tarifas - {tipo}', columnas, filas, formato, f'precios_tarifas_{tipo}', 'Valores económicos autorizados')
    else:
        return HttpResponse('Formato no permitido.', status=400)
    registrar_accion_segura(request.user, 'exportar_precios_tarifas', 'precios_tarifas', nuevos={'tipo': tipo, 'registros': len(filas)})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta
