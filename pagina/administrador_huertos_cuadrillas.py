"""Gestión administrativa de huertos, cuadrillas y asignaciones.

Este módulo es una fachada administrativa sobre los modelos y servicios de
asignaciones existentes. No crea un padrón paralelo ni atribuye producción sin
evidencia del registro original.
"""
import csv
import uuid
from decimal import Decimal

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .acceso import trabajadores_visibles
from .asignaciones import aplicar_asignacion
from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .models import Cosecha, Cuadrilla, EntregaCapacho, HistorialAsignacion, Huerto, Planilla, Trabajador
from .operaciones import contexto
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, PLANILLERO, obtener_rol, puede
from .transacciones import transaction


def exigir_administrador(usuario):
    if obtener_rol(usuario) != ADMINISTRADOR or not puede(usuario, 'pagina.gestionar_asignaciones'):
        raise PermissionDenied


class HuertoAdminForm(forms.ModelForm):
    class Meta:
        model = Huerto
        fields = ('codigo', 'nombre', 'ubicacion', 'descripcion', 'activo')
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 3})}


class CuadrillaAdminForm(forms.ModelForm):
    class Meta:
        model = Cuadrilla
        fields = ('codigo', 'nombre', 'huerto', 'responsable', 'activo')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['huerto'].queryset = Huerto.objects.filter(activo=True).order_by('nombre')
        self.fields['responsable'].queryset = __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model().objects.filter(
            is_active=True, groups__name=JEFE_CUADRILLA).distinct().order_by('username')

    def clean(self):
        cleaned = super().clean()
        huerto = cleaned.get('huerto')
        responsable = cleaned.get('responsable')
        if huerto and not huerto.activo:
            self.add_error('huerto', 'La cuadrilla debe pertenecer a un huerto activo.')
        if responsable and (not responsable.is_active or obtener_rol(responsable) != JEFE_CUADRILLA):
            self.add_error('responsable', 'El responsable debe ser un Jefe de cuadrilla activo y efectivo.')
        return cleaned


class AsignacionAdminForm(forms.Form):
    trabajador = forms.ModelChoiceField(queryset=Trabajador.objects.none())
    huerto = forms.ModelChoiceField(queryset=Huerto.objects.filter(activo=True), required=False)
    cuadrilla = forms.ModelChoiceField(queryset=Cuadrilla.objects.filter(activo=True).select_related('huerto'), required=False)
    planillera = forms.ModelChoiceField(queryset=__import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model().objects.none(), required=False)
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))
    fecha_efectiva = forms.DateField(initial=timezone.localdate, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = Trabajador.objects.filter(activo=True).order_by('primer_apellido', 'primer_nombre')
        self.fields['planillera'].queryset = __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model().objects.filter(
            is_active=True, groups__name=PLANILLERO).distinct().order_by('username')

    def clean(self):
        cleaned = super().clean()
        cuadrilla = cleaned.get('cuadrilla')
        huerto = cleaned.get('huerto')
        if cuadrilla and huerto and cuadrilla.huerto_id != huerto.pk:
            self.add_error('cuadrilla', 'La cuadrilla no pertenece al huerto seleccionado.')
        return cleaned


class AsignacionMultipleAdminForm(AsignacionAdminForm):
    trabajador = forms.ModelMultipleChoiceField(queryset=Trabajador.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = Trabajador.objects.filter(activo=True).order_by('primer_apellido', 'primer_nombre')


def _trabajadores_admin():
    return trabajadores_visibles(type('RequestUser', (), {'is_authenticated': True, 'is_active': True})())


def _inconsistencias():
    qs = Trabajador.objects.select_related('huerto', 'cuadrilla', 'planillera', 'supervisor').filter(activo=True)
    resultado = []
    for trabajador in qs:
        motivos = []
        if trabajador.huerto_id and not trabajador.huerto.activo:
            motivos.append('huerto inactivo')
        if trabajador.cuadrilla_id and not trabajador.cuadrilla.activo:
            motivos.append('cuadrilla inactiva')
        if trabajador.cuadrilla_id and trabajador.cuadrilla.huerto_id and trabajador.cuadrilla.huerto_id != trabajador.huerto_id:
            motivos.append('huerto distinto al de la cuadrilla')
        if trabajador.cuadrilla_id and obtener_rol(trabajador.cuadrilla.responsable) != JEFE_CUADRILLA:
            motivos.append('responsable sin rol Jefe efectivo')
        if motivos:
            resultado.append({'trabajador': trabajador, 'motivos': ', '.join(motivos)})
    return resultado


def _contexto(request, **extra):
    trabajadores = Trabajador.objects.select_related('huerto', 'cuadrilla', 'planillera', 'usuario').order_by('primer_apellido', 'primer_nombre')
    buscar = (request.GET.get('buscar') or '').strip()[:120]
    if buscar:
        trabajadores = trabajadores.filter(Q(rut__icontains=buscar) | Q(primer_nombre__icontains=buscar) | Q(primer_apellido__icontains=buscar))
    if request.GET.get('estado') in ('activo', 'inactivo'):
        trabajadores = trabajadores.filter(activo=request.GET['estado'] == 'activo')
    if request.GET.get('huerto'):
        trabajadores = trabajadores.filter(huerto_id=request.GET['huerto'])
    if request.GET.get('cuadrilla'):
        trabajadores = trabajadores.filter(cuadrilla_id=request.GET['cuadrilla'])
    if request.GET.get('planillera'):
        trabajadores = trabajadores.filter(planillera_id=request.GET['planillera'])
    huertos = Huerto.objects.annotate(cantidad_trabajadores=Count('trabajadores', distinct=True)).order_by('nombre')
    cuadrillas = Cuadrilla.objects.select_related('huerto', 'responsable').annotate(cantidad_trabajadores=Count('trabajadores', distinct=True)).order_by('nombre')
    indicadores = {
        'huertos_activos': huertos.filter(activo=True).count(),
        'huertos_inactivos': huertos.filter(activo=False).count(),
        'cuadrillas_activas': cuadrillas.filter(activo=True).count(),
        'cuadrillas_inactivas': cuadrillas.filter(activo=False).count(),
        'trabajadores_asignados': trabajadores.filter(huerto__isnull=False).distinct().count(),
        'cosecheros': trabajadores.filter(rol_laboral=Trabajador.RolLaboral.COSECHADOR, activo=True).count(),
        'planilleras': __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model().objects.filter(is_active=True, groups__name=PLANILLERO).distinct().count(),
        'jefes': __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model().objects.filter(is_active=True, groups__name=JEFE_CUADRILLA).distinct().count(),
        'sin_huerto': trabajadores.filter(activo=True, huerto__isnull=True).count(),
        'sin_cuadrilla': trabajadores.filter(activo=True, cuadrilla__isnull=True).count(),
        'cuadrillas_sin_responsable': cuadrillas.filter(activo=True, responsable__isnull=True).count(),
        'planillas_abiertas': Planilla.objects.filter(cerrada=False).count(),
        'inconsistencias': len(_inconsistencias()),
    }
    datos = contexto(request.user)
    datos.update(indicadores, huertos=huertos, cuadrillas=cuadrillas,
                 trabajadores=Paginator(trabajadores, 50).get_page(request.GET.get('page')),
                 sin_huerto=trabajadores.filter(activo=True, huerto__isnull=True)[:50],
                 sin_cuadrilla=trabajadores.filter(activo=True, cuadrilla__isnull=True)[:50],
                 inconsistencias=_inconsistencias()[:50],
                 seccion_administrador_estructura=True)
    datos.update(extra)
    return datos


@require_GET
@never_cache
def panel(request):
    exigir_administrador(request.user)
    return render(request, 'pagina/administrador_huertos_cuadrillas.html', _contexto(request))


@require_http_methods(['GET', 'POST'])
@never_cache
def huerto(request, pk=None):
    exigir_administrador(request.user)
    objeto = get_object_or_404(Huerto, pk=pk) if pk else None
    original_activo = objeto.activo if objeto else None
    form = HuertoAdminForm(request.POST or None, instance=objeto)
    if request.method == 'POST' and form.is_valid():
        if objeto and original_activo and request.POST.get('activo', '') in ('', '0', 'false', 'off'):
            dependencias = (Trabajador.objects.filter(huerto_id=objeto.pk, activo=True).exists()
                            or Cuadrilla.objects.filter(huerto_id=objeto.pk, activo=True).exists()
                            or Planilla.objects.filter(huerto=objeto.nombre, cerrada=False).exists())
            if dependencias:
                form.add_error(None, 'No se puede desactivar un huerto con trabajadores, cuadrillas o planillas abiertas.')
                return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Editar huerto'))
        desactivando = objeto and original_activo and (not form.cleaned_data.get('activo', False) or request.POST.get('activo', '') in ('', '0', 'false', 'off'))
        if desactivando:
            if Trabajador.objects.filter(huerto=objeto, activo=True).exists() or Cuadrilla.objects.filter(huerto=objeto, activo=True).exists() or Planilla.objects.filter(huerto=objeto.nombre, cerrada=False).exists():
                form.add_error(None, 'No se puede desactivar un huerto con trabajadores, cuadrillas o planillas abiertas.')
            else:
                form = form
        if not form.errors:
            try:
                with transaction.atomic():
                    guardado = form.save(commit=False)
                    guardado.actualizado_en = timezone.now()
                    guardado.full_clean(); guardado.save()
                    registrar_accion_segura(request.user, 'editar_huerto' if objeto else 'crear_huerto', 'huertos_cuadrillas', guardado)
            except (ValidationError, IntegrityError):
                form.add_error(None, 'No se pudo guardar el huerto; verifica el código y las dependencias abiertas.')
            else:
                return redirect('administrador_huertos_cuadrillas')
    return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Editar huerto' if objeto else 'Crear huerto'))


@require_http_methods(['GET', 'POST'])
@never_cache
def cuadrilla(request, pk=None):
    exigir_administrador(request.user)
    objeto = get_object_or_404(Cuadrilla, pk=pk) if pk else None
    original_activo = objeto.activo if objeto else None
    responsable_anterior = objeto.responsable_id if objeto else None
    form = CuadrillaAdminForm(request.POST or None, instance=objeto)
    if request.method == 'POST' and form.is_valid():
        if objeto and original_activo and not form.cleaned_data['activo'] and (Trabajador.objects.filter(cuadrilla=objeto, activo=True).exists() or Planilla.objects.filter(trabajadores__in=Trabajador.objects.filter(cuadrilla=objeto), cerrada=False).exists()):
            form.add_error(None, 'No se puede desactivar una cuadrilla con operaciones abiertas.')
        if not form.errors:
            try:
                with transaction.atomic():
                    guardado = form.save(commit=False); guardado.actualizado_en = timezone.now(); guardado.full_clean(); guardado.save()
                    registrar_accion_segura(request.user, 'editar_cuadrilla' if objeto else 'crear_cuadrilla', 'huertos_cuadrillas', guardado, anteriores={'responsable': responsable_anterior}, nuevos={'responsable': guardado.responsable_id})
            except (ValidationError, IntegrityError):
                form.add_error(None, 'No se pudo guardar la cuadrilla; verifica el código, huerto y responsable.')
            else:
                return redirect('administrador_huertos_cuadrillas')
    return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Editar cuadrilla' if objeto else 'Crear cuadrilla'))


@require_http_methods(['GET', 'POST'])
@never_cache
def asignar(request):
    exigir_administrador(request.user)
    form = AsignacionAdminForm(request.POST or None)
    if request.method == 'GET':
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar trabajador'))
    if not form.is_valid():
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar trabajador'), status=400)
    datos = form.cleaned_data
    trabajador = datos['trabajador']; cuadrilla_obj = datos.get('cuadrilla'); huerto = datos.get('huerto')
    if cuadrilla_obj and not huerto:
        huerto = cuadrilla_obj.huerto
    if cuadrilla_obj and (not cuadrilla_obj.huerto_id or not cuadrilla_obj.huerto.activo):
        form.add_error('cuadrilla', 'La cuadrilla debe pertenecer a un huerto activo.')
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar trabajador'), status=400)
    try:
        with transaction.atomic():
            aplicar_asignacion(trabajador, request.user, huerto=huerto, cuadrilla=cuadrilla_obj, planillera=datos.get('planillera'), motivo=datos['motivo'], vigencia=datos['fecha_efectiva'])
    except (ValidationError, IntegrityError) as error:
        form.add_error(None, '; '.join(getattr(error, 'messages', [str(error)])))
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar trabajador'), status=400)
    return redirect('administrador_huertos_cuadrillas')


@require_http_methods(['GET', 'POST'])
@never_cache
def asignar_multiples(request):
    exigir_administrador(request.user)
    form = AsignacionMultipleAdminForm(request.POST or None)
    if request.method == 'GET':
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar múltiples trabajadores'))
    if not form.is_valid():
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar múltiples trabajadores'), status=400)
    datos = form.cleaned_data
    cuadrilla_obj = datos.get('cuadrilla')
    huerto = datos.get('huerto') or (cuadrilla_obj.huerto if cuadrilla_obj else None)
    if cuadrilla_obj and (not cuadrilla_obj.huerto_id or not cuadrilla_obj.huerto.activo):
        form.add_error('cuadrilla', 'La cuadrilla debe pertenecer a un huerto activo.')
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar múltiples trabajadores'), status=400)
    operacion = uuid.uuid4().hex[:12]
    try:
        with transaction.atomic():
            for trabajador in datos['trabajador']:
                aplicar_asignacion(trabajador, request.user, huerto=huerto, cuadrilla=cuadrilla_obj, planillera=datos.get('planillera'), motivo=f'[operacion:{operacion}] {datos["motivo"]}', vigencia=datos['fecha_efectiva'] or timezone.localdate())
            registrar_accion_segura(request.user, 'asignacion_multiple', 'huertos_cuadrillas', cuadrilla_obj or huerto,
                                    nuevos={'operacion': operacion, 'trabajadores': [str(x.pk) for x in datos['trabajador']], 'fecha_efectiva': str(datos['fecha_efectiva']), 'motivo': datos['motivo']})
    except (ValidationError, IntegrityError) as error:
        form.add_error(None, '; '.join(getattr(error, 'messages', [str(error)])))
        return render(request, 'pagina/administrador_huertos_cuadrillas_form.html', _contexto(request, form=form, titulo='Asignar múltiples trabajadores'), status=400)
    return redirect('administrador_huertos_cuadrillas')


@require_GET
@never_cache
def detalle_huerto(request, pk):
    exigir_administrador(request.user)
    objeto = get_object_or_404(Huerto.objects.prefetch_related('trabajadores', 'cuadrillas'), pk=pk)
    cosechas = Cosecha.objects.filter(huerto__iexact=objeto.nombre)
    entregas = EntregaCapacho.objects.filter(planilla__huerto__iexact=objeto.nombre)
    return render(request, 'pagina/administrador_huertos_cuadrillas_detalle.html', _contexto(request, huerto=objeto, produccion_kilos=cosechas.aggregate(total=Sum('kilos'))['total'] or Decimal('0'), produccion_bins=cosechas.aggregate(total=Sum('bins'))['total'] or 0, capachos=entregas.aggregate(total=Sum('cantidad'))['total'] or 0))


@require_GET
@never_cache
def detalle_cuadrilla(request, pk):
    exigir_administrador(request.user)
    objeto = get_object_or_404(Cuadrilla.objects.select_related('huerto', 'responsable').prefetch_related('trabajadores'), pk=pk)
    ids = objeto.trabajadores.values('pk')
    cosechas = Cosecha.objects.filter(trabajador_id__in=ids)
    entregas = EntregaCapacho.objects.filter(trabajador_id__in=ids)
    return render(request, 'pagina/administrador_huertos_cuadrillas_detalle.html', _contexto(request, cuadrilla=objeto, produccion_kilos=cosechas.aggregate(total=Sum('kilos'))['total'] or Decimal('0'), produccion_bins=cosechas.aggregate(total=Sum('bins'))['total'] or 0, capachos=entregas.aggregate(total=Sum('cantidad'))['total'] or 0))


@require_GET
@never_cache
def planilleras(request):
    exigir_administrador(request.user)
    User = __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model()
    cuentas = User.objects.filter(is_active=True, groups__name=PLANILLERO).distinct().prefetch_related('huertos_asignados')
    filas = []
    for cuenta in cuentas:
        trabajadores = Trabajador.objects.filter(planillera=cuenta, activo=True)
        filas.append({'cuenta': cuenta, 'huertos': list(cuenta.huertos_asignados.filter(activo=True)), 'trabajadores': trabajadores.count(), 'cuadrillas': trabajadores.exclude(cuadrilla__isnull=True).values('cuadrilla').distinct().count(), 'planillas_abiertas': Planilla.objects.filter(creada_por=cuenta, cerrada=False).count()})
    return render(request, 'pagina/administrador_huertos_cuadrillas_planilleras.html', _contexto(request, planilleras=filas))


@require_POST
@never_cache
def asignar_planillera(request):
    exigir_administrador(request.user)
    User = __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model()
    planillera = get_object_or_404(User, pk=request.POST.get('planillera'))
    huerto = get_object_or_404(Huerto, pk=request.POST.get('huerto'))
    motivo = (request.POST.get('motivo') or '').strip()
    if obtener_rol(planillera) != PLANILLERO or not planillera.is_active or not huerto.activo or len(motivo) < 5:
        raise ValidationError('La Planillera, el huerto y el motivo deben ser válidos.')
    with transaction.atomic():
        huerto.planilleras.add(planillera)
        registrar_accion_segura(request.user, 'asignar_planillera_huerto', 'huertos_cuadrillas', huerto, nuevos={'planillera': planillera.pk, 'motivo': motivo})
    return redirect('administrador_planilleras_estructura')


@require_POST
@never_cache
def retirar_planillera(request):
    exigir_administrador(request.user)
    User = __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model()
    planillera = get_object_or_404(User, pk=request.POST.get('planillera'))
    huerto = get_object_or_404(Huerto, pk=request.POST.get('huerto'))
    motivo = (request.POST.get('motivo') or '').strip()
    if len(motivo) < 5:
        raise ValidationError('Indica un motivo de al menos 5 caracteres.')
    trabajadores = list(Trabajador.objects.filter(planillera=planillera, huerto=huerto, activo=True))
    with transaction.atomic():
        for trabajador in trabajadores:
            aplicar_asignacion(trabajador, request.user, quitar_planillera=True, motivo=motivo, vigencia=timezone.localdate())
        huerto.planilleras.remove(planillera)
        registrar_accion_segura(request.user, 'retirar_planillera_huerto', 'huertos_cuadrillas', huerto, nuevos={'planillera': planillera.pk, 'trabajadores': [x.pk for x in trabajadores], 'motivo': motivo})
    return redirect('administrador_planilleras_estructura')


@require_GET
@never_cache
def historial(request):
    exigir_administrador(request.user)
    movimientos = HistorialAsignacion.objects.select_related('trabajador', 'usuario_responsable').order_by('-fecha', '-pk')
    return render(request, 'pagina/administrador_huertos_cuadrillas_historial.html', _contexto(request, movimientos=Paginator(movimientos, 50).get_page(request.GET.get('page'))))


@require_GET
@never_cache
def reporte(request):
    exigir_administrador(request.user)
    tipo = request.GET.get('tipo', 'trabajadores')
    if tipo in {'planilleras', 'responsables', 'inconsistencias', 'historial', 'produccion'}:
        User = __import__('django.contrib.auth', fromlist=['get_user_model']).get_user_model()
        if tipo == 'planilleras':
            cuentas = User.objects.filter(is_active=True, groups__name=PLANILLERO).distinct().order_by('username')[:5000]
            columnas = ('Usuario', 'Huertos autorizados', 'Trabajadores activos', 'Cuadrillas', 'Planillas abiertas')
            filas = []
            for cuenta in cuentas:
                trabajadores = Trabajador.objects.filter(planillera=cuenta, activo=True)
                filas.append((cuenta.get_username(), cuenta.huertos_asignados.filter(activo=True).count(), trabajadores.count(), trabajadores.exclude(cuadrilla__isnull=True).values('cuadrilla_id').distinct().count(), Planilla.objects.filter(creada_por=cuenta, cerrada=False).count()))
        elif tipo == 'responsables':
            filas_qs = Cuadrilla.objects.select_related('huerto', 'responsable').order_by('nombre')[:5000]
            columnas = ('Cuadrilla', 'Huerto', 'Responsable', 'Rol efectivo', 'Activa')
            filas = [(x.nombre, x.huerto.nombre if x.huerto else '', x.responsable.get_username() if x.responsable else '', obtener_rol(x.responsable) if x.responsable else '', 'Si' if x.activo else 'No') for x in filas_qs]
        elif tipo == 'inconsistencias':
            columnas = ('RUT', 'Trabajador', 'Motivos')
            filas = [(x['trabajador'].rut, x['trabajador'].nombre_completo, x['motivos']) for x in _inconsistencias()[:5000]]
        elif tipo == 'historial':
            movimientos = HistorialAsignacion.objects.select_related('trabajador', 'usuario_responsable').order_by('-fecha', '-pk')[:5000]
            columnas = ('Fecha', 'Trabajador', 'Responsable', 'Motivo')
            filas = [(x.fecha, x.trabajador.nombre_completo if x.trabajador else '', x.usuario_responsable.get_username() if x.usuario_responsable else '', getattr(x, 'motivo', '')) for x in movimientos]
        else:
            cosechas = Cosecha.objects.select_related('trabajador').order_by('-fecha', '-pk')[:5000]
            columnas = ('Fecha', 'Trabajador', 'Kilos', 'Bines', 'Huerto')
            filas = [(x.fecha, x.trabajador.nombre_completo if x.trabajador else '', x.kilos, x.bins, x.huerto) for x in cosechas]
        formato = request.GET.get('formato', 'csv')
        if formato == 'csv':
            respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
            respuesta['Content-Disposition'] = f'attachment; filename="huertos_cuadrillas_{tipo}.csv"'
            respuesta.write('\ufeff'); escritor = csv.writer(respuesta); escritor.writerow(columnas); escritor.writerows(filas)
        elif formato in ('xlsx', 'pdf'):
            respuesta = exportar_tabla(f'Huertos y cuadrillas - {tipo}', columnas, filas, formato, f'huertos_cuadrillas_{tipo}', 'Registros autorizados')
        else:
            return HttpResponse('Formato no permitido.', status=400)
        registrar_accion_segura(request.user, 'exportar_huertos_cuadrillas', 'huertos_cuadrillas', anteriores={'formato': formato, 'tipo': tipo}, nuevos={'registros': len(filas)})
        respuesta['Cache-Control'] = 'private, no-store'
        return respuesta
    if request.GET.get('tipo') == 'cuadrillas':
        filas_qs = Cuadrilla.objects.select_related('huerto', 'responsable').order_by('nombre')[:5000]
        columnas = ('Código', 'Cuadrilla', 'Huerto', 'Responsable', 'Activa', 'Trabajadores')
        filas = [(x.codigo, x.nombre, x.huerto.nombre if x.huerto else '', x.responsable.get_username() if x.responsable else '', 'Sí' if x.activo else 'No', x.trabajadores.count()) for x in filas_qs]
    else:
        filas_qs = Trabajador.objects.select_related('huerto', 'cuadrilla').order_by('primer_apellido', 'primer_nombre')[:5000]
        columnas = ('RUT', 'Trabajador', 'Huerto', 'Cuadrilla', 'Activo')
        filas = [(x.rut, x.nombre_completo, x.huerto.nombre if x.huerto else x.huerto_asignado, x.cuadrilla.nombre if x.cuadrilla else '', 'Sí' if x.activo else 'No') for x in filas_qs]
    formato = request.GET.get('formato', 'csv')
    if formato == 'csv':
        salida = HttpResponse(content_type='text/csv; charset=utf-8'); salida['Content-Disposition'] = 'attachment; filename="huertos_cuadrillas.csv"'; salida.write('\ufeff'); escritor = csv.writer(salida); escritor.writerow(columnas); escritor.writerows(filas); respuesta = salida
    elif formato in ('xlsx', 'pdf'):
        respuesta = exportar_tabla('Huertos y cuadrillas', columnas, filas, formato, 'huertos_cuadrillas', 'Registros autorizados')
    else:
        return HttpResponse('Formato no permitido.', status=400)
    registrar_accion_segura(request.user, 'exportar_huertos_cuadrillas', 'huertos_cuadrillas', anteriores={'formato': formato}, nuevos={'registros': len(filas)})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta

