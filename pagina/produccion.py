"""Historial y totales de cosecha según el alcance de la sesión."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .acceso import ficha_personal, puede_consultar_precios, puede_editar, registros_visibles
from .forms import FiltroCosechasForm
from .fechas import filtrar_datetime_por_fechas, limites_dia_local
from .models import Cosecha, EntregaCapacho, RecepcionBodega
from .operaciones import contexto
from .roles import COSECHERO, PLANILLERO, obtener_rol, puede, roles_requeridos


def resumen_personal(usuario):
    registros = registros_visibles(usuario, Cosecha)
    total = registros.aggregate(kilos=Sum('kilos'))['kilos'] or Decimal('0')
    hoy = registros.filter(planilla__fecha=timezone.localdate()).aggregate(kilos=Sum('kilos'))['kilos'] or Decimal('0')
    cajas = registros.aggregate(cajas=Sum('cajas'))['cajas'] or 0
    cajas_hoy = registros.filter(planilla__fecha=timezone.localdate()).aggregate(cajas=Sum('cajas'))['cajas'] or 0
    cajas_ayer = registros.filter(planilla__fecha=timezone.localdate() - timedelta(days=1)).aggregate(cajas=Sum('cajas'))['cajas'] or 0
    return {'total': total, 'hoy': hoy, 'registros': registros.count(), 'cajas': cajas,
            'cajas_hoy': cajas_hoy, 'cajas_ayer': cajas_ayer}


def rango_produccion_personal(parametros):
    """Resuelve filtros por fecha usando fechas locales, nunca TruncDate."""
    hoy = timezone.localdate()
    periodo = parametros.get('periodo', 'todo')
    if periodo == 'hoy':
        return hoy, hoy
    if periodo == 'ayer':
        return hoy - timedelta(days=1), hoy - timedelta(days=1)
    if periodo == '7dias':
        return hoy - timedelta(days=6), hoy
    if periodo == 'mes':
        return hoy.replace(day=1), hoy
    if periodo == 'fecha':
        fecha = parse_date(parametros.get('fecha', ''))
        return (fecha, fecha) if fecha else (hoy, hoy)
    return None, None


def registros_produccion_personal(usuario, parametros):
    registros = registros_visibles(usuario, Cosecha)
    desde, hasta = rango_produccion_personal(parametros)
    if desde:
        registros = registros.filter(planilla__fecha__range=(desde, hasta))
    return registros, desde, hasta


def datos_cajas_personales(registros):
    por_dia = defaultdict(lambda: {'cajas': 0, 'kilos': Decimal('0'), 'bins': 0, 'entregas': []})
    for cosecha in registros.order_by('planilla__fecha', 'registrada_en', 'pk'):
        fecha = cosecha.planilla.fecha
        hora = timezone.localtime(cosecha.registrada_en).strftime('%H:%M:%S') if cosecha.registrada_en else 'Sin hora'
        por_dia[fecha]['cajas'] += cosecha.cajas or 0
        por_dia[fecha]['kilos'] += cosecha.kilos or Decimal('0')
        por_dia[fecha]['bins'] += cosecha.bins or 0
        por_dia[fecha]['entregas'].append({'hora': hora, 'cajas': cosecha.cajas or 0,
                                           'kilos': cosecha.kilos or Decimal('0'), 'bins': cosecha.bins or 0})
    return [{'fecha': fecha, **resumen} for fecha, resumen in sorted(por_dia.items(), reverse=True)]


def filtrar_cosechas(registros, valores):
    for campo, operador in (('desde', 'gte'), ('hasta', 'lte')):
        if valores.get(campo):
            registros = registros.filter(**{f'planilla__fecha__{operador}': valores[campo]})
    if valores.get('trabajador'):
        registros = registros.filter(trabajador=valores['trabajador'])
    if valores.get('cuadrilla'):
        registros = registros.filter(trabajador__supervisor=valores['cuadrilla'])
    if valores.get('variedad'):
        registros = registros.filter(variedad=valores['variedad'])
    for campo in ('predio', 'huerto', 'cuartel'):
        if valores.get(campo):
            destino = 'planilla__cuartel' if campo == 'cuartel' else campo
            registros = registros.filter(**{f'{destino}__icontains': valores[campo]})
    return registros


def estadisticas_produccion(registros):
    cosechas = list(registros)
    recibidos = defaultdict(lambda: Decimal('0'))
    for cosecha_id, kilos in RecepcionBodega.objects.filter(cosecha_id__in=[c.pk for c in cosechas]).values_list('cosecha_id', 'kilos'):
        recibidos[cosecha_id] += kilos
    grupos = {nombre: {} for nombre in ('semana', 'mes', 'huerto', 'cuartel', 'variedad')}
    for c in cosechas:
        fecha = c.planilla.fecha
        iso = fecha.isocalendar()
        etiquetas = {
            'semana': f'{iso.year}-S{iso.week:02d}', 'mes': f'{fecha.year}-{fecha.month:02d}',
            'huerto': f'{c.predio or "Sin predio"} / {c.huerto or "Sin huerto"}',
            'cuartel': f'{c.predio or "Sin predio"} / {c.huerto or "Sin huerto"} / {c.planilla.cuartel}',
            'variedad': c.fruta or 'Sin variedad / producto',
        }
        for campo, etiqueta in etiquetas.items():
            grupo = grupos[campo].setdefault(etiqueta, {'etiqueta': etiqueta, 'kilos': Decimal('0'),
                                                        'recibidos': Decimal('0'), 'pendientes': Decimal('0')})
            grupo['kilos'] += c.kilos
            grupo['recibidos'] += recibidos[c.pk]
            grupo['pendientes'] += c.kilos - recibidos[c.pk]
    total_recibido = sum(recibidos.values(), Decimal('0'))
    return {'kilos_recibidos': total_recibido,
            'kilos_pendientes': sum((c.kilos for c in cosechas), Decimal('0')) - total_recibido,
            'desgloses': [{'titulo': titulo, 'filas': sorted(grupos[campo].values(), key=lambda g: g['etiqueta'])}
                         for campo, titulo in (('semana', 'Por semana ISO (lunes a domingo)'), ('mes', 'Por mes'),
                                               ('huerto', 'Por predio y huerto'), ('cuartel', 'Por predio, huerto y cuartel'),
                                               ('variedad', 'Por variedad de manzana / producto'))]}


@login_required
@require_GET
@never_cache
def historial(request):
    if not puede(request.user, 'pagina.view_cosecha'):
        raise PermissionDenied
    filtro = FiltroCosechasForm(request.GET, actor=request.user)
    registros = registros_visibles(request.user, Cosecha)
    if filtro.is_valid():
        registros = filtrar_cosechas(registros, filtro.cleaned_data)
    else:
        registros = registros.none()
    personal_desde = personal_hasta = None
    if (obtener_rol(request.user) == COSECHERO and filtro.is_valid()
            and ('periodo' in request.GET or 'fecha' in request.GET)):
        registros, personal_desde, personal_hasta = registros_produccion_personal(request.user, request.GET)
    dias = defaultdict(lambda: {'kilos': Decimal('0'), 'registros': 0})
    trabajadores, cuadrillas = {}, {}
    total = Decimal('0')
    total_valor, precios_pendientes = Decimal('0'), 0
    for cosecha in registros:
        total += cosecha.kilos
        if cosecha.valor_produccion is None:
            precios_pendientes += 1
        else:
            total_valor += cosecha.valor_produccion
        dia = dias[cosecha.planilla.fecha]
        dia['kilos'] += cosecha.kilos
        dia['registros'] += 1
        grupo = trabajadores.setdefault(cosecha.trabajador_id, {'trabajador': cosecha.trabajador, 'kilos': Decimal('0'), 'registros': 0})
        grupo['kilos'] += cosecha.kilos
        grupo['registros'] += 1
        responsable = cosecha.trabajador.supervisor
        cuadrilla = cuadrillas.setdefault(cosecha.trabajador.supervisor_id, {
            'responsable': responsable, 'kilos': Decimal('0'), 'registros': 0, 'trabajadores': set(),
        })
        cuadrilla['kilos'] += cosecha.kilos
        cuadrilla['registros'] += 1
        cuadrilla['trabajadores'].add(cosecha.trabajador_id)
    pagina = Paginator(registros, 40).get_page(request.GET.get('page'))
    filas = [{'cosecha': cosecha, 'editar': reverse('editar_modulo', args=['cosechas', cosecha.pk])
              if obtener_rol(request.user) != PLANILLERO and puede_editar(request.user, cosecha) else None}
             for cosecha in pagina.object_list]
    parametros = request.GET.copy()
    parametros.pop('page', None)
    datos = contexto(request.user)
    datos.update(estadisticas_produccion(registros))
    capachos = EntregaCapacho.objects.none()
    if obtener_rol(request.user) == COSECHERO:
        trabajador = ficha_personal(request.user)
        if trabajador is not None:
            capachos = EntregaCapacho.objects.filter(trabajador=trabajador)
            capachos = filtrar_datetime_por_fechas(
                capachos, 'registrada_en', filtro.cleaned_data.get('desde'), filtro.cleaned_data.get('hasta'),
            )
    total_capachos = capachos.aggregate(total=Sum('cantidad'))['total'] or 0
    datos['capachos_total'] = total_capachos
    inicio_hoy, fin_hoy = limites_dia_local(timezone.localdate())
    datos['capachos_hoy'] = capachos.filter(
        registrada_en__gte=inicio_hoy, registrada_en__lt=fin_hoy,
    ).aggregate(total=Sum('cantidad'))['total'] or 0
    inicio_ayer, fin_ayer = limites_dia_local(timezone.localdate() - timedelta(days=1))
    datos['capachos_ayer'] = capachos.filter(
        registrada_en__gte=inicio_ayer, registrada_en__lt=fin_ayer,
    ).aggregate(total=Sum('cantidad'))['total'] or 0
    datos['capachos_historial'] = capachos.select_related('registrada_por').order_by('-registrada_en')[:100]
    datos['capachos_resumen_url'] = reverse('resumen_capachos_personal') if obtener_rol(request.user) == COSECHERO else None
    if obtener_rol(request.user) == COSECHERO:
        registros_personales, _, _ = registros_produccion_personal(request.user, request.GET)
        todos_mis_registros = registros_visibles(request.user, Cosecha)
        datos['cajas_hoy'] = todos_mis_registros.filter(planilla__fecha=timezone.localdate()).aggregate(total=Sum('cajas'))['total'] or 0
        datos['cajas_ayer'] = todos_mis_registros.filter(
            planilla__fecha=timezone.localdate() - timedelta(days=1),
        ).aggregate(total=Sum('cajas'))['total'] or 0
        datos['cajas_acumuladas'] = todos_mis_registros.aggregate(total=Sum('cajas'))['total'] or 0
        datos['kilos_hoy'] = todos_mis_registros.filter(planilla__fecha=timezone.localdate()).aggregate(total=Sum('kilos'))['total'] or Decimal('0')
        datos['kilos_ayer'] = todos_mis_registros.filter(planilla__fecha=timezone.localdate() - timedelta(days=1)).aggregate(total=Sum('kilos'))['total'] or Decimal('0')
        datos['kilos_acumulados'] = todos_mis_registros.aggregate(total=Sum('kilos'))['total'] or Decimal('0')
        datos['bins_hoy'] = todos_mis_registros.filter(planilla__fecha=timezone.localdate()).aggregate(total=Sum('bins'))['total'] or 0
        datos['bins_ayer'] = todos_mis_registros.filter(planilla__fecha=timezone.localdate() - timedelta(days=1)).aggregate(total=Sum('bins'))['total'] or 0
        datos['bins_acumulados'] = todos_mis_registros.aggregate(total=Sum('bins'))['total'] or 0
        datos['produccion_personal_dias'] = datos_cajas_personales(registros)
        datos['produccion_personal_desde'] = personal_desde
        datos['produccion_personal_hasta'] = personal_hasta
        datos['periodo_personal'] = request.GET.get('periodo', 'todo')
        datos['fecha_personal'] = request.GET.get('fecha', '')
    datos.update(filtro=filtro, total_kilos=total, pagina=pagina, filas=filas,
                 por_dia=[{'fecha': fecha, **resumen} for fecha, resumen in sorted(dias.items(), reverse=True)],
                 por_trabajador=sorted(trabajadores.values(), key=lambda grupo: grupo['trabajador'].nombre_completo),
                 por_cuadrilla=list(cuadrillas.values()),
                 parametros=parametros.urlencode())
    if puede_consultar_precios(request.user):
        datos.update(total_valor_produccion=total_valor, precios_pendientes=precios_pendientes)
    return render(request, 'pagina/historial_cosechas.html', datos, status=200 if filtro.is_valid() else 400)


@login_required
@require_GET
@never_cache
def resumen_produccion_personal(request):
    """Resumen de cajas del cosechero autenticado para actualización en vivo."""
    if obtener_rol(request.user) != COSECHERO or ficha_personal(request.user) is None:
        raise PermissionDenied
    registros, _, _ = registros_produccion_personal(request.user, request.GET)
    todos = registros_visibles(request.user, Cosecha)
    hoy = timezone.localdate()
    return JsonResponse({
        'hoy': todos.filter(planilla__fecha=hoy).aggregate(total=Sum('cajas'))['total'] or 0,
        'ayer': todos.filter(planilla__fecha=hoy - timedelta(days=1)).aggregate(total=Sum('cajas'))['total'] or 0,
        'total': todos.aggregate(total=Sum('cajas'))['total'] or 0,
        'kilos_hoy': todos.filter(planilla__fecha=hoy).aggregate(total=Sum('kilos'))['total'] or Decimal('0'),
        'kilos_ayer': todos.filter(planilla__fecha=hoy - timedelta(days=1)).aggregate(total=Sum('kilos'))['total'] or Decimal('0'),
        'kilos_total': todos.aggregate(total=Sum('kilos'))['total'] or Decimal('0'),
        'bins_hoy': todos.filter(planilla__fecha=hoy).aggregate(total=Sum('bins'))['total'] or 0,
        'bins_ayer': todos.filter(planilla__fecha=hoy - timedelta(days=1)).aggregate(total=Sum('bins'))['total'] or 0,
        'bins_total': todos.aggregate(total=Sum('bins'))['total'] or 0,
        'dias': [
            {'fecha': dia['fecha'].strftime('%d/%m/%Y'), 'cajas': dia['cajas'], 'kilos': dia['kilos'],
             'bins': dia['bins'], 'entregas': dia['entregas']}
            for dia in datos_cajas_personales(registros)
        ],
    })
