"""Registro de producción de Planillera, con huerto resuelto en servidor."""
import hashlib
import json
import uuid
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django import forms

from .acceso import ficha_personal, padron_planillera, trabajadores_cosecha_visibles
from .capachos import guardar_produccion
from .models import Cosecha, OperacionOffline, Planilla, Trabajador
from .forms import CorreccionEntregaPlanilleroForm
from .cosechas import guardar_con_historial as guardar_cosecha_con_historial
from .auditoria import registrar_accion_segura
from .fechas import filtrar_datetime_por_fechas
from .transacciones import obtener_bloqueado
from .nombres import buscar_trabajadores
from .operaciones import contexto
from .roles import ADMINISTRADOR, PLANILLERO, obtener_rol, roles_requeridos
from .transacciones import transaction


class EntregaCosechaForm(forms.Form):
    solicitud = forms.UUIDField(required=False, widget=forms.HiddenInput, initial=uuid.uuid4)
    trabajador = forms.ModelChoiceField(queryset=Trabajador.objects.none(), empty_label='Selecciona un trabajador')
    capachos = forms.IntegerField(min_value=0, required=False, initial=0, widget=forms.NumberInput(attrs={'min': 0, 'step': 1, 'inputmode': 'numeric'}))
    cajas = forms.IntegerField(min_value=0, initial=0, widget=forms.NumberInput(attrs={'min': 0, 'step': 1, 'inputmode': 'numeric'}))
    bins = forms.IntegerField(min_value=0, initial=0, widget=forms.NumberInput(attrs={'min': 0, 'step': 1, 'inputmode': 'numeric'}))
    kilos = forms.DecimalField(min_value=Decimal('0'), max_digits=10, decimal_places=2, initial=Decimal('0'),
                               widget=forms.NumberInput(attrs={'min': 0, 'step': '0.01', 'inputmode': 'decimal'}))
    observaciones = forms.CharField(required=False, max_length=2000, widget=forms.Textarea(attrs={'rows': 3}))

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.huerto = huerto_planillera(actor)
        self.fields['trabajador'].queryset = trabajadores_autorizados(actor, self.huerto)

    def clean(self):
        datos = super().clean()
        if not any((datos.get('capachos') or 0, datos.get('cajas') or 0, datos.get('bins') or 0, datos.get('kilos') or Decimal('0'))):
            raise ValidationError('Ingresa al menos una cantidad mayor que cero: capachos, cajas, kilos o bines.')
        return datos


class ProduccionDiariaForm(forms.Form):
    solicitud = forms.UUIDField(required=False, widget=forms.HiddenInput, initial=uuid.uuid4)
    fecha = forms.DateField(widget=forms.DateInput(attrs={'type': 'date', 'readonly': True}))
    trabajador = forms.ModelChoiceField(queryset=Trabajador.objects.none(), empty_label='Selecciona un cosechero')
    kilos = forms.DecimalField(required=False, min_value=Decimal('0'), max_digits=10, decimal_places=2,
                               widget=forms.NumberInput(attrs={'min': 0, 'step': '0.01', 'inputmode': 'decimal'}))
    bins = forms.IntegerField(required=False, min_value=0,
                              widget=forms.NumberInput(attrs={'min': 0, 'step': 1, 'inputmode': 'numeric'}))

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.huerto = huerto_planillera(actor)
        self.fields['fecha'].initial = timezone.localdate()
        self.fields['trabajador'].queryset = trabajadores_autorizados(actor, self.huerto)

    def clean(self):
        datos = super().clean()
        if not (datos.get('kilos') or 0 or datos.get('bins') or 0):
            raise ValidationError('Ingresa kilos, bines o ambas cantidades.')
        if datos.get('fecha') != timezone.localdate():
            raise ValidationError('La producción solo se puede registrar con la fecha actual.')
        return datos


def huerto_planillera(usuario):
    ficha = ficha_personal(usuario)
    return (ficha.huerto_asignado or '').strip() if ficha else ''


