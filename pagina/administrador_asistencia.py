"""Consola administrativa de asistencia.

Este módulo reutiliza Asistencia, HistorialAsistencia y el servicio de auditoría
existente. No participa en los flujos automáticos de producción ni en la cola
offline.
"""
import csv
from datetime import date, timedelta
from io import StringIO

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .acceso import trabajadores_visibles
from .asistencias_atlas import guardar_con_historial
from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .fechas import limites_dia_local
from .jornadas import DIAS_SEMANA
from .models import (AsignacionHorario, Asistencia, HistorialAsistencia,
                     LicenciaLaboral, PermisoLaboral, Trabajador,
                     VacacionLaboral)
from .roles import ADMINISTRADOR, obtener_rol, puede
from .transacciones import obtener_bloqueado, transaction


def _exigir_admin(usuario, permiso='pagina.view_asistencia'):
    if obtener_rol(usuario) != ADMINISTRADOR or not puede(usuario, permiso):
        raise PermissionDenied


class AsistenciaAdministradorForm(forms.ModelForm):
    motivo = forms.CharField(min_length=5, max_length=500, required=True,
                             widget=forms.Textarea(attrs={'rows': 3}))

    class Meta:
        model = Asistencia
        fields = ('trabajador', 'fecha', 'estado', 'entrada', 'salida', 'observaciones', 'motivo')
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
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).filter(
            Q(activo=True) | Q(pk=self.instance.trabajador_id)
        ).order_by('primer_apellido', 'primer_nombre')

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        instancia = self.instance
        for campo in ('trabajador', 'fecha', 'estado', 'entrada', 'salida', 'observaciones'):
            if campo in datos:
                setattr(instancia, campo, datos[campo])
        instancia.registrada_por = instancia.registrada_por or self.actor
        instancia.full_clean()
        return datos


class FiltroAsistenciaAdministradorForm(forms.Form):
    periodo = forms.ChoiceField(required=False, choices=(('', 'Intervalo'), ('dia', 'Día'), ('semana', 'Semana'), ('mes', 'Mes')))
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    buscar = forms.CharField(required=False, max_length=120)
    rut = forms.CharField(required=False, max_length=20)
    estado = forms.ChoiceField(required=False, choices=(('', 'Todos'), *Asistencia.ESTADOS))
    validacion = forms.ChoiceField(required=False, choices=(('', 'Todas'), ('pendiente', 'Pendiente'), ('validada', 'Validada')))
    origen = forms.ChoiceField(required=False, choices=(('', 'Todos'), *Asistencia.ORIGENES))
    cargo = forms.ChoiceField(required=False, choices=(('', 'Todos'), *Trabajador.RolLaboral.choices))
    huerto = forms.CharField(required=False, max_length=120)
    cuadrilla = forms.CharField(required=False, max_length=120)
    planillera = forms.CharField(required=False, max_length=120)
    activo = forms.ChoiceField(required=False, choices=(('', 'Todos'), ('1', 'Activos'), ('0', 'Inactivos')))

    def clean(self):
        datos = super().clean()
        if datos.get('desde') and datos.get('hasta') and datos['desde'] > datos['hasta']:
            raise forms.ValidationError('El inicio no puede ser posterior al término.')
        return datos


def _fechas(datos):
    hoy = timezone.localdate()
    periodo = datos.get('periodo')
    referencia = datos.get('hasta') or datos.get('desde') or hoy
    if periodo == 'dia':
        return referencia, referencia
    if periodo == 'semana':
        return referencia - timedelta(days=referencia.weekday()), referencia
    if periodo == 'mes':
        return referencia.replace(day=1), referencia
    return datos.get('desde') or hoy, datos.get('hasta') or datos.get('desde') or hoy


def _trabajadores_filtrados(usuario, datos):
    trabajadores = trabajadores_visibles(usuario)
    texto = (datos.get('buscar') or '').strip()
    if texto:
        trabajadores = trabajadores.filter(
            Q(primer_nombre__icontains=texto) | Q(segundo_nombre__icontains=texto) |
            Q(primer_apellido__icontains=texto) | Q(segundo_apellido__icontains=texto) |
            Q(rut__icontains=texto)
        )
    if datos.get('rut'):
        trabajadores = trabajadores.filter(rut__icontains=datos['rut'].strip())
    if datos.get('cargo'):
        trabajadores = trabajadores.filter(rol_laboral=datos['cargo'])
    if datos.get('activo') in ('0', '1'):
        trabajadores = trabajadores.filter(activo=datos['activo'] == '1')
    if datos.get('huerto'):
        trabajadores = trabajadores.filter(Q(huerto_asignado__icontains=datos['huerto']) | Q(huerto__nombre__icontains=datos['huerto']))
    if datos.get('cuadrilla'):
        trabajadores = trabajadores.filter(cuadrilla__nombre__icontains=datos['cuadrilla'])
    if datos.get('planillera'):
        trabajadores = trabajadores.filter(planillera__username__icontains=datos['planillera'])
    return trabajadores


