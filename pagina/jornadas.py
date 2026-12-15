import calendar
from datetime import date, datetime, timedelta

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_GET

from .acceso import trabajadores_visibles
from .auditoria import registrar_accion_segura
from .fechas import limites_dia_local
from .models import (AsignacionHorario, Asistencia, ContratoLaboral, Cuadrilla,
                     HistorialJornadaLaboral, HorarioLaboral, Huerto,
                     LicenciaLaboral, PermisoLaboral, TurnoLaboral,
                     VacacionLaboral, Trabajador)
from .operaciones import contexto
from .roles import ADMINISTRADOR, RECURSOS_HUMANOS, obtener_rol, puede
from .transacciones import transaction

DIAS_SEMANA = ('lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo')


def segundos_jornada(entrada, salida):
    """Calcula tiempo transcurrido, incluyendo una salida al día siguiente."""
    if entrada is None or salida is None:
        return None
    inicio = datetime.combine(date.min, entrada)
    fin = datetime.combine(date.min, salida)
    if fin < inicio:
        fin += timedelta(days=1)
    return int((fin - inicio).total_seconds())


def horas_efectivas(entrada, salida, descanso_inicio=None, descanso_fin=None, descanso_computa=False):
    segundos = segundos_jornada(entrada, salida)
    if segundos is None:
        return None
    if descanso_inicio and descanso_fin and not descanso_computa:
        descanso = segundos_jornada(descanso_inicio, descanso_fin)
        if descanso is not None:
            segundos = max(0, segundos - descanso)
    return round(segundos / 3600, 2)


def exigir_jornadas(usuario):
    if obtener_rol(usuario) not in (ADMINISTRADOR, RECURSOS_HUMANOS) or not puede(usuario, 'pagina.gestionar_jornadas'):
        raise PermissionDenied


class HorarioForm(forms.ModelForm):
    dias_trabajo = forms.MultipleChoiceField(
        choices=((d, d.replace('_', ' ').title()) for d in ('lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo')),
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = HorarioLaboral
        fields = ('identificador', 'nombre', 'dias_trabajo', 'hora_entrada', 'hora_salida', 'descanso_inicio', 'descanso_fin', 'descanso_computa', 'activo')
        widgets = {campo: forms.TimeInput(format='%H:%M', attrs={'type': 'time'}) for campo in ('hora_entrada', 'hora_salida', 'descanso_inicio', 'descanso_fin')}

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        self.instance.dias_trabajo = datos.get('dias_trabajo', [])
        return datos


class TurnoForm(forms.ModelForm):
    class Meta:
        model = TurnoLaboral
        fields = ('identificador', 'nombre', 'tipo', 'horario', 'vigencia_desde', 'vigencia_hasta', 'activo')
        widgets = {campo: forms.DateInput(attrs={'type': 'date'}) for campo in ('vigencia_desde', 'vigencia_hasta')}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['horario'].queryset = HorarioLaboral.objects.filter(activo=True).order_by('nombre')


class AsignacionHorarioForm(forms.ModelForm):
    motivo = forms.CharField(required=False, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))

    class Meta:
        model = AsignacionHorario
        fields = ('trabajador', 'horario', 'turno', 'desde', 'hasta', 'motivo')
        widgets = {campo: forms.DateInput(attrs={'type': 'date'}) for campo in ('desde', 'hasta')}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).filter(activo=True).order_by('primer_apellido', 'primer_nombre')
        self.fields['horario'].queryset = HorarioLaboral.objects.filter(activo=True).order_by('nombre')
        self.fields['turno'].queryset = TurnoLaboral.objects.filter(activo=True).order_by('-vigencia_desde')

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        trabajador, desde, hasta = datos['trabajador'], datos['desde'], datos.get('hasta')
        final = hasta or date.max
        for existente in AsignacionHorario.objects.filter(trabajador=trabajador).exclude(pk=self.instance.pk):
            if existente.desde <= final and (existente.hasta or date.max) >= desde:
                raise forms.ValidationError('El trabajador ya tiene una asignación de horario superpuesta.')
        for campo, valor in datos.items():
            if campo in {field.name for field in self.instance._meta.fields}:
                setattr(self.instance, campo, valor)
        return datos


