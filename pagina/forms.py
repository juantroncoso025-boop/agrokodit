import importlib.metadata
import logging
import platform
import sys
from urllib.parse import urlsplit

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, SetPasswordForm, UserChangeForm, UserCreationForm
from django.core.exceptions import ValidationError

from .rut import normalizar_rut
from .models import Asistencia, Cosecha, Cuadrilla, Huerto, Planilla, Trabajador, VariedadManzana
from .roles import (ADMINISTRADOR, GERENCIA, COSECHERO, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS,
                    SUPERVISOR, SUPERVISOR_CAMPO, obtener_rol, puede)
from .acceso import exigir_edicion, puede_asignar_rol_laboral, puede_registrar_cosecha_qr, trabajadores_cosecha_visibles, trabajadores_visibles
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone
from decimal import Decimal
from .identificadores import de_base
from .nombres import CAMPOS_NOMBRE


auth_logger = logging.getLogger('pagina.auth')


def _package_version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return 'no instalado'


def _login_configuration_ok():
    from django.conf import settings
    from django.db import connection

    database = settings.DATABASES.get('default', {})
    host = urlsplit(str(database.get('HOST', ''))).hostname
    return {
        'database_public': database.get('NAME') == 'agrokodit_public_demo',
        'atlas_host_expected': host == 'cluster0.0iog1wk.mongodb.net',
        'connection_vendor': connection.vendor,
        'backend_count': len(getattr(settings, 'AUTHENTICATION_BACKENDS', ())),
        'django': _package_version('Django'),
        'mongo_backend': _package_version('django-mongodb-backend'),
        'pymongo': _package_version('pymongo'),
        'python': platform.python_version(),
        'hashers': len(getattr(settings, 'PASSWORD_HASHERS', ())),
        'implementation': sys.implementation.name,
    }


class AdministradorPanelForm(forms.Form):
    periodo = forms.ChoiceField(
        choices=(('dia', 'Día'), ('semana', 'Últimos 7 días'), ('mes', 'Mes actual'), ('personalizado', 'Intervalo personalizado')),
        required=False, initial='dia',
    )
    fecha = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    huerto = forms.ModelChoiceField(required=False, queryset=Huerto.objects.filter(activo=True).order_by('nombre'))
    cuadrilla = forms.ModelChoiceField(required=False, queryset=Cuadrilla.objects.filter(activo=True).select_related('huerto').order_by('nombre'))
    planillera = forms.ModelChoiceField(
        required=False,
        queryset=get_user_model().objects.filter(is_active=True, groups__name=PLANILLERO).distinct().order_by('username'),
    )

    def clean(self):
        datos = super().clean()
        if datos.get('periodo') == 'personalizado':
            if not datos.get('desde') or not datos.get('hasta'):
                raise ValidationError('El intervalo personalizado requiere fecha desde y hasta.')
            if datos['desde'] > datos['hasta']:
                raise ValidationError('La fecha desde no puede ser posterior a hasta.')
        return datos


class RutInput(forms.TextInput):
    class Media:
        js = ('cartelera/js/rut.js',)


class CampoRut(forms.CharField):
    def __init__(self, *args, permitir_admin=False, **kwargs):
        self.permitir_admin = permitir_admin
        kwargs.setdefault('label', 'RUT')
        kwargs.setdefault('max_length', 12)
        kwargs.setdefault('error_messages', {'unique': 'Ya existe una cuenta con este RUT.'})
        kwargs.setdefault('help_text', 'RUT sin puntos y con guion. Ejemplo: 12345678-5. El guion se agrega automáticamente.')
        kwargs.setdefault('widget', RutInput(attrs={
            'placeholder': '12345678-5', 'autocomplete': 'username',
            'autocapitalize': 'characters', 'spellcheck': 'false',
            'data-rut': '', 'data-permitir-admin': 'true' if permitir_admin else 'false',
        }))
        super().__init__(*args, **kwargs)

    def clean(self, valor):
        valor = super().clean(valor)
        if self.permitir_admin and valor == 'admin':
            return valor
        return normalizar_rut(valor)


