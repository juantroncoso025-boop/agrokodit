"""Detalle de planillas con cosechas, asistencia y pagos laborales separados."""
import csv
from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .acceso import puede_consultar_precios, puede_editar, registros_visibles
from .dinero import pesos
from .forms import MarcarAsistenciaPlanillaForm
from .models import Asistencia, Cosecha, EntregaCapacho, Planilla, Trabajador
from .operaciones import celda_csv, contexto
from .roles import PLANILLERO, obtener_rol, puede, roles_requeridos
from .asistencias_atlas import guardar_con_historial
from .transacciones import obtener_bloqueado, transaction


def trabajadores_de_planilla(planilla):
    return Trabajador.objects.filter(
        Q(planillas_asignadas=planilla) | Q(cosechas__planilla=planilla)
    ).distinct()


@roles_requeridos(PLANILLERO)
@require_GET
@never_cache
def asistencia_planilla(request, pk):
    planilla = get_object_or_404(Planilla.objects.filter(creada_por=request.user), pk=pk)
    trabajadores = list(trabajadores_de_planilla(planilla).order_by(
        'primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre',
    ))
    asistencias = {
        registro.trabajador_id: registro
        for registro in Asistencia.objects.filter(fecha=planilla.fecha, trabajador__in=trabajadores)
    }
    filas = []
    for trabajador in trabajadores:
        asistencia = asistencias.get(trabajador.pk)
        filas.append({
            'trabajador': trabajador,
            'asistencia': asistencia,
        })
    datos = contexto(request.user)
    datos.update(planilla=planilla, filas_asistencia=filas)
    return render(request, 'pagina/asistencia_planilla.html', datos)


@roles_requeridos(PLANILLERO)
@require_POST
def marcar_asistencia_planilla(request, pk, trabajador_pk):
    url_retorno = reverse('asistencia_planilla', args=[pk])
    formulario = MarcarAsistenciaPlanillaForm(request.POST)
    if not formulario.is_valid():
        messages.error(request, 'No se pudo guardar la asistencia. ' + ' '.join(
            error for errores in formulario.errors.values() for error in errores
        ))
        return redirect(url_retorno)

    try:
        with transaction.atomic():
            planilla = get_object_or_404(
                Planilla.objects.filter(creada_por=request.user), pk=pk,
            )
            trabajador = get_object_or_404(trabajadores_de_planilla(planilla), pk=trabajador_pk)
            trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=trabajador.pk)
            anterior = Asistencia.objects.filter(
                trabajador=trabajador, fecha=planilla.fecha,
            ).first()
            anterior = obtener_bloqueado(Asistencia.objects.all(), pk=anterior.pk) if anterior else None
            asistencia = anterior or Asistencia(
                trabajador=trabajador, fecha=planilla.fecha, registrada_por=request.user,
            )
            estado = formulario.cleaned_data['estado']
            asistencia.estado = estado
            asistencia.entrada = (
                timezone.localtime().time().replace(microsecond=0)
                if estado in ('presente', 'atrasado') else None
            )
            if estado not in ('presente', 'atrasado'):
                asistencia.salida = None
            asistencia.validada = False
            asistencia.validada_por = None
            asistencia.full_clean()
            guardar_con_historial(asistencia, request.user, anterior, 'planillero_marcar')
    except ValidationError as error:
        messages.error(request, 'No se pudo guardar la asistencia. ' + ' '.join(error.messages))
    except IntegrityError:
        messages.error(request, 'La asistencia cambió al mismo tiempo. Revisa el registro y vuelve a intentarlo.')
    else:
        messages.success(
            request,
            f'Asistencia de {trabajador.nombre_completo} guardada para el {planilla.fecha:%d/%m/%Y}.',
        )
    return redirect(url_retorno)


@login_required
@require_GET
@never_cache
def detalle(request, pk):
    if not puede(request.user, 'pagina.view_planilla'):
        raise PermissionDenied
    if obtener_rol(request.user) == PLANILLERO:
        planilla = get_object_or_404(Planilla.objects.filter(creada_por=request.user), pk=pk)
    else:
        planilla = get_object_or_404(registros_visibles(request.user, Planilla), pk=pk)
    cosechas = list(registros_visibles(request.user, Cosecha).filter(planilla=planilla))
    trabajadores = {c.trabajador_id for c in cosechas}
    asociados = list(planilla.trabajadores.filter(pk__in=registros_visibles(request.user, Trabajador).values('pk')))
    trabajadores.update(t.pk for t in asociados)
    puede_ver_asistencia_planilla = puede(request.user, 'pagina.view_asistencia') or (
        obtener_rol(request.user) == PLANILLERO and planilla.creada_por_id == request.user.pk
    )
    if puede(request.user, 'pagina.view_asistencia'):
        asistencias = list(registros_visibles(request.user, Asistencia).filter(
            fecha=planilla.fecha, trabajador_id__in=trabajadores,
        ))
    elif puede_ver_asistencia_planilla:
        # La planillera no tiene acceso al módulo global de asistencias, pero
        # sí debe ver la asistencia de los trabajadores de su propia planilla.
        asistencias = list(Asistencia.objects.filter(
            fecha=planilla.fecha, trabajador_id__in=trabajadores,
        ))
    else:
        asistencias = None
    consulta_importes = puede_consultar_precios(request.user)
    total_cajas = sum((c.cajas for c in cosechas), 0)
    total_kilos = sum((c.kilos for c in cosechas), Decimal('0'))
    total_bins = sum((c.bins for c in cosechas), 0)
    entregas_capachos = list(EntregaCapacho.objects.filter(planilla=planilla).select_related('trabajador').order_by('-registrada_en'))
    total_capachos = sum((entrega.cantidad for entrega in entregas_capachos), 0)
    total_pago = sum((c.ganancia for c in cosechas if c.ganancia is not None), Decimal('0'))
    total_produccion = sum((c.valor_produccion for c in cosechas if c.valor_produccion is not None), Decimal('0'))
    capachos_por_trabajador = defaultdict(int)
    for entrega in entregas_capachos:
        capachos_por_trabajador[entrega.trabajador_id] += entrega.cantidad
    cosechas_por_trabajador = defaultdict(lambda: {'kilos': Decimal('0'), 'bins': 0})
    for cosecha in cosechas:
        cosechas_por_trabajador[cosecha.trabajador_id]['kilos'] += cosecha.kilos or Decimal('0')
        cosechas_por_trabajador[cosecha.trabajador_id]['bins'] += cosecha.bins or 0
    asistencia_por_trabajador = {asistencia.trabajador_id: asistencia for asistencia in (asistencias or [])}
    total_individual_kilos = total_kilos
    total_individual_bins = total_bins
    produccion_grupal = defaultdict(lambda: {'kilos': Decimal('0'), 'bins': 0, 'trabajadores': set()})
    for cosecha in cosechas:
        etiqueta = (cosecha.trabajador.supervisor.get_full_name() if cosecha.trabajador.supervisor_id
                    else 'Sin cuadrilla asignada')
        produccion_grupal[etiqueta]['kilos'] += cosecha.kilos or Decimal('0')
        produccion_grupal[etiqueta]['bins'] += cosecha.bins or 0
        produccion_grupal[etiqueta]['trabajadores'].add(cosecha.trabajador_id)
    filas_grupales = [dict(etiqueta=etiqueta, kilos=datos['kilos'], bins=datos['bins'],
                           trabajadores=len(datos['trabajadores']))
                      for etiqueta, datos in produccion_grupal.items()]
    filas_produccion = [
        {
            'trabajador': trabajador,
            'asistencia': asistencia_por_trabajador.get(trabajador.pk),
            'capachos': capachos_por_trabajador[trabajador.pk],
            'kilos': cosechas_por_trabajador[trabajador.pk]['kilos'],
            'bins': cosechas_por_trabajador[trabajador.pk]['bins'],
        }
        for trabajador in asociados
    ]
    if request.GET.get('formato') == 'csv':
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="planilla.csv"'
        respuesta.write('\ufeff')
        escritor = csv.writer(respuesta)
        columnas = ('Fecha', 'Cuartel', 'Trabajador', 'Variedad / producto', 'Kilos', 'Unidad de pago laboral', 'Tarifa laboral (CLP)', 'Pago laboral (CLP)')
        if consulta_importes:
            columnas += ('Precio de producción (CLP/kg)', 'Valor de producción (CLP)')
        escritor.writerow(columnas)
        for cosecha in cosechas:
            fila = (planilla.fecha, planilla.cuartel, cosecha.trabajador.nombre_completo, cosecha.fruta,
                    cosecha.kilos, cosecha.get_unidad_pago_display(), pesos(cosecha.tarifa), pesos(cosecha.ganancia))
            if consulta_importes:
                fila += tuple(pesos(valor) if valor is not None else 'Precio pendiente de configuración'
                              for valor in (cosecha.precio_kilo_produccion, cosecha.valor_produccion))
            escritor.writerow([celda_csv(valor) for valor in fila])
        return respuesta
    datos = contexto(request.user)
    datos.update(planilla=planilla, cosechas=cosechas, trabajadores_asociados=asociados, asistencias=asistencias, total_cajas=total_cajas, total_kilos=total_kilos,
                 total_bins=total_bins, entregas_capachos=entregas_capachos, total_capachos=total_capachos,
                 total_pago=total_pago, total_produccion=total_produccion,
                 filas_produccion=filas_produccion,
                 total_individual_kilos=total_individual_kilos, total_individual_bins=total_individual_bins,
                 filas_grupales=filas_grupales,
                 sin_tarifa=sum(c.tarifa is None for c in cosechas),
                 sin_precio=sum(c.precio_kilo_produccion is None for c in cosechas),
                 editar=reverse('editar_modulo', args=['planillas', pk]) if puede_editar(request.user, planilla) else None,
                 puede_marcar_asistencia=(obtener_rol(request.user) == PLANILLERO
                                          and planilla.creada_por_id == request.user.pk))
    return render(request, 'pagina/detalle_planilla.html', datos)
