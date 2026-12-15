import csv
from django.conf import settings
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from .transacciones import transaction, obtener_bloqueado
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods, require_GET
from django.views.decorators.cache import never_cache

from .acceso import (es_encargado_produccion, exigir_edicion, ficha_personal,
                     ofrece_modo_offline, puede_asignar_rol_laboral,
                     puede_consultar_precios, puede_editar, puede_gestionar_bodega,
                     puede_registrar_cosecha_qr, registros_visibles)
from .forms import (AsistenciaForm, CosechaForm, FiltroAsistenciaForm, FiltroCosechasForm,
                    FiltroReporteForm, FiltroTrabajadorForm, FiltroTrabajadorRHForm,
                    PlanillaForm, TrabajadorForm)
from .models import Asistencia, Cosecha, HistorialTrabajador, Planilla, Trabajador
from .nombres import CAMPOS_NOMBRE, buscar_trabajadores
from .asistencias_atlas import guardar_con_historial
from .cosechas import guardar_con_historial as guardar_cosecha_con_historial
from .roles import (ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS,
                    PERMISOS_ROL, obtener_rol, permiso_requerido, puede)
from .dinero import pesos


MODULOS = {
    'trabajadores': (Trabajador, TrabajadorForm, 'Trabajadores', ('RUT', 'Nombre', 'Rol del trabajador', 'Supervisor', 'Estado')),
    'asistencias': (Asistencia, AsistenciaForm, 'Asistencia', ('Fecha', 'Trabajador', 'Estado', 'Entrada', 'Salida', 'Validación')),
    'cosechas': (Cosecha, CosechaForm, 'Cosechas', ('Fecha', 'Trabajador', 'Cuartel', 'Cajas', 'Bins', 'Kilos', 'Fruta', 'Ganancia (CLP)')),
    'planillas': (Planilla, PlanillaForm, 'Planillas', ('Fecha', 'Cuartel', 'Estado')),
}


