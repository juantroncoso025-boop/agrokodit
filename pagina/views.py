import logging
import calendar
from datetime import date, timedelta
from smtplib import SMTPException
from urllib.parse import urlsplit
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import DatabaseError
from django.db.models import Count, Q, Sum
from django.shortcuts import render, redirect
from django.http import Http404
from django.utils import timezone
from django.views.decorators.http import require_GET

from .roles import (ADMINISTRADOR, GERENCIA, ENCARGADO_ASISTENCIA, ENCARGADO_BODEGA, ENCARGADO_COSECHA,
                    ENCARGADO_PRODUCCION, JEFE_CUADRILLA, OPERARIO_AGRICOLA,
                    SUPERVISOR, SUPERVISOR_CAMPO, TRABAJADOR, PLANILLERO, RECURSOS_HUMANOS,
                    obtener_rol, panel_de_rol, roles_requeridos, puede)
from .operaciones import MODULOS, contexto
from .acceso import ficha_personal, ofrece_modo_offline, registros_visibles
from .fechas import filtrar_datetime_por_fechas
from .models import (Asistencia, Cosecha, Cuadrilla, EntregaCapacho, IncidenciaLaboral,
                     Planilla, RecepcionBodega, TareaLaboral, Trabajador, Huerto)
from django.urls import reverse
from django.contrib.auth.views import LoginView, PasswordResetView
from .forms import AdministradorPanelForm, RecuperarContrasenaForm


logger = logging.getLogger(__name__)
auth_logger = logging.getLogger('pagina.auth')


class RecuperarContrasenaView(PasswordResetView):
    form_class = RecuperarContrasenaForm
    template_name = 'pagina/recuperar_contrasena.html'
    email_template_name = 'pagina/correo_recuperacion.txt'
    subject_template_name = 'pagina/asunto_recuperacion.txt'

    def get_context_data(self, **kwargs):
        datos = super().get_context_data(**kwargs)
        datos['recuperacion_disponible'] = settings.PASSWORD_RESET_EMAIL_ENABLED
        return datos

    def form_valid(self, form):
        if not settings.PASSWORD_RESET_EMAIL_ENABLED:
            form.add_error(None, 'La recuperación por correo no está disponible por el momento. Contacta al administrador.')
            return self.form_invalid(form)
        try:
            return super().form_valid(form)
        except (SMTPException, OSError):
            # La misma respuesta evita revelar si el correo pertenece a una cuenta.
            # No registrar direcciones, contraseñas ni tokens de recuperación.
            logger.error('No se pudo completar el envío del correo de recuperación de contraseña.')
            return redirect(self.get_success_url())


class LoginAgroView(LoginView):
    def form_invalid(self, form):
        auth_logger.info('login_stage=form_response result=FAIL')
        return super().form_invalid(form)

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except Exception:
            auth_logger.exception('login_stage=session_creation result=ERROR')
            raise
        auth_logger.info(
            'login_stage=session_creation result=%s authenticated=%s',
            'OK' if self.request.user.is_authenticated else 'FAIL',
            self.request.user.is_authenticated,
        )
        return response

    def get_success_url(self):
        destino = self.get_redirect_url()
        if destino and urlsplit(destino).path == reverse('aplicacion_offline') and not ofrece_modo_offline(self.request.user):
            return reverse('panel')
        if destino and urlsplit(destino).path != reverse('inicio'):
            return destino
        return reverse('panel') if obtener_rol(self.request.user) != 'Sin rol' else reverse('inicio')


def inicio(request):
    if request.user.is_authenticated and obtener_rol(request.user) != 'Sin rol':
        return redirect('panel')
    return render(request, 'pagina/inicio.html', contexto(request.user))


def normativa(request):
    return render(request, 'pagina/normativa.html', contexto(request.user))


@login_required
def panel(request):
    ruta = panel_de_rol(obtener_rol(request.user))
    return redirect(ruta) if ruta else redirect('inicio')


