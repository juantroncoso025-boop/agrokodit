"""Consultas y exportaciones privadas del módulo Reportes de RR. HH."""
import csv
from datetime import date, timedelta
from io import StringIO

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .acceso import trabajadores_visibles
from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .models import (AsignacionHorario, Asistencia, ContratoLaboral,
                     DocumentoTrabajador, LicenciaLaboral, PermisoLaboral,
                     Trabajador, VacacionLaboral)
from .roles import ADMINISTRADOR, RECURSOS_HUMANOS, obtener_rol, puede


def exigir_reportes(usuario):
    if obtener_rol(usuario) not in (ADMINISTRADOR, RECURSOS_HUMANOS) or not puede(usuario, 'pagina.gestionar_reportes'):
        raise PermissionDenied


def _fecha(valor, defecto):
    try:
        return date.fromisoformat(valor) if valor else defecto
    except (TypeError, ValueError):
        return defecto


def _rango(request):
    hoy = timezone.localdate()
    desde, hasta = _fecha(request.GET.get('desde'), hoy), _fecha(request.GET.get('hasta'), hoy)
    if hasta < desde:
        desde, hasta = hasta, desde
    limite = getattr(settings, 'REPORTES_MAX_DIAS', 366)
    if (hasta - desde).days > limite:
        hasta = desde + timedelta(days=limite)
    return desde, hasta


def _trabajadores(request):
    qs = trabajadores_visibles(request.user).select_related('huerto', 'cuadrilla', 'planillera', 'supervisor')
    buscar = (request.GET.get('buscar') or '').strip()
    if buscar:
        qs = qs.filter(Q(rut__icontains=buscar) | Q(primer_nombre__icontains=buscar) |
                       Q(segundo_nombre__icontains=buscar) | Q(primer_apellido__icontains=buscar) |
                       Q(segundo_apellido__icontains=buscar))
    if request.GET.get('rol'):
        qs = qs.filter(rol_laboral=request.GET['rol'])
    if request.GET.get('activo') in ('0', '1'):
        qs = qs.filter(activo=request.GET['activo'] == '1')
    if request.GET.get('huerto'):
        qs = qs.filter(Q(huerto__nombre__icontains=request.GET['huerto']) | Q(huerto_asignado__icontains=request.GET['huerto']))
    if request.GET.get('cuadrilla'):
        qs = qs.filter(cuadrilla__nombre__icontains=request.GET['cuadrilla'])
    if request.GET.get('planillera'):
        qs = qs.filter(planillera__username__icontains=request.GET['planillera'])
    return qs


def _estado(registro):
    return dict(Asistencia.ESTADOS).get(registro.estado, registro.estado) if registro else 'Sin registro'


def _datos(request):
    desde, hasta = _rango(request)
    trabajadores = _trabajadores(request)
    ids = trabajadores.values_list('pk', flat=True)
    asistencias = Asistencia.objects.filter(trabajador_id__in=ids, fecha__range=(desde, hasta)).select_related('trabajador')
    if request.GET.get('asistencia'):
        asistencias = asistencias.filter(estado=request.GET['asistencia'])
    if request.GET.get('responsable'):
        asistencias = asistencias.filter(registrada_por__username__icontains=request.GET['responsable'])
    del_dia = {a.trabajador_id: a for a in asistencias if a.fecha == desde}
    total = trabajadores.count()
    presentes = sum(a.estado == 'presente' for a in del_dia.values())
    atrasados = sum(a.estado == 'atrasado' for a in del_dia.values())
    ausentes = sum(a.estado == 'ausente' for a in del_dia.values())
    contratos_qs = ContratoLaboral.objects.filter(trabajador_id__in=ids).select_related('trabajador', 'huerto')
    if request.GET.get('contrato_tipo'):
        contratos_qs = contratos_qs.filter(tipo=request.GET['contrato_tipo'])
    if request.GET.get('contrato_estado'):
        contratos_qs = contratos_qs.filter(estado=request.GET['contrato_estado'])
    contratos = list(contratos_qs)
    estados_contrato = {e: sum(c.estado_vigencia() == e for c in contratos) for e in ContratoLaboral.Estado.values}
    documentos_qs = DocumentoTrabajador.objects.filter(trabajador_id__in=ids).select_related('trabajador', 'categoria')
    if request.GET.get('categoria'):
        documentos_qs = documentos_qs.filter(categoria_id=request.GET['categoria'])
    documentos = list(documentos_qs)
    estados_documento = {e: sum(d.estado_vigencia() == e for d in documentos) for e in ('pendiente', 'vigente', 'proximo', 'vencido', 'archivado')}
    filas = []
    for trabajador in trabajadores:
        a = del_dia.get(trabajador.pk)
        filas.append((trabajador.nombre_completo, trabajador.rut, trabajador.get_rol_laboral_display() or 'Sin rol',
                      trabajador.huerto.nombre if trabajador.huerto else trabajador.huerto_asignado or 'Sin huerto',
                      trabajador.cuadrilla.nombre if trabajador.cuadrilla else 'Sin cuadrilla', _estado(a),
                      a.entrada if a else None, a.salida if a else None))
    por_huerto = list(trabajadores.values('huerto__nombre').annotate(total=Count('pk')).order_by('-total'))
    por_cuadrilla = list(trabajadores.values('cuadrilla__nombre').annotate(total=Count('pk')).order_by('-total'))
    diario = {}
    for a in asistencias:
        clave = a.fecha.isoformat()
        diario.setdefault(clave, {'presente': 0, 'ausente': 0, 'atrasado': 0, 'sin_registro': 0})[a.estado] = diario.setdefault(clave, {'presente': 0, 'ausente': 0, 'atrasado': 0, 'sin_registro': 0}).get(a.estado, 0) + 1
    graficos_estado = {'Presentes': presentes, 'Ausentes': ausentes, 'Retrasos': atrasados, 'Sin registro': max(0, total - len(del_dia))}
    por_rol = list(trabajadores.values('rol_laboral').annotate(total=Count('pk')).order_by('-total'))
    evolucion_mensual = {}
    evolucion_semanal = {}
    for asistencia in asistencias:
        evolucion_mensual[asistencia.fecha.strftime('%Y-%m')] = evolucion_mensual.get(asistencia.fecha.strftime('%Y-%m'), 0) + 1
        inicio_semana = asistencia.fecha - timedelta(days=asistencia.fecha.weekday())
        evolucion_semanal[inicio_semana.isoformat()] = evolucion_semanal.get(inicio_semana.isoformat(), 0) + 1
    return {'desde': desde, 'hasta': hasta, 'trabajadores': trabajadores, 'filas': filas,
            'total_trabajadores': total, 'presentes': presentes, 'atrasados': atrasados, 'ausentes': ausentes,
            'sin_registro': max(0, total - len(del_dia)), 'denominador_asistencia': total,
            'porcentaje_asistencia': round((presentes + atrasados) * 100 / total, 2) if total else 0,
            'estados_contrato': estados_contrato, 'estados_documento': estados_documento,
            'por_huerto': por_huerto, 'por_cuadrilla': por_cuadrilla, 'por_rol': por_rol,
            'evolucion_mensual': evolucion_mensual, 'evolucion_semanal': evolucion_semanal,
            'graficos_estado': graficos_estado, 'grafico_diario': diario,
            'jornadas_incompletas': asistencias.filter(entrada__isnull=False, salida__isnull=True).count(),
            'roles': Trabajador.RolLaboral.choices, 'asistencia_estados': Asistencia.ESTADOS,
            'filas_reporte': filas, 'columnas': ('Trabajador', 'RUT', 'Rol laboral', 'Huerto', 'Cuadrilla', 'Asistencia', 'Entrada', 'Salida'),
            'tipo_reporte': request.GET.get('reporte', 'resumen')}