def contexto(usuario):
    rol = obtener_rol(usuario)
    tiene_ficha_personal = ficha_personal(usuario) is not None
    if rol == JEFE_CUADRILLA:
        return {'rol': rol, 'menu': [{'titulo': 'Mi panel', 'url': reverse('panel')},
                                     {'titulo': 'Mi cuadrilla', 'url': reverse('jefe_mi_cuadrilla')}],
                'gestiona_usuarios': False, 'ofrece_offline': False}
    codigos = PERMISOS_ROL.get(rol, set())
    permitidos = {codigo for codigo in codigos if usuario.has_perm(codigo)} if rol in PERMISOS_ROL else set()
    menu = []
    if rol == PLANILLERO:
        return {
            'rol': rol,
            'menu': [
                {'titulo': 'Mi panel', 'url': reverse('panel')},
                {'titulo': 'Asistencia de trabajadores', 'url': reverse('lista_modulo', args=['planillas'])},
                {'titulo': 'Cosechas', 'url': reverse('registrar_cosecha_planillero')},
                {'titulo': 'Registro de kilos y bines', 'url': reverse('registrar_produccion_planillero')},
                *([{'titulo': 'Mi asistencia', 'url': reverse('asistencia_personal')}] if tiene_ficha_personal else []),
            ],
            'gestiona_usuarios': False,
            'atlas_principal': getattr(settings, 'MONGODB_ACTIVO', False),
            'escanea_cosechas_qr': False,
            'encargado_produccion': False,
            'gestiona_bodega': False,
            'gestiona_precios': False,
            'consulta_precios': False,
            'ofrece_offline': ofrece_modo_offline(usuario),
            'tiene_ficha_personal': tiene_ficha_personal,
        }
    if rol == COSECHERO:
        return {
            'rol': rol,
            'menu': [
                {'titulo': 'Mi panel', 'url': reverse('panel')},
                *([{'titulo': 'Mi asistencia', 'url': reverse('asistencia_personal')}] if tiene_ficha_personal else []),
                {'titulo': 'Mi producción', 'url': reverse('historial_cosechas')},
            ],
            'gestiona_usuarios': False,
            'atlas_principal': getattr(settings, 'MONGODB_ACTIVO', False),
            'escanea_cosechas_qr': False,
            'encargado_produccion': False,
            'gestiona_bodega': False,
            'gestiona_precios': False,
            'consulta_precios': False,
            'ofrece_offline': ofrece_modo_offline(usuario),
            'tiene_ficha_personal': tiene_ficha_personal,
        }
    if rol == GERENCIA:
        return {
            'rol': rol,
            'menu': [
                {'titulo': 'Mi panel', 'url': reverse('panel')},
                {'titulo': 'Panel ejecutivo', 'url': reverse('panel_gerencia')},
                {'titulo': 'Reportes ejecutivos', 'url': reverse('gerencia_reportes')},
            ],
            'gestiona_usuarios': False,
            'atlas_principal': getattr(settings, 'MONGODB_ACTIVO', False),
            'escanea_cosechas_qr': False,
            'encargado_produccion': False,
            'gestiona_bodega': False,
            'gestiona_precios': False,
            'consulta_precios': False,
            'ofrece_offline': False,
        }
    if rol in PERMISOS_ROL:
        menu.append({'titulo': 'Mi panel', 'url': reverse('panel')})
    for clave, (modelo, _, titulo, _) in MODULOS.items():
        if f'pagina.view_{modelo._meta.model_name}' in permitidos:
            menu.append({'titulo': titulo, 'url': reverse('lista_modulo', args=[clave])})
    for tipo, permiso, titulo in (
        ('produccion', 'pagina.reporte_produccion', 'Producción'),
        ('asistencia', 'pagina.reporte_asistencia', 'Reporte de asistencia'),
    ):
        if permiso in permitidos:
            menu.append({'titulo': titulo, 'url': reverse('reporte', args=[tipo])})
    if 'pagina.reporte_produccion' in permitidos:
        menu.append({'titulo': 'Ganancias', 'url': reverse('ganancias_empresa' if rol == ADMINISTRADOR else 'ganancias')})
    consulta_precios = puede_consultar_precios(usuario)
    if consulta_precios:
        menu.append({'titulo': 'Precios de frutas', 'url': reverse('precios_frutas')})
    if 'pagina.view_cosecha' in permitidos:
        menu.append({'titulo': 'Historial de cosechas', 'url': reverse('historial_cosechas')})
    if rol == ADMINISTRADOR:
        menu.append({'titulo': 'Auditoria del sistema', 'url': reverse('historial_auditoria')})
    if rol in (ADMINISTRADOR, RECURSOS_HUMANOS, JEFE_CUADRILLA, PLANILLERO, COSECHERO, GERENCIA):
        menu.append({'titulo': 'Colleras agrícolas', 'url': reverse('colleras_listado')})
        menu.append({'titulo': 'Labores agrícolas', 'url': reverse('labores_listado')})
    gestiona_bodega = puede_gestionar_bodega(usuario)
    if gestiona_bodega:
        menu.append({'titulo': 'Recepción de producto', 'url': reverse('recepcion_producto')})
        menu.append({'titulo': 'Bodega', 'url': reverse('bodega')})
    return {
        'rol': rol, 'menu': menu,
        'gestiona_usuarios': rol == ADMINISTRADOR and 'auth.view_user' in permitidos,
        'atlas_principal': getattr(settings, 'MONGODB_ACTIVO', False),
        'escanea_cosechas_qr': puede_registrar_cosecha_qr(usuario),
        'encargado_produccion': es_encargado_produccion(usuario),
        'gestiona_bodega': gestiona_bodega,
        'gestiona_precios': rol == ADMINISTRADOR,
        'consulta_precios': consulta_precios,
        'ofrece_offline': ofrece_modo_offline(usuario),
        'tiene_ficha_personal': tiene_ficha_personal,
    }


