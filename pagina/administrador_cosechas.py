"""Consola administrativa de cosechas.

La consola usa el servicio compartido de cosechas y no registra capachos por
su cuenta: ese flujo puede generar asistencia automática y pertenece a QR/
Planillera. Capachos, kilos y bines se mantienen como fuentes separadas.
"""
import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .acceso import trabajadores_visibles
from .auditoria import registrar_accion_segura
from .cosechas import guardar_con_historial
from .exportaciones import exportar_tabla
from .fechas import filtrar_datetime_por_fechas
from .forms import CosechaForm
from .precios import VariedadManzanaForm
from .models import (Cosecha, EntregaCapacho, HistorialCosecha, Planilla,
                     Trabajador, VariedadManzana)
from .roles import ADMINISTRADOR, obtener_rol, puede
from .transacciones import obtener_bloqueado, transaction


def _exigir_admin(usuario, permiso='pagina.view_cosecha'):
    if obtener_rol(usuario) != ADMINISTRADOR or not puede(usuario, permiso):
        raise PermissionDenied


class FiltroCosechaAdministradorForm(forms.Form):
    periodo = forms.ChoiceField(required=False, choices=(('', 'Intervalo'), ('dia', 'Día'), ('semana', 'Semana'), ('mes', 'Mes')))
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    buscar = forms.CharField(required=False, max_length=120, label='Nombre o apellido')
    rut = forms.CharField(required=False, max_length=20)
    huerto = forms.CharField(required=False, max_length=120)
    cuadrilla = forms.CharField(required=False, max_length=120)
    planillera = forms.CharField(required=False, max_length=120)
    variedad = forms.ModelChoiceField(required=False, queryset=VariedadManzana.objects.all())
    planilla = forms.CharField(required=False, max_length=80)
    estado_planilla = forms.ChoiceField(required=False, choices=(('', 'Todas'), ('abierta', 'Abiertas'), ('cerrada', 'Cerradas')))
    origen = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('manual', 'Manual'), ('qr', 'QR')))
    correccion = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('corregido', 'Corregidos'), ('registrado', 'No corregidos')))

    def clean(self):
        datos = super().clean()
        if datos.get('desde') and datos.get('hasta') and datos['desde'] > datos['hasta']:
            raise forms.ValidationError('El inicio no puede ser posterior al término.')
        return datos


class AdministradorCosechaForm(CosechaForm):
    motivo = forms.CharField(min_length=5, max_length=500, required=True,
                             widget=forms.Textarea(attrs={'rows': 3}))
    confirmar = forms.BooleanField(required=True, label='Confirmo la operación administrativa')

    class Meta(CosechaForm.Meta):
        fields = ('trabajador', 'planilla', 'predio', 'huerto', 'variedad', 'fruta',
                  'cajas', 'bins', 'kilos', 'unidad_pago', 'observaciones', 'motivo', 'confirmar')

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, actor=actor, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).filter(
            activo=True, rol_laboral=Trabajador.RolLaboral.COSECHADOR,
        ).order_by('primer_apellido', 'primer_nombre')
        self.fields['planilla'].queryset = Planilla.objects.filter(cerrada=False).order_by('-fecha', 'cuartel')


def _fechas(datos):
    hoy = timezone.localdate()
    referencia = datos.get('hasta') or datos.get('desde') or hoy
    if datos.get('periodo') == 'dia':
        return referencia, referencia
    if datos.get('periodo') == 'semana':
        return referencia - timedelta(days=referencia.weekday()), referencia
    if datos.get('periodo') == 'mes':
        return referencia.replace(day=1), referencia
    return datos.get('desde') or hoy, datos.get('hasta') or datos.get('desde') or hoy