class AutenticacionRutForm(AuthenticationForm):
    username = CampoRut(permitir_admin=True, help_text='')
    error_messages = {
        'invalid_login': 'El RUT o la contraseña no son correctos.',
        'inactive': 'Esta cuenta está inactiva.',
    }

    def clean(self):
        raw_username = self.data.get(self.add_prefix('username'), '')
        try:
            normalized = normalizar_rut(raw_username) if raw_username != 'admin' else raw_username
            exists = get_user_model().objects.filter(username=normalized).first()
            configuration = _login_configuration_ok()
            auth_logger.info(
                'login_stage=pre_authentication rut_normalization=OK user_exists=%s user_active=%s '
                'password_received=%s password_outer_whitespace=%s '
                'database_public=%s atlas_host_expected=%s connection_vendor=%s '
                'backend_count=%s hashers=%s django=%s mongo_backend=%s pymongo=%s python=%s implementation=%s',
                exists is not None,
                bool(exists and exists.is_active),
                bool(self.data.get(self.add_prefix('password'))),
                self.data.get(self.add_prefix('password'), '') != self.data.get(self.add_prefix('password'), '').strip(),
                configuration['database_public'],
                configuration['atlas_host_expected'],
                configuration['connection_vendor'],
                configuration['backend_count'],
                configuration['hashers'],
                configuration['django'],
                configuration['mongo_backend'],
                configuration['pymongo'],
                configuration['python'],
                configuration['implementation'],
            )
            from django.contrib.auth.hashers import check_password as verify_password
            hash_ok = bool(exists and verify_password(self.data.get(self.add_prefix('password'), ''), exists.password))
            auth_logger.info('login_stage=check_password result=%s', 'OK' if hash_ok else 'FAIL')
        except Exception:
            auth_logger.info('login_stage=pre_authentication rut_normalization=FAIL')
        try:
            cleaned = super().clean()
        except ValidationError:
            auth_logger.info('login_stage=authentication result=FAIL form_validation=FAIL')
            raise
        authenticated = getattr(self, 'user_cache', None)
        auth_logger.info(
            'login_stage=authentication result=%s form_validation=OK',
            'OK' if authenticated is not None else 'FAIL',
        )
        return cleaned


class AutenticacionAdminRutForm(AdminAuthenticationForm):
    username = CampoRut(permitir_admin=True, help_text='')
    error_messages = {
        'invalid_login': 'Ingresa un RUT y una contraseña válidos para una cuenta con acceso a la administración.',
        'inactive': 'Esta cuenta está inactiva.',
    }


class RecuperarContrasenaForm(PasswordResetForm):
    email = forms.EmailField(
        label='Correo electrónico', max_length=254,
        widget=forms.EmailInput(attrs={'autocomplete': 'email', 'autofocus': True}),
    )


class NuevaContrasenaForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_password1'].label = 'Contraseña nueva'
        self.fields['new_password2'].label = 'Confirmar contraseña'


class CrearUsuarioRutForm(UserCreationForm):
    username = CampoRut()


class EditarUsuarioRutForm(UserChangeForm):
    username = CampoRut(permitir_admin=True)

    def clean_username(self):
        valor = self.cleaned_data['username']
        # Solo la cuenta admin que ya existe conserva su identificador anterior.
        if valor == 'admin' and not (self.instance.pk and self.instance.username == 'admin'):
            raise ValidationError('Las cuentas nuevas deben identificarse con un RUT válido.')
        return valor


class AdministradorCuentaForm(UserCreationForm):
    """Alta ordinaria: nunca expone grupos, staff, superusuario ni permisos."""
    username = CampoRut()
    perfil = forms.ChoiceField(choices=((COSECHERO, COSECHERO), (PLANILLERO, PLANILLERO), (RECURSOS_HUMANOS, RECURSOS_HUMANOS), (JEFE_CUADRILLA, JEFE_CUADRILLA), (GERENCIA, GERENCIA)))
    trabajador = forms.ModelChoiceField(queryset=Trabajador.objects.filter(usuario__isnull=True, activo=True).order_by('primer_apellido', 'primer_nombre'), required=False)
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 3}), label='Motivo')

    class Meta:
        model = get_user_model()
        fields = ('username', 'first_name', 'last_name', 'email')

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor

    def clean(self):
        datos = super().clean()
        perfil = datos.get('perfil')
        trabajador = datos.get('trabajador')
        username = datos.get('username')
        if perfil == ADMINISTRADOR:
            self.add_error('perfil', 'La creación de Administradores requiere aprovisionamiento privilegiado.')
        if perfil == COSECHERO and not trabajador:
            self.add_error('trabajador', 'Un Cosechero debe vincularse explícitamente a una ficha.')
        if trabajador and username and trabajador.rut != username:
            self.add_error('trabajador', 'La ficha seleccionada no coincide exactamente con el RUT normalizado.')
        return datos


class AdministradorCuentaEdicionForm(forms.ModelForm):
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 3}), label='Motivo')

    class Meta:
        model = get_user_model()
        fields = ('first_name', 'last_name', 'email')


