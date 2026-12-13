"""Aplicación móvil sin conexión y sincronización con los permisos existentes."""
import hashlib
import json
from pathlib import Path
from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.staticfiles import finders
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, DatabaseError
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils.cache import add_never_cache_headers, patch_vary_headers
from .identificadores import JsonResponse, de_base, publico
from .transacciones import transaction
from django.middleware.csrf import get_token
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .acceso import ofrece_modo_offline, registros_visibles, trabajadores_visibles
from .models import OperacionOffline, Trabajador
from .nombres import CAMPOS_NOMBRE, adaptar_nombres_anteriores
from .operaciones import MODULOS, guardar_formulario, valores
from .roles import ADMINISTRADOR, obtener_rol, puede


CAMPOS = {
    'trabajadores': ('rut', *CAMPOS_NOMBRE, 'telefono', 'email', 'rol_laboral', 'fecha_ingreso', 'activo', 'supervisor', 'huerto_asignado'),
    'asistencias': ('trabajador', 'fecha', 'estado', 'entrada', 'salida', 'observaciones'),
    'cosechas': ('trabajador', 'planilla', 'variedad', 'cajas', 'bins', 'kilos', 'predio', 'huerto', 'fruta', 'unidad_pago', 'tarifa', 'observaciones'),
    'planillas': ('fecha', 'cuartel', 'observaciones'),
    'capachos': ('trabajador', 'planilla', 'cantidad', 'kilos', 'bins', 'registrada_en'),
}
CAMPOS_ENTRADA = {**CAMPOS, 'trabajadores': (*CAMPOS['trabajadores'], 'nombres', 'apellidos')}


def serializar(objeto, modulo):
    datos = {}
    for campo in CAMPOS[modulo]:
        valor = getattr(objeto, campo + '_id' if campo in ('trabajador', 'planilla', 'supervisor', 'variedad') else campo)
        valor = publico(valor)
        if valor is None:
            valor = ''
        elif not isinstance(valor, (str, int, bool)):
            valor = valor.isoformat() if hasattr(valor, 'isoformat') else str(valor)
        datos[campo] = valor
    if modulo == 'trabajadores':
        # Compatibilidad de lectura para versiones de la PWA ya instaladas.
        datos['nombres'] = ' '.join(filter(None, (objeto.primer_nombre, objeto.segundo_nombre)))
        datos['apellidos'] = ' '.join(filter(None, (objeto.primer_apellido, objeto.segundo_apellido)))
    resultado = {
        'id': publico(objeto.pk), 'datos': datos, 'etiqueta': str(objeto),
        'valores': [str(valor) for valor in valores(objeto)],
        'activo': getattr(objeto, 'activo', True), 'cerrada': getattr(objeto, 'cerrada', False),
    }
    if modulo == 'cosechas':
        resultado['ganancia'] = str(objeto.ganancia) if objeto.ganancia is not None else None
    return resultado


def error_acceso(request):
    if not request.user.is_authenticated or not request.user.is_active:
        return JsonResponse({'error': 'Inicia sesión con la misma cuenta para continuar.', 'login': reverse('login')}, status=401)
    if obtener_rol(request.user) == 'Sin rol':
        return JsonResponse({'error': 'Tu cuenta no tiene un rol habilitado.'}, status=403)


@require_GET
def aplicacion(request):
    if not ofrece_modo_offline(request.user):
        respuesta = redirect('panel')
        add_never_cache_headers(respuesta)
        patch_vary_headers(respuesta, ('Cookie',))
        return respuesta
    # Este documento se guarda en Cache Storage. Nunca contiene una sesión,
    # un token CSRF ni datos privados; estos se descargan a IndexedDB aparte.
    contenido = documento_publico()
    respuesta = HttpResponse(contenido)
    respuesta['Cache-Control'] = 'no-cache'
    return respuesta


def documento_publico():
    return render_to_string('pagina/offline.html', {
        'user': AnonymousUser(), 'navegacion': {},
        'ofrece_offline': True,
        'roles_laborales': Trabajador.RolLaboral.choices,
    })