class AsignacionMultipleHorarioForm(forms.Form):
    trabajadores = forms.ModelMultipleChoiceField(queryset=Trabajador.objects.none(), required=True, label='Trabajadores', widget=forms.SelectMultiple(attrs={'size': 10}))
    huerto = forms.ModelChoiceField(queryset=Huerto.objects.none(), required=False, label='Filtrar por huerto')
    cuadrilla = forms.ModelChoiceField(queryset=Cuadrilla.objects.none(), required=False, label='Filtrar por cuadrilla')
    horario = forms.ModelChoiceField(queryset=HorarioLaboral.objects.none(), required=True)
    turno = forms.ModelChoiceField(queryset=TurnoLaboral.objects.none(), required=False)
    desde = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    motivo = forms.CharField(required=True, min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['huerto'].queryset = Huerto.objects.filter(activo=True).order_by('nombre')
        self.fields['cuadrilla'].queryset = Cuadrilla.objects.filter(activo=True).order_by('nombre')
        self.fields['horario'].queryset = HorarioLaboral.objects.filter(activo=True).order_by('nombre')
        self.fields['turno'].queryset = TurnoLaboral.objects.filter(activo=True).order_by('-vigencia_desde')
        self.fields['trabajadores'].queryset = trabajadores_visibles(actor).filter(activo=True).select_related('huerto', 'cuadrilla').order_by('primer_apellido', 'primer_nombre')

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        trabajadores = datos.get('trabajadores')
        if datos.get('huerto'):
            trabajadores = trabajadores.filter(huerto=datos['huerto'])
        if datos.get('cuadrilla'):
            trabajadores = trabajadores.filter(cuadrilla=datos['cuadrilla'])
        if not trabajadores.exists():
            raise forms.ValidationError('La selección no contiene trabajadores del huerto o cuadrilla indicada.')
        desde, hasta = datos['desde'], datos.get('hasta') or date.max
        turno = datos.get('turno')
        if turno and (turno.vigencia_desde > desde or (turno.vigencia_hasta and turno.vigencia_hasta < hasta)):
            raise forms.ValidationError('El período solicitado queda fuera de la vigencia del turno.')
        for trabajador in trabajadores:
            if AsignacionHorario.objects.filter(trabajador=trabajador, desde__lte=hasta).filter(Q(hasta__isnull=True) | Q(hasta__gte=desde)).exists():
                raise forms.ValidationError(f'{trabajador.nombre_completo} ya tiene una asignación superpuesta.')
        datos['trabajadores_filtrados'] = trabajadores
        return datos


class VacacionForm(forms.ModelForm):
    class Meta:
        model = VacacionLaboral
        fields = ('trabajador', 'desde', 'hasta', 'observaciones')
        widgets = {campo: forms.DateInput(attrs={'type': 'date'}) for campo in ('desde', 'hasta')}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).filter(activo=True)

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        if datos['hasta'] < datos['desde']:
            raise forms.ValidationError('El período de vacaciones no es válido.')
        qs = VacacionLaboral.objects.filter(trabajador=datos['trabajador'], activa=True).exclude(pk=self.instance.pk)
        if qs.filter(desde__lte=datos['hasta'], hasta__gte=datos['desde']).exists():
            raise forms.ValidationError('El período se superpone con vacaciones existentes.')
        return datos


class PermisoForm(forms.ModelForm):
    class Meta:
        model = PermisoLaboral
        fields = ('trabajador', 'tipo', 'desde', 'hasta', 'motivo', 'estado', 'observaciones')
        widgets = {campo: forms.DateTimeInput(attrs={'type': 'datetime-local'}) for campo in ('desde', 'hasta')}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).filter(activo=True)

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        if datos['hasta'] <= datos['desde']:
            raise forms.ValidationError('El término debe ser posterior al inicio.')
        qs = PermisoLaboral.objects.filter(trabajador=datos['trabajador'], estado='registrado').exclude(pk=self.instance.pk)
        if qs.filter(desde__lt=datos['hasta'], hasta__gt=datos['desde']).exists():
            raise forms.ValidationError('El período se superpone con otro permiso.')
        return datos