def contexto_navegacion(request):
    """Ofrece el mismo menú autorizado a todas las plantillas, incluido el admin."""
    datos = contexto(request.user)
    ruta = request.resolver_match
    nombre = ruta.url_name if ruta else ''
    argumentos = ruta.kwargs if ruta else {}
    destino_activo = None
    if nombre in {
        'panel', 'panel_administrador', 'panel_jefe', 'panel_supervisor',
        'panel_trabajador', 'panel_cosechero', 'panel_planillero',
                    'panel_recursos_humanos', 'panel_gestion', 'panel_gerencia',
    }:
        destino_activo = reverse('panel')
    elif nombre in {'lista_modulo', 'crear_modulo', 'editar_modulo'}:
        destino_activo = reverse('lista_modulo', args=[argumentos['modulo']])
    elif nombre == 'historial_trabajador':
        destino_activo = reverse('lista_modulo', args=['trabajadores'])
    elif nombre in {'detalle_planilla', 'asistencia_planilla', 'marcar_asistencia_planilla'}:
        destino_activo = reverse('lista_modulo', args=['planillas'])
    elif nombre == 'ficha_trabajador':
        destino_activo = reverse('lista_modulo', args=['trabajadores'])
    elif nombre in {'escanear_qr', 'historial_asistencia'}:
        destino_activo = reverse('lista_modulo', args=['asistencias'])
    elif nombre == 'asistencia_personal':
        destino_activo = reverse('asistencia_personal')
    elif nombre in {'escanear_cosecha_qr', 'ficha_cosecha'}:
        destino_activo = reverse('lista_modulo', args=['cosechas'])
    elif nombre == 'historial_cosechas':
        destino_activo = reverse('historial_cosechas')
    elif nombre == 'bodega':
        destino_activo = reverse('bodega')
    elif nombre == 'recepcion_producto':
        destino_activo = reverse('recepcion_producto')
    elif nombre in {'ganancias_empresa', 'registrar_movimiento'}:
        destino_activo = reverse('ganancias_empresa')
    elif nombre == 'reporte':
        destino_activo = reverse('reporte', args=[argumentos['tipo']])
    elif nombre == 'ganancias':
        destino_activo = reverse('ganancias')
    elif nombre in {'precios_frutas', 'editar_precio_fruta', 'agregar_variedad_manzana'}:
        destino_activo = reverse('precios_frutas')
    elif nombre == 'historial_auditoria':
        destino_activo = reverse('historial_auditoria')

    if datos['gestiona_usuarios'] and request.user.is_staff:
        datos['menu'].append({
            'titulo': 'Usuarios y roles', 'url': reverse('admin:auth_user_changelist'),
        })
        if request.user.has_usable_password():
            datos['menu'].append({
                'titulo': 'Cambiar contraseña', 'url': reverse('admin:password_change'),
            })
        if ruta and ruta.namespace == 'admin':
            destino_activo = reverse(
                'admin:password_change' if nombre in {'password_change', 'password_change_done'}
                else 'admin:auth_user_changelist'
            )
    for enlace in datos['menu']:
        enlace['activo'] = enlace['url'] == destino_activo
    if request.user.is_authenticated:
        datos['menu'].append({
            'titulo': 'Normativa y privacidad', 'url': reverse('normativa'),
            'activo': nombre == 'normativa',
        })
    datos.update({
        'inicio': nombre == 'inicio', 'privacidad': nombre == 'normativa',
        'desplegable': request.user.is_authenticated,
    })
    return {'navegacion': datos, 'ofrece_offline': datos['ofrece_offline'],
            'entorno_pruebas': getattr(settings, 'CUENTAS_PRUEBA_PERMITIDAS', False)}


def configuracion(modulo):
    if modulo not in MODULOS:
        from django.http import Http404
        raise Http404
    return MODULOS[modulo]


def valores(objeto):
    if isinstance(objeto, Trabajador):
        return (objeto.rut, objeto.nombre_completo, objeto.get_rol_laboral_display() or 'Sin asignar', str(objeto.supervisor or 'Sin asignar'), 'Activo' if objeto.activo else 'Inactivo')
    if isinstance(objeto, Asistencia):
        return (objeto.fecha, str(objeto.trabajador), objeto.get_estado_display(), objeto.entrada or '—', objeto.salida or '—', 'Validada' if objeto.validada else 'Pendiente')
    if isinstance(objeto, Cosecha):
        return (objeto.planilla.fecha, str(objeto.trabajador), objeto.planilla.cuartel,
                objeto.cajas, objeto.bins, objeto.kilos, objeto.fruta or 'Sin indicar', pesos(objeto.ganancia))
    return (objeto.fecha, objeto.cuartel, 'Cerrada' if objeto.cerrada else 'Abierta')


