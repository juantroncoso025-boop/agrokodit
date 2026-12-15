from datetime import date, timedelta
import csv
import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .auditoria import registrar_accion_segura
from .fechas import filtrar_datetime_por_fechas
from .exportaciones import exportar_tabla
from .models import (AsignacionTareaLaboral, Cuadrilla, HistorialIncidencia,
                     HistorialTareaLaboral, IncidenciaLaboral, SeguimientoIncidencia,
                     TareaLaboral, Trabajador, TransferenciaResponsabilidad)
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, obtener_rol
from .transacciones import transaction
from django.utils import timezone


def _admin(user):
    if not user.is_authenticated or not user.is_active or obtener_rol(user) != ADMINISTRADOR:
        raise PermissionDenied


def _uuid(value):
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise ValidationError('La solicitud no es válida.')


def _filtros(request, qs, tipo):
    p = request.GET
    allowed = {'estado', 'prioridad', 'categoria', 'cuadrilla', 'huerto', 'responsable', 'trabajador', 'q', 'desde', 'hasta', 'vencidas', 'page', 'tipo', 'formato'}
    if set(p) - allowed or any(len(v) != 1 for _, v in p.lists()):
        raise Http404
    if p.get('estado'):
        choices = dict((TareaLaboral if tipo == 'tareas' else IncidenciaLaboral).Estado.choices)
        if p['estado'] not in choices:
            raise Http404
        qs = qs.filter(estado=p['estado'])
    modelo = TareaLaboral if tipo == 'tareas' else IncidenciaLaboral
    if p.get('prioridad'):
        if p['prioridad'] not in dict(modelo.Prioridad.choices): raise Http404
        qs = qs.filter(prioridad=p['prioridad'])
    if p.get('categoria'):
        if p['categoria'] not in dict(modelo.Categoria.choices): raise Http404
        qs = qs.filter(categoria=p['categoria'])
    for field in ('cuadrilla', 'huerto', 'responsable'):
        if p.get(field):
            try: value = int(p[field])
            except ValueError: raise Http404
            qs = qs.filter(**({'jefe_responsable_id': value} if field == 'responsable' else {field + '_id': value}))
    if p.get('trabajador'):
        try: value = int(p['trabajador'])
        except ValueError: raise Http404
        qs = qs.filter(**({'asignaciones__trabajador_id': value, 'asignaciones__activo': True} if tipo == 'tareas' else {'trabajador_id': value}))
    if p.get('q'):
        if len(p['q']) > 120: raise Http404
        q = p['q'].strip()
        fields = Q(titulo__icontains=q) | Q(jefe_responsable__username__icontains=q)
        if tipo == 'tareas':
            fields |= Q(asignaciones__trabajador__rut__icontains=q) | Q(asignaciones__trabajador__primer_apellido__icontains=q)
        else:
            fields |= Q(trabajador__rut__icontains=q) | Q(trabajador__primer_apellido__icontains=q)
        qs = qs.filter(fields)
    if p.get('desde') or p.get('hasta'):
        try:
            desde = date.fromisoformat(p.get('desde', '2000-01-01')); hasta = date.fromisoformat(p.get('hasta', '2100-01-01'))
        except ValueError: raise Http404
        if desde > hasta or (hasta - desde).days > 366: raise Http404
        if tipo == 'tareas':
            qs = qs.filter(fecha_limite__range=(desde, hasta))
        else:
            qs = filtrar_datetime_por_fechas(qs, 'fecha_acontecimiento', desde, hasta)
    if p.get('vencidas'):
        if p['vencidas'] != '1': raise Http404
        qs = qs.filter(fecha_limite__lt=timezone.localdate()).exclude(estado__in=('completada', 'cancelada'))
    return qs.distinct()


def _contexto():
    hoy = timezone.localdate()
    abiertas = (TareaLaboral.Estado.PENDIENTE, TareaLaboral.Estado.EN_PROGRESO)
    return {
        'tareas_total': TareaLaboral.objects.count(),
        'tareas_pendientes': TareaLaboral.objects.filter(estado=TareaLaboral.Estado.PENDIENTE).count(),
        'tareas_progreso': TareaLaboral.objects.filter(estado=TareaLaboral.Estado.EN_PROGRESO).count(),
        'tareas_vencidas': TareaLaboral.objects.filter(fecha_limite__lt=hoy, estado__in=abiertas).count(),
        'incidencias_pendientes': IncidenciaLaboral.objects.filter(estado=IncidenciaLaboral.Estado.PENDIENTE).count(),
        'incidencias_revision': IncidenciaLaboral.objects.filter(estado=IncidenciaLaboral.Estado.EN_REVISION).count(),
        'incidencias_urgentes': IncidenciaLaboral.objects.filter(prioridad=IncidenciaLaboral.Prioridad.URGENTE, estado__in=('pendiente', 'en_revision')).count(),
    }


@never_cache
@require_GET
def panel(request):
    _admin(request.user)
    qs = TareaLaboral.objects.select_related('huerto', 'cuadrilla', 'jefe_responsable').prefetch_related('asignaciones__trabajador')
    qs = _filtros(request, qs, 'tareas').order_by('fecha_limite', '-pk')
    pagina = Paginator(qs, 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/administrador_tareas_incidencias.html', {'tareas': pagina, 'pagina': pagina, 'indicadores': _contexto(), 'filtros': request.GET, 'estados': TareaLaboral.Estado.choices, 'prioridades': TareaLaboral.Prioridad.choices, 'categorias': TareaLaboral.Categoria.choices})


@never_cache
@require_GET
def incidencias(request):
    _admin(request.user)
    qs = IncidenciaLaboral.objects.select_related('huerto', 'cuadrilla', 'jefe_responsable', 'trabajador').prefetch_related('seguimientos')
    qs = _filtros(request, qs, 'incidencias').order_by('-fecha_acontecimiento', '-pk')
    pagina = Paginator(qs, 50).get_page(request.GET.get('page'))
    return render(request, 'pagina/administrador_incidencias.html', {'incidencias': pagina, 'pagina': pagina, 'indicadores': _contexto(), 'filtros': request.GET, 'estados': IncidenciaLaboral.Estado.choices, 'prioridades': IncidenciaLaboral.Prioridad.choices, 'categorias': IncidenciaLaboral.Categoria.choices})


def _cuadrilla(pk):
    return get_object_or_404(Cuadrilla.objects.select_related('huerto'), pk=pk, activo=True)


@never_cache
@require_http_methods(['GET', 'POST'])
def tarea_crear(request):
    _admin(request.user)
    if request.method == 'GET':
        return render(request, 'pagina/administrador_tarea_formulario.html', {'solicitud_id': uuid.uuid4(), 'cuadrillas': Cuadrilla.objects.filter(activo=True), 'jefes': _jefes(), 'categorias': TareaLaboral.Categoria.choices, 'prioridades': TareaLaboral.Prioridad.choices})
    try:
        solicitud = _uuid(request.POST.get('solicitud_id'))
        if TareaLaboral.objects.filter(solicitud_id=solicitud).exists(): return redirect('administrador_tareas_incidencias')
        cuadrilla = _cuadrilla(request.POST.get('cuadrilla'))
        jefe = _jefe(request.POST.get('jefe_responsable'))
        if jefe != cuadrilla.responsable: raise ValidationError('El responsable debe ser el responsable actual de la cuadrilla.')
        inicio = date.fromisoformat(request.POST['fecha_programada_inicio']); limite = date.fromisoformat(request.POST['fecha_limite'])
        if limite < inicio: raise ValidationError('La fecha límite no puede ser anterior al inicio.')
        with transaction.atomic():
            tarea = TareaLaboral.objects.create(solicitud_id=solicitud, titulo=request.POST.get('titulo','').strip(), descripcion=request.POST.get('descripcion','').strip(), categoria=request.POST.get('categoria'), huerto=cuadrilla.huerto, cuadrilla=cuadrilla, jefe_responsable=jefe, creada_por=request.user, fecha_programada_inicio=inicio, fecha_limite=limite, prioridad=request.POST.get('prioridad'), observaciones_operativas=request.POST.get('observaciones_operativas','').strip())
            tarea.full_clean()
            ids = _trabajadores(cuadrilla, request.POST.getlist('trabajadores'))
            AsignacionTareaLaboral.objects.bulk_create([AsignacionTareaLaboral(tarea=tarea, trabajador=x, asignado_por=request.user) for x in ids])
            HistorialTareaLaboral.objects.create(tarea=tarea, usuario=request.user, accion='creacion', valores_anteriores={}, valores_nuevos={'estado': tarea.estado, 'responsable': jefe.pk})
            registrar_accion_segura(request.user, 'administrador_tarea_crear', 'tareas_laborales', tarea, nuevos={'estado': tarea.estado, 'responsable': jefe.pk})
        return redirect('administrador_tareas_incidencias')
    except (ValidationError, ValueError, TypeError, KeyError):
        return render(request, 'pagina/403.html', {'error': 'No se pudo crear la tarea con los datos autorizados.'}, status=400)


def _jefes():
    from django.contrib.auth import get_user_model
    User = get_user_model()
    return [u for u in User.objects.filter(is_active=True).order_by('username') if obtener_rol(u) == JEFE_CUADRILLA]


def _jefe(pk):
    try: user = next(u for u in _jefes() if str(u.pk) == str(pk))
    except StopIteration: raise ValidationError('El responsable no es un Jefe activo.')
    return user


def _trabajadores(cuadrilla, values):
    try: ids = [int(x) for x in values]
    except (TypeError, ValueError): raise ValidationError('Trabajadores inválidos.')
    if len(ids) != len(set(ids)): raise ValidationError('No se permiten asignaciones repetidas.')
    personas = list(Trabajador.objects.filter(pk__in=ids, cuadrilla=cuadrilla, activo=True))
    if len(personas) != len(ids): raise ValidationError('Todos deben pertenecer a la cuadrilla activa.')
    return personas


@never_cache
@require_http_methods(['GET', 'POST'])
def incidencia_crear(request):
    _admin(request.user)
    if request.method == 'GET': return render(request, 'pagina/administrador_incidencia_formulario.html', {'solicitud_id': uuid.uuid4(), 'cuadrillas': Cuadrilla.objects.filter(activo=True), 'jefes': _jefes(), 'categorias': IncidenciaLaboral.Categoria.choices, 'prioridades': IncidenciaLaboral.Prioridad.choices})
    try:
        solicitud = _uuid(request.POST.get('solicitud_id'))
        if IncidenciaLaboral.objects.filter(solicitud_id=solicitud).exists(): return redirect('administrador_incidencias')
        cuadrilla = _cuadrilla(request.POST.get('cuadrilla')); jefe = _jefe(request.POST.get('jefe_responsable'))
        if jefe != cuadrilla.responsable: raise ValidationError('El responsable no coincide con la cuadrilla.')
        with transaction.atomic():
            incidencia = IncidenciaLaboral.objects.create(solicitud_id=solicitud, titulo=request.POST.get('titulo','').strip(), descripcion=request.POST.get('descripcion','').strip(), categoria=request.POST.get('categoria'), huerto=cuadrilla.huerto, cuadrilla=cuadrilla, jefe_responsable=jefe, trabajador_id=request.POST.get('trabajador') or None, fecha_acontecimiento=timezone.now(), prioridad=request.POST.get('prioridad'))
            incidencia.full_clean()
            HistorialIncidencia.objects.create(incidencia=incidencia, usuario=request.user, accion='creacion', valores_anteriores={}, valores_nuevos={'estado': incidencia.estado, 'responsable': jefe.pk})
            registrar_accion_segura(request.user, 'administrador_incidencia_crear', 'incidencias_laborales', incidencia, nuevos={'estado': incidencia.estado, 'responsable': jefe.pk})
        return redirect('administrador_incidencias')
    except (ValidationError, ValueError, TypeError, KeyError): return render(request, 'pagina/403.html', {'error': 'No se pudo crear la incidencia con los datos autorizados.'}, status=400)


def _final(obj): return obj.estado in ('completada', 'cancelada', 'resuelta')


@require_http_methods(['POST'])
def cambiar_estado(request, tipo, pk):
    _admin(request.user)
    modelo = TareaLaboral if tipo == 'tarea' else IncidenciaLaboral
    obj = get_object_or_404(modelo, pk=pk)
    if _final(obj): raise PermissionDenied('Los registros finalizados son inmutables.')
    nuevo = request.POST.get('estado'); motivo = request.POST.get('motivo','').strip()
    validos = {'pendiente','en_progreso','completada','cancelada'} if tipo == 'tarea' else {'pendiente','en_revision','resuelta','cancelada'}
    if nuevo not in validos or (nuevo == 'cancelada' and not motivo) or (nuevo == 'completada' and obj.estado != 'en_progreso') or (nuevo == 'resuelta' and not request.POST.get('solucion_aplicada','').strip()):
        raise ValidationError('Transición no permitida o incompleta.')
    with transaction.atomic():
        anterior = obj.estado; obj.estado = nuevo
        if tipo == 'tarea' and nuevo == 'completada': obj.porcentaje_avance = 100; obj.fecha_finalizacion_real = timezone.now()
        if tipo == 'tarea' and nuevo == 'cancelada': obj.motivo_cancelacion = motivo; obj.fecha_finalizacion_real = timezone.now()
        if tipo == 'incidencia' and nuevo == 'resuelta': obj.solucion_aplicada = request.POST['solucion_aplicada'].strip(); obj.fecha_resolucion = timezone.now()
        if tipo == 'incidencia' and nuevo == 'cancelada': obj.motivo_cancelacion = motivo
        obj.full_clean(); obj.save()
        Hist = HistorialTareaLaboral if tipo == 'tarea' else HistorialIncidencia
        Hist.objects.create(**({'tarea': obj} if tipo == 'tarea' else {'incidencia': obj}), usuario=request.user, accion='cambio_estado', valores_anteriores={'estado': anterior}, valores_nuevos={'estado': nuevo}, motivo=motivo)
        registrar_accion_segura(request.user, 'administrador_cambio_estado', tipo, obj, anteriores={'estado': anterior}, nuevos={'estado': nuevo})
    return redirect('administrador_tareas_incidencias' if tipo == 'tarea' else 'administrador_incidencias')


@require_http_methods(['POST'])
def seguimiento(request, pk):
    _admin(request.user); incidencia = get_object_or_404(IncidenciaLaboral, pk=pk)
    if _final(incidencia): raise PermissionDenied('Las incidencias finalizadas son inmutables.')
    if not request.POST.get('descripcion','').strip(): raise ValidationError('Describe el seguimiento.')
    with transaction.atomic():
        SeguimientoIncidencia.objects.create(incidencia=incidencia, responsable=request.user, descripcion=request.POST['descripcion'].strip())
        HistorialIncidencia.objects.create(incidencia=incidencia, usuario=request.user, accion='seguimiento', valores_anteriores={}, valores_nuevos={'registrado': True})
        registrar_accion_segura(request.user, 'administrador_seguimiento_incidencia', 'incidencias_laborales', incidencia)
    return redirect('administrador_incidencias')


@require_http_methods(['POST'])
def asignar(request, pk):
    _admin(request.user); tarea = get_object_or_404(TareaLaboral, pk=pk)
    if _final(tarea): raise PermissionDenied
    personas = _trabajadores(tarea.cuadrilla, request.POST.getlist('trabajadores'))
    with transaction.atomic():
        actuales = {x.trabajador_id: x for x in tarea.asignaciones.all()}
        for x in actuales.values():
            x.activo = x.trabajador_id in {p.pk for p in personas}; x.retirado_por = None if x.activo else request.user; x.retirado_en = None if x.activo else timezone.now(); x.save(update_fields=['activo','retirado_por','retirado_en'])
        for p in personas:
            if p.pk not in actuales: AsignacionTareaLaboral.objects.create(tarea=tarea, trabajador=p, asignado_por=request.user)
        HistorialTareaLaboral.objects.create(tarea=tarea, usuario=request.user, accion='asignacion', valores_anteriores={}, valores_nuevos={'trabajadores': [p.pk for p in personas]})
        registrar_accion_segura(request.user, 'administrador_asignar_tarea', 'tareas_laborales', tarea, nuevos={'trabajadores': [p.pk for p in personas]})
    return redirect('administrador_tareas_incidencias')


@require_http_methods(['POST'])
def transferir(request):
    _admin(request.user)
    tipo = request.POST.get('tipo'); ids = request.POST.getlist('ids'); nuevo = _jefe(request.POST.get('responsable_nuevo')); motivo = request.POST.get('motivo','').strip(); solicitud = _uuid(request.POST.get('solicitud_id'))
    if tipo not in ('tarea','incidencia') or not ids or not motivo or request.POST.get('confirmacion') != 'si': raise ValidationError('La transferencia requiere motivo y confirmación.')
    if TransferenciaResponsabilidad.objects.filter(solicitud_id=solicitud).exists(): return redirect('administrador_tareas_incidencias')
    modelo = TareaLaboral if tipo == 'tarea' else IncidenciaLaboral
    with transaction.atomic():
        objetos = list(modelo.objects.select_for_update().select_related('cuadrilla','huerto').filter(pk__in=ids))
        if len(objetos) != len(set(ids)) or any(_final(x) for x in objetos): raise PermissionDenied('Solo se pueden transferir registros abiertos.')
        if any(x.cuadrilla.responsable_id != nuevo.pk for x in objetos): raise ValidationError('El nuevo responsable debe ser responsable formal de cada cuadrilla.')
        for indice, obj in enumerate(objetos):
            anterior = obj.jefe_responsable
            if anterior_id := getattr(obj, 'jefe_responsable_id', None):
                obj.jefe_responsable = nuevo; obj.save(update_fields=['jefe_responsable'])
            Hist = HistorialTareaLaboral if tipo == 'tarea' else HistorialIncidencia
            Hist.objects.create(**({'tarea': obj} if tipo == 'tarea' else {'incidencia': obj}), usuario=request.user, accion='transferencia_responsabilidad', valores_anteriores={'responsable': anterior.pk}, valores_nuevos={'responsable': nuevo.pk}, motivo=motivo)
            TransferenciaResponsabilidad.objects.create(solicitud_id=solicitud if indice == 0 else uuid.uuid4(), tipo=tipo, tarea=obj if tipo == 'tarea' else None, incidencia=obj if tipo == 'incidencia' else None, responsable_anterior=anterior, responsable_nuevo=nuevo, cuadrilla=obj.cuadrilla, huerto=obj.huerto, administrador=request.user, motivo=motivo, estado_anterior=obj.estado, estado_nuevo=obj.estado, asignaciones=list(obj.asignaciones.filter(activo=True).values_list('trabajador_id', flat=True)) if tipo == 'tarea' else [])
            registrar_accion_segura(request.user, 'transferir_responsabilidad', 'tareas_incidencias', obj, anteriores={'responsable': anterior.pk}, nuevos={'responsable': nuevo.pk, 'motivo': motivo})
    return redirect('administrador_tareas_incidencias')


@never_cache
@require_GET
def historial(request):
    _admin(request.user)
    transferencias = TransferenciaResponsabilidad.objects.select_related('responsable_anterior','responsable_nuevo','administrador','cuadrilla').all()[:500]
    return render(request, 'pagina/administrador_transferencias.html', {'transferencias': transferencias})


@never_cache
@require_GET
def reporte(request):
    _admin(request.user); tipo = request.GET.get('tipo', 'tareas'); formato = request.GET.get('formato','csv')
    if tipo == 'incidencias':
        origen = _filtros(request, IncidenciaLaboral.objects.select_related('cuadrilla','jefe_responsable'), 'incidencias').order_by('-fecha_acontecimiento', '-pk')[:5000]
        filas = [(x.titulo, x.categoria, x.prioridad, x.estado, x.cuadrilla.nombre, x.jefe_responsable.username) for x in origen]; columnas = ('Título','Categoría','Prioridad','Estado','Cuadrilla','Responsable')
    else:
        origen = _filtros(request, TareaLaboral.objects.select_related('cuadrilla','jefe_responsable'), 'tareas').order_by('fecha_limite', '-pk')[:5000]
        filas = [(x.titulo, x.categoria, x.prioridad, x.estado, x.fecha_limite, x.cuadrilla.nombre, x.jefe_responsable.username) for x in origen]; columnas = ('Título','Categoría','Prioridad','Estado','Límite','Cuadrilla','Responsable')
    if formato == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8'); response['Content-Disposition'] = f'attachment; filename="administrador_{tipo}.csv"'; response.write('\ufeff'); csv.writer(response).writerows([columnas, *filas])
    elif formato in ('xlsx','pdf'): response = exportar_tabla('Tareas e incidencias', columnas, filas, formato, f'administrador_{tipo}', 'Fase 12 · datos autorizados')
    else: return HttpResponse('Formato no permitido.', status=400)
    registrar_accion_segura(request.user, 'exportar_tareas_incidencias', 'tareas_incidencias', nuevos={'tipo': tipo, 'registros': len(filas)})
    response['Cache-Control'] = 'private, no-store'; return response


@never_cache
@require_GET
def calendario(request):
    _admin(request.user); inicio = timezone.localdate(); fin = inicio + timedelta(days=7)
    tareas = TareaLaboral.objects.filter(fecha_limite__range=(inicio, fin)).select_related('cuadrilla','jefe_responsable').order_by('fecha_limite','pk')
    return render(request, 'pagina/administrador_tareas_calendario.html', {'tareas': tareas, 'inicio': inicio, 'fin': fin})
