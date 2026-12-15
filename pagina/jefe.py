"""Frontera de lectura del jefe: nunca reutiliza serializadores administrativos."""
import csv
import calendar
import uuid
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .acceso import cuadrillas_jefe, ficha_personal
from .fechas import filtrar_datetime_por_fechas, limites_dia_local
from .identificadores import publico
from .models import (Asistencia, AsignacionHorario, AsignacionTareaLaboral, Cosecha, EntregaCapacho,
                      HistorialAsignacion, HistorialAsistencia, HistorialIncidencia, HistorialTareaLaboral,
                      IncidenciaLaboral, LicenciaLaboral, PermisoLaboral, Planilla, SeguimientoIncidencia,
                      TareaLaboral, Trabajador, TurnoLaboral, VacacionLaboral)
from .auditoria import registrar_accion_segura
from .operaciones import celda_csv
from .roles import JEFE_CUADRILLA, obtener_rol, puede, roles_requeridos
from .transacciones import transaction
from .jornadas import DIAS_SEMANA, horas_efectivas


class FronteraJefe(MiddlewareMixin):
    """Para este rol, solo las proyecciones revisadas pueden servir datos."""
    def process_view(self, request, view, args, kwargs):
        if not request.user.is_authenticated or obtener_rol(request.user) != JEFE_CUADRILLA:
            return None
        ruta = request.resolver_match.view_name
        if ruta in {'panel_jefe', 'jefe_mi_cuadrilla', 'jefe_trabajador', 'jefe_asistencia',
                    'jefe_asistencia_calendario', 'jefe_asistencia_detalle', 'panel', 'inicio', 'logout', 'login', 'normativa',
                    'password_reset', 'password_reset_done', 'password_reset_complete',
                    'password_reset_confirm', 'api_salir', 'manifiesto_offline', 'service_worker',
                    'ficha_trabajador', 'imagen_qr_trabajador', 'jefe_mi_asistencia', 'jefe_reportes', 'jefe_historial', 'jefe_historial_trabajador',
                    'colleras_listado', 'labores_listado', 'labor_formulario', 'labor_crear', 'labor_estado'}:
            return None
        if ruta in {'jefe_produccion', 'jefe_produccion_trabajador', 'jefe_produccion_planilla',
                    'jefe_tareas', 'jefe_tarea_crear', 'jefe_tarea_detalle', 'jefe_tarea_editar',
                    'jefe_tarea_estado', 'jefe_incidencias', 'jefe_incidencia_crear',
                    'jefe_incidencia_detalle', 'jefe_incidencia_editar', 'jefe_incidencia_estado',
                    'jefe_incidencia_seguimiento'}:
            return None
        if ruta == 'lista_modulo':
            seccion = {'trabajadores': 'equipo', 'asistencias': 'asistencia',
                       'cosechas': 'produccion', 'planillas': 'produccion'}.get(kwargs['modulo'])
        elif ruta == 'reporte':
            seccion = {'asistencia': 'reporte_asistencia', 'produccion': 'reporte_produccion'}.get(kwargs['tipo'])
        elif ruta == 'detalle_planilla':
            return panel(request, 'produccion', planilla=kwargs['pk'])
        elif ruta == 'historial_cosechas':
            seccion = 'historial'
        else:
            seccion = None
        if not seccion:
            return render(request, 'pagina/403.html', {'rol': JEFE_CUADRILLA}, status=403)
        return panel(request, seccion)


MODULOS = (
    ('Mi cuadrilla', 'equipo'), ('Asistencia de trabajadores', 'asistencia'),
    ('Producción', 'produccion'), ('Tareas laborales', 'tareas'), ('Incidencias', 'incidencias'),
    ('Mi asistencia', 'mi-asistencia'), ('Reportes', 'reportes'), ('Historial', 'historial'),
)
PERMISOS = {'equipo': 'view_trabajador', 'asistencia': 'view_asistencia',
            'produccion': 'view_cosecha', 'historial': 'view_cosecha',
            'reporte_produccion': 'reporte_produccion', 'reporte_asistencia': 'reporte_asistencia'}


def inicios_acreditados(personas, cuadrillas):
    """Primer instante demostrable en el período formal vigente de cada persona.

    El historial prueba la asignación del trabajador, no la jefatura. Para esta
    última se acepta únicamente el período posterior a la última edición formal
    de la cuadrilla. Sin versión histórica del responsable no se retrocede más.
    """
    limites = {c.pk: max(c.creado_en, c.actualizado_en) for c in cuadrillas}
    acreditados = {}
    ultimos = {}
    for h in HistorialAsignacion.objects.filter(trabajador__in=personas).order_by('trabajador_id', '-fecha', '-pk'):
        ultimos.setdefault(h.trabajador_id, h)
    for persona in personas:
        h = ultimos.get(persona.pk)
        if not h or not isinstance(h.asignacion_nueva, dict):
            continue
        if str(h.asignacion_nueva.get('cuadrilla')) not in {str(persona.cuadrilla_id), str(publico(persona.cuadrilla_id))}:
            continue
        inicio = max(limites[persona.cuadrilla_id], h.fecha)
        if h.fecha_vigencia:
            inicio = max(inicio, limites_dia_local(h.fecha_vigencia)[0])
        acreditados[persona.pk] = inicio
    return acreditados


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def panel(request, seccion=None, planilla=None):
    consulta = request.GET
    permitidos = {'cuadrilla', 'fecha', 'seccion', 'formato', 'page'}
    if set(consulta) - permitidos or any(len(v) != 1 for _, v in consulta.lists()):
        raise Http404
    if seccion and 'seccion' in consulta:
        raise Http404
    seccion = seccion or consulta.get('seccion', '')
    if seccion not in {'', 'reportes', *PERMISOS}:
        raise Http404
    if seccion in PERMISOS and not puede(request.user, 'pagina.' + PERMISOS[seccion]):
        raise PermissionDenied
    if not all(puede(request.user, 'pagina.' + p) for p in ('view_trabajador', 'view_asistencia', 'view_cosecha')):
        raise PermissionDenied
    if planilla is not None and not puede(request.user, 'pagina.view_planilla'):
        raise PermissionDenied
    todas = list(cuadrillas_jefe(request.user).select_related('huerto'))
    seleccion = consulta.get('cuadrilla', '')
    propias = [c for c in todas if not seleccion or str(c.pk) == seleccion]
    if seleccion and not propias:
        raise Http404
    fecha_base = timezone.localdate()
    if planilla is not None:
        fecha_base = Planilla.objects.filter(pk=planilla).values_list('fecha', flat=True).first()
        if fecha_base is None:
            raise Http404
    try:
        dia = date.fromisoformat(consulta.get('fecha', fecha_base.isoformat()))
    except ValueError:
        raise Http404 from None
    if not 2000 <= dia.year <= 2100:
        raise Http404
    inicio, fin = limites_dia_local(dia)
    ahora = timezone.now()
    personas = list(Trabajador.objects.filter(cuadrilla__in=[c.pk for c in propias]).select_related('cuadrilla'))
    desde = inicios_acreditados(personas, propias)
    ids = [pk for pk, limite in desde.items() if limite <= inicio <= ahora]
    nombres = {t.pk: t.nombre_completo for t in personas}
    asistencia = list(Asistencia.objects.filter(fecha=dia, trabajador_id__in=ids).values_list('trabajador_id', 'estado'))
    cosechas = Cosecha.objects.filter(
        Q(registrada_en__isnull=True) | Q(registrada_en__gte=inicio, registrada_en__lt=fin),
        planilla__fecha=dia, trabajador_id__in=list(desde),
    )
    entregas = EntregaCapacho.objects.filter(registrada_en__gte=inicio, registrada_en__lt=fin, trabajador_id__in=list(desde))
    if planilla is not None:
        cosechas = cosechas.filter(planilla_id=planilla)
        entregas = entregas.filter(planilla_id=planilla)
    produccion = [(nombres[t], k, b, 0) for t, k, b, momento in
                  cosechas.values_list('trabajador_id', 'kilos', 'bins', 'registrada_en')
                  if desde[t] <= (momento or inicio) <= ahora]
    produccion.extend((nombres[t], 0, 0, c) for t, c, momento in
                      entregas.values_list('trabajador_id', 'cantidad', 'registrada_en')
                      if desde[t] <= momento <= ahora)
    if planilla is not None and not produccion:
        raise Http404
    estados = Counter(e for _, e in asistencia)
    indicadores = [('Cuadrillas asignadas', len(propias)), ('Trabajadores asignados', len(personas)),
                   ('Presentes', estados['presente']), ('Ausentes', estados['ausente']),
                   ('Retrasos', estados['atrasado']), ('Sin registro', len(set(ids) - {t for t, _ in asistencia})),
                   ('Sin atribución acreditada', len(personas) - len(ids)),
                   ('Kilos', sum((r[1] for r in produccion), Decimal('0'))),
                   ('Bines', sum(r[2] for r in produccion)), ('Capachos', sum(r[3] for r in produccion))]
    columnas, filas = (), []
    if seccion == 'equipo':
        columnas, filas = ('Trabajador', 'Cuadrilla'), [(t.nombre_completo, t.cuadrilla.nombre) for t in personas]
    elif seccion in ('asistencia', 'reporte_asistencia'):
        columnas = ('Trabajador', 'Estado')
        filas = [(nombres[t], dict(Asistencia.ESTADOS).get(e, e)) for t, e in asistencia]
    elif seccion in ('produccion', 'reporte_produccion', 'historial'):
        columnas, filas = ('Trabajador', 'Kilos', 'Bines', 'Capachos'), produccion
    formato = consulta.get('formato')
    if formato:
        if formato != 'csv' or not columnas:
            raise Http404
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="cuadrilla.csv"'
        escritor = csv.writer(respuesta)
        escritor.writerow(columnas)
        escritor.writerows([celda_csv(v) for v in fila] for fila in filas)
        return respuesta

    def enlace(destino):
        if destino == 'equipo':
            return reverse('jefe_mi_cuadrilla') + '?' + urlencode({'cuadrilla': seleccion, 'fecha': dia.isoformat()})
        if destino == 'asistencia':
            return reverse('jefe_asistencia') + '?' + urlencode({'cuadrilla': seleccion, 'fecha': dia.isoformat()})
        if destino == 'produccion':
            return reverse('jefe_produccion') + '?' + urlencode({'cuadrilla': seleccion, 'fecha': dia.isoformat()})
        if destino == 'tareas':
            return reverse('jefe_tareas') + '?' + urlencode({'cuadrilla': seleccion})
        if destino == 'incidencias':
            return reverse('jefe_incidencias') + '?' + urlencode({'cuadrilla': seleccion})
        if destino == 'mi-asistencia':
            return reverse('jefe_mi_asistencia')
        return reverse('panel_jefe') + '?' + urlencode({'cuadrilla': seleccion, 'fecha': dia.isoformat(), 'seccion': destino})

    modulos = [(titulo, enlace(destino) if destino else None) for titulo, destino in MODULOS]
    reportes = [(titulo, enlace(destino)) for titulo, destino in (
        ('Reporte de asistencia', 'reporte_asistencia'), ('Reporte de producción', 'reporte_produccion'))]
    pagina = Paginator(filas, 40).get_page(consulta.get('page'))
    parametros = consulta.copy()
    parametros.pop('page', None)
    base = '?' + parametros.urlencode() + '&'
    return render(request, 'pagina/panel_jefe.html', dict(
        rol=JEFE_CUADRILLA, cuadrillas=todas, seleccion=seleccion, fecha=dia.isoformat(),
        indicadores=indicadores, modulos=modulos, reportes=reportes, seccion=seccion,
        columnas=columnas, pagina=pagina, base=base))


def _parametros_mi_cuadrilla(request):
    permitidos = {'cuadrilla', 'fecha', 'q', 'huerto', 'rol', 'planillera', 'estado', 'asistencia', 'page'}
    consulta = request.GET
    if set(consulta) - permitidos or any(len(v) != 1 for _, v in consulta.lists()):
        raise Http404
    try:
        fecha = date.fromisoformat(consulta.get('fecha', timezone.localdate().isoformat()))
    except ValueError:
        raise Http404 from None
    if not 2000 <= fecha.year <= 2100:
        raise Http404
    propias = list(cuadrillas_jefe(request.user).select_related('huerto'))
    seleccion = consulta.get('cuadrilla', '')
    if seleccion and not any(str(c.pk) == seleccion for c in propias):
        raise Http404
    seleccionadas = [c for c in propias if not seleccion or str(c.pk) == seleccion]
    return consulta, propias, seleccionadas, fecha