class LicenciaForm(forms.ModelForm):
    class Meta:
        model = LicenciaLaboral
        fields = ('trabajador', 'desde', 'hasta', 'referencia_administrativa', 'estado')
        widgets = {campo: forms.DateInput(attrs={'type': 'date'}) for campo in ('desde', 'hasta')}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).filter(activo=True)

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        if datos['hasta'] < datos['desde']:
            raise forms.ValidationError('El término debe ser posterior o igual al inicio.')
        qs = LicenciaLaboral.objects.filter(trabajador=datos['trabajador'], estado='registrada').exclude(pk=self.instance.pk)
        if qs.filter(desde__lte=datos['hasta'], hasta__gte=datos['desde']).exists():
            raise forms.ValidationError('El período se superpone con otra licencia.')
        return datos


class CorreccionVacacionForm(VacacionForm):
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))


class CorreccionPermisoForm(PermisoForm):
    motivo_correccion = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))


class CorreccionLicenciaForm(LicenciaForm):
    motivo_correccion = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))


def _base(request):
    datos = contexto(request.user)
    datos['url_panel_rrhh_jornadas'] = reverse('rrhh_jornadas_panel')
    return datos


def _serializar(objeto):
    resultado = {}
    for campo in objeto._meta.fields:
        if campo.name in {'id', 'creado_en', 'actualizado_en', 'creado_por', 'responsable'}:
            continue
        valor = getattr(objeto, campo.name)
        resultado[campo.name] = str(valor) if valor is not None else ''
    return resultado


def _guardar_auditado(objeto, usuario, accion, anterior=None, motivo=''):
    historial = HistorialJornadaLaboral.objects.create(
        trabajador=getattr(objeto, 'trabajador', None), responsable=usuario,
        entidad=objeto.__class__.__name__, entidad_id=str(objeto.pk), accion=accion,
        motivo=motivo, valores_anteriores=anterior or {}, valores_nuevos=_serializar(objeto),
    )
    registrar_accion_segura(usuario, accion, 'jornadas_laborales', objeto,
                            anteriores={'entidad': historial.entidad, 'motivo': motivo},
                            nuevos={'entidad': historial.entidad, 'entidad_id': str(objeto.pk)})
    return historial


def _horas_trabajadas(trabajadores, fecha):
    registros = Asistencia.objects.select_related('trabajador').filter(trabajador__in=trabajadores, fecha=fecha)
    resultado = []
    for asistencia in registros:
        asignacion = AsignacionHorario.objects.select_related('horario').filter(
            trabajador=asistencia.trabajador, desde__lte=fecha,
        ).filter(Q(hasta__isnull=True) | Q(hasta__gte=fecha)).order_by('-desde').first()
        planificado = horas_efectivas(
            asignacion.horario.hora_entrada, asignacion.horario.hora_salida,
            asignacion.horario.descanso_inicio, asignacion.horario.descanso_fin,
            asignacion.horario.descanso_computa,
        ) if asignacion else None
        real = horas_efectivas(asistencia.entrada, asistencia.salida)
        resultado.append({'asistencia': asistencia, 'asignacion': asignacion, 'planificado': planificado, 'real': real,
                          'diferencia': round(real - planificado, 2) if real is not None and planificado is not None else None})
    return resultado


def _crear(request, form_class, template, modelo, accion):
    exigir_jornadas(request.user)
    objeto = modelo()
    form = form_class(request.POST or None, actor=request.user, instance=objeto)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                objeto = form.save(commit=False)
                if hasattr(objeto, 'creado_por_id'):
                    objeto.creado_por = request.user
                if hasattr(objeto, 'responsable_id'):
                    objeto.responsable = request.user
                objeto.full_clean()
                objeto.save()
                _guardar_auditado(objeto, request.user, accion)
        except (ValidationError, IntegrityError) as error:
            form.add_error(None, error)
        else:
            return redirect('rrhh_jornadas_panel')
    datos = _base(request)
    datos.update(form=form, titulo=f'Registrar {modelo._meta.verbose_name}')
    return render(request, template, datos)


