"""Consola administrativa de fichas laborales; reutiliza Trabajador y RR. HH."""
from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
import uuid

from .auditoria import registrar_accion_segura
from .contratos import estado_actual
from .documentacion import DocumentoTrabajador
from .forms import TrabajadorForm
from .models import ContratoLaboral, HistorialTrabajador, Planilla, Trabajador
from .transacciones import obtener_bloqueado
from .roles import ADMINISTRADOR, PERFILES_DEFINITIVOS, ROLES_ANTIGUOS, obtener_rol, puede, roles_requeridos
from .operaciones import guardar_formulario


class FiltroTrabajadorAdministradorForm(forms.Form):
    buscar = forms.CharField(required=False, max_length=160)
    estado = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('activo', 'Activo'), ('inactivo', 'Inactivo')))
    cargo = forms.ChoiceField(required=False, choices=(('', 'Todos los cargos'), *Trabajador.RolLaboral.choices))
    perfil = forms.ChoiceField(required=False, choices=(('', 'Todos los perfiles'), *((rol, rol) for rol in (*PERFILES_DEFINITIVOS, *ROLES_ANTIGUOS))))
    huerto = forms.CharField(required=False, max_length=120)
    cuadrilla = forms.CharField(required=False, max_length=120)
    planillera = forms.CharField(required=False, max_length=160)


def _contexto(request, **extra):
    base = Trabajador.objects.select_related('usuario', 'huerto', 'cuadrilla', 'planillera').all()
    datos = {
        'total_trabajadores': base.count(),
        'trabajadores_activos': base.filter(activo=True).count(),
        'trabajadores_inactivos': base.filter(activo=False).count(),
        'con_cuenta': base.filter(usuario__isnull=False).count(),
        'sin_cuenta': base.filter(usuario__isnull=True).count(),
        'con_huerto': base.filter(huerto__isnull=False).count(),
        'sin_huerto': base.filter(huerto__isnull=True).count(),
        'con_cuadrilla': base.filter(cuadrilla__isnull=False).count(),
        'sin_cuadrilla': base.filter(cuadrilla__isnull=True).count(),
        'con_planillera': base.filter(planillera__isnull=False).count(),
        'sin_planillera': base.filter(planillera__isnull=True).count(),
        'contrato_vigente': sum(estado_actual(contrato) == ContratoLaboral.Estado.VIGENTE for contrato in ContratoLaboral.objects.select_related('trabajador')),
        'documentacion_pendiente': sum(documento.estado_vigencia() in ('pendiente', 'vencido') for documento in DocumentoTrabajador.objects.select_related('trabajador', 'categoria')),
        'panel_trabajadores_url': reverse('administrador_trabajadores'),
    }
    datos.update(extra)
    return datos


def _filtrar(qs, form):
    if not form.is_valid():
        return qs.none()
    datos = form.cleaned_data
    buscar = datos.get('buscar')
    if buscar:
        qs = qs.filter(Q(primer_nombre__icontains=buscar) | Q(segundo_nombre__icontains=buscar) | Q(primer_apellido__icontains=buscar) | Q(segundo_apellido__icontains=buscar) | Q(rut__icontains=buscar))
    if datos.get('estado'):
        qs = qs.filter(activo=datos['estado'] == 'activo')
    if datos.get('cargo'):
        qs = qs.filter(rol_laboral=datos['cargo'])
    if datos.get('huerto'):
        qs = qs.filter(Q(huerto__nombre__icontains=datos['huerto']) | Q(huerto_asignado__icontains=datos['huerto']))
    if datos.get('cuadrilla'):
        qs = qs.filter(Q(cuadrilla__nombre__icontains=datos['cuadrilla']) | Q(cuadrilla__codigo__icontains=datos['cuadrilla']))
    if datos.get('planillera'):
        qs = qs.filter(Q(planillera__username__icontains=datos['planillera']) | Q(planillera__first_name__icontains=datos['planillera']) | Q(planillera__last_name__icontains=datos['planillera']))
    if datos.get('perfil'):
        nombres = [datos['perfil']]
        qs = qs.filter(usuario__groups__name__in=nombres)
    return qs.distinct()


@roles_requeridos(ADMINISTRADOR)
@require_GET
@never_cache
def lista(request):
    form = FiltroTrabajadorAdministradorForm(request.GET or None)
    qs = _filtrar(Trabajador.objects.select_related('usuario', 'huerto', 'cuadrilla', 'planillera').order_by('primer_apellido', 'primer_nombre', 'pk'), form) if request.GET else Trabajador.objects.select_related('usuario', 'huerto', 'cuadrilla', 'planillera').order_by('primer_apellido', 'primer_nombre', 'pk')
    pagina = Paginator(qs, 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/administrador_trabajadores.html', _contexto(request, formulario=form, pagina=pagina))


@roles_requeridos(ADMINISTRADOR)
@require_GET
@never_cache
def crear(request):
    return render(request, 'pagina/administrador_trabajador_form.html', _contexto(request, formulario=TrabajadorForm(actor=request.user), titulo='Registrar trabajador'))


@roles_requeridos(ADMINISTRADOR)
@require_POST
@never_cache
def guardar(request):
    form = TrabajadorForm(request.POST, actor=request.user)
    if not form.is_valid():
        return render(request, 'pagina/administrador_trabajador_form.html', _contexto(request, formulario=form, titulo='Registrar trabajador'), status=400)
    with transaction.atomic():
        trabajador = guardar_formulario(form, request.user)
        registrar_accion_segura(request.user, 'trabajador_registrar', 'trabajadores', trabajador, nuevos={'rut': trabajador.rut, 'motivo': request.POST.get('motivo', '')[:500]})
    return redirect('administrador_trabajador_detalle', pk=trabajador.pk)


@roles_requeridos(ADMINISTRADOR)
@require_GET
@never_cache
def detalle(request, pk):
    trabajador = get_object_or_404(Trabajador.objects.select_related('usuario', 'huerto', 'cuadrilla', 'planillera'), pk=pk)
    return render(request, 'pagina/administrador_trabajador_detalle.html', _contexto(request, trabajador=trabajador, historial=trabajador.historial.select_related('responsable').all()[:50], contratos=trabajador.contratos.all(), documentos=trabajador.documentos.select_related('categoria').all(), editar_url=reverse('administrador_trabajador_editar', args=[pk]), qr_url=reverse('imagen_qr_trabajador', args=[pk])))


@roles_requeridos(ADMINISTRADOR)
@require_GET
def editar(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)
    return render(request, 'pagina/administrador_trabajador_form.html', _contexto(request, formulario=TrabajadorForm(instance=trabajador, actor=request.user), titulo='Editar trabajador', trabajador=trabajador))


@roles_requeridos(ADMINISTRADOR)
@require_POST
def guardar_edicion(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)
    form = TrabajadorForm(request.POST, instance=trabajador, actor=request.user)
    if not form.is_valid():
        return render(request, 'pagina/administrador_trabajador_form.html', _contexto(request, formulario=form, titulo='Editar trabajador', trabajador=trabajador), status=400)
    with transaction.atomic():
        anterior = {campo: str(getattr(trabajador, campo)) for campo in ('rut', 'rol_laboral', 'activo', 'usuario_id', 'supervisor_id', 'huerto_id', 'cuadrilla_id', 'planillera_id')}
        objeto = guardar_formulario(form, request.user)
        registrar_accion_segura(request.user, 'trabajador_editar', 'trabajadores', objeto, anteriores=anterior, nuevos={'motivo': request.POST.get('motivo', '')[:500]})
    return redirect('administrador_trabajador_detalle', pk=pk)


@roles_requeridos(ADMINISTRADOR)
@require_POST
def estado(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)
    motivo = (request.POST.get('motivo') or '').strip()
    if len(motivo) < 5 or request.POST.get('confirmacion') != 'confirmar':
        return render(request, 'pagina/administrador_trabajador_detalle.html', _contexto(request, trabajador=trabajador, error='La activación o desactivación requiere confirmación y motivo.'), status=400)
    nuevo = request.POST.get('activo') == 'true'
    if not nuevo and Planilla.objects.filter(trabajadores=trabajador, cerrada=False).exists():
        return render(request, 'pagina/administrador_trabajador_detalle.html', _contexto(request, trabajador=trabajador, error='No se puede desactivar: existen planillas abiertas.'), status=409)
    with transaction.atomic():
        anterior = trabajador.activo
        trabajador.activo = nuevo
        trabajador.save(update_fields=['activo'])
        HistorialTrabajador.objects.create(trabajador=trabajador, responsable=request.user, descripcion='Estado laboral actualizado', cambios={'activo': {'antes': anterior, 'despues': nuevo}, 'motivo': motivo})
        registrar_accion_segura(request.user, 'trabajador_estado', 'trabajadores', trabajador, anteriores={'activo': anterior}, nuevos={'activo': nuevo, 'motivo': motivo})
    return redirect('administrador_trabajador_detalle', pk=pk)


@roles_requeridos(ADMINISTRADOR)
@require_POST
def cambiar_qr(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)
    motivo = (request.POST.get('motivo') or '').strip()
    accion = request.POST.get('accion')
    if len(motivo) < 5 or request.POST.get('confirmacion') != 'confirmar' or accion not in ('renovar', 'revocar'):
        return render(request, 'pagina/administrador_trabajador_detalle.html', _contexto(request, trabajador=trabajador, error='La gestión del QR requiere acción válida, confirmación y motivo.'), status=400)
    with transaction.atomic():
        trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=pk)
        anterior = {'qr_uuid': str(trabajador.qr_uuid), 'qr_activo': trabajador.qr_activo}
        if accion == 'renovar':
            trabajador.qr_uuid = uuid.uuid4(); trabajador.qr_activo = True
        else:
            trabajador.qr_activo = False
        trabajador.save(update_fields=['qr_uuid', 'qr_activo'])
        nuevos = {'qr_uuid': str(trabajador.qr_uuid), 'qr_activo': trabajador.qr_activo, 'motivo': motivo}
        HistorialTrabajador.objects.create(trabajador=trabajador, responsable=request.user, descripcion='QR permanente renovado' if accion == 'renovar' else 'QR permanente revocado', cambios={'anteriores': anterior, 'nuevos': nuevos})
        registrar_accion_segura(request.user, 'qr_renovar' if accion == 'renovar' else 'qr_revocar', 'trabajadores', trabajador, anteriores=anterior, nuevos=nuevos)
    return redirect('administrador_trabajador_detalle', pk=pk)