def mostrar_panel(request, plantilla):
    datos = contexto(request.user)
    ficha_sesion = ficha_personal(request.user)
    datos['trabajador_qr'] = ficha_sesion
    datos['tiene_ficha_personal'] = ficha_sesion is not None
    if obtener_rol(request.user) == TRABAJADOR:
        from .produccion import resumen_personal
        datos['produccion_personal'] = resumen_personal(request.user)
        datos['asistencia_hoy'] = (Asistencia.objects.filter(trabajador=ficha_sesion, fecha=timezone.localdate()).first()
                                   if ficha_sesion is not None else None)
    if ficha_sesion is not None:
        nombre_sesion = f'{ficha_sesion.primer_nombre} {ficha_sesion.primer_apellido}'.strip()
    else:
        nombre_sesion = ' '.join(valor.split()[0] for valor in (request.user.first_name, request.user.last_name) if valor.strip())
    datos['nombre_sesion'] = nombre_sesion or request.user.get_username()
    datos['escanea_qr'] = puede(request.user, 'pagina.add_asistencia')
    modulos = []
    for clave, (modelo, _, titulo, _) in MODULOS.items():
        if obtener_rol(request.user) == TRABAJADOR and modelo == Asistencia:
            continue
        if puede(request.user, f'pagina.view_{modelo._meta.model_name}'):
            modulos.append({
                'titulo': titulo, 'cantidad': registros_visibles(request.user, modelo).count(),
                'url': reverse('lista_modulo', args=[clave]),
                'crear': reverse('crear_modulo', args=[clave]) if puede(request.user, f'pagina.add_{modelo._meta.model_name}') else None,
            })
    datos['modulos'] = modulos
    if obtener_rol(request.user) == PLANILLERO:
        huerto = (getattr(ficha_personal(request.user), 'huerto_asignado', '') or '').strip()
        datos['jornada_hoy'] = Planilla.objects.filter(
            fecha=timezone.localdate(), creada_por=request.user, huerto=huerto,
        ).first() if huerto else None
        datos['planillas_asistencia'] = [
            {
                'nombre': f'{planilla.fecha:%d/%m/%Y} · {planilla.cuartel}',
                'url': reverse('asistencia_planilla', args=[planilla.pk]),
            }
            for planilla in Planilla.objects.filter(creada_por=request.user).order_by('-fecha', '-pk')[:5]
        ]
        datos['crear_planilla_url'] = reverse('crear_modulo', args=['planillas'])
    if datos['gestiona_usuarios']:
        datos['total_usuarios'] = User.objects.count()
        datos['usuarios_activos'] = User.objects.filter(is_active=True).count()
    return render(request, plantilla, datos)


@roles_requeridos(ADMINISTRADOR, ENCARGADO_COSECHA, ENCARGADO_PRODUCCION, ENCARGADO_ASISTENCIA,
                  ENCARGADO_BODEGA)
def panel_gestion(request):
    return mostrar_panel(request, 'pagina/panel_gestion.html')