def filas_para(usuario, objetos, modulo):
    for objeto in objetos:
        yield {
            'objeto': objeto, 'valores': valores(objeto),
            'editar': reverse('editar_modulo', args=[modulo, objeto.pk]) if puede_editar(usuario, objeto) else None,
            'validar': reverse('validar_asistencia', args=[objeto.pk]) if isinstance(objeto, Asistencia) and not objeto.validada and puede(usuario, 'pagina.validar_asistencia') else None,
            'historial': (reverse('historial_asistencia', args=[objeto.pk]) if isinstance(objeto, Asistencia)
                          else reverse('historial_trabajador', args=[objeto.pk]) if isinstance(objeto, Trabajador) and puede(usuario, 'pagina.ver_historial_trabajador') else None),
            'ficha': reverse('ficha_trabajador', args=[objeto.pk]) if isinstance(objeto, Trabajador) else None,
            'qr_cosecha': reverse('ficha_cosecha', args=[objeto.pk]) if isinstance(objeto, Cosecha) else None,
            'planilla': reverse('detalle_planilla', args=[objeto.pk]) if isinstance(objeto, Planilla) else None,
        }


@login_required
def lista_modulo(request, modulo):
    modelo, _, titulo, columnas = configuracion(modulo)
    if obtener_rol(request.user) == COSECHERO:
        raise PermissionDenied
    if obtener_rol(request.user) == GERENCIA:
        equivalencias = {'trabajadores': 'trabajadores', 'asistencias': 'asistencia', 'cosechas': 'produccion', 'planillas': 'planillas'}
        destino = equivalencias.get(modulo)
        if destino:
            return redirect(f'{reverse("gerencia_reportes")}?reporte={destino}')
        raise PermissionDenied
    if not puede(request.user, f'pagina.view_{modelo._meta.model_name}'):
        raise PermissionDenied
    objetos = registros_visibles(request.user, modelo)
    filtro = (FiltroTrabajadorRHForm(request.GET, actor=request.user)
              if modelo == Trabajador and obtener_rol(request.user) == RECURSOS_HUMANOS else
              FiltroTrabajadorForm(request.GET) if modelo == Trabajador else
              FiltroAsistenciaForm(request.GET, actor=request.user) if modelo == Asistencia else None)
    if filtro is not None:
        if filtro.is_valid() and modelo == Trabajador:
            objetos = buscar_trabajadores(objetos, filtro.cleaned_data['buscar'])
            rol_laboral = filtro.cleaned_data['rol_laboral']
            if rol_laboral:
                objetos = objetos.filter(rol_laboral='' if rol_laboral == 'sin_asignar' else rol_laboral)
            if isinstance(filtro, FiltroTrabajadorRHForm):
                if filtro.cleaned_data['estado']:
                    objetos = objetos.filter(activo=filtro.cleaned_data['estado'] == 'activo')
                if filtro.cleaned_data['huerto']:
                    objetos = objetos.filter(huerto_asignado__icontains=filtro.cleaned_data['huerto'])
                if filtro.cleaned_data['supervisor']:
                    objetos = objetos.filter(supervisor=filtro.cleaned_data['supervisor'])
                if filtro.cleaned_data['planillera']:
                    objetos = objetos.filter(planillera=filtro.cleaned_data['planillera'])
        elif filtro.is_valid() and modelo == Asistencia:
            for campo, operador in (('desde', 'gte'), ('hasta', 'lte')):
                if filtro.cleaned_data[campo]:
                    objetos = objetos.filter(**{f'fecha__{operador}': filtro.cleaned_data[campo]})
            if filtro.cleaned_data['trabajador']:
                objetos = objetos.filter(trabajador=filtro.cleaned_data['trabajador'])
            if filtro.cleaned_data.get('cuadrilla'):
                objetos = objetos.filter(trabajador__supervisor=filtro.cleaned_data['cuadrilla'])
            if filtro.cleaned_data.get('estado'):
                objetos = objetos.filter(estado=filtro.cleaned_data['estado'])
        else:
            objetos = objetos.none()
    pagina = Paginator(objetos, 40).get_page(request.GET.get('page'))
    parametros = request.GET.copy()
    parametros.pop('page', None)
    datos = contexto(request.user)
    datos.update({
        'titulo': titulo, 'columnas': columnas, 'pagina': pagina,
        'filtro': filtro, 'parametros': parametros.urlencode(),
        'filtro_trabajadores': modelo == Trabajador,
        'filas': list(filas_para(request.user, pagina.object_list, modulo)),
        'crear': reverse('crear_modulo', args=[modulo]) if puede(request.user, f'pagina.add_{modelo._meta.model_name}') else None,
        'es_asistencia': modelo == Asistencia,
        'es_cosecha': modelo == Cosecha,
        'escanea_qr': modelo == Asistencia and puede(request.user, 'pagina.add_asistencia'),
    })
    return render(request, 'pagina/lista_registros.html', datos)


