"""Consola administrativa de usuarios AgroKODIT.

Todas las escrituras pasan por formularios explícitos, transacciones y auditoría
obligatoria. El superusuario técnico no se administra desde este flujo.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST
from django.utils import timezone

from .auditoria import registrar_accion_segura
from .forms import (AdministradorCuentaForm, AdministradorCuentaEdicionForm,
                    AdministradorEstadoCuentaForm, AdministradorPerfilForm,
                    AdministradorPasswordForm)
from .models import Trabajador
from .roles import (ADMINISTRADOR, ALIAS_ROLES, PERFILES_DEFINITIVOS,
                    ROLES_ANTIGUOS, asignar_rol, obtener_rol, roles_requeridos)
from .transacciones import transaction

User = get_user_model()


def _relaciones_usuarios(usuarios):
    """Carga grupos y fichas de un lote sin prefetch_related().

    django-mongodb-backend no implementa prefetch_related(). Las dos consultas
    por lote mantienen la página acotada y evitan una consulta por usuario.
    """
    usuarios = list(usuarios)
    ids = [usuario.pk for usuario in usuarios]
    grupos_por_usuario = {pk: set() for pk in ids}
    through = User.groups.through
    enlaces = list(through.objects.filter(user_id__in=ids).values_list('user_id', 'group_id'))
    group_ids = {group_id for _, group_id in enlaces}
    nombres = dict(Group.objects.filter(pk__in=group_ids).values_list('pk', 'name')) if group_ids else {}
    for usuario_id, group_id in enlaces:
        nombre = nombres.get(group_id)
        if nombre:
            grupos_por_usuario.setdefault(usuario_id, set()).add(nombre)
    fichas = {
        ficha.usuario_id: ficha
        for ficha in Trabajador.objects.filter(usuario_id__in=ids)
    }
    for usuario in usuarios:
        # Evita que la plantilla dispare una consulta inversa por cada fila.
        usuario._state.fields_cache['ficha_trabajador'] = fichas.get(usuario.pk)
    return grupos_por_usuario, fichas


def _rol_lote(usuario, grupos):
    if not usuario.is_authenticated or not usuario.is_active:
        return 'Sin rol'
    if usuario.is_superuser:
        return ADMINISTRADOR
    encontrados = {ALIAS_ROLES.get(nombre, nombre) for nombre in grupos}
    return encontrados.pop() if len(encontrados) == 1 else 'Sin rol'


def _usuarios_con_grupos(nombres=None):
    through = User.groups.through
    if nombres is None:
        return set(through.objects.values_list('user_id', flat=True))
    group_ids = list(Group.objects.filter(name__in=nombres).values_list('pk', flat=True))
    return set(through.objects.filter(group_id__in=group_ids).values_list('user_id', flat=True))


def invalidar_sesiones_usuario(usuario):
    """Invalida sesiones web del usuario sin afectar operaciones offline."""
    for sesion in Session.objects.filter(expire_date__gt=timezone.now()):
        if str(sesion.get_decoded().get('_auth_user_id')) == str(usuario.pk):
            sesion.delete()


def _consola_contexto(request, **extra):
    usuarios = User.objects.all()
    usuarios_lista = list(usuarios)
    grupos_por_usuario, fichas = _relaciones_usuarios(usuarios_lista)
    conflictos = []
    for usuario in usuarios_lista:
        grupos = grupos_por_usuario.get(usuario.pk, set())
        roles = grupos.intersection((*PERFILES_DEFINITIVOS, *ROLES_ANTIGUOS, 'Trabajador'))
        tiene_ficha = usuario.pk in fichas
        if not usuario.is_superuser and (len(roles) != 1 or (usuario.is_active and not tiene_ficha and _rol_lote(usuario, grupos) in ('Cosechero', 'Planillero'))):
            conflictos.append(usuario.pk)
    datos = {
        'total_cuentas': usuarios.count(),
        'cuentas_activas': usuarios.filter(is_active=True).count(),
        'cuentas_inactivas': usuarios.filter(is_active=False).count(),
        'cuentas_conflicto': len(conflictos),
        'perfiles': PERFILES_DEFINITIVOS,
        'pagina_usuarios': reverse('administrador_usuarios'),
    }
    datos.update(extra)
    return datos


@roles_requeridos(ADMINISTRADOR)
@require_GET
def lista_usuarios(request):
    queryset = User.objects.all().order_by('username', 'pk')
    buscar = request.GET.get('buscar', '').strip()[:120]
    perfil = request.GET.get('perfil', '').strip()
    estado = request.GET.get('estado', '').strip()
    vinculacion = request.GET.get('vinculacion', '').strip()
    conflicto = request.GET.get('conflicto', '').strip()
    if buscar:
        user_ids_rut = list(Trabajador.objects.filter(rut__icontains=buscar, usuario_id__isnull=False).values_list('usuario_id', flat=True))
        queryset = queryset.filter(Q(username__icontains=buscar) | Q(first_name__icontains=buscar) | Q(last_name__icontains=buscar) | Q(pk__in=user_ids_rut))
    if perfil in (*PERFILES_DEFINITIVOS, *ROLES_ANTIGUOS, 'Sin rol'):
        if perfil == 'Sin rol':
            queryset = queryset.exclude(pk__in=_usuarios_con_grupos())
        else:
            queryset = queryset.filter(pk__in=_usuarios_con_grupos((perfil,)))
    if estado == 'activo':
        queryset = queryset.filter(is_active=True)
    elif estado == 'inactivo':
        queryset = queryset.filter(is_active=False)
    if vinculacion == 'vinculado':
        queryset = queryset.filter(pk__in=list(Trabajador.objects.filter(usuario_id__isnull=False).values_list('usuario_id', flat=True)))
    elif vinculacion == 'sin_ficha':
        queryset = queryset.exclude(pk__in=list(Trabajador.objects.filter(usuario_id__isnull=False).values_list('usuario_id', flat=True)))
    if conflicto == 'si':
        agrupados = _usuarios_con_grupos()
        sin_grupo = set(User.objects.exclude(pk__in=agrupados).values_list('pk', flat=True))
        queryset = queryset.filter(pk__in=sin_grupo | _usuarios_con_grupos(ROLES_ANTIGUOS))
    pagina = Paginator(queryset, 50).get_page(request.GET.get('page'))
    grupos_por_usuario, _ = _relaciones_usuarios(list(pagina))
    filas = []
    for usuario in pagina:
        grupos = sorted(grupos_por_usuario.get(usuario.pk, set()))
        rol = _rol_lote(usuario, grupos)
        filas.append({'usuario': usuario, 'rol': rol, 'grupos': grupos, 'conflicto': not usuario.is_superuser and (rol == 'Sin rol' or len(grupos) != 1)})
    return render(request, 'pagina/administrador_usuarios.html', _consola_contexto(request, pagina=pagina, filas=filas, filtros=request.GET))


@roles_requeridos(ADMINISTRADOR)
@require_GET
def crear_usuario(request):
    return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=AdministradorCuentaForm(), titulo='Crear cuenta'))


@roles_requeridos(ADMINISTRADOR)
@require_POST
def guardar_usuario(request):
    formulario = AdministradorCuentaForm(request.POST, actor=request.user)
    if not formulario.is_valid():
        return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=formulario, titulo='Crear cuenta'), status=400)
    with transaction.atomic():
        usuario = formulario.save()
        trabajador = formulario.cleaned_data.get('trabajador')
        if trabajador:
            trabajador.usuario = usuario
            trabajador.save(update_fields=['usuario'])
        asignar_rol(usuario, formulario.cleaned_data['perfil'], actor=request.user)
        registrar_accion_segura(request.user, 'cuenta_crear', 'usuarios', usuario, nuevos={
            'username': usuario.username, 'perfil': formulario.cleaned_data['perfil'],
            'trabajador_id': str(formulario.cleaned_data['trabajador'].pk) if formulario.cleaned_data.get('trabajador') else '',
            'motivo': formulario.cleaned_data['motivo'],
        })
    return redirect('administrador_usuario_detalle', pk=usuario.pk)


@roles_requeridos(ADMINISTRADOR)
@require_GET
def detalle_usuario(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    _relaciones_usuarios([usuario])
    permisos = sorted(f'{perm.content_type.app_label}.{perm.codename}' for grupo in usuario.groups.all() for perm in grupo.permissions.select_related('content_type'))
    historial = usuario.auditoriaacciones_set.none() if hasattr(usuario, 'auditoriaacciones_set') else []
    historial = []
    from .models import AuditoriaAccion
    historial = AuditoriaAccion.objects.filter(usuario=usuario, modulo='usuarios').order_by('-fecha', '-pk')[:50]
    return render(request, 'pagina/administrador_usuario_detalle.html', _consola_contexto(request, usuario=usuario, rol=obtener_rol(usuario), permisos=permisos, historial=historial))


@roles_requeridos(ADMINISTRADOR)
@require_GET
def editar_usuario(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=AdministradorCuentaEdicionForm(instance=usuario), titulo='Editar cuenta', usuario=usuario))


@roles_requeridos(ADMINISTRADOR)
@require_POST
def guardar_edicion_usuario(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    anterior = {'first_name': usuario.first_name, 'last_name': usuario.last_name, 'email': usuario.email}
    formulario = AdministradorCuentaEdicionForm(request.POST, instance=usuario)
    if not formulario.is_valid():
        return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=formulario, titulo='Editar cuenta', usuario=usuario), status=400)
    with transaction.atomic():
        formulario.save()
        registrar_accion_segura(request.user, 'cuenta_editar', 'usuarios', usuario, anteriores=anterior, nuevos={**{clave: formulario.cleaned_data[clave] for clave in ('first_name', 'last_name', 'email')}, 'motivo': formulario.cleaned_data['motivo']})
    return redirect('administrador_usuario_detalle', pk=usuario.pk)


@roles_requeridos(ADMINISTRADOR)
@require_GET
def cambiar_perfil(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk or obtener_rol(usuario) == ADMINISTRADOR:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=AdministradorPerfilForm(instance=usuario), titulo='Cambiar perfil', usuario=usuario, rol_actual=obtener_rol(usuario)))


@roles_requeridos(ADMINISTRADOR)
@require_POST
def guardar_perfil(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk or obtener_rol(usuario) == ADMINISTRADOR:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    formulario = AdministradorPerfilForm(request.POST, instance=usuario)
    if not formulario.is_valid():
        return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=formulario, titulo='Cambiar perfil', usuario=usuario, rol_actual=obtener_rol(usuario)), status=400)
    anterior = obtener_rol(usuario)
    with transaction.atomic():
        asignar_rol(usuario, formulario.cleaned_data['perfil'], actor=request.user)
        invalidar_sesiones_usuario(usuario)
        registrar_accion_segura(request.user, 'perfil_cambiar', 'usuarios', usuario, anteriores={'perfil': anterior}, nuevos={'perfil': formulario.cleaned_data['perfil'], 'motivo': formulario.cleaned_data['motivo']})
    return redirect('administrador_usuario_detalle', pk=usuario.pk)


@roles_requeridos(ADMINISTRADOR)
@require_GET
def cambiar_estado(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk or obtener_rol(usuario) == ADMINISTRADOR:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=AdministradorEstadoCuentaForm(instance=usuario), titulo='Cambiar estado', usuario=usuario))


@roles_requeridos(ADMINISTRADOR)
@require_POST
def guardar_estado(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk or obtener_rol(usuario) == ADMINISTRADOR:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    formulario = AdministradorEstadoCuentaForm(request.POST, instance=usuario)
    if not formulario.is_valid():
        return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=formulario, titulo='Cambiar estado', usuario=usuario), status=400)
    anterior = usuario.is_active
    with transaction.atomic():
        usuario.is_active = formulario.cleaned_data['activo']
        usuario.save(update_fields=['is_active'])
        invalidar_sesiones_usuario(usuario)
        registrar_accion_segura(request.user, 'cuenta_estado', 'usuarios', usuario, anteriores={'activo': anterior}, nuevos={'activo': usuario.is_active, 'motivo': formulario.cleaned_data['motivo']})
    return redirect('administrador_usuario_detalle', pk=usuario.pk)


@roles_requeridos(ADMINISTRADOR)
@require_GET
def cambiar_password(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk or obtener_rol(usuario) == ADMINISTRADOR:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=AdministradorPasswordForm(user=usuario), titulo='Restablecer contraseña', usuario=usuario))


@roles_requeridos(ADMINISTRADOR)
@require_POST
def guardar_password(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.is_superuser or usuario.pk == request.user.pk or obtener_rol(usuario) == ADMINISTRADOR:
        raise PermissionDenied('La cuenta está protegida en este flujo.')
    formulario = AdministradorPasswordForm(user=usuario, data=request.POST)
    if not formulario.is_valid():
        return render(request, 'pagina/administrador_usuario_form.html', _consola_contexto(request, formulario=formulario, titulo='Restablecer contraseña', usuario=usuario), status=400)
    with transaction.atomic():
        formulario.save()
        invalidar_sesiones_usuario(usuario)
        registrar_accion_segura(request.user, 'cuenta_password', 'usuarios', usuario, nuevos={'motivo': formulario.cleaned_data['motivo']})
    return redirect('administrador_usuario_detalle', pk=usuario.pk)