@roles_requeridos(ADMINISTRADOR)
@require_GET
def panel_administrador(request):
    formulario = AdministradorPanelForm(request.GET or None)
    hoy = timezone.localdate()
    filtro_valido = formulario.is_valid()
    datos_filtro = formulario.cleaned_data if filtro_valido else {}
    periodo = datos_filtro.get('periodo') or 'dia'
    referencia = datos_filtro.get('fecha') or hoy
    if periodo == 'semana':
        desde, hasta = referencia - timedelta(days=6), referencia
    elif periodo == 'mes':
        desde, hasta = referencia.replace(day=1), referencia
    elif periodo == 'personalizado':
        desde, hasta = datos_filtro.get('desde') or hoy, datos_filtro.get('hasta') or hoy
    else:
        desde = hasta = referencia

    huerto = datos_filtro.get('huerto')
    cuadrilla = datos_filtro.get('cuadrilla')
    planillera = datos_filtro.get('planillera')
    trabajadores = Trabajador.objects.all()
    if huerto:
        trabajadores = trabajadores.filter(Q(huerto=huerto) | Q(huerto_asignado__iexact=huerto.nombre))
    if cuadrilla:
        trabajadores = trabajadores.filter(cuadrilla=cuadrilla)
    if planillera:
        trabajadores = trabajadores.filter(planillera=planillera)
    trabajadores = trabajadores.distinct()
    trabajador_ids = trabajadores.values('pk')

    asistencias = Asistencia.objects.filter(fecha__range=(desde, hasta), trabajador_id__in=trabajador_ids)
    cosechas = Cosecha.objects.filter(planilla__fecha__range=(desde, hasta), trabajador_id__in=trabajador_ids)
    if huerto:
        cosechas = cosechas.filter(Q(huerto__iexact=huerto.nombre) | Q(planilla__huerto__iexact=huerto.nombre))
    if cuadrilla:
        cosechas = cosechas.filter(trabajador__cuadrilla=cuadrilla)
    entregas = filtrar_datetime_por_fechas(
        EntregaCapacho.objects.filter(trabajador_id__in=trabajador_ids), 'registrada_en', desde, hasta,
    )
    if huerto:
        entregas = entregas.filter(planilla__huerto__iexact=huerto.nombre)
    if cuadrilla:
        entregas = entregas.filter(trabajador__cuadrilla=cuadrilla)
    planillas = Planilla.objects.filter(fecha__range=(desde, hasta))
    if huerto:
        planillas = planillas.filter(huerto__iexact=huerto.nombre)
    if cuadrilla:
        planillas = planillas.filter(trabajadores__cuadrilla=cuadrilla)
    if planillera:
        planillas = planillas.filter(creada_por=planillera)
    planillas = planillas.distinct()
    recepciones = filtrar_datetime_por_fechas(RecepcionBodega.objects.all(), 'fecha', desde, hasta)
    if huerto:
        recepciones = recepciones.filter(huerto__iexact=huerto.nombre)
    tareas = TareaLaboral.objects.filter(fecha_limite__range=(desde, hasta))
    incidencias = filtrar_datetime_por_fechas(IncidenciaLaboral.objects.all(), 'fecha_acontecimiento', desde, hasta)
    if huerto:
        tareas = tareas.filter(huerto=huerto)
        incidencias = incidencias.filter(huerto=huerto)
    if cuadrilla:
        tareas = tareas.filter(cuadrilla=cuadrilla)
        incidencias = incidencias.filter(cuadrilla=cuadrilla)

    asistencia_estados = list(asistencias.values('estado').annotate(total=Count('pk')).order_by('estado'))
    produccion_dias = list(cosechas.values('planilla__fecha').annotate(kilos=Sum('kilos'), bins=Sum('bins')).order_by('planilla__fecha'))
    semanal = {}
    for fila in produccion_dias:
        semana = fila['planilla__fecha'] - timedelta(days=fila['planilla__fecha'].weekday())
        acumulado = semanal.setdefault(semana, {'label': semana.isoformat(), 'kilos': Decimal('0'), 'bins': 0})
        acumulado['kilos'] += fila['kilos'] or Decimal('0')
        acumulado['bins'] += fila['bins'] or 0
    produccion_huertos = list(cosechas.values('huerto').annotate(kilos=Sum('kilos')).order_by('huerto'))
    capachos_huertos = list(entregas.values('planilla__huerto').annotate(capachos=Sum('cantidad')).order_by('planilla__huerto'))
    produccion_cuadrillas = list(cosechas.values('trabajador__cuadrilla__nombre').annotate(kilos=Sum('kilos')).order_by('trabajador__cuadrilla__nombre'))

    actividad = []
    for registro in cosechas.select_related('trabajador', 'planilla').order_by('-actualizada_en', '-pk')[:5]:
        actividad.append({'fecha': registro.actualizada_en, 'tipo': 'Producción', 'detalle': f'{registro.trabajador.nombre_completo} · {registro.kilos} kg'})
    for registro in planillas.order_by('-fecha', '-pk')[:5]:
        actividad.append({'fecha': registro.jornada_finalizada_en or registro.jornada_iniciada_en, 'tipo': 'Planilla', 'detalle': f'{registro.fecha:%d/%m/%Y} · {registro.cuartel}'})
    for registro in recepciones.order_by('-fecha', '-pk')[:5]:
        actividad.append({'fecha': registro.fecha, 'tipo': 'Recepción', 'detalle': f'{registro.producto} · {registro.kilos} kg'})
    for registro in tareas.order_by('-fecha_creacion', '-pk')[:3]:
        actividad.append({'fecha': registro.fecha_creacion, 'tipo': 'Tarea', 'detalle': f'{registro.titulo} · {registro.get_estado_display()}'})
    for registro in incidencias.order_by('-fecha_registro', '-pk')[:3]:
        actividad.append({'fecha': registro.fecha_registro, 'tipo': 'Incidencia', 'detalle': f'{registro.titulo} · {registro.get_estado_display()}'})
    actividad.sort(key=lambda fila: fila['fecha'], reverse=True)

    modulos = [
        {'titulo': 'Usuarios y permisos', 'url': reverse('administrador_usuarios'), 'activo': True},
        {'titulo': 'Trabajadores', 'url': reverse('administrador_trabajadores'), 'activo': True},
        {'titulo': 'Asistencia y validación', 'url': reverse('administrador_asistencia'), 'activo': True},
        {'titulo': 'Cosechas', 'url': reverse('administrador_cosechas'), 'activo': True},
        {'titulo': 'Producción y análisis', 'url': reverse('administrador_produccion'), 'activo': True},
        {'titulo': 'Producción', 'url': reverse('reporte', args=['produccion']), 'activo': True},
        {'titulo': 'Planillas', 'url': reverse('administrador_planillas'), 'activo': True},
          {'titulo': 'Bodega e inventario', 'url': reverse('administrador_bodega'), 'activo': True},
        {'titulo': 'Huertos y cuadrillas', 'url': reverse('administrador_huertos_cuadrillas'), 'activo': True},
        {'titulo': 'Precios y tarifas', 'url': reverse('administrador_precios_tarifas'), 'activo': True},
        {'titulo': 'Tareas e incidencias', 'url': reverse('administrador_tareas_incidencias'), 'activo': True},
        {'titulo': 'Reportes generales', 'url': reverse('administrador_reportes_generales'), 'activo': True},
        {'titulo': 'Auditoria general', 'url': reverse('administrador_auditoria'), 'activo': True},
        {'titulo': 'Historial centralizado', 'url': reverse('administrador_historial'), 'activo': True},
        {'titulo': 'Auditoría e historial', 'url': reverse('historial_auditoria'), 'activo': True},
        {'titulo': 'Configuración', 'url': reverse('administrador_configuracion'), 'activo': True},
    ]
    datos = contexto(request.user)
    datos.update({
        'formulario_admin': formulario, 'filtro_valido': filtro_valido, 'desde': desde, 'hasta': hasta,
        'modulos_admin': modulos, 'actividad_admin': actividad[:12],
        'total_usuarios': User.objects.count(), 'usuarios_activos': User.objects.filter(is_active=True).count(),
        'trabajadores_total': trabajadores.count(), 'trabajadores_activos': trabajadores.filter(activo=True).count(),
        'trabajadores_inactivos': trabajadores.filter(activo=False).count(),
        'presentes': asistencias.filter(estado='presente').count(), 'retrasos': asistencias.filter(estado='atrasado').count(),
        'ausentes_registrados': asistencias.filter(estado='ausente').count(),
        'sin_registro': trabajadores.exclude(pk__in=asistencias.values('trabajador_id')).count(),
        'capachos_total': entregas.aggregate(total=Sum('cantidad'))['total'] or 0,
        'kilos_total': cosechas.aggregate(total=Sum('kilos'))['total'] or Decimal('0'),
        'bins_total': cosechas.aggregate(total=Sum('bins'))['total'] or 0,
        'planillas_abiertas': planillas.filter(cerrada=False).count(), 'planillas_cerradas': planillas.filter(cerrada=True).count(),
        'recepciones_total': recepciones.count(), 'huertos_activos': Huerto.objects.filter(activo=True).count(),
        'cuadrillas_activas': Cuadrilla.objects.filter(activo=True).count(),
        'tareas_pendientes': tareas.filter(estado=TareaLaboral.Estado.PENDIENTE).count(),
        'tareas_progreso': tareas.filter(estado=TareaLaboral.Estado.EN_PROGRESO).count(),
        'incidencias_pendientes': incidencias.filter(estado=IncidenciaLaboral.Estado.PENDIENTE).count(),
        'incidencias_urgentes': incidencias.filter(prioridad=IncidenciaLaboral.Prioridad.URGENTE).exclude(estado__in=(IncidenciaLaboral.Estado.RESUELTA, IncidenciaLaboral.Estado.CANCELADA)).count(),
        'asistencia_estados': asistencia_estados, 'produccion_dias': produccion_dias, 'produccion_semanal': list(semanal.values()),
        'produccion_huertos': produccion_huertos, 'capachos_huertos': capachos_huertos,
        'produccion_cuadrillas': produccion_cuadrillas,
        'planillas_estado': [{'label': 'Abiertas', 'total': planillas.filter(cerrada=False).count()}, {'label': 'Cerradas', 'total': planillas.filter(cerrada=True).count()}],
        'tareas_estado': list(tareas.values('estado').annotate(total=Count('pk')).order_by('estado')),
        'incidencias_estado': list(incidencias.values('estado').annotate(total=Count('pk')).order_by('estado')),
        'inventario_disponible': False,
    })
    return render(request, 'pagina/administrador.html', datos)