@require_GET
def manifiesto(request):
    return JsonResponse({
        'id': reverse('aplicacion_offline'), 'name': 'AgroKODIT', 'short_name': 'AgroKODIT',
        'lang': 'es-CL', 'start_url': reverse('aplicacion_offline'), 'scope': '/',
        'display': 'standalone', 'background_color': '#0d0d0d', 'theme_color': '#173f2c',
        'description': 'Consulta y registra el trabajo agrícola sin conexión.',
        'icons': [
            {'src': static(f'cartelera/img/icono-{tamano}.png'), 'sizes': f'{tamano}x{tamano}', 'type': 'image/png', 'purpose': 'any maskable'}
            for tamano in (192, 512)
        ],
    }, content_type='application/manifest+json')


@require_GET
@never_cache
def service_worker(request):
    recursos = [reverse('aplicacion_offline'), reverse('manifiesto_offline')]
    archivos = (
        'css/estilos.css', 'css/navegacion.css', 'css/offline.css', 'css/asistencia-personal.css',
        'js/tema.js', 'js/navegacion.js', 'js/rut.js', 'js/pwa.js',
        'js/offline-store.js', 'js/nombres-trabajador.js', 'js/offline.js', 'img/icono-192.png', 'img/icono-512.png',
    )
    recursos.extend(static('cartelera/' + recurso) for recurso in archivos)
    version = hashlib.sha256(documento_publico().encode())
    for archivo in archivos:
        ruta = finders.find('cartelera/' + archivo)
        if ruta:
            version.update(Path(ruta).read_bytes())
    codigo_worker = Path(finders.find('cartelera/js/service-worker.js')).read_text(encoding='utf-8')
    version.update(codigo_worker.encode())
    configuracion_worker = {
        'recursos': recursos, 'paginaOffline': reverse('aplicacion_offline'),
        'version': version.hexdigest()[:16],
    }
    contenido = 'self.AGRO_OFFLINE = ' + json.dumps(configuracion_worker) + ';\n' + codigo_worker
    respuesta = HttpResponse(contenido, content_type='application/javascript')
    respuesta['Service-Worker-Allowed'] = '/'
    return respuesta


@require_GET
@never_cache
def descargar(request):
    error = error_acceso(request)
    if error is not None:
        return error
    usuario = request.user
    registros, permisos, columnas = {}, {}, {}
    for modulo, (modelo, _, _, titulos) in MODULOS.items():
        ver = puede(usuario, f'pagina.view_{modelo._meta.model_name}')
        permisos[modulo] = {'ver': ver, 'crear': puede(usuario, f'pagina.add_{modelo._meta.model_name}')}
        registros[modulo] = [serializar(objeto, modulo) for objeto in registros_visibles(usuario, modelo)] if ver else []
        columnas[modulo] = titulos
    supervisores = []
    if permisos['trabajadores']['crear']:
        supervisores = list(get_user_model().objects.filter(
            is_active=True, is_superuser=False, groups__name__in=['Supervisor', 'Jefe de cuadrilla'],
        ).distinct().values('id', 'username'))
    capachos = puede(usuario, 'pagina.registrar_capacho_qr')
    permisos['capachos'] = {'ver': capachos, 'crear': capachos}
    registros['capachos'] = []
    columnas['capachos'] = ('Fecha', 'Trabajador', 'Planilla', 'Capachos', 'Bines', 'Kilos')
    trabajadores = list(trabajadores_visibles(usuario).filter(activo=True).values('id', 'rut', *CAMPOS_NOMBRE))
    for trabajador in trabajadores:
        trabajador['nombres'] = ' '.join(filter(None, (trabajador['primer_nombre'], trabajador['segundo_nombre'])))
        trabajador['apellidos'] = ' '.join(filter(None, (trabajador['primer_apellido'], trabajador['segundo_apellido'])))
        trabajador['codigo'] = None
    return JsonResponse({
        'usuario': {'id': usuario.pk, 'nombre': usuario.get_username(), 'rol': obtener_rol(usuario)},
        'descargado': timezone.now().isoformat(), 'fecha': timezone.localdate().isoformat(),
        'permisos': permisos, 'asigna_rol': obtener_rol(usuario) == ADMINISTRADOR,
        'registros': registros, 'columnas': columnas,
        'opciones': {'trabajadores': trabajadores, 'supervisores': supervisores},
        'csrf': get_token(request),
    })


class DatosInvalidos(Exception):
    def __init__(self, errores):
        self.errores = errores


def resolver_referencias(datos, usuario):
    for campo, modulo in (('trabajador', 'trabajadores'), ('planilla', 'planillas')):
        valor = datos.get(campo)
        if isinstance(valor, str) and valor.startswith('local:'):
            try:
                identificador = UUID(valor[6:])
            except ValueError:
                raise ValidationError('La referencia pendiente no es válida.')
            anterior = OperacionOffline.objects.filter(id=identificador, usuario=usuario, modulo=modulo).first()
            if anterior is None:
                raise ValidationError('Sincroniza primero el trabajador o la planilla de este registro.')
            datos[campo] = anterior.resultado['registro']['id']