def trabajadores_autorizados(usuario, huerto):
    if obtener_rol(usuario) == PLANILLERO:
        return padron_planillera(usuario, huerto)
    if not huerto:
        return Trabajador.objects.none()
    visibles = trabajadores_cosecha_visibles(usuario).filter(activo=True, rol_laboral=Trabajador.RolLaboral.COSECHADOR)
    # Los trabajadores históricos sin asignación explícita siguen siendo
    # compatibles; los que sí tienen huerto quedan aislados por asignación.
    return visibles.filter(Q(huerto_asignado='') | Q(huerto_asignado__iexact=huerto)).order_by(
        'primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre')


def planilla_diaria(usuario, huerto, fecha):
    if not huerto:
        raise ValidationError('No tienes un huerto asignado. RR. HH. o Gerencia debe corregir tu asignación antes de registrar.')
    planilla = Planilla.objects.filter(fecha=fecha, creada_por=usuario, huerto=huerto).first()
    if planilla is None:
        raise ValidationError('Primero debes iniciar la jornada para crear la planilla de hoy.')
    if planilla.cerrada:
        raise ValidationError('La planilla de hoy está cerrada y no admite nuevas entregas.')
    return planilla


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_POST
@never_cache
def iniciar_jornada(request):
    huerto = huerto_planillera(request.user)
    if not huerto:
        messages.error(request, 'No tienes un huerto asignado. Solicita a RR. HH. o Gerencia que actualice tu asignación.')
        return redirect('panel_planillero')
    fecha = timezone.localdate()
    trabajadores = list(trabajadores_autorizados(request.user, huerto))
    try:
        with transaction.atomic():
            planilla, creada = Planilla.objects.get_or_create(
                fecha=fecha, creada_por=request.user, huerto=huerto,
                defaults={'cuartel': huerto, 'jornada_iniciada_en': timezone.now()},
            )
    except IntegrityError:
        planilla = Planilla.objects.get(fecha=fecha, creada_por=request.user, huerto=huerto)
    if planilla.cerrada:
        messages.error(request, 'La planilla de hoy está cerrada.')
        return redirect('panel_planillero')
    # Incorporar nuevas asignaciones también al recuperar la jornada; las entregas
    # y sus vínculos históricos permanecen intactos. El padrón valida cada alta.
    planilla.trabajadores.add(*trabajadores)
    messages.success(request, 'Jornada iniciada correctamente')
    if obtener_rol(request.user) == PLANILLERO and not planilla.cerrada:
        return redirect('escanear_capachos')
    return redirect('panel_planillero')