@transaction.atomic
def guardar_formulario(formulario, usuario):
    objeto = formulario.save(commit=False)
    nuevo = objeto.pk is None
    accion = 'add' if nuevo else 'change'
    cambios_auditados = {}
    if formulario.actor.pk != usuario.pk or not puede(usuario, f'pagina.{accion}_{objeto._meta.model_name}'):
        raise PermissionDenied
    if not nuevo:
        exigir_edicion(usuario, type(objeto).objects.get(pk=objeto.pk))
    if isinstance(objeto, (Asistencia, Cosecha)):
        # Coordinar todos los registros manuales/API/offline con la eliminación
        # de la ficha. En Atlas, tocar este documento evita escrituras huérfanas.
        try:
            objeto.trabajador = obtener_bloqueado(Trabajador.objects.all(), pk=objeto.trabajador_id)
        except Trabajador.DoesNotExist:
            raise ValidationError('El trabajador ya no está disponible. Actualiza el formulario.') from None
    if isinstance(objeto, Cosecha):
        planilla_actual = obtener_bloqueado(Planilla.objects.all(), pk=objeto.planilla_id)
        if planilla_actual.cerrada:
            raise ValidationError('La planilla fue cerrada y ya no admite registros o correcciones.')
    if isinstance(objeto, Trabajador):
        anterior = obtener_bloqueado(Trabajador.objects.all(), pk=objeto.pk) if not nuevo else None
        if objeto.rol_laboral != (anterior.rol_laboral if anterior else ''):
            if not puede_asignar_rol_laboral(usuario, objeto) or (
                anterior is not None and not puede_asignar_rol_laboral(usuario, anterior)
            ):
                raise PermissionDenied('Solo otro administrador autorizado puede asignar o modificar el rol laboral.')
        campos = ('rut', *CAMPOS_NOMBRE, 'telefono', 'email', 'rol_laboral', 'activo', 'fecha_ingreso', 'usuario_id', 'supervisor_id')
        cambios = {
            campo: {'antes': str(getattr(anterior, campo, '')), 'despues': str(getattr(objeto, campo))}
            for campo in campos if nuevo or getattr(anterior, campo) != getattr(objeto, campo)
        }
        cambios_auditados = cambios
        objeto.save()
        if cambios:
            HistorialTrabajador.objects.create(
                trabajador=objeto, responsable=usuario, cambios=cambios,
                descripcion='Trabajador registrado' if nuevo else 'Información del trabajador actualizada',
            )
    else:
        if isinstance(objeto, Asistencia):
            anterior = obtener_bloqueado(Asistencia.objects.all(), pk=objeto.pk) if not nuevo else None
            if nuevo:
                objeto.registrada_por = usuario
            objeto.validada = False
            objeto.validada_por = None
            guardar_con_historial(objeto, usuario, anterior, 'manual_crear' if nuevo else 'manual_corregir')
        if isinstance(objeto, Planilla) and nuevo:
            objeto.creada_por = usuario
        elif isinstance(objeto, Planilla):
            anterior = obtener_bloqueado(Planilla.objects.all(), pk=objeto.pk)
            if (objeto.fecha, objeto.cuartel) != (anterior.fecha, anterior.cuartel):
                from .models import RecepcionBodega
                if RecepcionBodega.objects.filter(cosecha__planilla=objeto).exists():
                    raise ValidationError('La planilla tiene cosechas recibidas. Conserva la fecha y el cuartel originales.')
        if isinstance(objeto, Cosecha):
            anterior = obtener_bloqueado(Cosecha.objects.all(), pk=objeto.pk) if not nuevo else None
            guardar_cosecha_con_historial(objeto, usuario, anterior, 'manual_crear' if nuevo else 'manual_corregir')
            cambios = {
                campo: {'antes': str(getattr(anterior, campo, '')), 'despues': str(getattr(objeto, campo))}
                for campo in ('trabajador_id', 'planilla_id', 'cajas', 'bins', 'kilos', 'predio', 'huerto')
                if nuevo or getattr(anterior, campo) != getattr(objeto, campo)
            }
            cambios_auditados = cambios
        if not isinstance(objeto, (Asistencia, Cosecha)):
            objeto.save()
    formulario.save_m2m()
    if not isinstance(objeto, Asistencia):
        from .auditoria import registrar_accion_segura
        registrar_accion_segura(
            usuario, accion, objeto._meta.model_name, objeto,
            anteriores={campo: valores['antes'] for campo, valores in cambios_auditados.items()},
            nuevos={campo: valores['despues'] for campo, valores in cambios_auditados.items()},
        )
    return objeto


@login_required
@require_http_methods(['GET', 'POST'])
def formulario_modulo(request, modulo, pk=None):
    modelo, clase_form, titulo, _ = configuracion(modulo)
    accion = 'change' if pk is not None else 'add'
    if not puede(request.user, f'pagina.{accion}_{modelo._meta.model_name}'):
        raise PermissionDenied
    objeto = get_object_or_404(registros_visibles(request.user, modelo), pk=pk) if pk is not None else None
    if objeto is not None:
        exigir_edicion(request.user, objeto)
    formulario = clase_form(request.POST if request.method == 'POST' else None, instance=objeto, actor=request.user)
    if request.method == 'POST' and formulario.is_valid():
        try:
            guardar_formulario(formulario, request.user)
        except ValidationError as error:
            formulario.add_error(None, error)
        except IntegrityError:
            formulario.add_error(None, 'Ya existe un registro con esos datos. Revisa la fecha, el trabajador o el RUT.')
        else:
            if isinstance(formulario.instance, Asistencia):
                formulario.instance.refresh_from_db()
                if getattr(settings, 'CUENTAS_PRUEBA_PERMITIDAS', False) and getattr(settings, 'ATLAS_DESHABILITADO', False):
                    messages.success(request, 'Asistencia de prueba registrada correctamente.')
                elif formulario.instance.revision_atlas < formulario.instance.revision:
                    messages.warning(request, 'Asistencia guardada en AgroKODIT. El envío a Atlas está pendiente; puedes reintentarlo desde Asistencia.')
                else:
                    messages.success(request, 'Asistencia registrada correctamente')
            else:
                messages.success(request, 'Registro guardado correctamente.')
            return redirect('lista_modulo', modulo=modulo)
    datos = contexto(request.user)
    datos.update({'titulo': ('Editar · ' if objeto else 'Registrar · ') + titulo, 'formulario': formulario, 'volver': reverse('lista_modulo', args=[modulo])})
    if isinstance(objeto, Trabajador):
        from .trabajadores import puede_eliminar_trabajador
        if puede_eliminar_trabajador(request.user):
            datos['eliminar_trabajador_url'] = reverse('eliminar_trabajador', args=[objeto.pk])
            datos['trabajador_a_eliminar'] = objeto
            datos['eliminacion_bloqueada'] = request.GET.get('eliminacion') == 'bloqueada'
    return render(request, 'pagina/formulario_registro.html', datos)