def _reporte_especifico(request, datos):
    """Construye filas independientes usando únicamente consultas autorizadas."""
    tipo = datos['tipo_reporte']
    trabajadores = datos['trabajadores']
    ids = trabajadores.values_list('pk', flat=True)
    desde, hasta = datos['desde'], datos['hasta']
    nombre = lambda t: (t.nombre_completo, t.rut)
    if tipo in ('trabajadores', 'activos_inactivos'):
        filas = [(t.nombre_completo, t.rut, t.get_rol_laboral_display(), 'Activo' if t.activo else 'Inactivo') for t in trabajadores]
        return ('Trabajador', 'RUT', 'Rol laboral', 'Estado'), filas
    if tipo == 'roles':
        return ('Rol laboral', 'Trabajadores'), [(label, trabajadores.filter(rol_laboral=value).count()) for value, label in Trabajador.RolLaboral.choices]
    asistencia = Asistencia.objects.filter(trabajador_id__in=ids, fecha__range=(desde, hasta)).select_related('trabajador', 'registrada_por')
    if request.GET.get('responsable'):
        asistencia = asistencia.filter(registrada_por__username__icontains=request.GET['responsable'])
    if tipo in ('asistencia', 'asistencia_diaria', 'asistencia_semanal', 'asistencia_mensual'):
        filas = [(a.fecha, a.trabajador.nombre_completo, a.trabajador.rut, a.get_estado_display(), a.entrada, a.salida, a.origen) for a in asistencia]
        return ('Fecha', 'Trabajador', 'RUT', 'Estado', 'Entrada', 'Salida', 'Origen'), filas
    if tipo in ('ausencias', 'retrasos'):
        estado = 'ausente' if tipo == 'ausencias' else 'atrasado'
        return ('Fecha', 'Trabajador', 'RUT', 'Estado', 'Origen'), [(a.fecha, a.trabajador.nombre_completo, a.trabajador.rut, a.get_estado_display(), a.get_origen_display()) for a in asistencia.filter(estado=estado)]
    if tipo == 'sin_registro':
        registradas = set(asistencia.filter(fecha=desde).values_list('trabajador_id', flat=True))
        return ('Trabajador', 'RUT', 'Rol laboral'), [(t.nombre_completo, t.rut, t.get_rol_laboral_display()) for t in trabajadores if t.pk not in registradas]
    if tipo in ('huertos', 'cuadrillas', 'planilleras'):
        if tipo == 'huertos':
            return ('Huerto', 'Trabajadores'), [(x['huerto__nombre'] or 'Sin huerto', x['total']) for x in datos['por_huerto']]
        if tipo == 'cuadrillas':
            return ('Cuadrilla', 'Trabajadores'), [(x['cuadrilla__nombre'] or 'Sin cuadrilla', x['total']) for x in datos['por_cuadrilla']]
        return ('Planillera', 'Trabajadores'), list(trabajadores.values_list('planillera__username').annotate(total=Count('pk')).order_by('-total'))
    if tipo == 'contratos':
        qs = ContratoLaboral.objects.filter(trabajador_id__in=ids).select_related('trabajador')
        if request.GET.get('contrato_tipo'):
            qs = qs.filter(tipo=request.GET['contrato_tipo'])
        if request.GET.get('contrato_estado'):
            qs = qs.filter(estado=request.GET['contrato_estado'])
        return ('Identificador', 'Trabajador', 'RUT', 'Tipo', 'Estado', 'Inicio', 'Término'), [(c.identificador, c.trabajador.nombre_completo, c.trabajador.rut, c.get_tipo_display(), c.estado_vigencia(), c.fecha_inicio, c.fecha_termino) for c in qs]
    if tipo == 'horas':
        return ('Fecha', 'Trabajador', 'RUT', 'Horas trabajadas'), [(a.fecha, a.trabajador.nombre_completo, a.trabajador.rut, a.horas_trabajadas) for a in asistencia if a.horas_trabajadas is not None]
    if tipo in ('horarios', 'turnos'):
        qs = AsignacionHorario.objects.filter(trabajador_id__in=ids).select_related('trabajador', 'horario', 'turno')
        return ('Trabajador', 'RUT', 'Horario', 'Turno', 'Desde', 'Hasta'), [(x.trabajador.nombre_completo, x.trabajador.rut, x.horario.nombre, x.turno.nombre if x.turno else '', x.desde, x.hasta) for x in qs]
    modelo, cols = {'vacaciones': (VacacionLaboral, ('Trabajador', 'RUT', 'Desde', 'Hasta')), 'permisos': (PermisoLaboral, ('Trabajador', 'RUT', 'Tipo', 'Desde', 'Hasta', 'Estado')), 'licencias': (LicenciaLaboral, ('Trabajador', 'RUT', 'Desde', 'Hasta', 'Estado'))}.get(tipo, (None, ()))
    if modelo:
        qs = modelo.objects.filter(trabajador_id__in=ids).select_related('trabajador')
        if tipo == 'vacaciones':
            return cols, [(x.trabajador.nombre_completo, x.trabajador.rut, x.desde, x.hasta) for x in qs]
        if tipo == 'permisos':
            return cols, [(x.trabajador.nombre_completo, x.trabajador.rut, x.tipo, x.desde, x.hasta, x.estado) for x in qs]
        return cols, [(x.trabajador.nombre_completo, x.trabajador.rut, x.desde, x.hasta, x.estado) for x in qs]
    if tipo in ('documentacion', 'documentos'):
        return ('Trabajador', 'RUT', 'Categoría', 'Vencimiento', 'Estado'), [(d.trabajador.nombre_completo, d.trabajador.rut, d.categoria.nombre, d.fecha_vencimiento, d.estado_vigencia()) for d in documentos_qs(request, ids)]
    return datos['columnas'], datos['filas']


