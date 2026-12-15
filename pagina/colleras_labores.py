"""Colleras y labores agrÃ­colas con alcance por rol y auditorÃ­a obligatoria."""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .auditoria import registrar_accion_segura
from .models import AsignacionLaborAgricola, Collera, ColleraIntegrante, Cuadrilla, HistorialCollera, Huerto, LaborAgricola, Trabajador
from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS, obtener_rol, puede
from .transacciones import transaction


def _rol(usuario):
    rol = obtener_rol(usuario)
    if rol == 'Sin rol':
        raise PermissionDenied
    return rol


def _colleras_qs(usuario):
    rol = _rol(usuario)
    qs = Collera.objects.select_related('huerto', 'cuadrilla', 'trabajador_a', 'trabajador_b', 'responsable')
    if rol in (ADMINISTRADOR, RECURSOS_HUMANOS, GERENCIA):
        return qs
    if rol == JEFE_CUADRILLA:
        return qs.filter(cuadrilla__responsable=usuario)
    if rol == COSECHERO:
        ficha = getattr(usuario, 'ficha_trabajador', None)
        return qs.filter(Q(trabajador_a=ficha) | Q(trabajador_b=ficha)) if ficha else qs.none()
    if rol == PLANILLERO:
        return qs.filter(Q(trabajador_a__planillera=usuario) | Q(trabajador_b__planillera=usuario)).distinct()
    return qs.none()


def _puede_gestionar_colleras(usuario):
    return obtener_rol(usuario) in (ADMINISTRADOR, RECURSOS_HUMANOS) and puede(usuario, 'pagina.gestionar_colleras')


def _labores_qs(usuario):
    rol = _rol(usuario)
    qs = LaborAgricola.objects.select_related('huerto', 'cuadrilla', 'collera', 'responsable').prefetch_related('asignaciones__trabajador')
    if rol in (ADMINISTRADOR, GERENCIA, RECURSOS_HUMANOS):
        return qs
    if rol == JEFE_CUADRILLA:
        return qs.filter(cuadrilla__responsable=usuario)
    if rol == COSECHERO:
        ficha = getattr(usuario, 'ficha_trabajador', None)
        return qs.filter(asignaciones__trabajador=ficha, asignaciones__activo=True).distinct() if ficha else qs.none()
    if rol == PLANILLERO:
        return qs.filter(asignaciones__trabajador__planillera=usuario, asignaciones__activo=True).distinct()
    return qs.none()


def _puede_gestionar_labor(usuario, labor=None):
    rol = obtener_rol(usuario)
    permiso_gestion = puede(usuario, 'pagina.gestionar_labores_agricolas') or puede(usuario, 'pagina.gestionar_tareas_laborales')
    if rol == ADMINISTRADOR and permiso_gestion:
        return True
    return rol == JEFE_CUADRILLA and permiso_gestion and (labor is None or labor.cuadrilla.responsable_id == usuario.pk)


class ColleraForm(forms.ModelForm):
    class Meta:
        model = Collera
        fields = ('codigo', 'nombre', 'huerto', 'cuadrilla', 'trabajador_a', 'trabajador_b', 'activa', 'motivo')
        widgets = {'motivo': forms.Textarea(attrs={'rows': 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['huerto'].queryset = Huerto.objects.filter(activo=True).order_by('nombre')
        self.fields['cuadrilla'].queryset = Cuadrilla.objects.filter(activo=True).select_related('huerto').order_by('nombre')
        self.fields['trabajador_a'].queryset = Trabajador.objects.filter(activo=True).select_related('cuadrilla').order_by('primer_apellido', 'primer_nombre')
        self.fields['trabajador_b'].queryset = self.fields['trabajador_a'].queryset


class LaborForm(forms.ModelForm):
    trabajadores = forms.ModelMultipleChoiceField(queryset=Trabajador.objects.none(), required=False)

    class Meta:
        model = LaborAgricola
        fields = ('titulo', 'tipo', 'fecha', 'huerto', 'cuadrilla', 'collera', 'trabajadores', 'estado', 'avance', 'observaciones', 'fecha_inicio', 'fecha_finalizacion')
        widgets = {'observaciones': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['huerto'].queryset = Huerto.objects.filter(activo=True).order_by('nombre')
        self.fields['cuadrilla'].queryset = Cuadrilla.objects.filter(activo=True).select_related('huerto').order_by('nombre')
        self.fields['collera'].queryset = Collera.objects.filter(activa=True).select_related('cuadrilla').order_by('nombre')
        self.fields['trabajadores'].queryset = Trabajador.objects.filter(activo=True).order_by('primer_apellido', 'primer_nombre')
        if self.instance.pk:
            self.initial['trabajadores'] = self.instance.asignaciones.filter(activo=True).values_list('trabajador_id', flat=True)


@never_cache
@require_GET
def colleras(request):
    qs = _colleras_qs(request.user)
    termino = request.GET.get('q', '').strip()
    if termino:
        qs = qs.filter(Q(codigo__icontains=termino) | Q(nombre__icontains=termino) | Q(trabajador_a__rut__icontains=termino) | Q(trabajador_b__rut__icontains=termino))
    pagina = Paginator(qs.order_by('nombre', 'pk'), 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/colleras.html', {'colleras': pagina, 'rol': obtener_rol(request.user), 'puede_gestionar': _puede_gestionar_colleras(request.user)})


@require_GET
def labor_listado(request):
    qs = _labores_qs(request.user)
    if request.GET.get('estado'):
        qs = qs.filter(estado=request.GET['estado'])
    if request.GET.get('tipo'):
        qs = qs.filter(tipo=request.GET['tipo'])
    pagina = Paginator(qs.order_by('-fecha', '-pk'), 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/labores.html', {'labores': pagina, 'rol': obtener_rol(request.user), 'puede_gestionar': _puede_gestionar_labor(request.user), 'tipos': LaborAgricola.Tipo.choices})


@require_POST
def collera_crear(request):
    if not _puede_gestionar_colleras(request.user):
        raise PermissionDenied
    form = ColleraForm(request.POST)
    if form.is_valid():
        datos = form.cleaned_data
        miembros = [datos['trabajador_a'].pk, datos['trabajador_b'].pk]
        if Collera.objects.filter(activa=True).filter(Q(trabajador_a_id__in=miembros) | Q(trabajador_b_id__in=miembros)).exists():
            form.add_error(None, 'Un trabajador no puede pertenecer a dos colleras activas.')
        else:
            try:
                with transaction.atomic():
                    objeto = form.save(commit=False); objeto.responsable = request.user; objeto.save()
                    ColleraIntegrante.objects.bulk_create([ColleraIntegrante(collera=objeto, trabajador_id=miembros[0]), ColleraIntegrante(collera=objeto, trabajador_id=miembros[1])])
                    HistorialCollera.objects.create(collera=objeto, responsable=request.user, accion='crear', motivo=objeto.motivo, valores_nuevos={'trabajadores': miembros})
                    registrar_accion_segura(request.user, 'crear_collera', 'colleras', objeto, nuevos={'trabajadores': miembros})
            except IntegrityError:
                form.add_error(None, 'La collera no pudo crearse porque uno de los trabajadores ya pertenece a otra collera activa.')
            else:
                return redirect('colleras_listado')
    return render(request, 'pagina/formulario_operativo.html', {'form': form, 'titulo': 'Crear collera', 'rol': obtener_rol(request.user)})


@require_GET
def collera_formulario(request):
    if not _puede_gestionar_colleras(request.user):
        raise PermissionDenied
    return render(request, 'pagina/formulario_operativo.html', {'form': ColleraForm(), 'titulo': 'Crear collera', 'rol': obtener_rol(request.user), 'action': reverse('collera_crear')})


@require_POST
def collera_editar(request, pk):
    if not _puede_gestionar_colleras(request.user):
        raise PermissionDenied
    objeto = get_object_or_404(Collera, pk=pk)
    anterior = {'trabajador_a': objeto.trabajador_a_id, 'trabajador_b': objeto.trabajador_b_id, 'activa': objeto.activa}
    form = ColleraForm(request.POST, instance=objeto)
    if form.is_valid():
        miembros = [form.cleaned_data['trabajador_a'].pk, form.cleaned_data['trabajador_b'].pk]
        if objeto.activa and Collera.objects.filter(activa=True).exclude(pk=objeto.pk).filter(Q(trabajador_a_id__in=miembros) | Q(trabajador_b_id__in=miembros)).exists():
            form.add_error(None, 'Un trabajador no puede pertenecer a dos colleras activas.')
        else:
            try:
                with transaction.atomic():
                    objeto = form.save(commit=False); objeto.responsable = request.user; objeto.save()
                    ColleraIntegrante.objects.filter(collera=objeto, activo=True).update(activo=False)
                    ColleraIntegrante.objects.bulk_create([ColleraIntegrante(collera=objeto, trabajador_id=miembros[0]), ColleraIntegrante(collera=objeto, trabajador_id=miembros[1])])
                    HistorialCollera.objects.create(collera=objeto, responsable=request.user, accion='editar', motivo=objeto.motivo, valores_anteriores=anterior, valores_nuevos={'trabajador_a': objeto.trabajador_a_id, 'trabajador_b': objeto.trabajador_b_id, 'activa': objeto.activa})
                    registrar_accion_segura(request.user, 'editar_collera', 'colleras', objeto, anteriores=anterior, nuevos={'trabajadores': miembros, 'activa': objeto.activa})
            except IntegrityError:
                form.add_error(None, 'La collera no pudo modificarse porque uno de los trabajadores ya pertenece a otra collera activa.')
            else:
                return redirect('colleras_listado')
    return render(request, 'pagina/formulario_operativo.html', {'form': form, 'titulo': 'Editar collera', 'rol': obtener_rol(request.user)})


@require_POST
def collera_desactivar(request, pk):
    if not _puede_gestionar_colleras(request.user):
        raise PermissionDenied
    objeto = get_object_or_404(Collera, pk=pk)
    motivo = request.POST.get('motivo', '').strip()
    if not motivo:
        raise ValidationError('El motivo es obligatorio.')
    with transaction.atomic():
        objeto.activa = False; objeto.motivo = motivo; objeto.responsable = request.user; objeto.save(update_fields=['activa', 'motivo', 'responsable', 'actualizada_en'])
        ColleraIntegrante.objects.filter(collera=objeto, activo=True).update(activo=False)
        HistorialCollera.objects.create(collera=objeto, responsable=request.user, accion='desactivar', motivo=motivo, valores_anteriores={'activa': True}, valores_nuevos={'activa': False})
        registrar_accion_segura(request.user, 'desactivar_collera', 'colleras', objeto, anteriores={'activa': True}, nuevos={'activa': False})
    return redirect('colleras_listado')


@require_POST
def labor_crear(request):
    if not _puede_gestionar_labor(request.user):
        raise PermissionDenied
    form = LaborForm(request.POST)
    if form.is_valid():
        trabajadores = form.cleaned_data['trabajadores']
        if trabajadores.exclude(cuadrilla_id=form.cleaned_data['cuadrilla'].pk).exists():
            form.add_error('trabajadores', 'Todos los trabajadores deben pertenecer a la cuadrilla.')
            return render(request, 'pagina/formulario_operativo.html', {'form': form, 'titulo': 'Crear labor agrícola', 'rol': obtener_rol(request.user)})
        with transaction.atomic():
            objeto = form.save(commit=False); objeto.responsable = request.user; objeto.save()
            for trabajador in trabajadores:
                AsignacionLaborAgricola.objects.create(labor=objeto, trabajador=trabajador, asignado_por=request.user)
            registrar_accion_segura(request.user, 'crear_labor_agricola', 'labores_agricolas', objeto, nuevos={'tipo': objeto.tipo, 'trabajadores': list(trabajadores.values_list('pk', flat=True))})
        return redirect('labores_listado')
    return render(request, 'pagina/formulario_operativo.html', {'form': form, 'titulo': 'Crear labor agrícola', 'rol': obtener_rol(request.user)})


@require_GET
def labor_formulario(request):
    if not _puede_gestionar_labor(request.user):
        raise PermissionDenied
    return render(request, 'pagina/formulario_operativo.html', {'form': LaborForm(), 'titulo': 'Crear labor agrícola', 'rol': obtener_rol(request.user), 'action': reverse('labor_crear')})


@require_POST
def labor_estado(request, pk):
    labor = get_object_or_404(_labores_qs(request.user), pk=pk)
    if not _puede_gestionar_labor(request.user, labor):
        raise PermissionDenied
    estado = request.POST.get('estado', '')
    if estado not in dict(LaborAgricola.ESTADOS):
        raise ValidationError('Estado de labor inválido.')
    anterior = labor.estado
    labor.estado = estado; labor.avance = 100 if estado == 'completada' else labor.avance
    labor.full_clean(); labor.save(update_fields=['estado', 'avance'])
    registrar_accion_segura(request.user, 'cambiar_estado_labor_agricola', 'labores_agricolas', labor, anteriores={'estado': anterior}, nuevos={'estado': estado})
    return redirect('labores_listado')