class AdministradorPerfilForm(forms.Form):
    perfil = forms.ChoiceField(choices=((COSECHERO, COSECHERO), (PLANILLERO, PLANILLERO), (RECURSOS_HUMANOS, RECURSOS_HUMANOS), (JEFE_CUADRILLA, JEFE_CUADRILLA), (GERENCIA, GERENCIA)))
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 3}), label='Motivo')

    def __init__(self, *args, instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance = instance
        if instance:
            self.fields['perfil'].initial = obtener_rol(instance)


class AdministradorEstadoCuentaForm(forms.ModelForm):
    activo = forms.BooleanField(required=False, label='Cuenta activa')
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 3}), label='Motivo')

    class Meta:
        model = get_user_model()
        fields = ()

    def __init__(self, *args, instance=None, **kwargs):
        super().__init__(*args, instance=instance, **kwargs)
        self.fields['activo'].initial = instance.is_active if instance else True


class AdministradorPasswordForm(SetPasswordForm):
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 3}), label='Motivo')


class FormularioOperativo(forms.ModelForm):
    def __init__(self, *args, actor, **kwargs):
        datos = args[0] if args else kwargs.get('data')
        if datos is not None:
            datos = datos.copy()
            for campo in ('usuario', 'supervisor', 'trabajador', 'planilla', 'variedad'):
                if datos.get(campo) not in (None, ''):
                    try:
                        datos[campo] = str(de_base(datos[campo]))
                    except (ValueError, TypeError):
                        pass  # ModelChoiceField informará el error del campo.
            if args:
                args = (datos, *args[1:])
            else:
                kwargs['data'] = datos
        super().__init__(*args, **kwargs)
        self.actor = actor
        accion = 'change' if self.instance.pk else 'add'
        if not puede(actor, f'pagina.{accion}_{self._meta.model._meta.model_name}'):
            raise PermissionDenied
        if self.instance.pk:
            exigir_edicion(actor, self.instance)