@roles_requeridos(GERENCIA)
def panel_gerencia(request):
    # El panel ejecutivo completo queda reservado para la Etapa 5. Esta vista
    # centralizada solo expone consultas efectivamente autorizadas.
    return mostrar_panel(request, 'pagina/panel_gestion.html')


@roles_requeridos(ADMINISTRADOR, SUPERVISOR, JEFE_CUADRILLA, SUPERVISOR_CAMPO)
def panel_jefe(request):
    return mostrar_panel(request, 'pagina/jefe_cuadrilla.html')


@roles_requeridos(ADMINISTRADOR, TRABAJADOR, PLANILLERO, OPERARIO_AGRICOLA)
def panel_trabajador(request):
    if obtener_rol(request.user) == PLANILLERO:
        return redirect('panel_planillero')
    return mostrar_panel(request, 'pagina/trabajador.html')


def _mes_consulta(valor):
    hoy = timezone.localdate()
    if not valor:
        return hoy.year, hoy.month
    try:
        anio, mes = (int(parte) for parte in valor.split('-', 1))
        if not 1 <= mes <= 12 or not 2000 <= anio <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        raise Http404('El mes solicitado no es válido.') from None
    return anio, mes


@roles_requeridos(TRABAJADOR, PLANILLERO, OPERARIO_AGRICOLA)
@require_GET
def asistencia_personal(request):
    """Calendario de consulta de la asistencia de la cuenta autenticada."""
    trabajador = ficha_personal(request.user)
    if trabajador is None:
        raise Http404('La cuenta no tiene una ficha de trabajador asociada.')
    anio, mes = _mes_consulta(request.GET.get('mes'))
    inicio = date(anio, mes, 1)
    fin = date(anio, mes, calendar.monthrange(anio, mes)[1])
    calendario_error = None
    try:
        registros = {
            registro.fecha: registro
            for registro in Asistencia.objects.filter(
                trabajador=trabajador, fecha__range=(inicio, fin),
            ).only('fecha', 'estado', 'entrada', 'observaciones')
        }
    except DatabaseError:
        logger.exception('No se pudo consultar la asistencia personal del cosechero.')
        registros = {}
        calendario_error = 'No se pudo cargar tu asistencia. Intenta nuevamente.'
    nombres_estado = dict(Asistencia.ESTADOS)
    estado_visual = {
        'presente': ('presente', nombres_estado['presente'], '✓'),
        'ausente': ('ausente', nombres_estado['ausente'], '×'),
        'atrasado': ('atrasado', nombres_estado['atrasado'], '⏱'),
        # Estado histórico: se conserva y se muestra como ausencia justificada.
        'permiso': ('ausente', 'Permiso', '—'),
    }
    semanas = []
    hoy = timezone.localdate()
    for semana in calendar.monthcalendar(anio, mes):
        dias = []
        for numero in semana:
            if not numero:
                dias.append(None)
                continue
            fecha = date(anio, mes, numero)
            registro = registros.get(fecha)
            codigo, etiqueta, icono = estado_visual.get(
                registro.estado if registro else '', ('sin-registro', 'Sin registro', '·')
            )
            dias.append({
                'fecha': fecha, 'numero': numero, 'registro': registro,
                'estado_codigo': codigo, 'estado': etiqueta, 'icono': icono,
                'hoy': fecha == hoy, 'futura': fecha > hoy,
            })
        semanas.append(dias)
    anterior = date(anio - (mes == 1), 12 if mes == 1 else mes - 1, 1)
    siguiente = date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1)
    datos = contexto(request.user)
    datos.update(
        trabajador=trabajador, mes=inicio, semanas=semanas,
        tiene_registros=bool(registros), calendario_error=calendario_error,
        mes_anterior=anterior.strftime('%Y-%m'), mes_siguiente=siguiente.strftime('%Y-%m'),
        mes_actual=hoy.strftime('%Y-%m'),
    )
    return render(request, 'pagina/asistencia_personal.html', datos)


@roles_requeridos(ADMINISTRADOR, PLANILLERO)
def panel_planillero(request):
    return mostrar_panel(request, 'pagina/planillero.html')


@roles_requeridos(ADMINISTRADOR, RECURSOS_HUMANOS)
def panel_recursos_humanos(request):
    return mostrar_panel(request, 'pagina/recursos_humanos.html')