def _filtros(request):
    formulario = FiltroCosechaAdministradorForm(request.GET or None)
    if request.GET and not formulario.is_valid():
        return formulario, None, None, Cosecha.objects.none()
    datos = formulario.cleaned_data if formulario.is_bound else {}
    desde, hasta = _fechas(datos)
    if desde > hasta or (hasta - desde).days > 366 or desde > timezone.localdate():
        raise Http404('El intervalo solicitado no es válido.')
    qs = Cosecha.objects.select_related('trabajador', 'trabajador__cuadrilla', 'planilla', 'variedad', 'registrada_por', 'actualizada_por').filter(
        planilla__fecha__range=(desde, hasta)
    )
    if datos.get('buscar'):
        texto = datos['buscar'].strip()
        qs = qs.filter(Q(trabajador__primer_nombre__icontains=texto) | Q(trabajador__segundo_nombre__icontains=texto) | Q(trabajador__primer_apellido__icontains=texto) | Q(trabajador__segundo_apellido__icontains=texto))
    if datos.get('rut'):
        qs = qs.filter(trabajador__rut__icontains=datos['rut'].strip())
    if datos.get('huerto'):
        texto = datos['huerto'].strip()
        qs = qs.filter(Q(huerto__icontains=texto) | Q(planilla__huerto__icontains=texto))
    if datos.get('cuadrilla'):
        qs = qs.filter(trabajador__cuadrilla__nombre__icontains=datos['cuadrilla'])
    if datos.get('planillera'):
        qs = qs.filter(planilla__creada_por__username__icontains=datos['planillera'])
    if datos.get('variedad'):
        qs = qs.filter(variedad=datos['variedad'])
    if datos.get('planilla'):
        try:
            qs = qs.filter(planilla_id=datos['planilla'])
        except (TypeError, ValueError):
            return formulario, desde, hasta, Cosecha.objects.none()
    if datos.get('estado_planilla') == 'abierta':
        qs = qs.filter(planilla__cerrada=False)
    elif datos.get('estado_planilla') == 'cerrada':
        qs = qs.filter(planilla__cerrada=True)
    if datos.get('origen'):
        qs = qs.filter(origen=datos['origen'])
    if datos.get('correccion'):
        qs = qs.filter(estado=datos['correccion'])
    return formulario, desde, hasta, qs.order_by('-planilla__fecha', '-registrada_en', '-pk')


def _capachos(qs, desde, hasta, datos=None):
    entregas = filtrar_datetime_por_fechas(
        EntregaCapacho.objects.select_related('trabajador', 'planilla', 'cosecha').filter(
            trabajador_id__in=qs.values('trabajador_id')
        ),
        'registrada_en', desde, hasta,
    )
    if datos:
        if datos.get('huerto'):
            entregas = entregas.filter(planilla__huerto__icontains=datos['huerto'])
        if datos.get('cuadrilla'):
            entregas = entregas.filter(trabajador__cuadrilla__nombre__icontains=datos['cuadrilla'])
        if datos.get('planillera'):
            entregas = entregas.filter(planilla__creada_por__username__icontains=datos['planillera'])
        if datos.get('planilla'):
            entregas = entregas.filter(planilla_id=datos['planilla'])
        if datos.get('variedad'):
            entregas = entregas.filter(cosecha__variedad=datos['variedad'])
    return entregas.order_by('-registrada_en', '-pk')


def _contexto(**extra):
    datos = {'rol': ADMINISTRADOR, 'url_panel': reverse('panel_administrador')}
    datos.update(extra)
    return datos