def _nombre_usuario(usuario):
    if usuario is None:
        return 'Sin asignar'
    return usuario.get_full_name().strip() or usuario.get_username()


def _asistencia_autorizada(personas, cuadrillas, fecha):
    """Return only attendance for workers with historical assignment evidence."""
    desde = inicios_acreditados(personas, cuadrillas)
    inicio, fin = limites_dia_local(fecha)
    ahora = timezone.now()
    ids = [pk for pk, limite in desde.items() if limite <= inicio <= ahora]
    registros = {
        trabajador_id: estado
        for trabajador_id, estado in Asistencia.objects.filter(
            trabajador_id__in=ids, fecha=fecha
        ).values_list('trabajador_id', 'estado')
    }
    return desde, registros, inicio, fin


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def mi_cuadrilla(request):
    consulta, todas, propias, fecha = _parametros_mi_cuadrilla(request)
    ids_cuadrilla = [c.pk for c in propias]
    base_qs = Trabajador.objects.filter(cuadrilla_id__in=ids_cuadrilla).select_related(
        'cuadrilla', 'cuadrilla__huerto', 'huerto', 'planillera'
    ).order_by('primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre', 'pk')
    personas = list(base_qs)
    desde, asistencias, _, _ = _asistencia_autorizada(personas, propias, fecha)

    # Las opciones nacen del padrón autorizado, no de la base completa.
    huertos = sorted({(p.huerto_id, str(p.huerto)) for p in personas if p.huerto_id}, key=lambda x: x[1])
    roles = sorted({(p.rol_laboral, dict(Trabajador.RolLaboral.choices).get(p.rol_laboral, p.rol_laboral))
                    for p in personas if p.rol_laboral}, key=lambda x: x[1])
    planilleras = sorted({(p.planillera_id, _nombre_usuario(p.planillera)) for p in personas if p.planillera_id}, key=lambda x: x[1])

    if consulta.get('q'):
        termino = consulta['q'].strip()
        if len(termino) > 120:
            raise Http404
        normalizado = termino.casefold()
        personas = [p for p in personas if normalizado in ' '.join((p.rut, p.nombre_completo)).casefold()]
    if consulta.get('huerto'):
        try:
            huerto_id = int(consulta['huerto'])
        except ValueError:
            raise Http404 from None
        if huerto_id not in {id_ for id_, _ in huertos}:
            raise Http404
        personas = [p for p in personas if p.huerto_id == huerto_id]
    if consulta.get('rol'):
        if consulta['rol'] not in {value for value, _ in roles}:
            raise Http404
        personas = [p for p in personas if p.rol_laboral == consulta['rol']]
    if consulta.get('planillera'):
        try:
            planillera_id = int(consulta['planillera'])
        except ValueError:
            raise Http404 from None
        if planillera_id not in {id_ for id_, _ in planilleras}:
            raise Http404
        personas = [p for p in personas if p.planillera_id == planillera_id]
    if consulta.get('estado'):
        if consulta['estado'] not in {'activo', 'inactivo'}:
            raise Http404
        personas = [p for p in personas if p.activo == (consulta['estado'] == 'activo')]
    if consulta.get('asistencia'):
        if consulta['asistencia'] not in {'presente', 'ausente', 'atrasado', 'permiso', 'sin_registro', 'sin_evidencia'}:
            raise Http404
        personas = [p for p in personas if (
            consulta['asistencia'] == 'sin_evidencia' and p.pk not in desde
        ) or (
            p.pk in desde and asistencias.get(p.pk, 'sin_registro') == consulta['asistencia']
        )]

    indicadores = {
        'Cuadrillas autorizadas': len(propias),
        'Trabajadores asignados': len(base_qs),
        'Trabajadores activos': sum(p.activo for p in base_qs),
        'Trabajadores inactivos': sum(not p.activo for p in base_qs),
        'Presentes': sum(estado == 'presente' for estado in asistencias.values()),
        'Ausentes': sum(estado == 'ausente' for estado in asistencias.values()),
        'Retrasos': sum(estado == 'atrasado' for estado in asistencias.values()),
        'Sin registro': sum(pk not in asistencias for pk in desde),
        'Registros sin evidencia suficiente': len(base_qs) - len(desde),
    }
    filas = [{
        'trabajador': persona,
        'asistencia': asistencias.get(persona.pk) if persona.pk in desde else None,
        'evidencia': persona.pk in desde,
    } for persona in personas]
    pagina = Paginator(filas, 50).get_page(consulta.get('page'))
    parametros = consulta.copy()
    parametros.pop('page', None)
    base = '?' + parametros.urlencode() + '&'
    return render(request, 'pagina/mi_cuadrilla.html', {
        'rol': JEFE_CUADRILLA, 'cuadrillas': todas, 'seleccion': consulta.get('cuadrilla', ''),
        'fecha': fecha.isoformat(), 'indicadores': indicadores.items(), 'filas': pagina,
        'pagina': pagina, 'base': base, 'huertos': huertos, 'roles': roles,
        'planilleras': planilleras, 'asistencia_choices': Asistencia.ESTADOS,
        'filtros': consulta,
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def ficha_trabajador(request, pk):
    consulta, propias, _, fecha = _parametros_mi_cuadrilla(request)
    persona = Trabajador.objects.select_related(
        'cuadrilla', 'cuadrilla__huerto', 'huerto', 'planillera'
    ).filter(pk=pk, cuadrilla__in=propias).first()
    if persona is None:
        raise Http404
    desde, asistencias, inicio, fin = _asistencia_autorizada([persona], propias, fecha)
    evidencia = persona.pk in desde
    produccion = {'kilos': Decimal('0'), 'bines': 0, 'capachos': 0}
    if evidencia:
        cosechas = Cosecha.objects.filter(
            Q(registrada_en__isnull=True) | Q(registrada_en__gte=inicio, registrada_en__lt=fin),
            trabajador=persona, planilla__fecha=fecha,
        ).values_list('kilos', 'bins', 'registrada_en')
        entregas = EntregaCapacho.objects.filter(
            trabajador=persona, registrada_en__gte=inicio, registrada_en__lt=fin
        ).values_list('cantidad', 'registrada_en')
        for kilos, bins, momento in cosechas:
            if desde[persona.pk] <= (momento or inicio) <= timezone.now():
                produccion['kilos'] += kilos or Decimal('0')
                produccion['bines'] += bins or 0
        for cantidad, momento in entregas:
            if desde[persona.pk] <= momento <= timezone.now():
                produccion['capachos'] += cantidad or 0
    return render(request, 'pagina/ficha_jefe_trabajador.html', {
        'rol': JEFE_CUADRILLA, 'trabajador': persona, 'fecha': fecha.isoformat(),
        'asistencia': asistencias.get(persona.pk) if evidencia else None,
        'evidencia': evidencia, 'produccion': produccion,
        'planillera_nombre': _nombre_usuario(persona.planillera),
    })


def _exigir_gestion_tareas(request):
    if not puede(request.user, 'pagina.gestionar_tareas_laborales'):
        raise PermissionDenied


def _tarea_cuadrillas(request, seleccion=''):
    propias = list(cuadrillas_jefe(request.user).select_related('huerto'))
    if seleccion and not any(str(c.pk) == str(seleccion) for c in propias):
        raise Http404
    return propias, [c for c in propias if not seleccion or str(c.pk) == str(seleccion)]


def _tarea_personas(cuadrillas):
    return list(Trabajador.objects.filter(cuadrilla__in=cuadrillas, activo=True).select_related(
        'cuadrilla', 'huerto'
    ).order_by('primer_apellido', 'segundo_apellido', 'primer_nombre', 'pk'))


def _tarea_snapshot(tarea):
    return {
        'titulo': tarea.titulo, 'descripcion': tarea.descripcion, 'categoria': tarea.categoria,
        'huerto': tarea.huerto_id, 'cuadrilla': tarea.cuadrilla_id,
        'fecha_programada_inicio': tarea.fecha_programada_inicio.isoformat(),
        'fecha_limite': tarea.fecha_limite.isoformat(), 'prioridad': tarea.prioridad,
        'estado': tarea.estado, 'porcentaje_avance': tarea.porcentaje_avance,
        'observaciones_operativas': tarea.observaciones_operativas,
        'trabajadores': list(tarea.asignaciones.filter(activo=True).values_list('trabajador_id', flat=True)),
    }


def _tarea_historial(tarea, usuario, accion, anteriores, nuevos, motivo=''):
    return HistorialTareaLaboral.objects.create(
        tarea=tarea, usuario=usuario, accion=accion,
        valores_anteriores=anteriores, valores_nuevos=nuevos, motivo=motivo,
    )


def _tarea_auditoria(tarea, usuario, accion, anteriores, nuevos):
    registrar_accion_segura(usuario, accion, 'tareas_laborales', tarea,
                            anteriores=anteriores, nuevos=nuevos)


def _tarea_asignar(tarea, trabajadores, usuario):
    permitidos = {persona.pk for persona in _tarea_personas([tarea.cuadrilla])}
    ids = [persona.pk for persona in trabajadores]
    if not ids or len(ids) != len(set(ids)) or not set(ids) <= permitidos:
        raise ValidationError('Todos los trabajadores deben estar activos y pertenecer a la cuadrilla.')
    existentes = {asignacion.trabajador_id: asignacion for asignacion in tarea.asignaciones.all()}
    for trabajador_id, asignacion in existentes.items():
        debe_estar = trabajador_id in ids
        if asignacion.activo != debe_estar:
            asignacion.activo = debe_estar
            asignacion.retirado_por = None if debe_estar else usuario
            asignacion.retirado_en = None if debe_estar else timezone.now()
            asignacion.motivo_retiro = '' if debe_estar else 'Edición de tarea pendiente'
            asignacion.save(update_fields=['activo', 'retirado_por', 'retirado_en', 'motivo_retiro'])
    for trabajador_id in set(ids) - set(existentes):
        AsignacionTareaLaboral.objects.create(tarea=tarea, trabajador_id=trabajador_id, asignado_por=usuario)


def _tarea_validar_datos(post, cuadrilla, categoria_actual=None):
    try:
        inicio = date.fromisoformat(post.get('fecha_programada_inicio', ''))
        limite = date.fromisoformat(post.get('fecha_limite', ''))
    except ValueError:
        raise ValidationError('Las fechas de la tarea no son válidas.') from None
    if limite < inicio:
        raise ValidationError('La fecha límite no puede ser anterior al inicio programado.')
    categoria = post.get('categoria') or categoria_actual or ''
    prioridad = post.get('prioridad', '')
    categorias = {codigo for codigo, _ in TareaLaboral.Categoria.choices}
    prioridades = {codigo for codigo, _ in TareaLaboral.Prioridad.choices}
    if categoria not in categorias or prioridad not in prioridades:
        raise ValidationError('La categoría o prioridad no es válida.')
    return inicio, limite, categoria, prioridad


def _tarea_formulario(request, propias, seleccion='', tarea=None, error=''):
    cuadrillas = [tarea.cuadrilla] if tarea else propias
    personas = _tarea_personas(cuadrillas)
    return render(request, 'pagina/jefe_tarea_formulario.html', {
        'rol': JEFE_CUADRILLA, 'propias': propias, 'cuadrillas_form': cuadrillas,
        'personas': personas, 'tarea': tarea, 'seleccion': seleccion, 'error': error,
        'solicitud_id': str(tarea.solicitud_id) if tarea else str(uuid.uuid4()),
        'categorias': TareaLaboral.Categoria.choices, 'prioridades': TareaLaboral.Prioridad.choices,
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def tareas(request):
    _exigir_gestion_tareas(request)
    permitidos = {'cuadrilla', 'huerto', 'categoria', 'estado', 'prioridad', 'trabajador', 'q',
                  'fecha', 'desde', 'hasta', 'vencidas', 'page'}
    consulta = request.GET
    if set(consulta) - permitidos or any(len(v) != 1 for _, v in consulta.lists()):
        raise Http404
    propias, cuadrillas = _tarea_cuadrillas(request, consulta.get('cuadrilla', ''))
    tareas_qs = TareaLaboral.objects.filter(jefe_responsable=request.user, cuadrilla__in=cuadrillas).select_related(
        'huerto', 'cuadrilla'
    ).prefetch_related('asignaciones__trabajador')
    todos = TareaLaboral.objects.filter(jefe_responsable=request.user, cuadrilla__in=cuadrillas)
    if consulta.get('huerto'):
        try:
            huerto = int(consulta['huerto'])
        except ValueError:
            raise Http404 from None
        permitidos_huertos = {c.huerto_id for c in cuadrillas if c.huerto_id}
        if huerto not in permitidos_huertos:
            raise Http404
        tareas_qs = tareas_qs.filter(huerto_id=huerto)
    if consulta.get('categoria'):
        if consulta['categoria'] not in {c for c, _ in TareaLaboral.Categoria.choices}:
            raise Http404
        tareas_qs = tareas_qs.filter(categoria=consulta['categoria'])
    if consulta.get('estado'):
        if consulta['estado'] not in {c for c, _ in TareaLaboral.Estado.choices}:
            raise Http404
        tareas_qs = tareas_qs.filter(estado=consulta['estado'])
    if consulta.get('prioridad'):
        if consulta['prioridad'] not in {c for c, _ in TareaLaboral.Prioridad.choices}:
            raise Http404
        tareas_qs = tareas_qs.filter(prioridad=consulta['prioridad'])
    if consulta.get('trabajador'):
        try:
            trabajador = int(consulta['trabajador'])
        except ValueError:
            raise Http404 from None
        ids = {p.pk for p in _tarea_personas(cuadrillas)}
        if trabajador not in ids:
            raise Http404
        tareas_qs = tareas_qs.filter(asignaciones__trabajador_id=trabajador, asignaciones__activo=True)
    if consulta.get('q'):
        if len(consulta['q']) > 120:
            raise Http404
        termino = consulta['q'].strip()
        tareas_qs = tareas_qs.filter(Q(titulo__icontains=termino) | Q(asignaciones__trabajador__rut__icontains=termino) |
                                     Q(asignaciones__trabajador__primer_nombre__icontains=termino) |
                                     Q(asignaciones__trabajador__primer_apellido__icontains=termino)).distinct()
    for campo, operador in (('fecha_programada_inicio', 'fecha'), ('fecha_limite', 'limite')):
        valor = consulta.get(operador)
        if valor:
            try:
                fecha = date.fromisoformat(valor)
            except ValueError:
                raise Http404 from None
            tareas_qs = tareas_qs.filter(**{campo: fecha})
    if consulta.get('desde') or consulta.get('hasta'):
        try:
            desde = date.fromisoformat(consulta.get('desde', '2000-01-01'))
            hasta = date.fromisoformat(consulta.get('hasta', '2100-01-01'))
        except ValueError:
            raise Http404 from None
        if desde > hasta or (hasta - desde).days > 366:
            raise Http404
        tareas_qs = tareas_qs.filter(fecha_limite__range=(desde, hasta))
    if consulta.get('vencidas'):
        if consulta['vencidas'] != '1':
            raise Http404
        tareas_qs = tareas_qs.filter(fecha_limite__lt=timezone.localdate()).exclude(
            estado__in=(TareaLaboral.Estado.COMPLETADA, TareaLaboral.Estado.CANCELADA)
        )
    tareas_qs = tareas_qs.order_by('fecha_limite', '-fecha_creacion', '-pk').distinct()
    hoy = timezone.localdate()
    indicadores = {
        'Total de tareas': todos.count(),
        'Pendientes': todos.filter(estado=TareaLaboral.Estado.PENDIENTE).count(),
        'En progreso': todos.filter(estado=TareaLaboral.Estado.EN_PROGRESO).count(),
        'Completadas': todos.filter(estado=TareaLaboral.Estado.COMPLETADA).count(),
        'Canceladas': todos.filter(estado=TareaLaboral.Estado.CANCELADA).count(),
        'Vencidas sin finalizar': todos.filter(fecha_limite__lt=hoy).exclude(estado__in=(TareaLaboral.Estado.COMPLETADA, TareaLaboral.Estado.CANCELADA)).count(),
        'Programadas para hoy': todos.filter(fecha_programada_inicio=hoy).count(),
        'Trabajadores con tareas': AsignacionTareaLaboral.objects.filter(tarea__in=todos, activo=True).values('trabajador_id').distinct().count(),
    }
    pagina = Paginator(tareas_qs, 50).get_page(consulta.get('page'))
    parametros = consulta.copy()
    parametros.pop('page', None)
    base = '?' + parametros.urlencode() + '&'
    huertos = sorted({(c.huerto_id, str(c.huerto)) for c in cuadrillas if c.huerto_id}, key=lambda item: item[1])
    personas = _tarea_personas(cuadrillas)
    return render(request, 'pagina/jefe_tareas.html', {
        'rol': JEFE_CUADRILLA, 'cuadrillas': propias, 'seleccion': consulta.get('cuadrilla', ''),
        'tareas': pagina, 'pagina': pagina, 'base': base, 'indicadores': indicadores.items(),
        'huertos': huertos, 'personas': personas, 'categorias': TareaLaboral.Categoria.choices,
        'estados': TareaLaboral.Estado.choices, 'prioridades': TareaLaboral.Prioridad.choices,
        'filtros': consulta, 'today': hoy,
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def tarea_crear(request):
    _exigir_gestion_tareas(request)
    propias, cuadrillas = _tarea_cuadrillas(request, request.GET.get('cuadrilla', request.POST.get('cuadrilla', '')))
    if request.method == 'GET':
        return _tarea_formulario(request, propias, request.GET.get('cuadrilla', ''))
    if request.method != 'POST':
        return HttpResponse(status=405)
    try:
        cuadrilla = cuadrillas[0] if len(cuadrillas) == 1 else next(c for c in propias if str(c.pk) == request.POST.get('cuadrilla'))
        inicio, limite, categoria, prioridad = _tarea_validar_datos(request.POST, cuadrilla)
        ids = [int(valor) for valor in request.POST.getlist('trabajadores')]
        personas = list(Trabajador.objects.filter(pk__in=ids, activo=True, cuadrilla=cuadrilla))
        if len(personas) != len(ids) or not ids or len(ids) != len(set(ids)):
            raise ValidationError('Selecciona únicamente trabajadores activos de la cuadrilla.')
        try:
            solicitud_id = uuid.UUID(request.POST.get('solicitud_id', ''))
        except ValueError:
            raise ValidationError('La solicitud de creación no es válida.') from None
        existente = TareaLaboral.objects.filter(solicitud_id=solicitud_id).first()
        if existente:
            if existente.jefe_responsable_id != request.user.pk:
                raise PermissionDenied
            return redirect('jefe_tarea_detalle', pk=existente.pk)
        with transaction.atomic():
            tarea = TareaLaboral.objects.create(
                solicitud_id=solicitud_id, titulo=request.POST.get('titulo', '').strip(),
                descripcion=request.POST.get('descripcion', '').strip(), categoria=categoria,
                huerto=cuadrilla.huerto, cuadrilla=cuadrilla, jefe_responsable=request.user,
                creada_por=request.user, fecha_programada_inicio=inicio, fecha_limite=limite,
                prioridad=prioridad, estado=TareaLaboral.Estado.PENDIENTE, porcentaje_avance=0,
                observaciones_operativas=request.POST.get('observaciones_operativas', '').strip(),
            )
            tarea.full_clean()
            tarea.save()
            AsignacionTareaLaboral.objects.bulk_create([
                AsignacionTareaLaboral(tarea=tarea, trabajador=persona, asignado_por=request.user) for persona in personas
            ])
            anteriores, nuevos = {}, _tarea_snapshot(tarea)
            _tarea_historial(tarea, request.user, 'creacion', anteriores, nuevos)
            _tarea_auditoria(tarea, request.user, 'tarea_crear', anteriores, nuevos)
        return redirect('jefe_tarea_detalle', pk=tarea.pk)
    except (ValidationError, ValueError, StopIteration) as error:
        response = _tarea_formulario(request, propias, request.POST.get('cuadrilla', ''), error=str(error))
        response.status_code = 400
        return response
    except Exception:
        response = _tarea_formulario(request, propias, request.POST.get('cuadrilla', ''), error='No se pudo completar la operación auditada.')
        response.status_code = 400
        return response


def _tarea_autorizada(request, pk):
    propias, _ = _tarea_cuadrillas(request)
    tarea = TareaLaboral.objects.select_related('huerto', 'cuadrilla', 'jefe_responsable').prefetch_related(
        'asignaciones__trabajador', 'historial__usuario'
    ).filter(pk=pk, cuadrilla__in=propias, jefe_responsable=request.user).first()
    if tarea is None:
        raise Http404
    return tarea, propias


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def tarea_detalle(request, pk):
    _exigir_gestion_tareas(request)
    tarea, propias = _tarea_autorizada(request, pk)
    return render(request, 'pagina/jefe_tarea_detalle.html', {'rol': JEFE_CUADRILLA, 'tarea': tarea, 'propias': propias})


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def tarea_editar(request, pk):
    _exigir_gestion_tareas(request)
    tarea, propias = _tarea_autorizada(request, pk)
    if tarea.estado in (TareaLaboral.Estado.COMPLETADA, TareaLaboral.Estado.CANCELADA):
        raise PermissionDenied
    if request.method == 'GET':
        return _tarea_formulario(request, propias, str(tarea.cuadrilla_id), tarea=tarea)
    if request.method != 'POST':
        return HttpResponse(status=405)
    anteriores = _tarea_snapshot(tarea)
    try:
        inicio, limite, _, prioridad = _tarea_validar_datos(request.POST, tarea.cuadrilla, tarea.categoria)
        if tarea.estado == TareaLaboral.Estado.EN_PROGRESO:
            inicio, limite = tarea.fecha_programada_inicio, tarea.fecha_limite
        avance = int(request.POST.get('porcentaje_avance', tarea.porcentaje_avance))
        if not 0 <= avance <= 100 or tarea.estado == TareaLaboral.Estado.PENDIENTE and avance != 0:
            raise ValidationError('El porcentaje de avance no es válido para el estado actual.')
        if tarea.estado == TareaLaboral.Estado.EN_PROGRESO and avance == 100:
            raise ValidationError('La finalización requiere confirmación explícita.')
        nuevos_datos = {
            'descripcion': request.POST.get('descripcion', '').strip(),
            'observaciones_operativas': request.POST.get('observaciones_operativas', '').strip(),
            'prioridad': prioridad, 'fecha_programada_inicio': inicio, 'fecha_limite': limite,
            'porcentaje_avance': avance,
        }
        ids = [int(valor) for valor in request.POST.getlist('trabajadores')]
        asignaciones_anteriores = set(anteriores['trabajadores'])
        cambio_relevante = (anteriores['fecha_programada_inicio'] != inicio.isoformat() or
                            anteriores['fecha_limite'] != limite.isoformat() or
                            anteriores['prioridad'] != prioridad or set(ids) != asignaciones_anteriores)
        motivo = request.POST.get('motivo', '').strip()
        if cambio_relevante and not motivo:
            raise ValidationError('Indica un motivo para el cambio relevante.')
        with transaction.atomic():
            tarea.descripcion = nuevos_datos['descripcion']
            tarea.observaciones_operativas = nuevos_datos['observaciones_operativas']
            tarea.prioridad = prioridad
            tarea.fecha_programada_inicio = inicio
            tarea.fecha_limite = limite
            tarea.porcentaje_avance = avance
            tarea.full_clean()
            tarea.save()
            if tarea.estado == TareaLaboral.Estado.PENDIENTE:
                personas = list(Trabajador.objects.filter(pk__in=ids, activo=True, cuadrilla=tarea.cuadrilla))
                if len(personas) != len(ids) or not ids or len(ids) != len(set(ids)):
                    raise ValidationError('Las asignaciones deben ser trabajadores activos de la cuadrilla.')
                _tarea_asignar(tarea, personas, request.user)
            nuevos = _tarea_snapshot(tarea)
            _tarea_historial(tarea, request.user, 'edicion', anteriores, nuevos, motivo)
            _tarea_auditoria(tarea, request.user, 'tarea_editar', anteriores, nuevos)
        return redirect('jefe_tarea_detalle', pk=tarea.pk)
    except (ValidationError, ValueError) as error:
        response = _tarea_formulario(request, propias, str(tarea.cuadrilla_id), tarea=tarea, error=str(error))
        response.status_code = 400
        return response
    except Exception:
        response = _tarea_formulario(request, propias, str(tarea.cuadrilla_id), tarea=tarea, error='No se pudo completar la operación auditada.')
        response.status_code = 400
        return response


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def tarea_estado(request, pk):
    _exigir_gestion_tareas(request)
    if request.method != 'POST':
        return HttpResponse(status=405)
    tarea, _ = _tarea_autorizada(request, pk)
    accion = request.POST.get('accion', '')
    anteriores = _tarea_snapshot(tarea)
    try:
        with transaction.atomic():
            ahora = timezone.now()
            if accion == 'iniciar' and tarea.estado == TareaLaboral.Estado.PENDIENTE:
                tarea.estado = TareaLaboral.Estado.EN_PROGRESO
                tarea.fecha_inicio_real = ahora
            elif accion == 'completar' and tarea.estado == TareaLaboral.Estado.EN_PROGRESO and request.POST.get('confirmacion') == 'si':
                tarea.estado = TareaLaboral.Estado.COMPLETADA
                tarea.porcentaje_avance = 100
                tarea.fecha_finalizacion_real = ahora
            elif accion == 'cancelar' and tarea.estado in (TareaLaboral.Estado.PENDIENTE, TareaLaboral.Estado.EN_PROGRESO):
                motivo = request.POST.get('motivo', '').strip()
                if not motivo:
                    raise ValidationError('El motivo de cancelación es obligatorio.')
                tarea.estado = TareaLaboral.Estado.CANCELADA
                tarea.motivo_cancelacion = motivo
                tarea.fecha_finalizacion_real = ahora
            else:
                raise ValidationError('La transición de estado no está permitida.')
            tarea.full_clean()
            tarea.save()
            nuevos = _tarea_snapshot(tarea)
            motivo = request.POST.get('motivo', '').strip()
            _tarea_historial(tarea, request.user, accion, anteriores, nuevos, motivo)
            _tarea_auditoria(tarea, request.user, 'tarea_' + accion, anteriores, nuevos)
        return redirect('jefe_tarea_detalle', pk=tarea.pk)
    except (ValidationError, ValueError) as error:
        return render(request, 'pagina/403.html', {'rol': JEFE_CUADRILLA, 'error': str(error)}, status=400)
    except Exception:
        return render(request, 'pagina/403.html', {'rol': JEFE_CUADRILLA, 'error': 'No se pudo completar la operación auditada.'}, status=400)


def _exigir_gestion_incidencias(request):
    if not puede(request.user, 'pagina.gestionar_incidencias_laborales'):
        raise PermissionDenied


def _incidencia_cuadrillas(request, seleccion=''):
    propias = list(cuadrillas_jefe(request.user).select_related('huerto'))
    if seleccion and not any(str(c.pk) == str(seleccion) for c in propias):
        raise Http404
    return propias, [c for c in propias if not seleccion or str(c.pk) == str(seleccion)]


def _incidencia_personas(cuadrillas):
    return list(Trabajador.objects.filter(cuadrilla__in=cuadrillas, activo=True).select_related(
        'cuadrilla', 'huerto'
    ).order_by('primer_apellido', 'segundo_apellido', 'primer_nombre', 'pk'))


def _incidencia_tareas(request, cuadrillas):
    return list(TareaLaboral.objects.filter(
        jefe_responsable=request.user, cuadrilla__in=cuadrillas
    ).select_related('cuadrilla').order_by('fecha_limite', '-pk'))


def _incidencia_snapshot(incidencia):
    return {
        'titulo': incidencia.titulo, 'descripcion': incidencia.descripcion,
        'categoria': incidencia.categoria, 'huerto': incidencia.huerto_id,
        'cuadrilla': incidencia.cuadrilla_id, 'trabajador': incidencia.trabajador_id,
        'tarea': incidencia.tarea_id, 'fecha_acontecimiento': incidencia.fecha_acontecimiento.isoformat(),
        'prioridad': incidencia.prioridad, 'estado': incidencia.estado,
        'observaciones': incidencia.observaciones, 'solucion_aplicada': incidencia.solucion_aplicada,
        'motivo_cancelacion': incidencia.motivo_cancelacion,
    }


def _incidencia_historial(incidencia, usuario, accion, anteriores, nuevos, motivo=''):
    return HistorialIncidencia.objects.create(
        incidencia=incidencia, usuario=usuario, accion=accion,
        valores_anteriores=anteriores, valores_nuevos=nuevos, motivo=motivo,
    )


def _incidencia_auditoria(incidencia, usuario, accion, anteriores, nuevos):
    registrar_accion_segura(usuario, accion, 'incidencias_laborales', incidencia,
                            anteriores=anteriores, nuevos=nuevos)


def _incidencia_fecha(valor):
    try:
        momento = timezone.datetime.fromisoformat(valor)
    except (TypeError, ValueError):
        raise ValidationError('La fecha y hora del acontecimiento no son válidas.') from None
    if timezone.is_naive(momento):
        momento = timezone.make_aware(momento, timezone.get_current_timezone())
    if momento > timezone.now():
        raise ValidationError('La fecha del acontecimiento no puede estar en el futuro.')
    return momento


def _incidencia_validar(post):
    categorias = {codigo for codigo, _ in IncidenciaLaboral.Categoria.choices}
    prioridades = {codigo for codigo, _ in IncidenciaLaboral.Prioridad.choices}
    if post.get('categoria') not in categorias or post.get('prioridad') not in prioridades:
        raise ValidationError('La categoría o prioridad no es válida.')
    return _incidencia_fecha(post.get('fecha_acontecimiento', ''))


def _incidencia_formulario(request, propias, cuadrillas, personas, tareas_relacionadas, incidencia=None, error=''):
    return render(request, 'pagina/jefe_incidencia_formulario.html', {
        'rol': JEFE_CUADRILLA, 'propias': propias, 'cuadrillas_form': cuadrillas,
        'personas': personas, 'tareas_relacionadas': tareas_relacionadas,
        'incidencia': incidencia, 'error': error, 'categorias': IncidenciaLaboral.Categoria.choices,
        'prioridades': IncidenciaLaboral.Prioridad.choices,
        'solicitud_id': request.POST.get('solicitud_id') or str(uuid.uuid4()),
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def incidencias(request):
    _exigir_gestion_incidencias(request)
    permitidos = {'cuadrilla', 'huerto', 'trabajador', 'categoria', 'prioridad', 'estado', 'tarea',
                  'q', 'desde', 'hasta', 'page'}
    consulta = request.GET
    if set(consulta) - permitidos or any(len(v) != 1 for _, v in consulta.lists()):
        raise Http404
    propias, cuadrillas = _incidencia_cuadrillas(request, consulta.get('cuadrilla', ''))
    base_qs = IncidenciaLaboral.objects.filter(jefe_responsable=request.user, cuadrilla__in=cuadrillas).select_related(
        'huerto', 'cuadrilla', 'trabajador', 'tarea'
    ).prefetch_related('seguimientos')
    incidencias_qs = base_qs
    if consulta.get('huerto'):
        try:
            huerto = int(consulta['huerto'])
        except ValueError:
            raise Http404 from None
        if huerto not in {c.huerto_id for c in cuadrillas if c.huerto_id}:
            raise Http404
        incidencias_qs = incidencias_qs.filter(huerto_id=huerto)
    for campo, opciones in (
        ('categoria', {c for c, _ in IncidenciaLaboral.Categoria.choices}),
        ('prioridad', {c for c, _ in IncidenciaLaboral.Prioridad.choices}),
        ('estado', {c for c, _ in IncidenciaLaboral.Estado.choices}),
    ):
        if consulta.get(campo):
            if consulta[campo] not in opciones:
                raise Http404
            incidencias_qs = incidencias_qs.filter(**{campo: consulta[campo]})
    personas = _incidencia_personas(cuadrillas)
    if consulta.get('trabajador'):
        try:
            trabajador = int(consulta['trabajador'])
        except ValueError:
            raise Http404 from None
        if trabajador not in {p.pk for p in personas}:
            raise Http404
        incidencias_qs = incidencias_qs.filter(trabajador_id=trabajador)
    tareas_relacionadas = _incidencia_tareas(request, cuadrillas)
    if consulta.get('tarea'):
        try:
            tarea = int(consulta['tarea'])
        except ValueError:
            raise Http404 from None
        if tarea not in {t.pk for t in tareas_relacionadas}:
            raise Http404
        incidencias_qs = incidencias_qs.filter(tarea_id=tarea)
    if consulta.get('q'):
        if len(consulta['q']) > 120:
            raise Http404
        termino = consulta['q'].strip()
        incidencias_qs = incidencias_qs.filter(Q(titulo__icontains=termino) | Q(trabajador__rut__icontains=termino) |
                                               Q(trabajador__primer_nombre__icontains=termino) |
                                               Q(trabajador__primer_apellido__icontains=termino)).distinct()
    if consulta.get('desde') or consulta.get('hasta'):
        try:
            desde = date.fromisoformat(consulta.get('desde', '2000-01-01'))
            hasta = date.fromisoformat(consulta.get('hasta', '2100-01-01'))
        except ValueError:
            raise Http404 from None
        if desde > hasta or (hasta - desde).days > 366:
            raise Http404
        incidencias_qs = filtrar_datetime_por_fechas(incidencias_qs, 'fecha_acontecimiento', desde, hasta)
    incidencias_qs = incidencias_qs.order_by('-fecha_acontecimiento', '-fecha_registro', '-pk')
    hoy = timezone.localdate()
    indicadores = {
        'Total de incidencias': base_qs.count(),
        'Pendientes': base_qs.filter(estado=IncidenciaLaboral.Estado.PENDIENTE).count(),
        'En revisión': base_qs.filter(estado=IncidenciaLaboral.Estado.EN_REVISION).count(),
        'Resueltas': base_qs.filter(estado=IncidenciaLaboral.Estado.RESUELTA).count(),
        'Canceladas': base_qs.filter(estado=IncidenciaLaboral.Estado.CANCELADA).count(),
        'Urgentes sin resolver': base_qs.filter(prioridad=IncidenciaLaboral.Prioridad.URGENTE).exclude(estado__in=(IncidenciaLaboral.Estado.RESUELTA, IncidenciaLaboral.Estado.CANCELADA)).count(),
        'Registradas hoy': filtrar_datetime_por_fechas(base_qs, 'fecha_registro', hoy, hoy).count(),
    }
    categorias = list(base_qs.values('categoria').annotate(total=Count('pk')).order_by('categoria'))
    cuadrillas_grafico = list(base_qs.values('cuadrilla__nombre').annotate(total=Count('pk')).order_by('cuadrilla__nombre'))
    pagina = Paginator(incidencias_qs, 50).get_page(consulta.get('page'))
    parametros = consulta.copy(); parametros.pop('page', None)
    base = '?' + parametros.urlencode() + '&'
    huertos = sorted({(c.huerto_id, str(c.huerto)) for c in cuadrillas if c.huerto_id}, key=lambda item: item[1])
    return render(request, 'pagina/jefe_incidencias.html', {
        'rol': JEFE_CUADRILLA, 'cuadrillas': propias, 'seleccion': consulta.get('cuadrilla', ''),
        'incidencias': pagina, 'pagina': pagina, 'base': base, 'indicadores': indicadores.items(),
        'huertos': huertos, 'personas': personas, 'tareas_relacionadas': tareas_relacionadas,
        'categorias': IncidenciaLaboral.Categoria.choices, 'estados': IncidenciaLaboral.Estado.choices,
        'prioridades': IncidenciaLaboral.Prioridad.choices, 'categorias_grafico': categorias,
        'cuadrillas_grafico': cuadrillas_grafico, 'filtros': consulta,
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def incidencia_crear(request):
    _exigir_gestion_incidencias(request)
    propias, cuadrillas = _incidencia_cuadrillas(request, request.GET.get('cuadrilla', request.POST.get('cuadrilla', '')))
    personas = _incidencia_personas(cuadrillas)
    tareas_relacionadas = _incidencia_tareas(request, cuadrillas)
    if request.method == 'GET':
        return _incidencia_formulario(request, propias, cuadrillas, personas, tareas_relacionadas)
    if request.method != 'POST':
        return HttpResponse(status=405)
    try:
        cuadrilla = cuadrillas[0] if len(cuadrillas) == 1 else next(c for c in propias if str(c.pk) == request.POST.get('cuadrilla'))
        momento = _incidencia_validar(request.POST)
        try:
            solicitud_id = uuid.UUID(request.POST.get('solicitud_id', ''))
        except ValueError:
            raise ValidationError('La solicitud de registro no es válida.') from None
        existente = IncidenciaLaboral.objects.filter(solicitud_id=solicitud_id).first()
        if existente:
            if existente.jefe_responsable_id != request.user.pk:
                raise PermissionDenied
            return redirect('jefe_incidencia_detalle', pk=existente.pk)
        trabajador_id = request.POST.get('trabajador') or None
        trabajador = next((p for p in personas if str(p.pk) == str(trabajador_id)), None) if trabajador_id else None
        if trabajador_id and trabajador is None:
            raise ValidationError('El trabajador no pertenece a una cuadrilla autorizada y activa.')
        tarea_id = request.POST.get('tarea') or None
        tarea = next((t for t in tareas_relacionadas if str(t.pk) == str(tarea_id)), None) if tarea_id else None
        if tarea_id and tarea is None:
            raise ValidationError('La tarea no pertenece al alcance autorizado.')
        if tarea and tarea.cuadrilla_id != cuadrilla.pk:
            raise ValidationError('La tarea debe pertenecer a la misma cuadrilla.')
        if trabajador and trabajador.cuadrilla_id != cuadrilla.pk:
            raise ValidationError('El trabajador debe pertenecer a la misma cuadrilla.')
        if trabajador and not _fecha_evento_autorizada(trabajador, [cuadrilla], momento.date()):
            raise ValidationError('No existe evidencia suficiente de pertenencia histórica para la fecha indicada.')
        with transaction.atomic():
            incidencia = IncidenciaLaboral.objects.create(
                solicitud_id=solicitud_id, titulo=request.POST.get('titulo', '').strip(),
                descripcion=request.POST.get('descripcion', '').strip(), categoria=request.POST.get('categoria'),
                huerto=cuadrilla.huerto, cuadrilla=cuadrilla, trabajador=trabajador, tarea=tarea,
                jefe_responsable=request.user, fecha_acontecimiento=momento,
                prioridad=request.POST.get('prioridad'), observaciones=request.POST.get('observaciones', '').strip(),
                estado=IncidenciaLaboral.Estado.PENDIENTE,
            )
            incidencia.full_clean(); incidencia.save()
            anteriores, nuevos = {}, _incidencia_snapshot(incidencia)
            _incidencia_historial(incidencia, request.user, 'creacion', anteriores, nuevos)
            _incidencia_auditoria(incidencia, request.user, 'incidencia_crear', anteriores, nuevos)
        return redirect('jefe_incidencia_detalle', pk=incidencia.pk)
    except (ValidationError, ValueError, StopIteration) as error:
        response = _incidencia_formulario(request, propias, cuadrillas, personas, tareas_relacionadas, error=str(error))
        response.status_code = 400
        return response
    except Exception:
        response = _incidencia_formulario(request, propias, cuadrillas, personas, tareas_relacionadas, error='No se pudo completar la operación auditada.')
        response.status_code = 400
        return response


def _incidencia_autorizada(request, pk):
    propias, _ = _incidencia_cuadrillas(request)
    incidencia = IncidenciaLaboral.objects.select_related('huerto', 'cuadrilla', 'trabajador', 'tarea', 'jefe_responsable').prefetch_related(
        'seguimientos__responsable', 'historial__usuario'
    ).filter(pk=pk, cuadrilla__in=propias, jefe_responsable=request.user).first()
    if incidencia is None:
        raise Http404
    return incidencia, propias


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def incidencia_detalle(request, pk):
    _exigir_gestion_incidencias(request)
    incidencia, propias = _incidencia_autorizada(request, pk)
    return render(request, 'pagina/jefe_incidencia_detalle.html', {'rol': JEFE_CUADRILLA, 'incidencia': incidencia, 'propias': propias})


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def incidencia_editar(request, pk):
    _exigir_gestion_incidencias(request)
    incidencia, propias = _incidencia_autorizada(request, pk)
    if incidencia.estado in (IncidenciaLaboral.Estado.RESUELTA, IncidenciaLaboral.Estado.CANCELADA):
        raise PermissionDenied
    personas = _incidencia_personas([incidencia.cuadrilla])
    tareas_relacionadas = _incidencia_tareas(request, [incidencia.cuadrilla])
    if request.method == 'GET':
        return _incidencia_formulario(request, propias, [incidencia.cuadrilla], personas, tareas_relacionadas, incidencia=incidencia)
    if request.method != 'POST':
        return HttpResponse(status=405)
    anteriores = _incidencia_snapshot(incidencia)
    try:
        momento = _incidencia_fecha(request.POST.get('fecha_acontecimiento', ''))
        prioridad = request.POST.get('prioridad')
        if prioridad not in {codigo for codigo, _ in IncidenciaLaboral.Prioridad.choices}:
            raise ValidationError('La prioridad no es válida.')
        motivo = request.POST.get('motivo', '').strip()
        if anteriores['fecha_acontecimiento'] != momento.isoformat() or anteriores['prioridad'] != prioridad:
            if not motivo:
                raise ValidationError('Indica un motivo para el cambio relevante.')
        with transaction.atomic():
            incidencia.fecha_acontecimiento = momento
            incidencia.prioridad = prioridad
            incidencia.titulo = request.POST.get('titulo', incidencia.titulo).strip()
            incidencia.descripcion = request.POST.get('descripcion', incidencia.descripcion).strip()
            incidencia.observaciones = request.POST.get('observaciones', '').strip()
            incidencia.full_clean(); incidencia.save()
            nuevos = _incidencia_snapshot(incidencia)
            _incidencia_historial(incidencia, request.user, 'edicion', anteriores, nuevos, motivo)
            _incidencia_auditoria(incidencia, request.user, 'incidencia_editar', anteriores, nuevos)
        return redirect('jefe_incidencia_detalle', pk=incidencia.pk)
    except (ValidationError, ValueError) as error:
        response = _incidencia_formulario(request, propias, [incidencia.cuadrilla], personas, tareas_relacionadas, incidencia=incidencia, error=str(error))
        response.status_code = 400
        return response
    except Exception:
        response = _incidencia_formulario(request, propias, [incidencia.cuadrilla], personas, tareas_relacionadas, incidencia=incidencia, error='No se pudo completar la operación auditada.')
        response.status_code = 400
        return response


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def incidencia_seguimiento(request, pk):
    _exigir_gestion_incidencias(request)
    if request.method != 'POST':
        return HttpResponse(status=405)
    incidencia, _ = _incidencia_autorizada(request, pk)
    if incidencia.estado in (IncidenciaLaboral.Estado.RESUELTA, IncidenciaLaboral.Estado.CANCELADA):
        raise PermissionDenied
    descripcion = request.POST.get('descripcion', '').strip()
    if not descripcion:
        return render(request, 'pagina/403.html', {'rol': JEFE_CUADRILLA, 'error': 'Describe el seguimiento.'}, status=400)
    with transaction.atomic():
        seguimiento = SeguimientoIncidencia.objects.create(incidencia=incidencia, responsable=request.user, descripcion=descripcion)
        anteriores = _incidencia_snapshot(incidencia)
        nuevos = dict(anteriores, seguimiento=descripcion)
        _incidencia_historial(incidencia, request.user, 'seguimiento', anteriores, nuevos)
        _incidencia_auditoria(incidencia, request.user, 'incidencia_seguimiento', anteriores, nuevos)
    return redirect('jefe_incidencia_detalle', pk=incidencia.pk)


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
def incidencia_estado(request, pk):
    _exigir_gestion_incidencias(request)
    if request.method != 'POST':
        return HttpResponse(status=405)
    incidencia, _ = _incidencia_autorizada(request, pk)
    accion = request.POST.get('accion', '')
    anteriores = _incidencia_snapshot(incidencia)
    try:
        with transaction.atomic():
            if accion == 'revision' and incidencia.estado == IncidenciaLaboral.Estado.PENDIENTE:
                incidencia.estado = IncidenciaLaboral.Estado.EN_REVISION
            elif accion == 'resolver' and incidencia.estado == IncidenciaLaboral.Estado.EN_REVISION and request.POST.get('confirmacion') == 'si':
                solucion = request.POST.get('solucion_aplicada', '').strip()
                if not solucion:
                    raise ValidationError('La solución aplicada es obligatoria.')
                incidencia.estado = IncidenciaLaboral.Estado.RESUELTA
                incidencia.solucion_aplicada = solucion
                incidencia.fecha_resolucion = timezone.now()
            elif accion == 'cancelar' and incidencia.estado in (IncidenciaLaboral.Estado.PENDIENTE, IncidenciaLaboral.Estado.EN_REVISION):
                motivo = request.POST.get('motivo', '').strip()
                if not motivo:
                    raise ValidationError('El motivo de cancelación es obligatorio.')
                incidencia.estado = IncidenciaLaboral.Estado.CANCELADA
                incidencia.motivo_cancelacion = motivo
                incidencia.fecha_resolucion = timezone.now()
            else:
                raise ValidationError('La transición de estado no está permitida.')
            incidencia.full_clean(); incidencia.save()
            nuevos = _incidencia_snapshot(incidencia)
            motivo = request.POST.get('motivo', '').strip()
            _incidencia_historial(incidencia, request.user, accion, anteriores, nuevos, motivo)
            _incidencia_auditoria(incidencia, request.user, 'incidencia_' + accion, anteriores, nuevos)
        return redirect('jefe_incidencia_detalle', pk=incidencia.pk)
    except (ValidationError, ValueError) as error:
        return render(request, 'pagina/403.html', {'rol': JEFE_CUADRILLA, 'error': str(error)}, status=400)
    except Exception:
        return render(request, 'pagina/403.html', {'rol': JEFE_CUADRILLA, 'error': 'No se pudo completar la operación auditada.'}, status=400)


def _exigir_mi_asistencia(request):
    if not puede(request.user, 'pagina.consultar_asistencia_personal'):
        raise PermissionDenied


def _ficha_jefe_personal(usuario):
    vinculada = list(Trabajador.objects.select_related('huerto', 'cuadrilla').filter(usuario_id=usuario.pk))
    if len(vinculada) == 1:
        return vinculada[0]
    if vinculada:
        return None
    por_rut = list(Trabajador.objects.select_related('huerto', 'cuadrilla').filter(
        rut=usuario.get_username(), usuario__isnull=True,
    ))
    return por_rut[0] if len(por_rut) == 1 else None


def _mi_asistencia_periodo(consulta):
    permitidos = {'periodo', 'fecha', 'mes', 'desde', 'hasta', 'estado', 'origen', 'page', 'detalle'}
    if set(consulta) - permitidos or any(len(v) != 1 for _, v in consulta.lists()):
        raise Http404
    hoy = timezone.localdate()
    periodo = consulta.get('periodo', 'mes')
    try:
        if consulta.get('mes'):
            anio, mes = (int(parte) for parte in consulta['mes'].split('-', 1))
            inicio = date(anio, mes, 1)
            fin = date(anio, mes, calendar.monthrange(anio, mes)[1])
        else:
            ancla = date.fromisoformat(consulta.get('fecha', hoy.isoformat()))
            if periodo == 'dia':
                inicio = fin = ancla
            elif periodo == 'semana':
                inicio = ancla - timedelta(days=ancla.weekday())
                fin = inicio + timedelta(days=6)
            elif periodo == 'mes':
                inicio = ancla.replace(day=1)
                fin = inicio.replace(day=calendar.monthrange(inicio.year, inicio.month)[1])
            elif periodo == 'intervalo':
                inicio = date.fromisoformat(consulta.get('desde', ''))
                fin = date.fromisoformat(consulta.get('hasta', ''))
            else:
                raise ValueError
    except (TypeError, ValueError):
        raise Http404('El período solicitado no es válido.') from None
    if periodo not in {'dia', 'semana', 'mes', 'intervalo'}:
        raise Http404
    if inicio > fin or (fin - inicio).days > 366 or inicio.year < 2000 or fin.year > 2100:
        raise Http404
    if inicio > hoy:
        raise Http404
    fin_consulta = min(fin, hoy)
    estados = {codigo for codigo, _ in Asistencia.ESTADOS}
    origenes = {codigo for codigo, _ in Asistencia.ORIGENES}
    if consulta.get('estado') and consulta['estado'] not in estados:
        raise Http404
    if consulta.get('origen') and consulta['origen'] not in origenes:
        raise Http404
    return inicio, fin, fin_consulta, periodo


def _mi_asistencia_asignacion(trabajador, fecha):
    return AsignacionHorario.objects.select_related('horario', 'turno').filter(
        trabajador=trabajador, desde__lte=fecha,
    ).filter(Q(hasta__isnull=True) | Q(hasta__gte=fecha)).order_by('-desde', '-pk').first()


def _mi_asistencia_dia(fecha, registro, asignacion, vacaciones, permisos, licencias, hoy):
    if registro:
        etiqueta = dict(Asistencia.ESTADOS).get(registro.estado, registro.estado)
        return registro.estado, etiqueta, registro
    if fecha in licencias:
        return 'licencia', 'Licencia laboral', None
    if fecha in vacaciones:
        return 'vacaciones', 'Vacaciones', None
    if fecha in permisos:
        return 'permiso', 'Permiso', None
    programada = bool(asignacion and DIAS_SEMANA[fecha.weekday()] in (asignacion.horario.dias_trabajo or []))
    if programada and fecha <= hoy:
        return 'sin-registro', 'Sin registro', None
    return 'no-laborable', 'Día no laborable', None


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def mi_asistencia(request):
    _exigir_mi_asistencia(request)
    trabajador = _ficha_jefe_personal(request.user)
    if trabajador is None:
        return render(request, 'pagina/jefe_mi_asistencia.html', {
            'rol': JEFE_CUADRILLA, 'sin_ficha': True,
            'error': 'No existe una ficha laboral vinculada de forma inequívoca. Contacta a Recursos Humanos.',
        })
    inicio, fin, fin_consulta, periodo = _mi_asistencia_periodo(request.GET)
    registros_todos_qs = Asistencia.objects.select_related('registrada_por', 'actualizada_por').filter(
        trabajador=trabajador, fecha__range=(inicio, fin_consulta),
    )
    registros_todos = list(registros_todos_qs.order_by('-fecha', '-pk'))
    for registro in registros_todos:
        registro.horas_personales = horas_efectivas(registro.entrada, registro.salida)
    registros_qs = registros_todos_qs
    if request.GET.get('estado'):
        registros_qs = registros_qs.filter(estado=request.GET['estado'])
    if request.GET.get('origen'):
        registros_qs = registros_qs.filter(origen=request.GET['origen'])
    registros = list(registros_qs.order_by('-fecha', '-pk'))
    for registro in registros:
        registro.horas_personales = horas_efectivas(registro.entrada, registro.salida)
    registro_por_fecha = {registro.fecha: registro for registro in registros_todos}
    asignaciones = list(AsignacionHorario.objects.select_related('horario', 'turno').filter(
        trabajador=trabajador, desde__lte=fin,
    ).filter(Q(hasta__isnull=True) | Q(hasta__gte=inicio)))
    vacaciones = set()
    for vacacion in VacacionLaboral.objects.filter(trabajador=trabajador, activa=True, desde__lte=fin, hasta__gte=inicio):
        desde_v, hasta_v = max(vacacion.desde, inicio), min(vacacion.hasta, fin)
        vacaciones.update(desde_v + timedelta(days=i) for i in range((hasta_v - desde_v).days + 1))
    permisos = set()
    inicio_dt, fin_dt = limites_dia_local(inicio)[0], limites_dia_local(fin)[1]
    for permiso in PermisoLaboral.objects.filter(
        trabajador=trabajador, estado='registrado', desde__lt=fin_dt, hasta__gte=inicio_dt,
    ):
        desde_p, hasta_p = max(permiso.desde.date(), inicio), min(permiso.hasta.date(), fin)
        permisos.update(desde_p + timedelta(days=i) for i in range((hasta_p - desde_p).days + 1))
    licencias = set()
    for licencia in LicenciaLaboral.objects.filter(trabajador=trabajador, estado='registrada', desde__lte=fin, hasta__gte=inicio):
        desde_l, hasta_l = max(licencia.desde, inicio), min(licencia.hasta, fin)
        licencias.update(desde_l + timedelta(days=i) for i in range((hasta_l - desde_l).days + 1))
    dias = []
    for numero in range(1, fin.day + 1) if inicio.year == fin.year and inicio.month == fin.month else []:
        fecha = date(fin.year, fin.month, numero)
        if fecha < inicio or fecha > fin:
            continue
        asignacion = next((a for a in asignaciones if a.desde <= fecha and (not a.hasta or a.hasta >= fecha)), None)
        codigo, etiqueta, registro = _mi_asistencia_dia(fecha, registro_por_fecha.get(fecha), asignacion, vacaciones, permisos, licencias, timezone.localdate())
        dias.append({'fecha': fecha, 'codigo': codigo, 'estado': etiqueta, 'registro': registro,
                     'programada': bool(asignacion and DIAS_SEMANA[fecha.weekday()] in (asignacion.horario.dias_trabajo or [])),
                     'hoy': fecha == timezone.localdate()})
    if not dias:
        cursor = inicio
        while cursor <= fin:
            asignacion = next((a for a in asignaciones if a.desde <= cursor and (not a.hasta or a.hasta >= cursor)), None)
            codigo, etiqueta, registro = _mi_asistencia_dia(cursor, registro_por_fecha.get(cursor), asignacion, vacaciones, permisos, licencias, timezone.localdate())
            dias.append({'fecha': cursor, 'codigo': codigo, 'estado': etiqueta, 'registro': registro,
                         'programada': bool(asignacion and DIAS_SEMANA[cursor.weekday()] in (asignacion.horario.dias_trabajo or [])),
                         'hoy': cursor == timezone.localdate()})
            cursor += timedelta(days=1)
    programados = [d for d in dias if d['programada'] and d['fecha'] <= fin_consulta]
    horas = [horas_efectivas(r.entrada, r.salida) for r in registros_todos]
    horas_validas = [h for h in horas if h is not None]
    indicadores = {
        'Presentes': sum(r.estado == 'presente' for r in registros_todos),
        'Ausentes registrados': sum(r.estado == 'ausente' for r in registros_todos),
        'Retrasos': sum(r.estado == 'atrasado' for r in registros_todos),
        'Días sin registro': sum(d['codigo'] == 'sin-registro' for d in programados),
        'Permisos laborales': len(permisos), 'Vacaciones': len(vacaciones),
        'Horas trabajadas': round(sum(horas_validas), 2),
        'Registros incompletos': sum(r.estado in ('presente', 'atrasado') and (r.entrada is None or r.salida is None) for r in registros_todos),
    }
    detalle = None
    if request.GET.get('detalle'):
        try:
            fecha_detalle = date.fromisoformat(request.GET['detalle'])
        except ValueError:
            raise Http404 from None
        if fecha_detalle < inicio or fecha_detalle > fin:
            raise Http404
        detalle = next((d for d in dias if d['fecha'] == fecha_detalle), None)
    pagina = Paginator(registros, 50).get_page(request.GET.get('page'))
    historial = HistorialAsistencia.objects.filter(asistencia__trabajador=trabajador,
                                                     asistencia__fecha__range=(inicio, fin_consulta)).select_related('responsable')[:100]
    asignacion_hoy = _mi_asistencia_asignacion(trabajador, timezone.localdate())
    datos = {
        'rol': JEFE_CUADRILLA, 'trabajador': trabajador, 'inicio': inicio, 'fin': fin,
        'fin_consulta': fin_consulta, 'periodo': periodo, 'registros': pagina, 'pagina': pagina,
        'indicadores': indicadores.items(), 'dias': dias, 'detalle': detalle,
        'historial': historial, 'asignacion_hoy': asignacion_hoy,
        'qr_disponible': bool(trabajador.qr_activo and trabajador.activo),
        'estados': Asistencia.ESTADOS, 'origenes': Asistencia.ORIGENES,
        'filtros': request.GET, 'vacaciones': sorted(vacaciones), 'permisos': sorted(permisos),
        'licencias': sorted(licencias), 'horas_validas': horas_validas,
    }
    return render(request, 'pagina/jefe_mi_asistencia.html', datos)


def _rango_produccion(consulta):
    permitidos = {'periodo', 'fecha', 'desde', 'hasta', 'cuadrilla', 'huerto', 'trabajador',
                  'q', 'rol', 'planillera', 'planilla', 'estado_planilla', 'page'}
    if set(consulta) - permitidos or any(len(v) != 1 for _, v in consulta.lists()):
        raise Http404
    try:
        ancla = date.fromisoformat(consulta.get('fecha', timezone.localdate().isoformat()))
        periodo = consulta.get('periodo', 'dia')
        if periodo not in {'dia', 'semana', 'mes'}:
            raise ValueError
        inicio = date.fromisoformat(consulta['desde']) if consulta.get('desde') else ancla
        if consulta.get('hasta'):
            fin = date.fromisoformat(consulta['hasta'])
        elif periodo == 'semana':
            inicio -= timedelta(days=inicio.weekday())
            fin = inicio + timedelta(days=6)
        elif periodo == 'mes':
            inicio = inicio.replace(day=1)
            fin = inicio.replace(day=calendar.monthrange(inicio.year, inicio.month)[1])
        else:
            fin = inicio
    except (TypeError, ValueError):
        raise Http404 from None
    hoy = timezone.localdate()
    if not consulta.get('hasta') and fin > hoy:
        fin = hoy
    if not 2000 <= inicio.year <= 2100 or not 2000 <= fin.year <= 2100 or inicio > fin or fin > hoy:
        raise Http404
    if (fin - inicio).days > 366:
        raise Http404
    return inicio, fin, periodo


def _produccion_filtros(consulta, personas):
    huertos = sorted({(p.huerto_id, str(p.huerto)) for p in personas if p.huerto_id}, key=lambda item: item[1])
    roles = sorted({(p.rol_laboral, dict(Trabajador.RolLaboral.choices).get(p.rol_laboral, p.rol_laboral))
                    for p in personas if p.rol_laboral}, key=lambda item: item[1])
    planilleras = sorted({(p.planillera_id, _nombre_usuario(p.planillera)) for p in personas if p.planillera_id}, key=lambda item: item[1])
    if consulta.get('huerto'):
        try:
            valor = int(consulta['huerto'])
        except ValueError:
            raise Http404 from None
        if valor not in {item[0] for item in huertos}:
            raise Http404
        personas = [p for p in personas if p.huerto_id == valor]
    if consulta.get('trabajador'):
        try:
            valor = int(consulta['trabajador'])
        except ValueError:
            raise Http404 from None
        if valor not in {p.pk for p in personas}:
            raise Http404
        personas = [p for p in personas if p.pk == valor]
    if consulta.get('q'):
        termino = consulta['q'].strip()
        if len(termino) > 120:
            raise Http404
        termino = termino.casefold()
        personas = [p for p in personas if termino in ' '.join((p.rut, p.nombre_completo)).casefold()]
    if consulta.get('rol'):
        if consulta['rol'] not in {item[0] for item in roles}:
            raise Http404
        personas = [p for p in personas if p.rol_laboral == consulta['rol']]
    if consulta.get('planillera'):
        if consulta['planillera'] == '__none__':
            personas = [p for p in personas if p.planillera_id is None]
        else:
            try:
                valor = int(consulta['planillera'])
            except ValueError:
                raise Http404 from None
            if valor not in {item[0] for item in planilleras}:
                raise Http404
            personas = [p for p in personas if p.planillera_id == valor]
    return personas, huertos, roles, planilleras


def _produccion_scope(request, consulta, inicio, fin):
    propias = list(cuadrillas_jefe(request.user).select_related('huerto'))
    seleccion = consulta.get('cuadrilla', '')
    if seleccion and not any(str(c.pk) == seleccion for c in propias):
        raise Http404
    cuadrillas = [c for c in propias if not seleccion or str(c.pk) == seleccion]
    personas = list(Trabajador.objects.filter(cuadrilla__in=cuadrillas).select_related(
        'cuadrilla', 'cuadrilla__huerto', 'huerto', 'planillera'
    ).order_by('primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre', 'pk'))
    personas, huertos, roles, planilleras = _produccion_filtros(consulta, personas)
    evidencia = inicios_acreditados(personas, cuadrillas)
    fin_dt = limites_dia_local(fin)[0]
    ahora = timezone.now()
    evidencia = {pk: marca for pk, marca in evidencia.items() if marca <= fin_dt <= ahora}
    ids = list(evidencia)
    desde_dt, hasta_dt = limites_dia_local(inicio)[0], limites_dia_local(fin)[1]
    planilla_q = Q(planilla__fecha__range=(inicio, fin))
    cosechas = Cosecha.objects.select_related('planilla', 'planilla__creada_por', 'trabajador').filter(
        planilla_q, trabajador_id__in=ids
    ).order_by('planilla__fecha', 'trabajador_id', 'pk')
    entregas = EntregaCapacho.objects.select_related(
        'planilla', 'planilla__creada_por', 'cosecha', 'trabajador'
    ).filter(trabajador_id__in=ids).filter(
        Q(planilla__fecha__range=(inicio, fin)) |
        Q(planilla__isnull=True, registrada_en__gte=desde_dt, registrada_en__lt=hasta_dt)
    ).order_by('registrada_en', 'trabajador_id', 'pk')
    agrupadas = {}

    def fila_para(trabajador, planilla, fecha):
        clave = (trabajador.pk, planilla.pk if planilla else None, fecha)
        if clave not in agrupadas:
            agrupadas[clave] = {
                'trabajador': trabajador, 'planilla': planilla, 'fecha': fecha,
                'capachos': 0, 'kilos': Decimal('0'), 'bines': 0,
                'fuentes': set(), 'evidencia': True,
            }
        return agrupadas[clave]

    for cosecha in cosechas:
        fecha = cosecha.planilla.fecha
        momento = cosecha.registrada_en or limites_dia_local(fecha)[0]
        if cosecha.trabajador_id not in evidencia or not (evidencia[cosecha.trabajador_id] <= momento <= ahora):
            continue
        fila = fila_para(cosecha.trabajador, cosecha.planilla, fecha)
        fila['kilos'] += cosecha.kilos or Decimal('0')
        fila['bines'] += cosecha.bins or 0
        fila['fuentes'].add('cosecha')
    for entrega in entregas:
        fecha = entrega.planilla.fecha if entrega.planilla_id else timezone.localtime(entrega.registrada_en).date()
        momento = entrega.registrada_en
        if not (inicio <= fecha <= fin) or entrega.trabajador_id not in evidencia or not (evidencia[entrega.trabajador_id] <= momento <= ahora):
            continue
        fila = fila_para(entrega.trabajador, entrega.planilla, fecha)
        fila['capachos'] += entrega.cantidad or 0
        fila['fuentes'].add('entrega')
    filas = sorted(agrupadas.values(), key=lambda item: (
        -item['fecha'].toordinal(), item['trabajador'].primer_apellido,
        item['trabajador'].segundo_apellido, item['trabajador'].primer_nombre,
        item['trabajador'].pk, item['planilla'].pk if item['planilla'] else 0,
    ))
    planillas = {}
    for fila in filas:
        if fila['planilla']:
            planillas[fila['planilla'].pk] = fila['planilla']
    if consulta.get('planilla'):
        try:
            planilla_id = int(consulta['planilla'])
        except ValueError:
            raise Http404 from None
        if planilla_id not in planillas:
            raise Http404
        filas = [fila for fila in filas if fila['planilla'] and fila['planilla'].pk == planilla_id]
    if consulta.get('estado_planilla'):
        if consulta['estado_planilla'] not in {'activa', 'cerrada'}:
            raise Http404
        cerrada = consulta['estado_planilla'] == 'cerrada'
        filas = [fila for fila in filas if fila['planilla'] and fila['planilla'].cerrada == cerrada]
    return propias, cuadrillas, personas, evidencia, filas, huertos, roles, planilleras, planillas


def _produccion_resumen(filas, personas, evidencia):
    total_capachos = sum(fila['capachos'] for fila in filas)
    total_kilos = sum((fila['kilos'] for fila in filas), Decimal('0'))
    total_bines = sum(fila['bines'] for fila in filas)
    trabajadores_con = {fila['trabajador'].pk for fila in filas if any((fila['capachos'], fila['kilos'], fila['bines']))}
    trabajadores_evidenciados = set(evidencia)
    sin_produccion = len(trabajadores_evidenciados - trabajadores_con)
    por_trabajador = defaultdict(lambda: {'capachos': 0, 'kilos': Decimal('0'), 'bines': 0, 'trabajador': None})
    por_cuadrilla = defaultdict(lambda: {'capachos': 0, 'kilos': Decimal('0'), 'bines': 0, 'nombre': ''})
    por_fecha = defaultdict(lambda: {'capachos': 0, 'kilos': Decimal('0'), 'bines': 0})
    for fila in filas:
        trabajador = por_trabajador[fila['trabajador'].pk]
        trabajador['trabajador'] = fila['trabajador']
        trabajador['capachos'] += fila['capachos']
        trabajador['kilos'] += fila['kilos']
        trabajador['bines'] += fila['bines']
        cuadrilla = por_cuadrilla[fila['trabajador'].cuadrilla_id]
        cuadrilla['nombre'] = fila['trabajador'].cuadrilla.nombre
        cuadrilla['capachos'] += fila['capachos']
        cuadrilla['kilos'] += fila['kilos']
        cuadrilla['bines'] += fila['bines']
        por_fecha[fila['fecha']]['capachos'] += fila['capachos']
        por_fecha[fila['fecha']]['kilos'] += fila['kilos']
        por_fecha[fila['fecha']]['bines'] += fila['bines']
    return {
        'total_capachos': total_capachos, 'total_kilos': total_kilos, 'total_bines': total_bines,
        'trabajadores_con': len(trabajadores_con), 'trabajadores_sin': sin_produccion,
        'sin_evidencia': len(personas) - len(trabajadores_evidenciados),
        'promedio_capachos': (Decimal(total_capachos) / len(trabajadores_con)).quantize(Decimal('0.01')) if trabajadores_con else Decimal('0.00'),
        'promedio_kilos': (total_kilos / len(trabajadores_con)).quantize(Decimal('0.01')) if trabajadores_con else Decimal('0.00'),
        'por_trabajador': sorted(por_trabajador.values(), key=lambda item: (item['trabajador'].primer_apellido, item['trabajador'].primer_nombre, item['trabajador'].pk)),
        'por_cuadrilla': sorted(por_cuadrilla.values(), key=lambda item: item['nombre']),
        'por_fecha': sorted((dict(fecha=fecha, **valores) for fecha, valores in por_fecha.items()), key=lambda item: item['fecha']),
    }


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def produccion(request):
    consulta = request.GET
    inicio, fin, periodo = _rango_produccion(consulta)
    propias, cuadrillas, personas, evidencia, filas, huertos, roles, planilleras, planillas = _produccion_scope(
        request, consulta, inicio, fin
    )
    resumen = _produccion_resumen(filas, personas, evidencia)
    def porcentaje(valor, total):
        return (Decimal(str(valor)) * Decimal('100') / Decimal(str(total))).quantize(Decimal('0.1')) if total else Decimal('0.0')
    for item in resumen['por_trabajador']:
        item['capachos_pct'] = porcentaje(item['capachos'], resumen['total_capachos'])
        item['kilos_pct'] = porcentaje(item['kilos'], resumen['total_kilos'])
        item['rendimiento'] = f"{item['kilos'] / item['capachos']:.2f}" if item['capachos'] else 'No disponible'
    for item in resumen['por_cuadrilla']:
        item['kilos_pct'] = porcentaje(item['kilos'], resumen['total_kilos'])
    for item in resumen['por_fecha']:
        item['kilos_pct'] = porcentaje(item['kilos'], resumen['total_kilos'])
    pagina = Paginator(filas, 50).get_page(consulta.get('page'))
    parametros = consulta.copy()
    parametros.pop('page', None)
    base = '?' + parametros.urlencode() + '&'
    return render(request, 'pagina/jefe_produccion.html', {
        'rol': JEFE_CUADRILLA, 'cuadrillas': propias, 'seleccion': consulta.get('cuadrilla', ''),
        'inicio': inicio, 'fin': fin, 'periodo': periodo, 'filtros': consulta,
        'huertos': huertos, 'roles': roles, 'planilleras': planilleras,
        'planillas': sorted(planillas.values(), key=lambda item: (-item.fecha.toordinal(), item.pk)),
        'resumen': resumen, 'pagina': pagina, 'filas': pagina, 'base': base,
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def produccion_trabajador(request, pk):
    consulta = request.GET.copy()
    consulta['trabajador'] = str(pk)
    inicio, fin, periodo = _rango_produccion(consulta)
    propias, cuadrillas, personas, evidencia, filas, huertos, roles, planilleras, _ = _produccion_scope(
        request, consulta, inicio, fin
    )
    persona = next((p for p in personas if str(p.pk) == str(pk)), None)
    if persona is None:
        raise Http404
    evidencia_persona = persona.pk in evidencia
    resumen = _produccion_resumen(filas, [persona], {persona.pk: evidencia[persona.pk]} if evidencia_persona else {})
    return render(request, 'pagina/jefe_produccion_trabajador.html', {
        'rol': JEFE_CUADRILLA, 'trabajador': persona, 'inicio': inicio, 'fin': fin,
        'periodo': periodo, 'filtros': request.GET, 'filas': filas, 'resumen': resumen,
        'evidencia': evidencia_persona,
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def produccion_planilla(request, pk):
    consulta = request.GET.copy()
    consulta['planilla'] = str(pk)
    inicio, fin, periodo = _rango_produccion(consulta)
    propias, cuadrillas, personas, evidencia, filas, huertos, roles, planilleras, planillas = _produccion_scope(
        request, consulta, inicio, fin
    )
    planilla = next(iter(planillas.values()), None)
    if planilla is None or not filas:
        raise Http404
    resumen = _produccion_resumen(filas, personas, evidencia)
    return render(request, 'pagina/jefe_produccion_planilla.html', {
        'rol': JEFE_CUADRILLA, 'planilla': planilla, 'inicio': inicio, 'fin': fin,
        'filas': filas, 'resumen': resumen,
    })


def _rango_asistencia(consulta):
    permitidos = {'periodo', 'fecha', 'desde', 'hasta', 'cuadrilla', 'huerto', 'trabajador',
                  'q', 'rol', 'planillera', 'estado', 'origen', 'page'}
    if set(consulta) - permitidos or any(len(v) != 1 for _, v in consulta.lists()):
        raise Http404
    try:
        ancla = date.fromisoformat(consulta.get('fecha', timezone.localdate().isoformat()))
        periodo = consulta.get('periodo', 'dia')
        if periodo not in {'dia', 'semana', 'mes'}:
            raise ValueError
        if consulta.get('desde'):
            inicio = date.fromisoformat(consulta['desde'])
        else:
            inicio = ancla
        if consulta.get('hasta'):
            fin = date.fromisoformat(consulta['hasta'])
        elif periodo == 'semana':
            inicio = inicio - timedelta(days=inicio.weekday())
            fin = inicio + timedelta(days=6)
        elif periodo == 'mes':
            inicio = inicio.replace(day=1)
            fin = inicio.replace(day=calendar.monthrange(inicio.year, inicio.month)[1])
        else:
            fin = inicio
    except (TypeError, ValueError):
        raise Http404 from None
    hoy = timezone.localdate()
    if not consulta.get('hasta') and fin > hoy:
        fin = hoy
    if not 2000 <= inicio.year <= 2100 or not 2000 <= fin.year <= 2100 or inicio > fin or fin > hoy:
        raise Http404
    if (fin - inicio).days > 366:
        raise Http404
    return inicio, fin, periodo


def _asistencia_scope(request, consulta, inicio, fin):
    propias = list(cuadrillas_jefe(request.user).select_related('huerto'))
    seleccion = consulta.get('cuadrilla', '')
    if seleccion and not any(str(c.pk) == seleccion for c in propias):
        raise Http404
    cuadrillas = [c for c in propias if not seleccion or str(c.pk) == seleccion]
    personas = list(Trabajador.objects.filter(cuadrilla__in=cuadrillas).select_related(
        'cuadrilla', 'cuadrilla__huerto', 'huerto', 'planillera'
    ).order_by('primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre', 'pk'))
    huertos = sorted({(p.huerto_id, str(p.huerto)) for p in personas if p.huerto_id}, key=lambda item: item[1])
    roles = sorted({(p.rol_laboral, dict(Trabajador.RolLaboral.choices).get(p.rol_laboral, p.rol_laboral))
                    for p in personas if p.rol_laboral}, key=lambda item: item[1])
    planilleras = sorted({(p.planillera_id, _nombre_usuario(p.planillera)) for p in personas if p.planillera_id}, key=lambda item: item[1])
    if consulta.get('q'):
        texto = consulta['q'].strip()
        if len(texto) > 120:
            raise Http404
        texto = texto.casefold()
        personas = [p for p in personas if texto in ' '.join((p.rut, p.nombre_completo)).casefold()]
    if consulta.get('huerto'):
        try:
            huerto = int(consulta['huerto'])
        except ValueError:
            raise Http404 from None
        if huerto not in {item[0] for item in huertos}:
            raise Http404
        personas = [p for p in personas if p.huerto_id == huerto]
    if consulta.get('trabajador'):
        try:
            trabajador = int(consulta['trabajador'])
        except ValueError:
            raise Http404 from None
        if trabajador not in {p.pk for p in personas}:
            raise Http404
        personas = [p for p in personas if p.pk == trabajador]
    if consulta.get('rol'):
        if consulta['rol'] not in {item[0] for item in roles}:
            raise Http404
        personas = [p for p in personas if p.rol_laboral == consulta['rol']]
    if consulta.get('planillera'):
        valor = consulta['planillera']
        if valor == '__none__':
            personas = [p for p in personas if p.planillera_id is None]
        else:
            try:
                planillera = int(valor)
            except ValueError:
                raise Http404 from None
            if planillera not in {item[0] for item in planilleras}:
                raise Http404
            personas = [p for p in personas if p.planillera_id == planillera]
    ids = [p.pk for p in personas]
    fin_dt = limites_dia_local(fin)[0]
    ahora = timezone.now()
    evidencia = inicios_acreditados(personas, cuadrillas)
    evidencia = {pk: marca for pk, marca in evidencia.items() if marca <= fin_dt <= ahora}
    registros = list(Asistencia.objects.select_related(
        'trabajador', 'trabajador__cuadrilla', 'trabajador__huerto', 'trabajador__planillera'
    ).filter(trabajador_id__in=ids, fecha__range=(inicio, fin)).order_by(
        '-fecha', 'trabajador__primer_apellido', 'trabajador__segundo_apellido', 'trabajador__primer_nombre', 'pk'
    ))
    registros = [r for r in registros if r.trabajador_id in evidencia and evidencia[r.trabajador_id] <= limites_dia_local(r.fecha)[0] <= ahora]
    return propias, cuadrillas, personas, evidencia, registros, huertos, roles, planilleras


def _filtrar_registros_asistencia(consulta, registros, inicio, fin):
    opciones_estado = {codigo for codigo, _ in Asistencia.ESTADOS}
    opciones_origen = {codigo for codigo, _ in Asistencia.ORIGENES}
    if consulta.get('estado') and consulta['estado'] not in opciones_estado:
        raise Http404
    if consulta.get('origen') and consulta['origen'] not in opciones_origen:
        raise Http404
    if consulta.get('estado'):
        registros = [r for r in registros if r.estado == consulta['estado']]
    if consulta.get('origen'):
        registros = [r for r in registros if r.origen == consulta['origen']]
    return registros


def _jornadas_asistencia_autorizadas(personas, evidencia, inicio, fin):
    """Clasifica jornadas supervisadas usando horario y justificaciones reales."""
    asignaciones = {
        persona.pk: list(AsignacionHorario.objects.select_related('horario').filter(
            trabajador=persona, desde__lte=fin,
        ).filter(Q(hasta__isnull=True) | Q(hasta__gte=inicio)))
        for persona in personas
    }
    vacaciones = list(VacacionLaboral.objects.filter(
        trabajador_id__in=evidencia, activa=True, desde__lte=fin, hasta__gte=inicio,
    ).values_list('trabajador_id', 'desde', 'hasta'))
    inicio_dt, fin_dt = limites_dia_local(inicio)[0], limites_dia_local(fin)[1]
    permisos = list(PermisoLaboral.objects.filter(
        trabajador_id__in=evidencia, estado='registrado', desde__lt=fin_dt, hasta__gte=inicio_dt,
    ).values_list('trabajador_id', 'desde', 'hasta'))
    licencias = list(LicenciaLaboral.objects.filter(
        trabajador_id__in=evidencia, estado='registrada', desde__lte=fin, hasta__gte=inicio,
    ).values_list('trabajador_id', 'desde', 'hasta'))

    def en_rango(dia, rangos, trabajador_id):
        return any(
            pk == trabajador_id
            and (desde.date() if hasattr(desde, 'date') else desde) <= dia <= (hasta.date() if hasattr(hasta, 'date') else hasta)
            for pk, desde, hasta in rangos
        )

    programadas = set()
    justificadas = set()
    cursor = inicio
    while cursor <= fin:
        for persona in personas:
            marca = evidencia.get(persona.pk)
            if marca is None or cursor < timezone.localtime(marca).date():
                continue
            asignacion = next((item for item in asignaciones.get(persona.pk, [])
                               if item.desde <= cursor and (not item.hasta or item.hasta >= cursor)), None)
            if not (asignacion and asignacion.horario.activo and
                    DIAS_SEMANA[cursor.weekday()] in (asignacion.horario.dias_trabajo or [])):
                continue
            clave = (persona.pk, cursor)
            if (en_rango(cursor, vacaciones, persona.pk) or
                    en_rango(cursor, permisos, persona.pk) or
                    en_rango(cursor, licencias, persona.pk)):
                justificadas.add(clave)
            else:
                programadas.add(clave)
        cursor += timedelta(days=1)
    return programadas, justificadas


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def asistencia(request):
    consulta = request.GET
    inicio, fin, periodo = _rango_asistencia(consulta)
    propias, cuadrillas, personas, evidencia, registros_base, huertos, roles, planilleras = _asistencia_scope(
        request, consulta, inicio, fin
    )
    jornadas_programadas, jornadas_justificadas = _jornadas_asistencia_autorizadas(personas, evidencia, inicio, fin)
    registros_base = [r for r in registros_base if (r.trabajador_id, r.fecha) in jornadas_programadas]
    registros = _filtrar_registros_asistencia(consulta, registros_base, inicio, fin)
    trabajadores_evidenciados = set(evidencia)
    trabajadores_asignados = len(personas)
    denominador = len(jornadas_programadas)
    conteo = Counter(r.estado for r in registros_base)
    presentes = conteo['presente']
    atrasados = conteo['atrasado']
    porcentaje = (Decimal(presentes + atrasados) * Decimal('100') / Decimal(denominador)).quantize(Decimal('0.1')) if denominador else Decimal('0.0')
    estados = dict(Asistencia.ESTADOS)
    estados_disponibles = [(codigo, estados[codigo]) for codigo in sorted({r.estado for r in registros_base})]
    origenes = dict(Asistencia.ORIGENES)
    origenes_disponibles = [(codigo, origenes[codigo]) for codigo in sorted({r.origen for r in registros_base})]
    indicadores = {
        'Trabajadores asignados': trabajadores_asignados,
        'Presentes': presentes,
        'Ausentes': conteo['ausente'],
        'Retrasos': atrasados,
        'Sin registro': max(denominador - len({(r.trabajador_id, r.fecha) for r in registros_base}), 0),
        'Días no laborables': max(0, (fin - inicio).days + 1) * len(personas) - denominador - len(jornadas_justificadas),
        'Ausencias justificadas': len(jornadas_justificadas),
        'Permisos registrados': conteo['permiso'],
        'Otros estados': sum(count for estado, count in conteo.items() if estado not in {'presente', 'ausente', 'atrasado', 'permiso'}),
        'Registros sin evidencia suficiente': len(personas) - len(trabajadores_evidenciados),
        'Porcentaje de asistencia': f'{porcentaje}% ({presentes + atrasados}/{denominador} jornadas con evidencia)',
    }
    pagina = Paginator(registros, 50).get_page(consulta.get('page'))
    parametros = consulta.copy()
    parametros.pop('page', None)
    base = '?' + parametros.urlencode() + '&'
    return render(request, 'pagina/jefe_asistencia.html', {
        'rol': JEFE_CUADRILLA, 'cuadrillas': propias, 'seleccion': consulta.get('cuadrilla', ''),
        'inicio': inicio, 'fin': fin, 'periodo': periodo, 'indicadores': indicadores.items(),
        'pagina': pagina, 'registros': pagina, 'base': base, 'huertos': huertos, 'roles': roles,
        'planilleras': planilleras, 'estados': estados_disponibles, 'origenes': origenes_disponibles,
        'filtros': consulta, 'estados_mostrados': estados,
    })


def _trabajador_autorizado(request, pk):
    propias = list(cuadrillas_jefe(request.user).select_related('huerto'))
    persona = Trabajador.objects.select_related('cuadrilla', 'cuadrilla__huerto', 'huerto', 'planillera').filter(
        pk=pk, cuadrilla__in=propias
    ).first()
    if persona is None:
        raise Http404
    return persona, propias


def _fecha_evento_autorizada(persona, propias, fecha):
    desde = inicios_acreditados([persona], propias)
    if persona.pk not in desde:
        return False
    return desde[persona.pk] <= limites_dia_local(fecha)[0] <= timezone.now()


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def asistencia_calendario(request, pk):
    persona, propias = _trabajador_autorizado(request, pk)
    try:
        anio = int(request.GET.get('anio', timezone.localdate().year))
        mes = int(request.GET.get('mes', timezone.localdate().month))
        if not 2000 <= anio <= 2100 or not 1 <= mes <= 12:
            raise ValueError
    except (TypeError, ValueError):
        raise Http404 from None
    inicio = date(anio, mes, 1)
    fin = date(anio, mes, calendar.monthrange(anio, mes)[1])
    registros = {r.fecha: r for r in Asistencia.objects.filter(trabajador=persona, fecha__range=(inicio, fin))}
    evidencia = {fecha: _fecha_evento_autorizada(persona, propias, fecha) for fecha in registros}
    semanas = []
    for semana in calendar.monthcalendar(anio, mes):
        dias = []
        for numero in semana:
            if not numero:
                dias.append(None)
                continue
            fecha = date(anio, mes, numero)
            registro = registros.get(fecha)
            autorizado = evidencia.get(fecha, _fecha_evento_autorizada(persona, propias, fecha))
            dias.append({'fecha': fecha, 'registro': registro if autorizado else None,
                         'estado_codigo': (registro.estado if registro and autorizado else 'sin-registro' if autorizado else 'sin-evidencia')})
        semanas.append(dias)
    anterior = date(anio - (mes == 1), 12 if mes == 1 else mes - 1, 1)
    siguiente = date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1)
    return render(request, 'pagina/jefe_asistencia_calendario.html', {
        'rol': JEFE_CUADRILLA, 'trabajador': persona, 'semanas': semanas, 'mes': inicio,
        'mes_anterior': anterior, 'mes_siguiente': siguiente, 'nombres_estado': dict(Asistencia.ESTADOS),
    })


@roles_requeridos(JEFE_CUADRILLA)
@never_cache
@require_GET
def asistencia_detalle(request, pk):
    registro = Asistencia.objects.select_related('trabajador', 'trabajador__cuadrilla', 'trabajador__huerto').filter(pk=pk).first()
    if registro is None:
        raise Http404
    persona, propias = _trabajador_autorizado(request, registro.trabajador_id)
    if not _fecha_evento_autorizada(persona, propias, registro.fecha):
        raise Http404
    cambios = []
    campos = {'estado', 'entrada', 'salida', 'origen', 'validada', 'fecha'}
    for movimiento in HistorialAsistencia.objects.filter(asistencia=registro).order_by('-fecha', '-pk'):
        permitidos = {clave: valor for clave, valor in (movimiento.cambios or {}).items() if clave in campos}
        cambios.append({'fecha': movimiento.fecha, 'accion': movimiento.accion, 'revision': movimiento.revision, 'cambios': permitidos})
    return render(request, 'pagina/jefe_asistencia_detalle.html', {
        'rol': JEFE_CUADRILLA, 'registro': registro, 'cambios': cambios,
    })
