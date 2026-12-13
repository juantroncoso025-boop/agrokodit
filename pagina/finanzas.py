"""Ventas, costos y gastos reales, separados de la valoración de las cosechas."""
import uuid
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from pymongo.errors import PyMongoError

from .forms import FiltroReporteForm
from .models import Cosecha, MovimientoFinanciero, VariedadManzana
from .operaciones import contexto
from .roles import ADMINISTRADOR, obtener_rol, roles_requeridos
from .transacciones import transaction


class FiltroFinanzasForm(FiltroReporteForm):
    variedad = forms.ModelChoiceField(queryset=VariedadManzana.objects.all(), required=False)
    predio = forms.CharField(required=False, max_length=120)
    huerto = forms.CharField(required=False, max_length=120)
    cuartel = forms.CharField(required=False, max_length=120)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop('trabajador')


class MovimientoFinancieroForm(forms.ModelForm):
    solicitud = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)

    class Meta:
        model = MovimientoFinanciero
        fields = ('tipo', 'fecha', 'concepto', 'monto', 'variedad', 'predio', 'huerto', 'cuartel', 'observaciones')
        widgets = {'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
                   'monto': forms.NumberInput(attrs={'min': '1', 'step': '1'}),
                   'observaciones': forms.Textarea(attrs={'rows': 3})}
        help_texts = {'monto': 'Importe realmente registrado en pesos chilenos. Una remuneración pagada se registra una sola vez.',
                      'variedad': 'Opcional. Deja sin asignar los movimientos generales; no se repartirán con valores inventados.'}


@transaction.atomic
def guardar_movimiento(usuario, datos):
    if obtener_rol(usuario) != ADMINISTRADOR:
        raise PermissionDenied
    valores = {campo: datos[campo] for campo in MovimientoFinancieroForm.Meta.fields}
    anterior = MovimientoFinanciero.objects.filter(pk=datos['solicitud']).first()
    if anterior:
        if anterior.responsable_id != usuario.pk or any(getattr(anterior, campo) != valor for campo, valor in valores.items()):
            raise ValidationError('La solicitud ya corresponde a otro movimiento. No se registró de nuevo.')
        return anterior
    movimiento = MovimientoFinanciero(pk=datos['solicitud'], responsable=usuario, **valores)
    movimiento.full_clean()
    movimiento.save(force_insert=True)
    return movimiento


def filtrar(registros, valores, cosechas=False):
    fecha = 'planilla__fecha' if cosechas else 'fecha'
    for nombre, operador in (('desde', 'gte'), ('hasta', 'lte')):
        if valores.get(nombre):
            registros = registros.filter(**{f'{fecha}__{operador}': valores[nombre]})
    if valores.get('variedad'):
        registros = registros.filter(variedad=valores['variedad'])
    for campo in ('predio', 'huerto', 'cuartel'):
        if valores.get(campo):
            destino = 'planilla__cuartel' if cosechas and campo == 'cuartel' else campo
            registros = registros.filter(**{f'{destino}__icontains': valores[campo]})
    return registros


def resumen_financiero(valores):
    registros = list(filtrar(MovimientoFinanciero.objects.select_related('variedad', 'responsable'), valores))
    cosechas = filtrar(Cosecha.objects.select_related('planilla', 'variedad'), valores, cosechas=True)
    sumas = {tipo: Decimal('0') for tipo, _ in MovimientoFinanciero._meta.get_field('tipo').choices}
    grupos = {campo: {} for campo in ('fecha', 'variedad', 'huerto', 'cuartel')}
    for r in registros:
        sumas[r.tipo] += r.monto
        for campo, agrupacion in grupos.items():
            etiqueta = str(getattr(r, campo) or ('General / sin asignar' if campo == 'variedad' else 'Sin informar'))
            grupo = agrupacion.setdefault(etiqueta, {'etiqueta': etiqueta, 'ventas': Decimal('0'), 'egresos': Decimal('0'),
                                                     'tiene_ventas': False, 'tiene_egresos': False})
            ingreso = r.tipo == 'venta'
            grupo['ventas' if ingreso else 'egresos'] += r.monto
            grupo['tiene_ventas' if ingreso else 'tiene_egresos'] = True
    for agrupacion in grupos.values():
        for grupo in agrupacion.values():
            grupo['neta'] = grupo['ventas'] - grupo['egresos'] if grupo['tiene_ventas'] and grupo['tiene_egresos'] else None
    egresos = sum((v for k, v in sumas.items() if k != 'venta'), Decimal('0'))
    tiene_ventas = any(r.tipo == 'venta' for r in registros)
    tiene_egresos = any(r.tipo != 'venta' for r in registros)
    produccion = cosechas.aggregate(valor=Sum('valor_produccion'))['valor'] or Decimal('0')
    sin_precio = cosechas.filter(precio_kilo_produccion__isnull=True).count()
    pago = sum((c.ganancia for c in cosechas if c.ganancia is not None), Decimal('0'))
    return {'movimientos': registros, 'sumas': sumas, 'total_egresos': egresos,
            'ganancia_neta': sumas['venta'] - egresos if tiene_ventas and tiene_egresos else None,
            'valor_estimado': produccion, 'sin_precio': sin_precio, 'pago_laboral_calculado': pago,
            'sin_tarifa': cosechas.filter(tarifa__isnull=True).count(),
            'agrupaciones': [{'titulo': titulo, 'filas': sorted(grupos[campo].values(), key=lambda g: g['etiqueta'])}
                             for campo, titulo in (('fecha', 'Por fecha'), ('variedad', 'Por variedad de manzana'),
                                                   ('huerto', 'Por huerto'), ('cuartel', 'Por cuartel'))]}


@roles_requeridos(ADMINISTRADOR)
@require_GET
@never_cache
def reporte(request):
    parametros = request.GET.copy()
    if 'desde' not in parametros and 'hasta' not in parametros:
        hoy = timezone.localdate()
        parametros.update(desde=hoy.replace(day=1).isoformat(), hasta=hoy.isoformat())
    filtro = FiltroFinanzasForm(parametros, actor=request.user)
    datos = contexto(request.user)
    if not filtro.is_valid():
        datos.update(titulo='Filtros de ganancias de la empresa', formulario=filtro,
                     volver=reverse('ganancias_empresa'), es_filtro=True)
        return render(request, 'pagina/formulario_registro.html', datos, status=400)
    datos.update(resumen_financiero(filtro.cleaned_data))
    datos['pagina'] = Paginator(datos['movimientos'], 40).get_page(request.GET.get('page'))
    parametros.pop('page', None)
    datos.update(filtro=filtro, parametros=parametros.urlencode())
    return render(request, 'pagina/finanzas.html', datos)


@roles_requeridos(ADMINISTRADOR)
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar(request):
    formulario = MovimientoFinancieroForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and formulario.is_valid():
        try:
            guardar_movimiento(request.user, formulario.cleaned_data)
        except ValidationError as error:
            formulario.add_error(None, error)
        except (DatabaseError, PyMongoError):
            formulario.add_error(None, 'No se pudo confirmar el movimiento. Reintenta el mismo formulario sin cambiar su solicitud.')
        else:
            messages.success(request, 'Movimiento financiero registrado en CLP.')
            return redirect('ganancias_empresa')
    datos = contexto(request.user)
    datos.update(titulo='Registrar venta, costo o gasto', formulario=formulario, volver=reverse('ganancias_empresa'))
    return render(request, 'pagina/formulario_registro.html', datos)