def resumen_produccion_diaria(usuario, fecha=None):
    huerto = huerto_planillera(usuario)
    trabajadores = trabajadores_autorizados(usuario, huerto)
    fecha = fecha or timezone.localdate()
    registros = Cosecha.objects.filter(trabajador__in=trabajadores, planilla__fecha=fecha)
    filas = list(registros.values('trabajador_id', 'trabajador__primer_nombre', 'trabajador__primer_apellido').annotate(
        kilos=Sum('kilos'), bins=Sum('bins')).order_by('trabajador__primer_apellido', 'trabajador__primer_nombre'))
    return filas, registros.aggregate(kilos=Sum('kilos'), bins=Sum('bins'))


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_GET
@never_cache
def registrar_produccion(request):
    formulario = ProduccionDiariaForm(actor=request.user)
    filas, totales = resumen_produccion_diaria(request.user)
    datos = contexto(request.user)
    datos.update(formulario=formulario, huerto=huerto_planillera(request.user), filas=filas,
                 total_kilos=totales['kilos'] or Decimal('0'), total_bins=totales['bins'] or 0,
                 volver=reverse('panel_planillero'))
    return render(request, 'pagina/registrar_produccion_planillero.html', datos)


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_POST
@never_cache
def guardar_produccion_diaria(request):
    huerto = huerto_planillera(request.user)
    formulario = ProduccionDiariaForm(request.POST, actor=request.user)
    if formulario.is_valid():
        try:
            with transaction.atomic():
                trabajador = formulario.cleaned_data['trabajador']
                if not trabajadores_autorizados(request.user, huerto).filter(pk=trabajador.pk).exists():
                    raise PermissionDenied
                planilla = planilla_diaria(request.user, huerto, formulario.cleaned_data['fecha'])
                kilos = formulario.cleaned_data.get('kilos') or Decimal('0')
                bins = formulario.cleaned_data.get('bins') or 0
                solicitud = formulario.cleaned_data.get('solicitud') or uuid.uuid4()
                datos_entrega = {'trabajador': trabajador.pk, 'kilos': str(kilos), 'bins': bins,
                                 'fecha': str(formulario.cleaned_data['fecha'])}
                huella = hashlib.sha256(json.dumps(datos_entrega, sort_keys=True).encode()).hexdigest()
                operacion, nueva = OperacionOffline.objects.get_or_create(
                    pk=solicitud, defaults={'usuario': request.user, 'modulo': 'planillero_kilos_bines', 'huella': huella})
                if not nueva:
                    if (operacion.usuario_id != request.user.pk or operacion.modulo != 'planillero_kilos_bines'
                            or operacion.huella != huella):
                        raise ValidationError('La solicitud ya corresponde a otro registro.')
                else:
                    resultado = guardar_produccion(request.user, trabajador, capachos=0, cajas=0, kilos=kilos,
                                                   bins=bins, registrada_en=timezone.now(), planilla=planilla)
                    operacion.resultado = resultado
                    operacion.save(update_fields=['resultado'])
        except PermissionDenied:
            formulario.add_error('trabajador', 'El cosechero no pertenece a tu huerto o ya no está autorizado.')
        except ValidationError as error:
            formulario.add_error(None, error)
        except IntegrityError:
            formulario.add_error(None, 'La producción cambió al mismo tiempo. Vuelve a enviar el registro.')
        else:
            messages.success(request, f'Producción de {trabajador.nombre_completo} guardada correctamente.')
            return redirect('registrar_produccion_planillero')
    filas, totales = resumen_produccion_diaria(request.user)
    datos = contexto(request.user)
    datos.update(formulario=formulario, huerto=huerto, filas=filas,
                 total_kilos=totales['kilos'] or Decimal('0'), total_bins=totales['bins'] or 0,
                 volver=reverse('panel_planillero'))
    return render(request, 'pagina/registrar_produccion_planillero.html', datos, status=400)


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_GET
@never_cache
def registrar(request):
    huerto = huerto_planillera(request.user)
    formulario = EntregaCosechaForm(actor=request.user)
    datos = contexto(request.user)
    datos.update(formulario=formulario, huerto=huerto, bloqueado=not huerto,
                 planilla_hoy=Planilla.objects.filter(fecha=timezone.localdate(), creada_por=request.user, huerto=huerto).first() if huerto else None,
                 volver=reverse('panel_planillero'))
    return render(request, 'pagina/registrar_cosecha_planillero.html', datos)


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_GET
@never_cache
def buscar(request):
    huerto = huerto_planillera(request.user)
    consulta = request.GET.get('q', '').strip()
    trabajadores = trabajadores_autorizados(request.user, huerto)
    if consulta:
        compacto = consulta.replace('.', '').replace('-', '').replace(' ', '').upper()
        if compacto and all(caracter.isdigit() or caracter == 'K' for caracter in compacto) and any(caracter.isdigit() for caracter in compacto):
            trabajadores = [trabajador for trabajador in trabajadores if compacto in trabajador.rut.replace('.', '').replace('-', '').upper()]
        else:
            trabajadores = buscar_trabajadores(trabajadores, consulta)
    return JsonResponse({'huerto': huerto, 'trabajadores': [
        {'id': trabajador.pk, 'nombre': trabajador.nombre_completo, 'rut': trabajador.rut}
        for trabajador in trabajadores[:30]
    ]})


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_POST
@never_cache
def guardar(request):
    huerto = huerto_planillera(request.user)
    if not huerto:
        messages.error(request, 'No tienes un huerto asignado. Solicita a RR. HH. o Gerencia que actualice tu asignación.')
        return redirect('registrar_cosecha_planillero')
    formulario = EntregaCosechaForm(request.POST, actor=request.user)
    if formulario.is_valid():
        try:
            with transaction.atomic():
                trabajador = formulario.cleaned_data['trabajador']
                autorizado = trabajadores_autorizados(request.user, huerto).filter(pk=trabajador.pk).exists()
                if not autorizado:
                    raise PermissionDenied
                planilla = planilla_diaria(request.user, huerto, timezone.localdate())
                datos_entrega = {
                    'trabajador': trabajador.pk, 'capachos': formulario.cleaned_data.get('capachos') or 0,
                    'cajas': formulario.cleaned_data['cajas'], 'kilos': str(formulario.cleaned_data['kilos']),
                    'bins': formulario.cleaned_data['bins'], 'observaciones': formulario.cleaned_data['observaciones'],
                }
                solicitud = formulario.cleaned_data.get('solicitud') or uuid.uuid4()
                huella = hashlib.sha256(json.dumps(datos_entrega, sort_keys=True).encode()).hexdigest()
                operacion, nueva = OperacionOffline.objects.get_or_create(
                    pk=solicitud,
                    defaults={'usuario': request.user, 'modulo': 'planillero_prod', 'huella': huella},
                )
                if not nueva:
                    if (operacion.usuario_id != request.user.pk or operacion.modulo != 'planillero_prod'
                            or operacion.huella != huella):
                        raise ValidationError('La solicitud ya corresponde a otro registro.')
                else:
                    resultado = guardar_produccion(
                        request.user, trabajador, capachos=datos_entrega['capachos'],
                        cajas=datos_entrega['cajas'], kilos=formulario.cleaned_data['kilos'],
                        bins=datos_entrega['bins'], observaciones=datos_entrega['observaciones'],
                        registrada_en=timezone.now(), planilla=planilla, origen='lista',
                    )
                    operacion.resultado = resultado
                    operacion.save(update_fields=['resultado'])
        except PermissionDenied:
            formulario.add_error('trabajador', 'El trabajador no pertenece a tu huerto o ya no está autorizado.')
        except ValidationError as error:
            formulario.add_error(None, error)
        except IntegrityError:
            formulario.add_error(None, 'La planilla diaria cambió al mismo tiempo. Vuelve a enviar la entrega.')
        else:
            messages.success(request, f'Entrega de {trabajador.nombre_completo} registrada en la planilla de hoy.')
            return redirect('registrar_cosecha_planillero')
    datos = contexto(request.user)
    datos.update(formulario=formulario, huerto=huerto, bloqueado=False,
                 planilla_hoy=Planilla.objects.filter(fecha=timezone.localdate(), creada_por=request.user, huerto=huerto).first(),
                 volver=reverse('panel_planillero'))
    return render(request, 'pagina/registrar_cosecha_planillero.html', datos, status=400)


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_GET
def hoy(request):
    huerto = huerto_planillera(request.user)
    planilla = Planilla.objects.filter(fecha=timezone.localdate(), creada_por=request.user, huerto=huerto).first() if huerto else None
    if planilla is None:
        messages.info(request, 'Todavía no existe una planilla para hoy. Se creará al guardar la primera entrega.')
        return redirect('registrar_cosecha_planillero')
    return redirect('detalle_planilla', pk=planilla.pk)


