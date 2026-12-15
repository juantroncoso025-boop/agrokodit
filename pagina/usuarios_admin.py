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
from .roles import (ADMINISTRADOR, PERFILES_DEFINITIVOS, ROLES_ANTIGUOS,
                    asignar_rol, obtener_rol, roles_requeridos)
from .transacciones import transaction

User = get_user_model()


def invalidar_sesiones_usuario(usuario):
    """Invalida sesiones web del usuario sin afectar operaciones offline."""
    for sesion in Session.objects.filter(expire_date__gt=timezone.now()):
        if str(sesion.get_decoded().get('_auth_user_id')) == str(usuario.pk):
            sesion.delete()


def _consola_contexto(request, **extra):
    usuarios = User.objects.all()
    conflictos = []
    for usuario in usuarios.select_related('ficha_trabajador').prefetch_related('groups'):
        grupos = {grupo.name for grupo in usuario.groups.all()}
        roles = grupos.intersection((*PERFILES_DEFINITIVOS, *ROLES_ANTIGUOS, 'Trabajador'))
        tiene_ficha = Trabajador.objects.filter(usuario_id=usuario.pk).exists()
        if not usuario.is_superuser and (len(roles) != 1 or (usuario.is_active and not tiene_ficha and obtener_rol(usuario) in ('Cosechero', 'Planillero'))):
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
    queryset = User.objects.select_related('ficha_trabajador').prefetch_related('groups').order_by('username', 'pk')
    buscar = request.GET.get('buscar', '').strip()[:120]
    perfil = request.GET.get('perfil', '').strip()
    estado = request.GET.get('estado', '').strip()
    vinculacion = request.GET.get('vinculacion', '').strip()
    conflicto = request.GET.get('conflicto', '').strip()
    if buscar:
        queryset = queryset.filter(Q(username__icontains=buscar) | Q(first_name__icontains=buscar) | Q(last_name__icontains=buscar) | Q(ficha_trabajador__rut__icontains=buscar))
    if perfil in (*PERFILES_DEFINITIVOS, *ROLES_ANTIGUOS, 'Sin rol'):
        if perfil == 'Sin rol':
            queryset = queryset.filter(groups__isnull=True)
        else:
            queryset = queryset.filter(groups__name=perfil)
    if estado == 'activo':
        queryset = queryset.filter(is_active=True)
    elif estado == 'inactivo':
        queryset = queryset.filter(is_active=False)
    if vinculacion == 'vinculado':
        queryset = queryset.filter(ficha_trabajador__isnull=False)
    elif vinculacion == 'sin_ficha':
        queryset = queryset.filter(ficha_trabajador__isnull=True)
    if conflicto == 'si':
        queryset = queryset.filter(Q(groups__isnull=True) | Q(groups__name__in=ROLES_ANTIGUOS)).distinct()
    pagina = Paginator(queryset.distinct(), 50).get_page(request.GET.get('page'))
    filas = []
    for usuario in pagina:
        grupos = list(usuario.groups.values_list('name', flat=True))
        rol = obtener_rol(usuario)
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
    usuario = get_object_or_404(User.objects.select_related('ficha_trabajador').prefetch_related('groups'), pk=pk)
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