def _filtros(request):
    formulario = FiltroAsistenciaAdministradorForm(request.GET or None)
    if request.GET and not formulario.is_valid():
        return formulario, None, None, Asistencia.objects.none()
    datos = formulario.cleaned_data if formulario.is_bound else {}
    desde, hasta = _fechas(datos)
    if hasta < desde or (hasta - desde).days > 366 or desde > timezone.localdate():
        raise Http404('El intervalo solicitado no es válido.')
    trabajadores = _trabajadores_filtrados(request.user, datos)
    qs = Asistencia.objects.select_related('trabajador', 'registrada_por', 'validada_por').filter(
        trabajador__in=trabajadores, fecha__range=(desde, hasta)
    )
    if datos.get('estado'):
        qs = qs.filter(estado=datos['estado'])
    if datos.get('validacion') == 'validada':
        qs = qs.filter(validada=True)
    elif datos.get('validacion') == 'pendiente':
        qs = qs.filter(validada=False)
    if datos.get('origen'):
        qs = qs.filter(origen=datos['origen'])
    return formulario, desde, hasta, qs.order_by('-fecha', 'trabajador__primer_apellido', 'trabajador__primer_nombre', 'pk')


def _justificada(trabajador_id, fecha):
    if VacacionLaboral.objects.filter(trabajador_id=trabajador_id, activa=True, desde__lte=fecha, hasta__gte=fecha).exists():
        return 'vacaciones'
    inicio, fin_exclusivo = limites_dia_local(fecha)
    if PermisoLaboral.objects.filter(
        trabajador_id=trabajador_id, estado='registrado',
        desde__lt=fin_exclusivo, hasta__gte=inicio,
    ).exists():
        return 'permiso'
    if LicenciaLaboral.objects.filter(trabajador_id=trabajador_id, estado='registrada', desde__lte=fecha, hasta__gte=fecha).exists():
        return 'licencia'
    return ''


def _jornadas(trabajadores, desde, hasta):
    hoy = min(hasta, timezone.localdate())
    asignaciones = {}
    for asignacion in AsignacionHorario.objects.filter(trabajador__in=trabajadores, desde__lte=hoy).filter(
        Q(hasta__isnull=True) | Q(hasta__gte=desde)
    ).select_related('horario'):
        asignaciones.setdefault(asignacion.trabajador_id, []).append(asignacion)
    programadas, descansos, justificadas, sin_evidencia = set(), set(), set(), set()
    cursor = desde
    while cursor <= hoy:
        for trabajador in trabajadores:
            asignacion = next((a for a in asignaciones.get(trabajador.pk, [])
                               if a.desde <= cursor and (not a.hasta or a.hasta >= cursor)), None)
            clave = (trabajador.pk, cursor)
            if not asignacion or not asignacion.horario.activo:
                sin_evidencia.add(clave)
            elif DIAS_SEMANA[cursor.weekday()] not in (asignacion.horario.dias_trabajo or []):
                descansos.add(clave)
            elif _justificada(trabajador.pk, cursor):
                justificadas.add(clave)
            else:
                programadas.add(clave)
        cursor += timedelta(days=1)
    return programadas, descansos, justificadas, sin_evidencia


def _contexto(request, **extra):
    datos = {'rol': ADMINISTRADOR, 'url_panel': reverse('panel_administrador')}
    datos.update(extra)
    return datos


