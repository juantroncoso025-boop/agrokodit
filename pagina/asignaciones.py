from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .acceso import trabajadores_visibles
from .auditoria import registrar_accion_segura
from .models import Cuadrilla, HistorialAsignacion, Huerto, Planilla, Trabajador
from .operaciones import contexto
from .roles import JEFE_CUADRILLA, RECURSOS_HUMANOS, SUPERVISOR, SUPERVISOR_CAMPO, obtener_rol, puede
from .transacciones import obtener_bloqueado, transaction

User = get_user_model()
RESPONSABLES = (SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA)


def exigir_asignaciones(usuario):
    if obtener_rol(usuario) != RECURSOS_HUMANOS or not puede(usuario, 'pagina.gestionar_asignaciones'):
        raise PermissionDenied


class HuertoForm(forms.ModelForm):
    class Meta:
        model = Huerto
        fields = ('codigo', 'nombre', 'ubicacion', 'descripcion', 'activo')
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 3})}


class CuadrillaForm(forms.ModelForm):
    class Meta:
        model = Cuadrilla
        fields = ('codigo', 'nombre', 'huerto', 'responsable', 'activo')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['huerto'].queryset = Huerto.objects.filter(activo=True).order_by('nombre')
        self.fields['responsable'].queryset = User.objects.filter(is_active=True, groups__name__in=RESPONSABLES).distinct().order_by('first_name', 'last_name', 'username')


class FiltroAsignacionForm(forms.Form):
    buscar = forms.CharField(required=False, max_length=120, label='RUT, nombre o apellido')
    rol_laboral = forms.ChoiceField(required=False, choices=[('', 'Todos los roles'), *Trabajador.RolLaboral.choices])
    estado = forms.ChoiceField(required=False, choices=[('', 'Todos'), ('activo', 'Activo'), ('inactivo', 'Inactivo')])
    huerto = forms.ModelChoiceField(required=False, queryset=Huerto.objects.none())
    cuadrilla = forms.ModelChoiceField(required=False, queryset=Cuadrilla.objects.none())
    planillera = forms.ModelChoiceField(required=False, queryset=User.objects.none())
    responsable = forms.ModelChoiceField(required=False, queryset=User.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['huerto'].queryset = Huerto.objects.order_by('nombre')
        self.fields['cuadrilla'].queryset = Cuadrilla.objects.order_by('nombre')
        self.fields['planillera'].queryset = User.objects.filter(is_active=True, groups__name='Planillero').distinct().order_by('username')
        self.fields['responsable'].queryset = User.objects.filter(is_active=True, groups__name__in=RESPONSABLES).distinct().order_by('username')


def datos_base(request):
    datos = contexto(request.user)
    datos['seccion_asignaciones'] = True
    return datos


def trabajadores_filtrados(request):
    form = FiltroAsignacionForm(request.GET or None)
    qs = trabajadores_visibles(request.user).select_related('huerto', 'cuadrilla', 'supervisor', 'planillera')
    if form.is_valid():
        d = form.cleaned_data
        texto = (d.get('buscar') or '').strip()
        if texto:
            qs = qs.filter(Q(rut__icontains=texto) | Q(primer_nombre__icontains=texto) | Q(segundo_nombre__icontains=texto) | Q(primer_apellido__icontains=texto) | Q(segundo_apellido__icontains=texto))
        if d.get('rol_laboral'):
            qs = qs.filter(rol_laboral=d['rol_laboral'])
        if d.get('estado'):
            qs = qs.filter(activo=d['estado'] == 'activo')
        if d.get('huerto'):
            qs = qs.filter(huerto=d['huerto'])
        if d.get('cuadrilla'):
            qs = qs.filter(cuadrilla=d['cuadrilla'])
        if d.get('planillera'):
            qs = qs.filter(planillera=d['planillera'])
        if d.get('responsable'):
            qs = qs.filter(Q(supervisor=d['responsable']) | Q(cuadrilla__responsable=d['responsable']))
    return form, qs.order_by('primer_apellido', 'primer_nombre')


def resumen_asignacion(trabajador):
    return {
        'huerto': trabajador.huerto_id,
        'huerto_legacy': trabajador.huerto_asignado,
        'cuadrilla': trabajador.cuadrilla_id,
        'supervisor': trabajador.supervisor_id,
        'planillera': trabajador.planillera_id,
    }


def registrar_cambio(trabajador, usuario, anterior, motivo, vigencia, nueva):
    historial = HistorialAsignacion.objects.create(
        trabajador=trabajador,
        responsable_afectado=trabajador.supervisor,
        usuario_responsable=usuario,
        motivo=motivo,
        fecha_vigencia=vigencia,
        asignacion_anterior=anterior,
        asignacion_nueva=nueva,
    )
    registrar_accion_segura(usuario, 'cambiar_asignacion', 'asignaciones', trabajador,
                            anteriores=anterior, nuevos={**nueva, 'motivo': motivo, 'fecha_vigencia': str(vigencia) if vigencia else ''})
    return historial


def aplicar_asignacion(trabajador, usuario, *, huerto=None, cuadrilla=None, planillera=None,
                       quitar_planillera=False, motivo, vigencia=None):
    if Planilla.objects.filter(trabajadores=trabajador, cerrada=False).exists():
        raise ValidationError('No se puede reasignar un trabajador mientras tenga una jornada de producción abierta.')
    anterior = resumen_asignacion(trabajador)
    if huerto is not None:
        if not huerto.activo:
            raise ValidationError('No puedes asignar un huerto inactivo.')
        trabajador.huerto = huerto
        trabajador.huerto_asignado = huerto.nombre
    if cuadrilla is not None:
        if not cuadrilla.activo:
            raise ValidationError('No puedes asignar una cuadrilla inactiva.')
        if cuadrilla.huerto_id and trabajador.huerto_id != cuadrilla.huerto_id:
            raise ValidationError('La cuadrilla y el trabajador deben pertenecer al mismo huerto.')
        trabajador.cuadrilla = cuadrilla
        trabajador.supervisor = cuadrilla.responsable
    if planillera is not None:
        if not planillera.is_active or not planillera.groups.filter(name='Planillero').exists():
            raise ValidationError('La planillera debe ser una cuenta activa con rol Planillero.')
        trabajador.planillera = planillera
    elif quitar_planillera:
        trabajador.planillera = None
    trabajador.save(update_fields=['huerto', 'huerto_asignado', 'cuadrilla', 'supervisor', 'planillera'])
    nueva = resumen_asignacion(trabajador)
    registrar_cambio(trabajador, usuario, anterior, motivo, vigencia, nueva)


@login_required
@never_cache
@require_http_methods(['GET'])
def panel(request):
    exigir_asignaciones(request.user)
    form, trabajadores = trabajadores_filtrados(request)
    sin_huerto = trabajadores_visibles(request.user).filter(activo=True, huerto__isnull=True)
    sin_cuadrilla = trabajadores_visibles(request.user).filter(activo=True, rol_laboral=Trabajador.RolLaboral.COSECHADOR, cuadrilla__isnull=True)
    sin_planillera = trabajadores_visibles(request.user).filter(activo=True, rol_laboral=Trabajador.RolLaboral.COSECHADOR, planillera__isnull=True)
    planilleras_sin_huerto = User.objects.filter(is_active=True, groups__name='Planillero').exclude(Q(pk__in=Huerto.objects.values('planilleras')) | Q(ficha_trabajador__huerto_asignado__gt='')).distinct()
    inconsistentes = [trabajador for trabajador in trabajadores_visibles(request.user).select_related('huerto', 'cuadrilla') if trabajador.cuadrilla_id and trabajador.cuadrilla.huerto_id and trabajador.huerto_id != trabajador.cuadrilla.huerto_id]
    datos = datos_base(request)
    datos.update(form=form, trabajadores=trabajadores, huertos=Huerto.objects.order_by('nombre'), cuadrillas=Cuadrilla.objects.select_related('huerto', 'responsable').order_by('nombre'), planilleras=User.objects.filter(is_active=True, groups__name='Planillero').distinct().order_by('username'), sin_huerto=sin_huerto, sin_cuadrilla=sin_cuadrilla, sin_planillera=sin_planillera, planilleras_sin_huerto=planilleras_sin_huerto, inconsistentes=inconsistentes)
    return render(request, 'pagina/recursos_humanos_asignaciones.html', datos)


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def huerto(request, pk=None):
    exigir_asignaciones(request.user)
    instancia = get_object_or_404(Huerto, pk=pk) if pk else None
    form = HuertoForm(request.POST or None, instance=instancia)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                objeto = form.save(commit=False)
                objeto.actualizado_en = timezone.now()
                objeto.full_clean()
                objeto.save()
                registrar_accion_segura(request.user, 'editar_huerto' if instancia else 'crear_huerto', 'asignaciones', objeto)
        except (ValidationError, IntegrityError):
            form.add_error(None, 'No se pudo guardar el huerto. Verifica que el código no esté duplicado.')
        else:
            return redirect('rrhh_asignaciones_panel')
    datos = datos_base(request); datos.update(form=form, titulo='Editar huerto' if instancia else 'Registrar huerto')
    return render(request, 'pagina/recursos_humanos_asignacion_form.html', datos)


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def cuadrilla(request, pk=None):
    exigir_asignaciones(request.user)
    instancia = get_object_or_404(Cuadrilla, pk=pk) if pk else None
    form = CuadrillaForm(request.POST or None, instance=instancia)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                objeto = form.save(commit=False); objeto.actualizado_en = timezone.now(); objeto.full_clean(); objeto.save()
                registrar_accion_segura(request.user, 'editar_cuadrilla' if instancia else 'crear_cuadrilla', 'asignaciones', objeto)
        except (ValidationError, IntegrityError):
            form.add_error(None, 'No se pudo guardar la cuadrilla. Verifica código, huerto y responsable.')
        else:
            return redirect('rrhh_asignaciones_panel')
    datos = datos_base(request); datos.update(form=form, titulo='Editar cuadrilla' if instancia else 'Crear cuadrilla')
    return render(request, 'pagina/recursos_humanos_asignacion_form.html', datos)


@login_required
@never_cache
@require_http_methods(['POST'])
def asignar(request):
    exigir_asignaciones(request.user)
    ids = request.POST.getlist('trabajadores')
    motivo = (request.POST.get('motivo') or '').strip()
    if not ids or len(motivo) < 5:
        return HttpResponse('Selecciona trabajadores e indica un motivo de al menos 5 caracteres.', status=400)
    huerto_obj = get_object_or_404(Huerto, pk=request.POST['huerto']) if request.POST.get('huerto') else None
    cuadrilla_obj = get_object_or_404(Cuadrilla.objects.select_related('huerto', 'responsable'), pk=request.POST['cuadrilla']) if request.POST.get('cuadrilla') else None
    planillera_obj = get_object_or_404(User, pk=request.POST['planillera']) if request.POST.get('planillera') else None
    qs = trabajadores_visibles(request.user).filter(pk__in=ids)
    if qs.count() != len(set(ids)):
        raise PermissionDenied
    try:
        with transaction.atomic():
            for trabajador in qs.select_related('huerto', 'cuadrilla', 'supervisor', 'planillera'):
                aplicar_asignacion(trabajador, request.user, huerto=huerto_obj, cuadrilla=cuadrilla_obj, planillera=planillera_obj, motivo=motivo, vigencia=timezone.localdate())
    except (ValidationError, IntegrityError) as error:
        return HttpResponse('; '.join(error.messages) if hasattr(error, 'messages') else 'No se pudo aplicar la asignación.', status=400)
    return redirect('rrhh_asignaciones_panel')


@login_required
@never_cache
@require_http_methods(['POST'])
def asignar_planillera(request):
    exigir_asignaciones(request.user)
    planillera = get_object_or_404(User, pk=request.POST.get('planillera'))
    huerto = get_object_or_404(Huerto, pk=request.POST.get('huerto'))
    motivo = (request.POST.get('motivo') or '').strip()
    if len(motivo) < 5 or not planillera.is_active or not planillera.groups.filter(name='Planillero').exists() or not huerto.activo:
        return HttpResponse('La planillera, el huerto y el motivo deben ser válidos.', status=400)
    if Planilla.objects.filter(creada_por=planillera, cerrada=False).exists():
        return HttpResponse('No se puede reasignar una planillera mientras tenga una jornada abierta.', status=400)
    with transaction.atomic():
        anterior = list(huerto.planilleras.values_list('pk', flat=True))
        huerto.planilleras.add(planillera)
        ficha = Trabajador.objects.filter(usuario=planillera).first()
        if ficha:
            ficha.huerto = huerto
            ficha.huerto_asignado = huerto.nombre
            ficha.save(update_fields=['huerto', 'huerto_asignado'])
        registrar_accion_segura(request.user, 'asignar_planillera_huerto', 'asignaciones', huerto,
                                anteriores={'planilleras': anterior}, nuevos={'planillera': planillera.pk, 'huerto': huerto.pk, 'motivo': motivo})
    return redirect('rrhh_asignaciones_panel')


@login_required
@never_cache
@require_http_methods(['GET'])
def historial(request):
    exigir_asignaciones(request.user)
    datos = datos_base(request); datos['movimientos'] = HistorialAsignacion.objects.select_related('trabajador', 'usuario_responsable').all()
    return render(request, 'pagina/recursos_humanos_asignaciones_historial.html', datos)