@never_cache
@require_GET
def panel(request):
    _exigir_admin(request.user)
    formulario, desde, hasta, registros = _filtros(request)
    if desde is None:
        desde = hasta = timezone.localdate()
    datos_filtro = formulario.cleaned_data if formulario.is_valid() else {}
    capachos = _capachos(registros, desde, hasta, datos_filtro)
    totales = registros.aggregate(kilos=Sum('kilos'), bins=Sum('bins'), registros=Count('pk'))
    datos = _contexto(formulario=formulario, desde=desde, hasta=hasta,
        pagina=Paginator(registros, 50).get_page(request.GET.get('page')),
        capachos=capachos[:50], capachos_total=capachos.aggregate(total=Sum('cantidad'))['total'] or 0,
        kilos_total=totales['kilos'] or Decimal('0.00'), bins_total=totales['bins'] or 0,
        cosecheros=registros.values('trabajador_id').distinct().count(),
        huertos=registros.values('huerto', 'planilla__huerto').distinct().count(),
        cuadrillas=registros.values('trabajador__cuadrilla_id').exclude(trabajador__cuadrilla_id=None).distinct().count(),
        planilleras=registros.values('planilla__creada_por_id').distinct().count(),
        variedades=registros.values('variedad_id').exclude(variedad_id=None).distinct().count(),
        planillas_abiertas=registros.filter(planilla__cerrada=False).values('planilla_id').distinct().count(),
        planillas_cerradas=registros.filter(planilla__cerrada=True).values('planilla_id').distinct().count(),
        corregidos=registros.filter(estado='corregido').count(),
        produccion_por_dia=list(registros.values('planilla__fecha').annotate(kilos=Sum('kilos'), bins=Sum('bins')).order_by('planilla__fecha')),
        parametros=request.GET.copy(),)
    datos['parametros'].pop('page', None)
    datos['parametros'] = datos['parametros'].urlencode()
    return render(request, 'pagina/administrador_cosechas.html', datos)


@never_cache
@require_http_methods(['GET', 'POST'])
def registrar(request):
    _exigir_admin(request.user, 'pagina.add_cosecha')
    formulario = AdministradorCosechaForm(request.POST or None, actor=request.user)
    if request.method == 'POST' and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            with transaction.atomic():
                planilla = obtener_bloqueado(Planilla.objects.all(), pk=datos['planilla'].pk)
                if planilla.cerrada:
                    raise ValidationError('La planilla está cerrada y no admite registros.')
                trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=datos['trabajador'].pk)
                if not trabajador.activo or trabajador.rol_laboral != Trabajador.RolLaboral.COSECHADOR:
                    raise ValidationError('El trabajador no está activo o no es cosechero.')
                cosecha = Cosecha(**{campo: datos[campo] for campo in ('trabajador', 'planilla', 'predio', 'huerto', 'variedad', 'fruta', 'cajas', 'bins', 'kilos', 'unidad_pago', 'observaciones')},
                                  registrada_por=request.user, actualizada_por=request.user, registrada_en=timezone.now())
                guardar_con_historial(cosecha, request.user, accion='admin_crear_cosecha')
                registrar_accion_segura(request.user, 'admin_crear_cosecha', 'cosecha', cosecha,
                    nuevos={'trabajador': str(trabajador.pk), 'planilla': str(planilla.pk), 'motivo': datos['motivo']})
        except (ValidationError, IntegrityError) as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_cosechas')
    return render(request, 'pagina/administrador_cosecha_form.html', _contexto(formulario=formulario, titulo='Registrar cosecha administrativa'))


@never_cache
@require_http_methods(['GET', 'POST'])
def corregir(request, pk):
    _exigir_admin(request.user, 'pagina.change_cosecha')
    cosecha = get_object_or_404(Cosecha.objects.select_related('planilla', 'trabajador', 'variedad'), pk=pk)
    if cosecha.planilla.cerrada:
        raise PermissionDenied('Las planillas cerradas no admiten correcciones.')
    anterior = Cosecha.objects.get(pk=pk)
    formulario = AdministradorCosechaForm(request.POST or None, instance=cosecha, actor=request.user)
    if request.method == 'POST' and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            with transaction.atomic():
                objeto = obtener_bloqueado(Cosecha.objects.all(), pk=pk)
                planilla = obtener_bloqueado(Planilla.objects.all(), pk=datos['planilla'].pk)
                if planilla.cerrada:
                    raise ValidationError('La planilla fue cerrada durante la operación.')
                for campo in ('trabajador', 'planilla', 'predio', 'huerto', 'variedad', 'fruta', 'cajas', 'bins', 'kilos', 'unidad_pago', 'observaciones'):
                    setattr(objeto, campo, datos[campo])
                guardar_con_historial(objeto, request.user, anterior, 'admin_corregir_cosecha')
                historial = objeto.historial.order_by('-pk').first()
                historial.cambios['motivo'] = {'antes': '', 'despues': datos['motivo']}
                historial.save(update_fields=['cambios'])
                registrar_accion_segura(request.user, 'admin_corregir_cosecha', 'cosecha', objeto,
                    anteriores={'kilos': str(anterior.kilos), 'bins': anterior.bins, 'cajas': anterior.cajas},
                    nuevos={'kilos': str(objeto.kilos), 'bins': objeto.bins, 'cajas': objeto.cajas, 'motivo': datos['motivo']})
        except (ValidationError, IntegrityError) as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_cosechas')
    return render(request, 'pagina/administrador_cosecha_form.html', _contexto(formulario=formulario, titulo='Corregir cosecha', cosecha=cosecha, anterior=anterior))