@never_cache
@require_GET
def panel(request):
    _exigir_admin(request.user)
    formulario, desde, hasta, registros = _filtros(request)
    if desde is None:
        desde, hasta, registros = timezone.localdate(), timezone.localdate(), Asistencia.objects.none()
    trabajadores = list(trabajadores_visibles(request.user).filter(activo=True).select_related('huerto', 'cuadrilla', 'planillera'))
    # Los indicadores usan el mismo alcance y rango autorizado que la tabla.
    if formulario.is_valid():
        trabajadores = list(_trabajadores_filtrados(request.user, formulario.cleaned_data).filter(activo=True).select_related('huerto', 'cuadrilla', 'planillera'))
    programadas, descansos, justificadas, sin_evidencia = _jornadas(trabajadores, desde, hasta)
    ids = {r.pk for r in registros}
    programadas_con_registro = {(r.trabajador_id, r.fecha) for r in registros if (r.trabajador_id, r.fecha) in programadas}
    datos = _contexto(request, formulario=formulario, desde=desde, hasta=hasta,
                      trabajadores_programados=len({pk for pk, _ in programadas}),
                      presentes=registros.filter(estado='presente').count(),
                      retrasos=registros.filter(estado='atrasado').count(),
                      ausentes=registros.filter(estado='ausente').count(),
                      sin_registro=max(0, len(programadas) - len(programadas_con_registro)),
                      descansos=len(descansos), vacaciones=sum(1 for clave in justificadas if _justificada(*clave) == 'vacaciones'),
                      justificadas=len(justificadas), falta_evidencia=len(sin_evidencia),
                      pendientes=registros.filter(validada=False).count(), validadas=registros.filter(validada=True).count(),
                      horas=sum((r.horas_trabajadas or 0 for r in registros), 0),
                      porcentaje=(round(100 * len(programadas_con_registro) / len(programadas), 2) if programadas else None),
                      registros=Paginator(registros, 50).get_page(request.GET.get('page')),
                      asistencia_estados=list(registros.values('estado').order_by('estado').annotate(total=Count('pk'))),
                      criterios='El denominador son jornadas programadas acreditadas; se excluyen descansos, vacaciones, permisos y licencias.')
    return render(request, 'pagina/administrador_asistencia.html', datos)


@never_cache
@require_http_methods(['GET', 'POST'])
def registrar(request):
    _exigir_admin(request.user, 'pagina.add_asistencia')
    formulario = AsistenciaAdministradorForm(request.POST or None, actor=request.user)
    if request.method == 'POST' and formulario.is_valid():
        datos = formulario.cleaned_data
        if Asistencia.objects.filter(trabajador=datos['trabajador'], fecha=datos['fecha']).exists():
            formulario.add_error(None, 'Ya existe asistencia para esa jornada; utiliza Corrección.')
        else:
            try:
                with transaction.atomic():
                    objeto = Asistencia(**{k: datos[k] for k in ('trabajador', 'fecha', 'estado', 'entrada', 'salida', 'observaciones')}, registrada_por=request.user)
                    objeto.full_clean()
                    guardar_con_historial(objeto, request.user, accion='admin_registro_manual', motivo=datos['motivo'], origen='manual')
            except (ValidationError, IntegrityError) as error:
                formulario.add_error(None, error)
            else:
                return redirect('administrador_asistencia')
    return render(request, 'pagina/administrador_asistencia_form.html', _contexto(request, formulario=formulario, titulo='Registrar asistencia manual'))


@never_cache
@require_http_methods(['GET', 'POST'])
def corregir(request, pk):
    _exigir_admin(request.user, 'pagina.change_asistencia')
    asistencia = get_object_or_404(Asistencia.objects.select_related('trabajador'), pk=pk)
    anterior = Asistencia.objects.get(pk=pk)
    formulario = AsistenciaAdministradorForm(request.POST or None, instance=asistencia, actor=request.user)
    if request.method == 'POST' and formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            with transaction.atomic():
                objeto = obtener_bloqueado(Asistencia.objects, pk=pk)
                anterior = Asistencia.objects.get(pk=pk)
                for campo in ('trabajador', 'fecha', 'estado', 'entrada', 'salida', 'observaciones'):
                    setattr(objeto, campo, datos[campo])
                objeto.validada = False
                objeto.validada_por = None
                objeto.full_clean()
                guardar_con_historial(objeto, request.user, anterior, 'admin_correccion', datos['motivo'])
        except (ValidationError, IntegrityError) as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_asistencia')
    return render(request, 'pagina/administrador_asistencia_form.html', _contexto(request, formulario=formulario, titulo='Corregir asistencia', asistencia=asistencia, anterior=anterior))


def _validar_registro(usuario, pk, motivo):
    objeto = obtener_bloqueado(Asistencia.objects.select_related('trabajador'), pk=pk)
    objeto.full_clean()
    if objeto.validada:
        return objeto
    anterior = Asistencia.objects.get(pk=pk)
    objeto.validada = True
    objeto.validada_por = usuario
    guardar_con_historial(objeto, usuario, anterior, 'admin_validacion', motivo)
    return objeto