def _planillas_planillero(usuario):
    return Planilla.objects.filter(creada_por=usuario).select_related('creada_por').order_by('-fecha', '-pk')


def _operaciones_pendientes(planilla):
    # Las operaciones recibidas por el servidor quedan con resultado. Un
    # comprobante vacío representa el único estado pendiente persistido aquí.
    return filtrar_datetime_por_fechas(OperacionOffline.objects.filter(
        usuario=planilla.creada_por, modulo__in=('planillero_prod', 'planillero_kilos_bines', 'capachos_qr'),
        resultado={},
    ), 'creada_en', planilla.fecha, planilla.fecha).count()


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_GET
@never_cache
def historial_planillas(request):
    fecha = request.GET.get('fecha', '').strip()
    planillas = _planillas_planillero(request.user)
    if fecha:
        planillas = planillas.filter(fecha=fecha)
    datos = contexto(request.user)
    datos.update(planillas=planillas, fecha=fecha, volver=reverse('panel_planillero'))
    return render(request, 'pagina/historial_planillas_planillero.html', datos)


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_GET
@never_cache
def cierre_jornada(request, pk):
    planilla = get_object_or_404(_planillas_planillero(request.user), pk=pk)
    cosechas = planilla.cosechas.all()
    datos = contexto(request.user)
    datos.update(planilla=planilla, total_capachos=planilla.entregas_capachos.aggregate(total=Sum('cantidad'))['total'] or 0,
                 total_kilos=cosechas.aggregate(total=Sum('kilos'))['total'] or Decimal('0'),
                 total_bins=cosechas.aggregate(total=Sum('bins'))['total'] or 0,
                 pendientes=_operaciones_pendientes(planilla), volver=reverse('detalle_planilla', args=[pk]))
    return render(request, 'pagina/cierre_jornada_planillero.html', datos)


