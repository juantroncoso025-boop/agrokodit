from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin, GroupAdmin
from django.contrib.auth.models import User, Group

from .roles import ADMINISTRADOR, GERENCIA, JEFE_CUADRILLA, TRABAJADOR, PLANILLERO, RECURSOS_HUMANOS, asignar_rol, obtener_rol
from .forms import AutenticacionAdminRutForm, CrearUsuarioRutForm, EditarUsuarioRutForm

admin.site.site_header = 'Administración de AgroKODIT'
admin.site.site_title = 'AgroKODIT'
admin.site.index_title = 'Usuarios y roles'
admin.site.login_form = AutenticacionAdminRutForm


def aplicar_rol(modeladmin, request, queryset, rol):
    if obtener_rol(request.user) != ADMINISTRADOR:
        modeladmin.message_user(request, 'Solo un administrador puede asignar roles.', messages.ERROR)
        return
    if rol == ADMINISTRADOR and not request.user.is_superuser:
        modeladmin.message_user(request, 'La creación de Administradores requiere aprovisionamiento privilegiado.', messages.ERROR)
        return
    actualizados = 0
    for usuario in queryset:
        if usuario.pk == request.user.pk and rol != ADMINISTRADOR:
            modeladmin.message_user(request, 'No puedes quitarte tu propio acceso de administrador.', messages.WARNING)
            continue
        if usuario.is_superuser and rol != ADMINISTRADOR:
            modeladmin.message_user(request, f'{usuario.username} es superusuario y conserva el rol Administrador.', messages.WARNING)
            continue
        asignar_rol(usuario, rol, actor=request.user)
        modeladmin.log_change(request, usuario, f'Rol asignado: {rol}')
        actualizados += 1
    modeladmin.message_user(request, f'Rol {rol} asignado a {actualizados} usuario(s).', messages.SUCCESS)


@admin.action(description='Asignar rol: Administrador', permissions=['change'])
def hacer_administrador(modeladmin, request, queryset):
    aplicar_rol(modeladmin, request, queryset, ADMINISTRADOR)


@admin.action(description='Asignar rol: Supervisor / Capataz', permissions=['change'])
def hacer_jefe(modeladmin, request, queryset):
    aplicar_rol(modeladmin, request, queryset, JEFE_CUADRILLA)


@admin.action(description='Asignar rol: Cosechero', permissions=['change'])
def hacer_trabajador(modeladmin, request, queryset):
    aplicar_rol(modeladmin, request, queryset, TRABAJADOR)


@admin.action(description='Asignar rol: Planillero', permissions=['change'])
def hacer_planillero(modeladmin, request, queryset):
    aplicar_rol(modeladmin, request, queryset, PLANILLERO)


@admin.action(description='Asignar rol: Recursos Humanos', permissions=['change'])
def hacer_recursos_humanos(modeladmin, request, queryset):
    aplicar_rol(modeladmin, request, queryset, RECURSOS_HUMANOS)


@admin.action(description='Asignar rol: Gerencia', permissions=['change'])
def hacer_gerencia(modeladmin, request, queryset):
    aplicar_rol(modeladmin, request, queryset, GERENCIA)


class SoloAdministradorMixin:
    def has_module_permission(self, request):
        return obtener_rol(request.user) == ADMINISTRADOR and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return obtener_rol(request.user) == ADMINISTRADOR and super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        return obtener_rol(request.user) == ADMINISTRADOR and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return obtener_rol(request.user) == ADMINISTRADOR and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return obtener_rol(request.user) == ADMINISTRADOR and super().has_delete_permission(request, obj)


class UsuarioAgroAdmin(SoloAdministradorMixin, UserAdmin):
    add_fieldsets = ((None, {'classes': ('wide',), 'fields': ('username', 'password1', 'password2')}),)
    form = EditarUsuarioRutForm
    add_form = CrearUsuarioRutForm
    list_display = ('rut_usuario', 'first_name', 'last_name', 'email', 'rol_agrokodit', 'is_active', 'is_staff')
    list_display_links = ('rut_usuario',)
    list_filter = ('groups', 'is_active', 'is_staff')
    search_fields = ('username', 'first_name', 'last_name', 'email')
    actions = (hacer_administrador, hacer_jefe, hacer_trabajador, hacer_planillero, hacer_recursos_humanos, hacer_gerencia)

    def get_form(self, request, obj=None, **kwargs):
        formulario = super().get_form(request, obj, **kwargs)
        if not request.user.is_superuser:
            for campo in ('groups', 'user_permissions', 'is_staff', 'is_superuser'):
                formulario.base_fields.pop(campo, None)
        # La selección de grupos del formulario también es exclusiva del administrador.
        if 'groups' in formulario.base_fields:
            formulario.base_fields['groups'].help_text = 'Asigna un único rol de AgroKODIT o usa las acciones de la lista de usuarios.'
        return formulario

    def has_change_permission(self, request, obj=None):
        if obj is not None and (obj.is_superuser or obj.pk == request.user.pk) and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='RUT', ordering='username')
    def rut_usuario(self, usuario):
        return usuario.username

    @admin.display(description='Rol AgroKODIT')
    def rol_agrokodit(self, usuario):
        return obtener_rol(usuario)


admin.site.unregister(User)
admin.site.register(User, UsuarioAgroAdmin)
class GrupoAgroAdmin(SoloAdministradorMixin, GroupAdmin):
    pass


admin.site.unregister(Group)
admin.site.register(Group, GrupoAgroAdmin)
