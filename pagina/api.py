"""API JSON de AgroKODIT: las credenciales de base de datos nunca llegan al cliente."""
import json
from uuid import uuid4

from django.contrib.auth import login, logout
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from .identificadores import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .acceso import exigir_edicion, registros_visibles
from .forms import AutenticacionRutForm
from .offline import CAMPOS_ENTRADA, error_acceso, guardar_solicitud, serializar
from .nombres import adaptar_nombres_anteriores, buscar_trabajadores
from .operaciones import MODULOS, guardar_formulario
from .roles import obtener_rol, puede


def leer_json(request):
    if request.content_type != 'application/json' or len(request.body) > 32000:
        raise ValueError
    datos = json.loads(request.body)
    if not isinstance(datos, dict):
        raise ValueError
    return datos


def perfil_sesion(request):
    return JsonResponse({
        'usuario': {'id': request.user.pk, 'nombre': request.user.get_username(), 'rol': obtener_rol(request.user)},
        'csrf': get_token(request),
        'permisos': {
            modulo: {accion: puede(request.user, f'pagina.{codigo}_{modelo._meta.model_name}')
                     for accion, codigo in (('consultar', 'view'), ('registrar', 'add'), ('editar', 'change'))}
            for modulo, (modelo, _, _, _) in MODULOS.items()
        },
    })


@require_GET
@never_cache
def csrf(request):
    return JsonResponse({'csrf': get_token(request)})


@require_GET
@never_cache
def sesion(request):
    error = error_acceso(request)
    return error if error is not None else perfil_sesion(request)


@require_http_methods(['POST'])
@never_cache
def ingresar(request):
    try:
        datos = leer_json(request)
        if set(datos) != {'username', 'password'} or any(not isinstance(valor, str) for valor in datos.values()):
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Envía username (RUT) y password como texto.'}, status=400)
    formulario = AutenticacionRutForm(request=request, data=datos)
    if not formulario.is_valid():
        return JsonResponse({'error': 'El RUT o la contraseña no son correctos.'}, status=401)
    usuario = formulario.get_user()
    if obtener_rol(usuario) == 'Sin rol':
        return JsonResponse({'error': 'La cuenta no tiene un rol habilitado.'}, status=403)
    login(request, usuario)
    return perfil_sesion(request)


@require_http_methods(['POST'])
@never_cache
def salir(request):
    logout(request)
    return JsonResponse({'sesion_cerrada': True})


@require_http_methods(['GET', 'POST'])
@never_cache
def coleccion(request, modulo):
    error = error_acceso(request)
    if error is not None:
        return error
    if modulo not in MODULOS:
        return JsonResponse({'error': 'Recurso desconocido.'}, status=404)
    modelo = MODULOS[modulo][0]
    if request.method == 'POST':
        try:
            datos = leer_json(request)
        except (ValueError, TypeError):
            return JsonResponse({'error': 'Envía un objeto JSON válido.'}, status=400)
        return guardar_solicitud(request, {
            'id': request.headers.get('Idempotency-Key', str(uuid4())), 'modulo': modulo, 'datos': datos,
        })
    if not puede(request.user, f'pagina.view_{modelo._meta.model_name}'):
        return JsonResponse({'error': 'No tienes permiso para consultar estos registros.'}, status=403)
    objetos = registros_visibles(request.user, modelo)
    if modulo == 'trabajadores':
        objetos = buscar_trabajadores(objetos, request.GET.get('buscar', '').strip())
    if modulo == 'trabajadores' and request.GET.get('rol_laboral'):
        rol = request.GET['rol_laboral']
        if rol not in (*modelo.RolLaboral.values, 'sin_asignar'):
            return JsonResponse({'error': 'El rol laboral indicado no es válido.'}, status=400)
        objetos = objetos.filter(rol_laboral='' if rol == 'sin_asignar' else rol)
    try:
        tamano = int(request.GET.get('limite', 40))
        pagina = int(request.GET.get('pagina', 1))
        if not 1 <= tamano <= 100 or pagina < 1:
            raise ValueError
    except ValueError:
        return JsonResponse({'error': 'Usa pagina >= 1 y limite entre 1 y 100.'}, status=400)
    paginador = Paginator(objetos, tamano)
    if pagina > paginador.num_pages:
        return JsonResponse({'error': 'La página solicitada no existe.'}, status=404)
    return JsonResponse({
        'resultados': [serializar(objeto, modulo) for objeto in paginador.page(pagina)],
        'total': paginador.count, 'pagina': pagina, 'paginas': paginador.num_pages,
    })


@require_http_methods(['GET', 'PATCH'])
@never_cache
def detalle(request, modulo, pk):
    error = error_acceso(request)
    if error is not None:
        return error
    if modulo not in MODULOS:
        return JsonResponse({'error': 'Recurso desconocido.'}, status=404)
    modelo, clase_form, _, _ = MODULOS[modulo]
    accion = 'view' if request.method == 'GET' else 'change'
    if not puede(request.user, f'pagina.{accion}_{modelo._meta.model_name}'):
        return JsonResponse({'error': 'No tienes permiso para esta operación.'}, status=403)
    objeto = registros_visibles(request.user, modelo).filter(pk=pk).first()
    if objeto is None:
        return JsonResponse({'error': 'Registro no encontrado.'}, status=404)
    if request.method == 'GET':
        return JsonResponse(serializar(objeto, modulo))
    try:
        nuevos = leer_json(request)
        if set(nuevos) - set(CAMPOS_ENTRADA[modulo]) or any(not isinstance(valor, (str, int, bool)) for valor in nuevos.values()):
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Envía campos válidos del registro; los permisos y responsables no son editables por esta API.'}, status=400)
    try:
        exigir_edicion(request.user, objeto)
        if modulo == 'trabajadores':
            nuevos = adaptar_nombres_anteriores(nuevos)
        datos = serializar(objeto, modulo)['datos']
        datos.update(nuevos)
        if modulo == 'trabajadores':
            # PATCH no puede quitar la cuenta asociada por omitir este campo.
            datos['usuario'] = objeto.usuario_id or ''
        if modulo == 'planillas':
            datos['cerrada'] = objeto.cerrada
            datos['trabajadores'] = list(objeto.trabajadores.values_list('pk', flat=True))
        formulario = clase_form(datos, instance=objeto, actor=request.user)
        if not formulario.is_valid():
            return JsonResponse({'error': 'Revisa los datos.', 'campos': formulario.errors.get_json_data()}, status=400)
        objeto = guardar_formulario(formulario, request.user)
    except PermissionDenied:
        return JsonResponse({'error': 'No tienes permiso para editar este registro.'}, status=403)
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    except IntegrityError:
        return JsonResponse({'error': 'Ya existe un registro con esos datos.'}, status=409)
    return JsonResponse(serializar(objeto, modulo))