@roles_requeridos(PLANILLERO, ADMINISTRADOR)
@require_POST
def finalizar_jornada(request, pk):
    if request.POST.get('confirmar') != 'on':
        messages.error(request, 'Confirma explícitamente el cierre de la jornada.')
        return redirect('cierre_jornada_planillero', pk=pk)
    with transaction.atomic():
        planilla = get_object_or_404(_planillas_planillero(request.user), pk=pk)
        planilla = obtener_bloqueado(Planilla.objects.all(), pk=planilla.pk)
        if planilla.cerrada:
            messages.info(request, 'La jornada ya estaba finalizada.')
        elif _operaciones_pendientes(planilla):
            messages.error(request, 'No se puede finalizar: existen entregas pendientes de sincronización.')
            return redirect('cierre_jornada_planillero', pk=pk)
        else:
            planilla.cerrada = True
            planilla.jornada_finalizada_en = timezone.now()
            planilla.save(update_fields=('cerrada', 'jornada_finalizada_en'))
            registrar_accion_segura(request.user, 'finalizar_jornada', 'planilla', planilla,
                                    nuevos={'finalizada_en': planilla.jornada_finalizada_en.isoformat()})
            messages.success(request, 'Jornada finalizada y planilla disponible para revisión.')
    return redirect('detalle_planilla', pk=pk)


@roles_requeridos(PLANILLERO)
@require_http_methods(['GET', 'POST'])
@never_cache
def corregir_entrega(request, pk):
    planilla_qs = Planilla.objects.filter(creada_por=request.user)
    cosecha = get_object_or_404(Cosecha.objects.select_related('trabajador', 'planilla'), pk=pk, planilla__in=planilla_qs)
    if cosecha.planilla.cerrada:
        messages.error(request, 'La jornada está finalizada y no admite correcciones.')
        return redirect('detalle_planilla', pk=cosecha.planilla_id)
    inicial = {'cajas': cosecha.cajas, 'bins': cosecha.bins, 'kilos': cosecha.kilos}
    formulario = CorreccionEntregaPlanilleroForm(request.POST or None, initial=inicial)
    if request.method == 'POST' and formulario.is_valid():
        if (cosecha.cajas == formulario.cleaned_data['cajas']
                and cosecha.bins == formulario.cleaned_data['bins']
                and cosecha.kilos == formulario.cleaned_data['kilos']):
            formulario.add_error(None, 'La corrección debe cambiar al menos una cantidad.')
        else:
            with transaction.atomic():
                anterior = obtener_bloqueado(Cosecha.objects.all(), pk=cosecha.pk)
                cosecha.cajas = formulario.cleaned_data['cajas']
                cosecha.bins = formulario.cleaned_data['bins']
                cosecha.kilos = formulario.cleaned_data['kilos']
                guardar_cosecha_con_historial(cosecha, request.user, anterior, 'planillero_corregir_entrega')
                registro = cosecha.historial.order_by('-pk').first()
                if registro:
                    registro.cambios['motivo'] = formulario.cleaned_data['motivo']
                    registro.save(update_fields=['cambios'])
                registrar_accion_segura(request.user, 'corregir_entrega', 'cosecha', cosecha,
                                        anteriores={'cajas': anterior.cajas, 'bins': anterior.bins, 'kilos': str(anterior.kilos),
                                                    'motivo': formulario.cleaned_data['motivo']},
                                        nuevos={'cajas': cosecha.cajas, 'bins': cosecha.bins, 'kilos': str(cosecha.kilos)})
            messages.success(request, 'Entrega corregida; el valor original quedó en el historial de auditoría.')
            return redirect('detalle_planilla', pk=cosecha.planilla_id)
    datos = contexto(request.user)
    datos.update(formulario=formulario, cosecha=cosecha, volver=reverse('detalle_planilla', args=[cosecha.planilla_id]))
    return render(request, 'pagina/corregir_entrega_planillero.html', datos, status=400 if request.method == 'POST' else 200)