@permiso_requerido('pagina.validar_asistencia')
@require_POST
def validar_asistencia(request, pk):
    with transaction.atomic():
        asistencia = get_object_or_404(registros_visibles(request.user, Asistencia), pk=pk)
        anterior = obtener_bloqueado(Asistencia.objects.all(), pk=pk)
        asistencia.validada = True
        asistencia.validada_por = request.user
        guardar_con_historial(asistencia, request.user, anterior, 'validar')
    messages.success(request, 'Asistencia validada.')
    return redirect('lista_modulo', modulo='asistencias')


@permiso_requerido('pagina.ver_historial_trabajador')
def historial_trabajador(request, pk):
    trabajador = get_object_or_404(registros_visibles(request.user, Trabajador), pk=pk)
    datos = contexto(request.user)
    datos.update({
        'trabajador': trabajador,
        'movimientos': trabajador.historial.select_related('responsable')[:100],
        'asistencias': trabajador.asistencias.all()[:30],
    })
    return render(request, 'pagina/historial_trabajador.html', datos)


def celda_csv(valor):
    texto = str(valor)
    return "'" + texto if texto.lstrip().startswith(('=', '+', '-', '@')) else texto


@login_required
@require_GET
@never_cache
def reporte(request, tipo):
    if tipo not in ('produccion', 'asistencia'):
        from django.http import Http404
        raise Http404
    if obtener_rol(request.user) == GERENCIA:
        return redirect(f'{reverse("gerencia_reportes")}?reporte={tipo}')
    produccion = tipo == 'produccion'
    permiso = 'pagina.reporte_produccion' if produccion else 'pagina.reporte_asistencia'
    if not puede(request.user, permiso):
        raise PermissionDenied
    modelo = Cosecha if produccion else Asistencia
    modulo = 'cosechas' if produccion else 'asistencias'
    qs = registros_visibles(request.user, modelo)
    datos_filtro = request.GET.copy()
    if produccion and 'desde' not in datos_filtro and 'hasta' not in datos_filtro:
        datos_filtro['desde'] = timezone.localdate().isoformat()
        datos_filtro['hasta'] = timezone.localdate().isoformat()
    formulario = (FiltroCosechasForm if produccion else FiltroAsistenciaForm)(datos_filtro, actor=request.user)
    if not formulario.is_valid():
        datos = contexto(request.user)
        datos.update({'titulo': 'Filtros del reporte', 'formulario': formulario, 'volver': reverse('reporte', args=[tipo]), 'es_filtro': True})
        return render(request, 'pagina/formulario_registro.html', datos, status=400)
    filtros = formulario.cleaned_data
    if produccion:
        from .produccion import filtrar_cosechas
        qs = filtrar_cosechas(qs, filtros)
    else:
        for nombre, operador in (('desde', 'gte'), ('hasta', 'lte')):
            if filtros.get(nombre):
                qs = qs.filter(**{f'fecha__{operador}': filtros[nombre]})
        if filtros.get('trabajador'):
            qs = qs.filter(trabajador=filtros['trabajador'])
        if filtros.get('cuadrilla'):
            qs = qs.filter(trabajador__supervisor=filtros['cuadrilla'])
        if filtros.get('estado'):
            qs = qs.filter(estado=filtros['estado'])
    columnas = MODULOS[modulo][3]
    consulta_importes = produccion and puede_consultar_precios(request.user)
    if produccion:
        columnas = (*columnas[:7], 'Predio', 'Huerto', 'Responsable de cuadrilla')
        if consulta_importes:
            columnas += ('Precio usado (CLP/kg)', 'Valor de producción (CLP)')
    else:
        columnas = (*columnas, 'Horas trabajadas', 'Cuadrilla')

    def valores_reporte(registro):
        if not produccion:
            responsable = registro.trabajador.supervisor
            return (*valores(registro), registro.horas_trabajadas if registro.horas_trabajadas is not None else 'Información pendiente',
                    responsable.get_full_name() or responsable.username if responsable else 'Sin cuadrilla asignada')
        responsable = registro.trabajador.supervisor
        fila = (*valores(registro)[:7], registro.predio, registro.huerto,
                responsable.get_full_name() or responsable.username if responsable else 'Sin cuadrilla asignada')
        if consulta_importes:
            fila += (pesos(registro.precio_kilo_produccion) if registro.precio_kilo_produccion is not None else 'Precio pendiente de configuración',
                     pesos(registro.valor_produccion) if registro.valor_produccion is not None else 'Precio pendiente de configuración')
        return fila
    formato = request.GET.get('formato')
    if formato in ('pdf', 'xlsx'):
        from .exportaciones import exportar_tabla
        detalle_filtro = '; '.join(f'{formulario.fields[k].label or k}: {v}' for k, v in filtros.items() if v)
        if not produccion:
            from datetime import timedelta
            columnas_archivo = ('Fecha', 'RUT', 'Trabajador', 'Estado', 'Entrada', 'Salida', 'Horas trabajadas', 'Cuadrilla', 'Validada')
            def fila_archivo(r):
                responsable = r.trabajador.supervisor
                return (r.fecha, r.trabajador.rut, r.trabajador.nombre_completo, r.get_estado_display(), r.entrada,
                        r.salida, timedelta(seconds=r.segundos_trabajados) if r.segundos_trabajados is not None else 'Información pendiente',
                        responsable.get_full_name() or responsable.username if responsable else 'Sin cuadrilla asignada',
                        'Sí' if r.validada else 'No')
        else:
            columnas_archivo, fila_archivo = columnas, valores_reporte
        return exportar_tabla('Reporte de producción' if produccion else 'Reporte de asistencia', columnas_archivo,
                              (fila_archivo(r) for r in qs.iterator()), formato, f'reporte_{tipo}', detalle_filtro)
    if formato == 'csv':
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = f'attachment; filename="reporte_{tipo}.csv"'
        respuesta.write('\ufeff')
        escritor = csv.writer(respuesta)
        escritor.writerow(columnas)
        for registro in qs.iterator():
            escritor.writerow([celda_csv(valor) for valor in valores_reporte(registro)])
        return respuesta
    pagina = Paginator(qs, 40).get_page(request.GET.get('page'))
    resumen = []
    if produccion:
        totales = qs.aggregate(cajas=Sum('cajas'), bins=Sum('bins'), kilos=Sum('kilos'))
        resumen = [('Cajas', totales['cajas'] or 0), ('Bins', totales['bins'] or 0), ('Kilos', totales['kilos'] or Decimal('0'))]
    else:
        horas = sum((r.segundos_trabajados for r in qs if r.segundos_trabajados is not None), 0)
        incompletas = sum(r.estado in ('presente', 'atrasado') and r.segundos_trabajados is None for r in qs)
        resumen = [('Registros', qs.count()), ('Presentes', qs.filter(estado='presente').count()),
                   ('Atrasos', qs.filter(estado='atrasado').count()),
                   ('Ausencias', qs.filter(estado='ausente').count()), ('Validados', qs.filter(validada=True).count()),
                   ('Horas con entrada y salida válidas', (Decimal(horas) / Decimal('3600')).quantize(Decimal('0.01'))),
                   ('Jornadas sin salida válida', incompletas)]
    parametros = datos_filtro.copy()
    parametros['formato'] = 'csv'
    parametros.pop('page', None)
    datos = contexto(request.user)
    if produccion:
        from .produccion import estadisticas_produccion
        datos.update(estadisticas_produccion(qs))
    filas = list(filas_para(request.user, pagina.object_list, modulo))
    for fila in filas:
        fila['valores'] = valores_reporte(fila['objeto'])
    datos.update({
        'titulo': 'Reporte de producción' if produccion else 'Reporte de asistencia',
        'columnas': columnas, 'filas': filas,
        'pagina': pagina, 'filtro': formulario, 'resumen': resumen,
        'exportar': '?' + parametros.urlencode(), 'parametros': datos_filtro.urlencode(),
    })
    for formato_exportado, clave in (('pdf', 'exportar_pdf'), ('xlsx', 'exportar_excel')):
        parametros['formato'] = formato_exportado
        datos[clave] = '?' + parametros.urlencode()
    return render(request, 'pagina/lista_registros.html', datos)