@never_cache
@require_GET
def detalle(request, pk):
    _exigir_admin(request.user)
    cosecha = get_object_or_404(Cosecha.objects.select_related('trabajador', 'planilla', 'variedad', 'registrada_por', 'actualizada_por'), pk=pk)
    capachos = cosecha.entregas_capachos.select_related('trabajador', 'planilla').all()
    return render(request, 'pagina/administrador_cosecha_detalle.html', _contexto(cosecha=cosecha, capachos=capachos, movimientos=cosecha.historial.select_related('responsable').all()))


@never_cache
@require_GET
def variedades(request):
    _exigir_admin(request.user)
    return render(request, 'pagina/administrador_variedades.html', _contexto(variedades=VariedadManzana.objects.order_by('nombre'), formulario=VariedadManzanaForm()))


@never_cache
@require_GET
def reporte(request):
    _exigir_admin(request.user, 'pagina.reporte_produccion')
    formulario, desde, hasta, registros = _filtros(request)
    if not formulario.is_valid() or desde is None:
        raise Http404('Filtros no válidos.')
    filas = list(registros[:5001])
    if len(filas) > 5000:
        raise PermissionDenied('El límite de exportación es 5000 registros.')
    columnas = ('Trabajador', 'RUT', 'Fecha', 'Planilla', 'Huerto', 'Cuadrilla', 'Variedad', 'Cajas', 'Bines', 'Kilos', 'Origen', 'Estado')
    valores = [(c.trabajador.nombre_completo, c.trabajador.rut, c.planilla.fecha, c.planilla.cuartel, c.huerto or c.planilla.huerto,
                c.trabajador.cuadrilla.nombre if c.trabajador.cuadrilla else 'Sin cuadrilla', c.variedad.nombre if c.variedad else c.fruta,
                c.cajas, c.bins, c.kilos, c.get_origen_display(), c.get_estado_display()) for c in filas]
    formato = request.GET.get('formato', 'csv')
    filtro = f'Período: {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}'
    if formato in ('pdf', 'xlsx'):
        respuesta = exportar_tabla('Reporte administrativo de cosechas', columnas, valores, formato, 'cosechas_administrador', filtro)
    elif formato == 'csv':
        salida = StringIO(newline=''); escritor = csv.writer(salida); escritor.writerow(('Reporte administrativo de cosechas',)); escritor.writerow((filtro,)); escritor.writerow(columnas)
        for fila in valores:
            escritor.writerow([("'" + str(valor) if str(valor).lstrip().startswith(('=', '+', '-', '@')) else valor) for valor in fila])
        respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="cosechas_administrador.csv"'
    else:
        raise Http404('Formato no disponible.')
    with transaction.atomic():
        registrar_accion_segura(request.user, 'exportar_cosechas_admin', 'cosecha', None,
            nuevos={'desde': str(desde), 'hasta': str(hasta), 'cantidad': len(filas), 'formato': formato})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta
