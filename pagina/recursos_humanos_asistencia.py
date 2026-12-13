import calendar
from datetime import date

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .acceso import trabajadores_visibles
from .asistencias_atlas import guardar_con_historial
from .models import Asistencia, HistorialAsistencia, Trabajador
from .operaciones import contexto
from .roles import RECURSOS_HUMANOS, obtener_rol, puede
from .transacciones import transaction, obtener_bloqueado


def _exigir_rrhh(usuario, permiso='pagina.view_asistencia'):
    if obtener_rol(usuario) != RECURSOS_HUMANOS or not puede(usuario, permiso):
        raise PermissionDenied


class AsistenciaRHForm(forms.ModelForm):
    class Meta:
        model = Asistencia
        fields = ('trabajador', 'fecha', 'estado', 'entrada', 'salida', 'observaciones')
        widgets = {
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'entrada': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'salida': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        if not self.instance.registrada_por_id:
            self.instance.registrada_por = actor
        visibles = trabajadores_visibles(actor)
        self.fields['trabajador'].queryset = visibles.filter(
            Q(activo=True) | Q(pk=self.instance.trabajador_id)
        ).order_by('primer_apellido', 'primer_nombre')

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        instancia = self.instance
        for campo, valor in datos.items():
            if campo != 'trabajador':
                setattr(instancia, campo, valor)
        instancia.trabajador = datos.get('trabajador')
        instancia.full_clean()
        return datos


class CorreccionAsistenciaRHForm(AsistenciaRHForm):
    motivo = forms.CharField(
        min_length=5, max_length=500, required=True, label='Motivo de la corrección',
        widget=forms.Textarea(attrs={'rows': 3}),
    )


class FiltroAsistenciaRHForm(forms.Form):
    buscar = forms.CharField(required=False, max_length=120, label='RUT, nombre o apellido')
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    estado = forms.ChoiceField(required=False, choices=[('', 'Todos los estados'), *Asistencia.ESTADOS])
    rol_laboral = forms.ChoiceField(required=False, choices=[('', 'Todos los roles'), *Trabajador.RolLaboral.choices])
    huerto = forms.CharField(required=False, max_length=120)
    supervisor = forms.ModelChoiceField(required=False, queryset=None, label='Supervisor / cuadrilla')
    planillera = forms.ModelChoiceField(required=False, queryset=None, label='Planillera')

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        visibles = trabajadores_visibles(actor)
        self.fields['supervisor'].queryset = visibles.exclude(supervisor__isnull=True).values_list(
            'supervisor_id', flat=True
        )
        self.fields['planillera'].queryset = visibles.exclude(planillera__isnull=True).values_list(
            'planillera_id', flat=True
        )
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.fields['supervisor'].queryset = User.objects.filter(pk__in=self.fields['supervisor'].queryset).order_by('username')
        self.fields['planillera'].queryset = User.objects.filter(pk__in=self.fields['planillera'].queryset).order_by('username')

    def clean(self):
        datos = super().clean()
        if datos.get('desde') and datos.get('hasta') and datos['desde'] > datos['hasta']:
            raise forms.ValidationError('La fecha inicial debe ser anterior o igual a la fecha final.')
        return datos


def _base(request):
    datos = contexto(request.user)
    datos['url_panel_rrhh_asistencia'] = reverse('rrhh_asistencia_panel')
    return datos


def _fecha(valor):
    if not valor:
        return timezone.localdate()
    try:
        resultado = date.fromisoformat(valor)
    except (TypeError, ValueError):
        raise Http404('La fecha solicitada no es válida.') from None
    if resultado > timezone.localdate():
        raise Http404('La fecha solicitada no puede ser futura.')
    return resultado


def _filtrar_asistencias(request, form):
    trabajadores = trabajadores_visibles(request.user)
    qs = Asistencia.objects.select_related('trabajador', 'registrada_por', 'actualizada_por').filter(
        trabajador__in=trabajadores
    )
    datos = form.cleaned_data
    texto = (datos.get('buscar') or '').strip()
    if texto:
        qs = qs.filter(Q(trabajador__rut__icontains=texto) | Q(trabajador__primer_nombre__icontains=texto) |
                       Q(trabajador__segundo_nombre__icontains=texto) | Q(trabajador__primer_apellido__icontains=texto) |
                       Q(trabajador__segundo_apellido__icontains=texto))
    if datos.get('desde'):
        qs = qs.filter(fecha__gte=datos['desde'])
    if datos.get('hasta'):
        qs = qs.filter(fecha__lte=datos['hasta'])
    if datos.get('estado'):
        qs = qs.filter(estado=datos['estado'])
    if datos.get('rol_laboral'):
        qs = qs.filter(trabajador__rol_laboral=datos['rol_laboral'])
    if datos.get('huerto'):
        qs = qs.filter(trabajador__huerto_asignado__icontains=datos['huerto'].strip())
    if datos.get('supervisor'):
        qs = qs.filter(trabajador__supervisor=datos['supervisor'])
    if datos.get('planillera'):
        qs = qs.filter(trabajador__planillera=datos['planillera'])
    return qs


@login_required
@require_GET
@never_cache
def panel(request):
    _exigir_rrhh(request.user)
    fecha = _fecha(request.GET.get('fecha'))
    trabajadores = trabajadores_visibles(request.user).filter(activo=True)
    registros = Asistencia.objects.select_related('trabajador').filter(trabajador__in=trabajadores, fecha=fecha)
    presentes = registros.filter(estado='presente').count()
    ausentes = registros.filter(estado__in=('ausente', 'permiso')).count()
    atrasados = registros.filter(estado='atrasado').count()
    sin_salida = registros.filter(estado__in=('presente', 'atrasado'), entrada__isnull=False, salida__isnull=True).count()
    datos = _base(request)
    datos.update(fecha=fecha, total_trabajadores=trabajadores.count(), presentes=presentes,
                 ausentes=ausentes, atrasados=atrasados, sin_registro=max(trabajadores.count() - registros.count(), 0),
                 sin_salida=sin_salida, registros=registros.order_by('trabajador__primer_apellido'))
    return render(request, 'pagina/recursos_humanos_asistencia.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def consulta(request):
    _exigir_rrhh(request.user)
    form = FiltroAsistenciaRHForm(request.GET or None, actor=request.user)
    registros = _filtrar_asistencias(request, form) if request.GET and form.is_valid() else Asistencia.objects.select_related(
        'trabajador', 'registrada_por', 'actualizada_por',
    ).filter(trabajador__in=trabajadores_visibles(request.user))
    datos = _base(request)
    datos.update(form=form, registros=registros.order_by('-fecha', 'trabajador__primer_apellido')[:300])
    return render(request, 'pagina/recursos_humanos_asistencia_consulta.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_manual(request):
    _exigir_rrhh(request.user, 'pagina.add_asistencia')
    form = AsistenciaRHForm(request.POST or None, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        datos = form.cleaned_data
        if Asistencia.objects.filter(trabajador=datos['trabajador'], fecha=datos['fecha']).exists():
            form.add_error(None, 'Ya existe asistencia para este trabajador y fecha. Usa corregir para modificarla.')
        else:
            try:
                with transaction.atomic():
                    asistencia = Asistencia(**datos, registrada_por=request.user)
                    asistencia.full_clean()
                    guardar_con_historial(asistencia, request.user, accion='rrhh_registro_manual')
            except (ValidationError, IntegrityError) as error:
                form.add_error(None, error)
            else:
                return redirect('rrhh_asistencia_panel')
    datos = _base(request)
    datos['form'] = form
    return render(request, 'pagina/recursos_humanos_asistencia_form.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def corregir(request, pk):
    _exigir_rrhh(request.user, 'pagina.change_asistencia')
    asistencia = get_object_or_404(Asistencia.objects.select_related('trabajador'), pk=pk)
    if not trabajadores_visibles(request.user).filter(pk=asistencia.trabajador_id).exists():
        raise PermissionDenied
    anterior = Asistencia.objects.get(pk=asistencia.pk)
    form = CorreccionAsistenciaRHForm(request.POST or None, instance=asistencia, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                objeto = obtener_bloqueado(Asistencia.objects, pk=asistencia.pk)
                anterior = Asistencia.objects.get(pk=objeto.pk)
                for campo, valor in form.cleaned_data.items():
                    if campo != 'motivo':
                        setattr(objeto, campo, valor)
                objeto.validada = False
                objeto.validada_por = None
                objeto.full_clean()
                guardar_con_historial(objeto, request.user, anterior, 'rrhh_correccion', form.cleaned_data['motivo'])
        except (ValidationError, IntegrityError) as error:
            form.add_error(None, error)
        else:
            return redirect('rrhh_asistencia_consulta')
    datos = _base(request)
    datos.update(form=form, asistencia=asistencia, titulo='Corregir asistencia')
    return render(request, 'pagina/recursos_humanos_asistencia_form.html', datos)


@login_required
@require_GET
@never_cache
def calendario(request, pk):
    _exigir_rrhh(request.user)
    trabajador = get_object_or_404(trabajadores_visibles(request.user), pk=pk)
    try:
        anio = int(request.GET.get('anio', timezone.localdate().year))
        mes = int(request.GET.get('mes', timezone.localdate().month))
        if not 2000 <= anio <= 2100 or not 1 <= mes <= 12:
            raise ValueError
    except (TypeError, ValueError):
        raise Http404('El mes solicitado no es válido.') from None
    inicio, fin = date(anio, mes, 1), date(anio, mes, calendar.monthrange(anio, mes)[1])
    registros = {a.fecha: a for a in Asistencia.objects.select_related('registrada_por', 'actualizada_por').filter(trabajador=trabajador, fecha__range=(inicio, fin))}
    semanas = []
    for semana in calendar.monthcalendar(anio, mes):
        dias = []
        for numero in semana:
            if not numero:
                dias.append(None)
                continue
            fecha = date(anio, mes, numero)
            registro = registros.get(fecha)
            dias.append({'fecha': fecha, 'registro': registro, 'estado_codigo': registro.estado if registro else 'sin-registro'})
        semanas.append(dias)
    anterior = date(anio - (mes == 1), 12 if mes == 1 else mes - 1, 1)
    siguiente = date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1)
    datos = _base(request)
    datos.update(trabajador=trabajador, semanas=semanas, mes=inicio, mes_anterior=anterior,
                 mes_siguiente=siguiente, nombres_estado=dict(Asistencia.ESTADOS))
    return render(request, 'pagina/recursos_humanos_asistencia_calendario.html', datos)


@login_required
@require_GET
@never_cache
def historial(request, pk):
    _exigir_rrhh(request.user)
    asistencia = get_object_or_404(Asistencia.objects.select_related('trabajador'), pk=pk)
    if not trabajadores_visibles(request.user).filter(pk=asistencia.trabajador_id).exists():
        raise PermissionDenied
    datos = _base(request)
    datos.update(asistencia=asistencia, movimientos=asistencia.historial.select_related('responsable').all())
    return render(request, 'pagina/historial_asistencia.html', datos)