@require_POST
@never_cache
def sincronizar(request):
    error = error_acceso(request)
    if error is not None:
        return error
    try:
        if len(request.body) > 32000:
            raise ValueError
        solicitud = json.loads(request.body)
    except (ValueError, TypeError):
        return JsonResponse({'error': 'El registro pendiente no tiene un formato válido.'}, status=400)
    return guardar_solicitud(request, solicitud)


def guardar_solicitud(request, solicitud):
    """Misma operación idempotente para la PWA y la API versionada."""
    try:
        identificador = UUID(solicitud['id'])
        modulo = solicitud['modulo']
        originales = solicitud['datos']
        if modulo not in CAMPOS or not isinstance(originales, dict):
            raise ValueError
        if set(originales) - set(CAMPOS_ENTRADA[modulo]) or any(not isinstance(valor, (str, int, bool)) for valor in originales.values()):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        return JsonResponse({'error': 'El registro pendiente no tiene un formato válido.'}, status=400)
    if modulo == 'capachos':
        from .capachos import ConflictoSolicitud, guardar_offline
        try:
            resultado = guardar_offline(request.user, solicitud)
        except ValidationError as error:
            return JsonResponse({'error': ' '.join(error.messages)}, status=400)
        except ConflictoSolicitud as error:
            return JsonResponse({'error': str(error)}, status=409)
        registro = {
            'id': resultado['operacion'], 'datos': solicitud['datos'],
            'etiqueta': f"{resultado['trabajador']} · {resultado['fecha']} {resultado['hora']}",
            'valores': [resultado['fecha'], resultado['trabajador'], resultado.get('planilla', ''),
                        str(resultado['capachos']), str(resultado['bines']), str(resultado['kilos'])],
            'activo': True, 'cerrada': False,
        }
        return JsonResponse({'id': solicitud['id'], 'modulo': modulo, 'registro': registro}, status=201 if resultado['nuevo'] else 200)
    modelo, clase_form, _, _ = MODULOS[modulo]
    if not puede(request.user, f'pagina.add_{modelo._meta.model_name}'):
        return JsonResponse({'error': 'Tu cuenta ya no tiene permiso para registrar estos datos.'}, status=403)
    huella = hashlib.sha256(json.dumps({'modulo': modulo, 'datos': originales}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    try:
        with transaction.atomic():
            operacion, nueva = OperacionOffline.objects.get_or_create(
                id=identificador, defaults={'usuario': request.user, 'modulo': modulo, 'huella': huella},
            )
            if not nueva:
                if operacion.usuario_id != request.user.pk or operacion.huella != huella:
                    return JsonResponse({'error': 'Este identificador ya corresponde a otro envío.'}, status=409)
                return JsonResponse(operacion.resultado)
            datos = originales.copy()
            if modulo == 'trabajadores':
                datos = adaptar_nombres_anteriores(datos)
            resolver_referencias(datos, request.user)
            formulario = clase_form(datos, actor=request.user)
            if not formulario.is_valid():
                raise DatosInvalidos(formulario.errors.get_json_data())
            objeto = guardar_formulario(formulario, request.user)
            resultado = {'id': str(identificador), 'modulo': modulo, 'registro': serializar(objeto, modulo)}
            operacion.resultado = resultado
            operacion.save(update_fields=['resultado'])
    except DatosInvalidos as error:
        return JsonResponse({'error': 'Corrige el registro antes de sincronizar.', 'campos': error.errores}, status=400)
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except PermissionDenied:
        return JsonResponse({'error': 'No tienes autorización para guardar este registro.'}, status=403)
    except IntegrityError:
        anterior = OperacionOffline.objects.filter(pk=identificador, usuario=request.user, huella=huella).first()
        if anterior is not None:
            return JsonResponse(anterior.resultado)
        return JsonResponse({'error': 'Ya existe un registro con ese RUT, fecha o cuartel. Revisa los datos.'}, status=400)
    except DatabaseError:
        return JsonResponse({'error': 'No se pudo confirmar el envío. Conserva el pendiente y vuelve a sincronizar.'}, status=503)
    return JsonResponse(resultado, status=201)