class TrabajadorForm(FormularioOperativo):
    rut = CampoRut()
    es_trabajador = True
    campos_nombre = CAMPOS_NOMBRE

    class Meta:
        model = Trabajador
        fields = ('rut', *CAMPOS_NOMBRE, 'telefono', 'rol_laboral', 'email', 'fecha_ingreso', 'activo', 'usuario', 'supervisor', 'huerto_asignado', 'planillera')
        widgets = {
            'primer_nombre': forms.TextInput(attrs={'autocomplete': 'given-name'}),
            'segundo_nombre': forms.TextInput(attrs={'autocomplete': 'additional-name'}),
            'primer_apellido': forms.TextInput(attrs={'autocomplete': 'family-name'}),
            'fecha_ingreso': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }
        help_texts = {'segundo_nombre': 'Opcional.', 'segundo_apellido': 'Opcional.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo_rol = self.fields['rol_laboral']
        campo_rol.disabled = not puede_asignar_rol_laboral(self.actor, self.instance)
        campo_rol.required = not campo_rol.disabled
        campo_rol.help_text = 'Cargo laboral. No otorga permisos de acceso al sistema.'
        if campo_rol.disabled:
            campo_rol.help_text += ' Solo otro administrador autorizado puede asignarlo o modificarlo.'
        User = get_user_model()
        if obtener_rol(self.actor) in (ADMINISTRADOR, RECURSOS_HUMANOS):
            self.fields['planillera'].queryset = User.objects.filter(is_active=True, groups__name=PLANILLERO)
            self.fields['planillera'].help_text = 'Responsable de producción del cosechero; no cambia su jefe de cuadrilla.'
        else:
            self.fields.pop('planillera')
        self.fields['usuario'].queryset = User.objects.filter(is_active=True, is_superuser=False, groups__name__in=['Cosechero', 'Trabajador']).distinct()
        self.fields['supervisor'].queryset = User.objects.filter(is_active=True, is_superuser=False, groups__name__in=['Supervisor', 'Jefe de cuadrilla']).distinct()
        self.fields['usuario'].help_text = 'Opcional. Debe ser una cuenta Cosechero con el mismo RUT.'

    def clean(self):
        datos = super().clean()
        if 'rol_laboral' in self.changed_data and (
            datos.get('rut') == self.actor.get_username()
            or datos.get('usuario') == self.actor
        ):
            self.add_error('rol_laboral', 'No puedes asignarte ni cambiar tu propio rol laboral.')
        return datos


class FiltroTrabajadorForm(forms.Form):
    buscar = forms.CharField(
        label='Buscar trabajadores', required=False, max_length=200,
        widget=forms.TextInput(attrs={'type': 'search', 'placeholder': 'Nombres, apellidos o RUT…'}),
    )
    rol_laboral = forms.ChoiceField(
        label='Rol del trabajador', required=False,
        choices=[('', 'Todos los roles'), *Trabajador.RolLaboral.choices, ('sin_asignar', 'Sin asignar')],
    )


class FiltroTrabajadorRHForm(forms.Form):
    """Filtros completos de trabajadores para el panel de Recursos Humanos."""

    buscar = forms.CharField(
        label='Buscar trabajadores', required=False, max_length=200,
        widget=forms.TextInput(attrs={'type': 'search', 'placeholder': 'Nombres, apellidos o RUT…'}),
    )
    rol_laboral = forms.ChoiceField(
        label='Rol laboral', required=False,
        choices=[('', 'Todos los roles'), *Trabajador.RolLaboral.choices, ('sin_asignar', 'Sin asignar')],
    )
    estado = forms.ChoiceField(
        label='Estado', required=False,
        choices=(('', 'Todos'), ('activo', 'Activo'), ('inactivo', 'Inactivo')),
    )
    huerto = forms.CharField(label='Huerto', required=False, max_length=120)
    supervisor = forms.ModelChoiceField(label='Supervisor / cuadrilla', required=False,
                                        queryset=get_user_model().objects.none())
    planillera = forms.ModelChoiceField(label='Planillera', required=False,
                                        queryset=get_user_model().objects.none())

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['supervisor'].queryset = get_user_model().objects.filter(
            is_active=True, is_superuser=False,
            groups__name__in=(SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA),
        ).distinct().order_by('first_name', 'last_name', 'username')
        self.fields['planillera'].queryset = get_user_model().objects.filter(
            is_active=True, groups__name=PLANILLERO,
        ).distinct().order_by('first_name', 'last_name', 'username')


class AsistenciaForm(FormularioOperativo):
    class Meta:
        model = Asistencia
        fields = ('trabajador', 'fecha', 'estado', 'entrada', 'salida', 'observaciones')
        widgets = {
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'entrada': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'salida': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        visibles = trabajadores_visibles(self.actor)
        self.fields['trabajador'].queryset = visibles.filter(Q(activo=True) | Q(pk=self.instance.trabajador_id))


class MarcarAsistenciaPlanillaForm(forms.Form):
    estado = forms.ChoiceField(
        choices=[estado for estado in Asistencia.ESTADOS if estado[0] != 'permiso'],
    )


class CorreccionEntregaPlanilleroForm(forms.Form):
    cajas = forms.IntegerField(min_value=0, label='Cajas')
    bins = forms.IntegerField(min_value=0, label='Bines')
    kilos = forms.DecimalField(min_value=Decimal('0'), max_digits=10, decimal_places=2, label='Kilos')
    motivo = forms.CharField(min_length=5, max_length=500, label='Motivo de la corrección',
                             widget=forms.Textarea(attrs={'rows': 3}))

    def clean(self):
        datos = super().clean()
        if not any((datos.get('cajas') or 0, datos.get('bins') or 0, datos.get('kilos') or Decimal('0'))):
            raise ValidationError('La entrega corregida debe conservar una cantidad positiva.')
        return datos


class PlanillaForm(FormularioOperativo):
    class Meta:
        model = Planilla
        fields = ('fecha', 'cuartel', 'huerto', 'trabajadores', 'observaciones', 'cerrada')
        widgets = {
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajadores'].queryset = trabajadores_visibles(self.actor)
        self.fields['trabajadores'].help_text = 'La asociación no crea asistencias ni cosechas automáticamente.'
        if obtener_rol(self.actor) != ADMINISTRADOR:
            self.fields.pop('cerrada')


class CosechaForm(FormularioOperativo):
    es_cosecha = True

    class Meta:
        model = Cosecha
        fields = ('trabajador', 'planilla', 'predio', 'huerto', 'variedad', 'fruta', 'cajas', 'bins', 'kilos', 'unidad_pago', 'tarifa', 'observaciones')
        widgets = {
            'observaciones': forms.Textarea(attrs={'rows': 3}),
            'fruta': forms.TextInput(attrs={'placeholder': 'Ej.: manzana, cereza, uva'}),
            'tarifa': forms.NumberInput(attrs={'min': '0', 'step': '0.01'}),
        }
        help_texts = {'tarifa': 'Tarifa laboral independiente del valor de la producción. Déjala vacía si no está definida.',
                      'variedad': 'El precio por kilo de esta variedad determina el valor de producción, no el sueldo.',
                      'fruta': 'Para otros productos o registros antiguos. Si eliges una variedad, se guardará su nombre.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(self.actor).filter(activo=True)
        self.fields['planilla'].queryset = Planilla.objects.filter(cerrada=False)
        if self.instance.pk:
            self.fields['variedad'].disabled = True
        if obtener_rol(self.actor) != ADMINISTRADOR:
            self.fields['tarifa'].disabled = True
            self.fields['tarifa'].help_text = 'La tarifa laboral solo puede modificarla el administrador. Es independiente del precio de producción.'
            if self.instance.pk and self.instance.tarifa is not None:
                self.fields['fruta'].disabled = True
                self.fields['unidad_pago'].disabled = True

    def clean_unidad_pago(self):
        return self.cleaned_data['unidad_pago'] or Cosecha.UnidadPago.KILOS

    def clean(self):
        datos = super().clean()
        if datos.get('variedad'):
            datos['fruta'] = datos['variedad'].nombre
        return datos


class CosechaQRForm(forms.ModelForm):
    """Captura autorizada por QR sin conceder edición general al supervisor."""

    fecha = forms.DateField(label='Fecha de cosecha', initial=timezone.localdate,
                           widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    cuartel = forms.CharField(label='Cuartel', max_length=120)
    variedad = forms.ModelChoiceField(label='Variedad de manzana', queryset=VariedadManzana.objects.none(),
                                     empty_label='Selecciona una variedad')
    kilos = forms.DecimalField(label='Kilos cosechados', max_digits=10, decimal_places=2,
                              min_value=Decimal('0.01'), widget=forms.NumberInput(attrs={'min': '0.01', 'step': '0.01'}))

    class Meta(CosechaForm.Meta):
        fields = ('fecha', 'predio', 'huerto', 'cuartel', 'variedad', 'kilos', 'observaciones')

    def __init__(self, *args, actor, **kwargs):
        if not puede_registrar_cosecha_qr(actor):
            raise PermissionDenied
        super().__init__(*args, **kwargs)
        self.fields['predio'].required = True
        self.fields['huerto'].required = True
        self.fields['variedad'].queryset = VariedadManzana.objects.all()

    def clean_fecha(self):
        fecha = self.cleaned_data['fecha']
        if fecha > timezone.localdate():
            raise ValidationError('La fecha de cosecha no puede ser futura.')
        return fecha


class FiltroReporteForm(forms.Form):
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    trabajador = forms.ModelChoiceField(queryset=Trabajador.objects.none(), required=False)

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(actor)

    def clean(self):
        datos = super().clean()
        if datos.get('desde') and datos.get('hasta') and datos['desde'] > datos['hasta']:
            raise ValidationError('La fecha inicial debe ser anterior o igual a la final.')
        return datos


class FiltroGananciasForm(FiltroReporteForm):
    fruta = forms.CharField(label='Fruta', required=False, max_length=100)


class FiltroCosechasForm(FiltroReporteForm):
    variedad = forms.ModelChoiceField(queryset=VariedadManzana.objects.all(), required=False)
    predio = forms.CharField(label='Predio', required=False, max_length=120)
    huerto = forms.CharField(label='Huerto', required=False, max_length=120)
    cuartel = forms.CharField(label='Cuartel', required=False, max_length=120)
    cuadrilla = forms.ModelChoiceField(label='Cuadrilla (responsable asignado)',
                                      queryset=get_user_model().objects.none(), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_cosecha_visibles(kwargs['actor'])
        responsables = self.fields['trabajador'].queryset.exclude(supervisor__isnull=True).values_list('supervisor_id', flat=True)
        self.fields['cuadrilla'].queryset = get_user_model().objects.filter(pk__in=responsables).order_by('first_name', 'username')
        self.fields['cuadrilla'].label_from_instance = lambda usuario: usuario.get_full_name() or usuario.get_username()


class FiltroAsistenciaForm(FiltroReporteForm):
    cuadrilla = forms.ModelChoiceField(label='Cuadrilla (responsable asignado)',
                                      queryset=get_user_model().objects.none(), required=False)
    estado = forms.ChoiceField(required=False, choices=[('', 'Todos los estados'), *Asistencia.ESTADOS])

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, actor=actor, **kwargs)
        responsables = trabajadores_visibles(actor).exclude(supervisor__isnull=True).values_list('supervisor_id', flat=True)
        self.fields['cuadrilla'].queryset = get_user_model().objects.filter(pk__in=responsables).order_by('username')
        self.fields['cuadrilla'].label_from_instance = lambda usuario: usuario.get_full_name() or usuario.username