@login_required
@require_GET
@never_cache
def panel(request):
    exigir_jornadas(request.user)
    fecha = request.GET.get('fecha') or timezone.localdate().isoformat()
    try:
        fecha = date.fromisoformat(fecha)
    except ValueError:
        raise PermissionDenied('Fecha inválida.') from None
    trabajadores = trabajadores_visibles(request.user).filter(activo=True)
    asignaciones = AsignacionHorario.objects.select_related('trabajador', 'horario', 'turno').filter(
        trabajador__in=trabajadores, desde__lte=fecha).filter(Q(hasta__isnull=True) | Q(hasta__gte=fecha))
    vacaciones = VacacionLaboral.objects.filter(trabajador__in=trabajadores, activa=True, desde__lte=fecha, hasta__gte=fecha)
    inicio, fin_exclusivo = limites_dia_local(fecha)
    permisos = PermisoLaboral.objects.filter(
        trabajador__in=trabajadores, estado='registrado',
        desde__lt=fin_exclusivo, hasta__gte=inicio,
    )
    licencias = LicenciaLaboral.objects.filter(trabajador__in=trabajadores, estado='registrada', desde__lte=fecha, hasta__gte=fecha)
    asistencia = {a.trabajador_id: a for a in Asistencia.objects.filter(trabajador__in=trabajadores, fecha=fecha)}
    datos = _base(request)
    datos.update(fecha=fecha, trabajadores=trabajadores, asignaciones=asignaciones, asistencia=asistencia,
                 indicadores={'programados': asignaciones.values('trabajador_id').distinct().count(),
                              'sin_horario': trabajadores.exclude(pk__in=asignaciones.values('trabajador_id')).count(),
                              'vacaciones': vacaciones.values('trabajador_id').distinct().count(),
                              'permisos': permisos.values('trabajador_id').distinct().count(),
                              'licencias': licencias.values('trabajador_id').distinct().count(),
                              'incompletas': sum(a.entrada is not None and a.salida is None for a in asistencia.values())},
                 vacaciones=vacaciones, permisos=permisos, licencias=licencias,
                 horas_trabajadas=_horas_trabajadas(trabajadores, fecha),
                 horarios=HorarioLaboral.objects.all(), turnos=TurnoLaboral.objects.select_related('horario').all(),
                 historial=HistorialJornadaLaboral.objects.select_related('responsable').all()[:100])
    return render(request, 'pagina/recursos_humanos_jornadas.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_horario(request):
    return _crear(request, HorarioForm, 'pagina/recursos_humanos_jornada_form.html', HorarioLaboral, 'crear_horario')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_turno(request):
    return _crear(request, TurnoForm, 'pagina/recursos_humanos_jornada_form.html', TurnoLaboral, 'crear_turno')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_asignacion(request):
    return _crear(request, AsignacionHorarioForm, 'pagina/recursos_humanos_jornada_form.html', AsignacionHorario, 'asignar_horario')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_asignaciones_multiples(request):
    exigir_jornadas(request.user)
    form = AsignacionMultipleHorarioForm(request.POST or None, actor=request.user)
    resumen = None
    if request.method == 'POST' and form.is_valid():
        trabajadores = list(form.cleaned_data['trabajadores_filtrados'])
        resumen = {
            'trabajadores': trabajadores, 'horario': form.cleaned_data['horario'],
            'turno': form.cleaned_data.get('turno'), 'desde': form.cleaned_data['desde'],
            'hasta': form.cleaned_data.get('hasta'), 'motivo': form.cleaned_data['motivo'],
        }
        if request.POST.get('confirmar') == '1':
            try:
                with transaction.atomic():
                    for trabajador in trabajadores:
                        asignacion = AsignacionHorario(
                            trabajador=trabajador, horario=form.cleaned_data['horario'],
                            turno=form.cleaned_data.get('turno'), desde=form.cleaned_data['desde'],
                            hasta=form.cleaned_data.get('hasta'), motivo=form.cleaned_data['motivo'], responsable=request.user,
                        )
                        asignacion.full_clean()
                        asignacion.save()
                        _guardar_auditado(asignacion, request.user, 'asignar_horario_multiple', motivo=form.cleaned_data['motivo'])
            except (ValidationError, IntegrityError):
                form.add_error(None, 'No se confirmó ninguna asignación porque una operación no pudo validarse o auditarse.')
            else:
                return redirect('rrhh_jornadas_panel')
    datos = _base(request)
    datos.update(form=form, titulo='Asignación múltiple de horarios y turnos', resumen=resumen)
    return render(request, 'pagina/recursos_humanos_jornada_form.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_vacacion(request):
    return _crear(request, VacacionForm, 'pagina/recursos_humanos_jornada_form.html', VacacionLaboral, 'crear_vacaciones')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_permiso(request):
    return _crear(request, PermisoForm, 'pagina/recursos_humanos_jornada_form.html', PermisoLaboral, 'crear_permiso')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar_licencia(request):
    return _crear(request, LicenciaForm, 'pagina/recursos_humanos_jornada_form.html', LicenciaLaboral, 'crear_licencia')


def _corregir(request, modelo, form_class, pk, accion):
    exigir_jornadas(request.user)
    objeto = get_object_or_404(modelo, pk=pk)
    anterior = _serializar(objeto)
    form = form_class(request.POST or None, actor=request.user, instance=objeto)
    if request.method == 'POST' and form.is_valid():
        motivo = form.cleaned_data.get('motivo') or form.cleaned_data.get('motivo_correccion')
        try:
            with transaction.atomic():
                objeto = form.save(commit=False)
                objeto.full_clean()
                objeto.save()
                _guardar_auditado(objeto, request.user, accion, anterior, motivo)
        except (ValidationError, IntegrityError) as error:
            form.add_error(None, error)
        else:
            return redirect('rrhh_jornadas_panel')
    datos = _base(request)
    datos.update(form=form, titulo='Corregir registro de jornada laboral')
    return render(request, 'pagina/recursos_humanos_jornada_form.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def corregir_vacacion(request, pk):
    return _corregir(request, VacacionLaboral, CorreccionVacacionForm, pk, 'corregir_vacaciones')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def corregir_permiso(request, pk):
    return _corregir(request, PermisoLaboral, CorreccionPermisoForm, pk, 'corregir_permiso')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def corregir_licencia(request, pk):
    return _corregir(request, LicenciaLaboral, CorreccionLicenciaForm, pk, 'corregir_licencia')


@login_required
@require_GET
@never_cache
def calendario(request):
    exigir_jornadas(request.user)
    trabajador = get_object_or_404(trabajadores_visibles(request.user), pk=request.GET.get('trabajador')) if request.GET.get('trabajador') else None
    hoy = timezone.localdate()
    try:
        anio, mes = int(request.GET.get('anio', hoy.year)), int(request.GET.get('mes', hoy.month))
        inicio, fin = date(anio, mes, 1), date(anio, mes, calendar.monthrange(anio, mes)[1])
    except (ValueError, TypeError):
        raise PermissionDenied('Mes inválido.') from None
    asignaciones = AsignacionHorario.objects.filter(trabajador=trabajador, desde__lte=fin).filter(Q(hasta__isnull=True) | Q(hasta__gte=inicio)) if trabajador else AsignacionHorario.objects.none()
    registros = {a.fecha: a for a in Asistencia.objects.filter(trabajador=trabajador, fecha__range=(inicio, fin))} if trabajador else {}
    dias = []
    for numero in range(1, fin.day + 1):
        dia = date(anio, mes, numero)
        dia_semana = DIAS_SEMANA[dia.weekday()]
        programada = any(a.desde <= dia and (not a.hasta or a.hasta >= dia) and dia_semana in a.horario.dias_trabajo for a in asignaciones.select_related('horario'))
        dias.append({'fecha': dia, 'programada': programada, 'asistencia': registros.get(dia)})
    datos = _base(request)
    datos.update(trabajador=trabajador, dias=dias, trabajadores=trabajadores_visibles(request.user), anio=anio, mes=mes)
    return render(request, 'pagina/recursos_humanos_jornadas_calendario.html', datos)