def documentos_qs(request, ids):
    qs = DocumentoTrabajador.objects.filter(trabajador_id__in=ids).select_related('trabajador', 'categoria')
    if request.GET.get('categoria'):
        qs = qs.filter(categoria_id=request.GET['categoria'])
    return qs


def _filtros(request, datos):
    return 'Desde %s hasta %s; búsqueda=%s; rol=%s; trabajador=%s; asistencia=%s' % (
        datos['desde'].strftime('%d/%m/%Y'), datos['hasta'].strftime('%d/%m/%Y'), request.GET.get('buscar', 'todos'),
        request.GET.get('rol', 'todos'), request.GET.get('activo', 'todos'), request.GET.get('asistencia', 'todos'))


@never_cache
def panel(request):
    exigir_reportes(request.user)
    datos = _datos(request)
    datos['columnas'], datos['filas_reporte'] = _reporte_especifico(request, datos)
    datos['total_reporte'] = len(datos['filas_reporte'])
    formato = request.GET.get('formato')
    if formato in ('csv', 'xlsx', 'pdf'):
        filtros = _filtros(request, datos)
        registrar_accion_segura(request.user, 'exportar_reporte_rrhh', 'reportes', nuevos={'formato': formato, 'filtros': filtros, 'filas': len(datos['filas_reporte']), 'tipo': datos['tipo_reporte']})
        columnas = datos['columnas']
        if formato == 'csv':
            salida = StringIO(); escritor = csv.writer(salida)
            escritor.writerow(['Reporte de Recursos Humanos', timezone.localtime().strftime('%d/%m/%Y %H:%M'), request.user.get_username()])
            escritor.writerow([filtros]); escritor.writerow(columnas)
            for fila in datos['filas_reporte']:
                escritor.writerow(("'" + str(v)) if isinstance(v, str) and v[:1] in '=+-@' else v for v in fila)
            respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
            respuesta['Content-Disposition'] = 'attachment; filename="reporte_recursos_humanos.csv"'
        else:
            respuesta = exportar_tabla('Reporte de Recursos Humanos', columnas, datos['filas_reporte'], formato, 'reporte_recursos_humanos', filtros)
        respuesta['Cache-Control'] = 'no-store, private'
        return respuesta
    datos['pagina'] = Paginator(datos['filas_reporte'], 50).get_page(request.GET.get('page'))
    datos['rol'] = obtener_rol(request.user)
    return render(request, 'pagina/recursos_humanos_reportes.html', datos)


@never_cache
def individual(request, pk):
    exigir_reportes(request.user)
    trabajador = get_object_or_404(_trabajadores(request), pk=pk)
    datos = _datos(request)
    datos.update({'trabajador': trabajador, 'rol': obtener_rol(request.user),
        'asistencias_individuales': Asistencia.objects.filter(trabajador=trabajador).order_by('-fecha')[:200],
        'contratos_individuales': ContratoLaboral.objects.filter(trabajador=trabajador),
        'horarios_individuales': AsignacionHorario.objects.filter(trabajador=trabajador).select_related('horario', 'turno'),
        'vacaciones_individuales': VacacionLaboral.objects.filter(trabajador=trabajador),
        'permisos_individuales': PermisoLaboral.objects.filter(trabajador=trabajador),
        'licencias_individuales': LicenciaLaboral.objects.filter(trabajador=trabajador),
        'documentos_individuales': DocumentoTrabajador.objects.filter(trabajador=trabajador).values('categoria__nombre', 'fecha_vencimiento', 'archivado')})
    return render(request, 'pagina/recursos_humanos_reporte_individual.html', datos)