@require_POST
def validar(request, pk):
    _exigir_admin(request.user, 'pagina.validar_asistencia')
    motivo = (request.POST.get('motivo') or '').strip()
    if len(motivo) < 5 or request.POST.get('confirmar') != '1':
        raise ValidationError('La validación requiere confirmación y motivo.')
    with transaction.atomic():
        _validar_registro(request.user, pk, motivo)
    return redirect('administrador_asistencia')


@require_POST
def validar_multiples(request):
    _exigir_admin(request.user, 'pagina.validar_asistencia')
    ids = list(dict.fromkeys(request.POST.getlist('asistencia')))
    motivo = (request.POST.get('motivo') or '').strip()
    if not ids or len(motivo) < 5 or request.POST.get('confirmar') != '1':
        raise ValidationError('La validación múltiple requiere registros, confirmación y motivo.')
    with transaction.atomic():
        for pk in ids:
            _validar_registro(request.user, pk, motivo)
    return redirect('administrador_asistencia')


@never_cache
@require_GET
def historial(request, pk):
    _exigir_admin(request.user)
    asistencia = get_object_or_404(Asistencia.objects.select_related('trabajador'), pk=pk)
    return render(request, 'pagina/administrador_asistencia_historial.html', _contexto(request, asistencia=asistencia, movimientos=asistencia.historial.select_related('responsable').all()))


@never_cache
@require_GET
def calendario(request, pk):
    _exigir_admin(request.user)
    trabajador = get_object_or_404(trabajadores_visibles(request.user), pk=pk)
    try:
        anio = int(request.GET.get('anio', timezone.localdate().year)); mes = int(request.GET.get('mes', timezone.localdate().month))
        if anio < 2000 or anio > 2100 or mes < 1 or mes > 12: raise ValueError
    except (TypeError, ValueError):
        raise Http404('Calendario no válido.') from None
    import calendar
    inicio, fin = date(anio, mes, 1), date(anio, mes, calendar.monthrange(anio, mes)[1])
    registros = {x.fecha: x for x in Asistencia.objects.filter(trabajador=trabajador, fecha__range=(inicio, fin))}
    dias = [{'fecha': date(anio, mes, n), 'registro': registros.get(date(anio, mes, n))} for n in range(1, fin.day + 1)]
    return render(request, 'pagina/administrador_asistencia_calendario.html', _contexto(request, trabajador=trabajador, dias=dias, mes=inicio))


@never_cache
@require_GET
def reporte(request):
    _exigir_admin(request.user, 'pagina.reporte_asistencia')
    formulario, desde, hasta, registros = _filtros(request)
    if not formulario.is_valid() or desde is None:
        raise Http404('Filtros no válidos.')
    limite = 5000
    filas_qs = registros[:limite + 1]
    filas = list(filas_qs)
    if len(filas) > limite:
        raise PermissionDenied('El límite de exportación es 5000 registros.')
    columnas = ('Trabajador', 'RUT', 'Fecha', 'Estado', 'Entrada', 'Salida', 'Origen', 'Validación', 'Horas')
    valores = [(x.trabajador.nombre_completo, x.trabajador.rut, x.fecha, x.get_estado_display(), x.entrada, x.salida, x.get_origen_display(), 'Validada' if x.validada else 'Pendiente', x.horas_trabajadas) for x in filas]
    formato = request.GET.get('formato', 'csv')
    filtros = f'Período: {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}'
    if formato in ('pdf', 'xlsx'):
        respuesta = exportar_tabla('Reporte administrativo de asistencia', columnas, valores, formato, 'asistencia_administrador', filtros)
    elif formato == 'csv':
        salida = StringIO(newline=''); escritor = csv.writer(salida); escritor.writerow(('Reporte administrativo de asistencia',)); escritor.writerow((filtros,)); escritor.writerow(columnas)
        for fila in valores:
            escritor.writerow([("'" + str(valor) if str(valor).lstrip().startswith(('=', '+', '-', '@')) else valor) for valor in fila])
        respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="asistencia_administrador.csv"'
    else:
        raise Http404('Formato no disponible.')
    with transaction.atomic():
        registrar_accion_segura(request.user, 'exportar_asistencia_admin', 'asistencia', None, nuevos={'desde': str(desde), 'hasta': str(hasta), 'cantidad': len(filas), 'formato': formato})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta
