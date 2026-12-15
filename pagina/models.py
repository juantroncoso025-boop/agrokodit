from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.utils import timezone
import uuid
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from .rut import normalizar_rut
from .roles import ADMINISTRADOR, PLANILLERO
from .almacenamiento_privado import private_document_storage


class Huerto(models.Model):
    codigo = models.CharField(max_length=40, unique=True)
    nombre = models.CharField(max_length=120)
    ubicacion = models.CharField(max_length=240, blank=True, default='')
    descripcion = models.TextField(blank=True, default='', max_length=2000)
    activo = models.BooleanField(default=True)
    planilleras = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='huertos_asignados')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)
    actualizado_en = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ('nombre', 'codigo')
        permissions = [('gestionar_asignaciones', 'Gestionar asignaciones laborales')]

    def __str__(self):
        return f'{self.nombre} ({self.codigo})'

    def clean(self):
        self.codigo = self.codigo.strip().upper()
        self.nombre = self.nombre.strip()
        if not self.codigo:
            raise ValidationError({'codigo': 'Indica un código de huerto.'})
        if not self.nombre:
            raise ValidationError({'nombre': 'Indica un nombre de huerto.'})


class Cuadrilla(models.Model):
    codigo = models.CharField(max_length=40, unique=True)
    nombre = models.CharField(max_length=120)
    huerto = models.ForeignKey(Huerto, null=True, blank=True, on_delete=models.PROTECT, related_name='cuadrillas')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='cuadrillas_responsables')
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)
    actualizado_en = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ('nombre', 'codigo')

    def __str__(self):
        return f'{self.nombre} ({self.codigo})'

    def save(self, *args, **kwargs):
        # La fecha limita la responsabilidad histórica que se puede demostrar.
        # Nunca prolongar hacia atrás el período al guardar una edición.
        if not self._state.adding:
            self.actualizado_en = timezone.now()
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'actualizado_en'}
        return super().save(*args, **kwargs)

    def clean(self):
        self.codigo = self.codigo.strip().upper()
        self.nombre = self.nombre.strip()
        if not self.codigo:
            raise ValidationError({'codigo': 'Indica un código de cuadrilla.'})
        if not self.nombre:
            raise ValidationError({'nombre': 'Indica un nombre de cuadrilla.'})
        if self.responsable_id:
            from .roles import JEFE_CUADRILLA, SUPERVISOR, SUPERVISOR_CAMPO, obtener_rol
            if not self.responsable.is_active or obtener_rol(self.responsable) not in (SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA):
                raise ValidationError({'responsable': 'El responsable debe ser una cuenta activa autorizada.'})


class Trabajador(models.Model):
    class RolLaboral(models.TextChoices):
        COSECHADOR = 'cosechador', 'Cosechador'
        JEFE_CUADRILLA = 'jefe_cuadrilla', 'Jefe de cuadrilla'
        SUPERVISOR_CAMPO = 'supervisor_campo', 'Supervisor de campo'
        ENCARGADO_ASISTENCIA = 'encargado_asistencia', 'Encargado de asistencia'
        ENCARGADO_COSECHA = 'encargado_cosecha', 'Encargado de cosecha'
        ENCARGADO_PRODUCCION = 'encargado_produccion', 'Encargado de producción'
        PLANILLERO = 'planillero', PLANILLERO
        ENCARGADO_BODEGA = 'encargado_bodega', 'Encargado de bodega'
        OPERARIO_AGRICOLA = 'operario_agricola', 'Operario agrícola'
        ADMINISTRADOR = 'administrador', ADMINISTRADOR

    rut = models.CharField('RUT', max_length=10, unique=True)
    primer_nombre = models.CharField('Primer nombre', max_length=100)
    segundo_nombre = models.CharField('Segundo nombre', max_length=100, blank=True, default='')
    primer_apellido = models.CharField('Primer apellido', max_length=100)
    segundo_apellido = models.CharField('Segundo apellido', max_length=100, blank=True, default='')
    telefono = models.CharField('teléfono', max_length=30, blank=True)
    email = models.EmailField(blank=True)
    # El cargo laboral nunca modifica grupos ni permisos de la cuenta asociada.
    rol_laboral = models.CharField('Rol del trabajador', max_length=30, choices=RolLaboral.choices, blank=True, default='')
    fecha_ingreso = models.DateField(default=timezone.localdate)
    activo = models.BooleanField(default=True)
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='ficha_trabajador')
    supervisor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='trabajadores_asignados')
    qr_uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    planillera = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name='Planillera de producción',
                                   null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='cosecheros_de_produccion')
    qr_activo = models.BooleanField(default=True, editable=False)
    # Huerto operativo asignado por RR. HH. o Gerencia. Se conserva en la ficha
    # para que el servidor pueda resolverlo sin confiar en el navegador.
    huerto_asignado = models.CharField('Huerto asignado', max_length=120, blank=True, default='')
    huerto = models.ForeignKey(Huerto, null=True, blank=True, on_delete=models.PROTECT, related_name='trabajadores')
    cuadrilla = models.ForeignKey(Cuadrilla, null=True, blank=True, on_delete=models.PROTECT, related_name='trabajadores')

    class Meta:
        ordering = ('primer_apellido', 'segundo_apellido', 'primer_nombre', 'segundo_nombre')
        permissions = [
            ('ver_historial_trabajador', 'Consultar historial de trabajadores'),
            ('gestionar_reportes', 'Generar reportes de Recursos Humanos'),
            ('consultar_reportes_jefe', 'Consultar reportes del Jefe de cuadrilla'),
            ('consultar_historial_jefe', 'Consultar historial operativo del Jefe de cuadrilla'),
        ]

    @property
    def nombre_completo(self):
        return ' '.join(valor.strip() for valor in (
            self.primer_nombre, self.segundo_nombre, self.primer_apellido, self.segundo_apellido,
        ) if valor.strip())

    def __str__(self):
        return f'{self.nombre_completo} ({self.rut})'

    def clean(self):
        self.rut = normalizar_rut(self.rut)
        from .roles import COSECHERO, OPERARIO_AGRICOLA, SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA, obtener_rol
        if self.usuario_id:
            if obtener_rol(self.usuario) not in (COSECHERO, OPERARIO_AGRICOLA) or self.usuario.username != self.rut:
                raise ValidationError({'usuario': 'Selecciona una cuenta de trabajador cuyo RUT coincida con la ficha.'})
        if self.supervisor_id and obtener_rol(self.supervisor) not in (SUPERVISOR, SUPERVISOR_CAMPO, JEFE_CUADRILLA):
            raise ValidationError({'supervisor': 'La cuenta asignada debe tener el rol Supervisor.'})


class Asistencia(models.Model):
    ESTADOS = [('presente', 'Presente'), ('ausente', 'Ausente'), ('atrasado', 'Atrasado'), ('permiso', 'Permiso')]
    ORIGENES = [('manual', 'Manual'), ('qr_asistencia', 'QR de asistencia'), ('automatico_produccion', 'Automático por producción'), ('offline', 'Sincronización offline')]
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='asistencias')
    fecha = models.DateField(default=timezone.localdate)
    estado = models.CharField(max_length=12, choices=ESTADOS, default='presente')
    entrada = models.TimeField(null=True, blank=True)
    salida = models.TimeField(null=True, blank=True)
    observaciones = models.TextField(blank=True, max_length=2000)
    origen = models.CharField(max_length=30, choices=ORIGENES, default='manual')
    origen_produccion_id = models.CharField(max_length=80, blank=True, default='')
    validada = models.BooleanField(default=False)
    validada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    atlas_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    actualizada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    actualizada_en = models.DateTimeField(default=timezone.now, editable=False)
    revision = models.PositiveIntegerField(default=1, editable=False)
    revision_atlas = models.PositiveIntegerField(default=0, editable=False)
    sincronizada_en = models.DateTimeField(null=True, editable=False)
    error_atlas = models.CharField(max_length=200, blank=True, editable=False)

    class Meta:
        db_table = 'asistencias' if getattr(settings, 'MONGODB_ACTIVO', False) else 'pagina_asistencia'
        ordering = ('-fecha', 'trabajador__primer_apellido', 'trabajador__segundo_apellido')
        constraints = [models.UniqueConstraint(fields=['trabajador', 'fecha'], name='asistencia_trabajador_fecha')]
        permissions = [('validar_asistencia', 'Validar asistencia'), ('reporte_asistencia', 'Generar reportes de asistencia'),
                       ('consultar_asistencia_personal', 'Consultar asistencia personal')]

    def clean(self):
        if self.fecha and self.fecha > timezone.localdate():
            raise ValidationError({'fecha': 'La asistencia no puede registrarse en una fecha futura.'})
        if self.estado in ('presente', 'atrasado') and not self.entrada:
            raise ValidationError({'entrada': 'Indica la hora de entrada.'})
        if self.estado not in ('presente', 'atrasado') and (self.entrada or self.salida):
            raise ValidationError('Una ausencia o permiso no debe contener horas trabajadas.')
        if self.salida and (not self.entrada or self.salida < self.entrada):
            raise ValidationError({'salida': 'La salida debe ser posterior o igual a la entrada de esta jornada.'})

    @property
    def segundos_trabajados(self):
        if self.estado not in ('presente', 'atrasado') or self.entrada is None or self.salida is None or self.salida < self.entrada:
            return None
        segundos = lambda hora: hora.hour * 3600 + hora.minute * 60 + hora.second
        return segundos(self.salida) - segundos(self.entrada)

    @property
    def horas_trabajadas(self):
        segundos = self.segundos_trabajados
        return (Decimal(segundos) / Decimal('3600')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if segundos is not None else None

    @property
    def estado_atlas(self):
        if getattr(settings, 'CUENTAS_PRUEBA_PERMITIDAS', False) and getattr(settings, 'ATLAS_DESHABILITADO', False):
            return 'Registro local de prueba'
        if getattr(settings, 'MONGODB_ACTIVO', False):
            return 'Guardada en Atlas'
        return 'Guardada en Atlas' if self.revision_atlas >= self.revision else 'Pendiente de enviar a Atlas'


class HistorialAsistencia(models.Model):
    asistencia = models.ForeignKey(Asistencia, on_delete=models.PROTECT, related_name='historial')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now)
    accion = models.CharField(max_length=30)
    cambios = models.JSONField(default=dict)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class HistorialAsignacion(models.Model):
    trabajador = models.ForeignKey(Trabajador, null=True, blank=True, on_delete=models.PROTECT, related_name='historial_asignaciones')
    responsable_afectado = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    usuario_responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now)
    fecha_vigencia = models.DateField(null=True, blank=True)
    motivo = models.CharField(max_length=500)
    asignacion_anterior = models.JSONField(default=dict)
    asignacion_nueva = models.JSONField(default=dict)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class ContratoLaboral(models.Model):
    class Tipo(models.TextChoices):
        INDEFINIDO = 'indefinido', 'Indefinido'
        PLAZO_FIJO = 'plazo_fijo', 'Plazo fijo'
        OBRA_FAENA = 'obra_faena', 'Obra o faena'

    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        VIGENTE = 'vigente', 'Vigente'
        PROXIMO = 'proximo', 'Próximo a vencer'
        VENCIDO = 'vencido', 'Vencido'
        FINALIZADO = 'finalizado', 'Finalizado'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identificador = models.CharField(max_length=50, unique=True)
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='contratos')
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    cargo_contractual = models.CharField(max_length=120)
    fecha_inicio = models.DateField()
    fecha_termino = models.DateField(null=True, blank=True)
    obra_faena = models.CharField(max_length=200, blank=True, default='')
    remuneracion = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal('0'))])
    moneda = models.CharField(max_length=3, default='CLP', choices=(('CLP', 'CLP'), ('USD', 'USD')))
    horas_semanales = models.DecimalField(max_digits=5, decimal_places=2, validators=[MinValueValidator(Decimal('0'))])
    distribucion_jornada = models.CharField(max_length=500)
    lugar_trabajo = models.CharField(max_length=240)
    huerto = models.ForeignKey('Huerto', null=True, blank=True, on_delete=models.PROTECT, related_name='contratos')
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.PENDIENTE)
    observaciones = models.TextField(blank=True, default='', max_length=2000)
    documento = models.FileField(storage=private_document_storage, upload_to='contratos/%Y/%m/', blank=True, null=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='contratos_registrados')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)
    actualizado_en = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ('-fecha_inicio', '-creado_en')
        permissions = [('gestionar_contratos', 'Gestionar contratos laborales')]

    def clean(self):
        self.identificador = self.identificador.strip()
        self.cargo_contractual = self.cargo_contractual.strip()
        self.obra_faena = self.obra_faena.strip()
        if not self.identificador or not self.cargo_contractual:
            raise ValidationError('El identificador y el cargo contractual son obligatorios.')
        if self.fecha_termino and self.fecha_termino < self.fecha_inicio:
            raise ValidationError({'fecha_termino': 'La fecha de término no puede ser anterior al inicio.'})
        if self.tipo == self.Tipo.PLAZO_FIJO and not self.fecha_termino:
            raise ValidationError({'fecha_termino': 'El contrato a plazo fijo requiere fecha de término.'})
        if self.tipo == self.Tipo.INDEFINIDO and self.fecha_termino and self.estado != self.Estado.FINALIZADO:
            raise ValidationError({'fecha_termino': 'El contrato indefinido no debe tener fecha de término.'})
        if self.tipo == self.Tipo.OBRA_FAENA and not self.obra_faena:
            raise ValidationError({'obra_faena': 'Identifica la obra o faena.'})

    def estado_vigencia(self, hoy=None):
        hoy = hoy or timezone.localdate()
        if self.estado == self.Estado.FINALIZADO:
            return self.Estado.FINALIZADO
        if self.fecha_inicio > hoy or self.estado == self.Estado.PENDIENTE:
            return self.Estado.PENDIENTE
        if not self.fecha_termino:
            return self.Estado.VIGENTE
        if self.fecha_termino < hoy:
            return self.Estado.VENCIDO
        if self.fecha_termino <= hoy + timedelta(days=getattr(settings, 'CONTRATOS_PROXIMO_DIAS', 30)):
            return self.Estado.PROXIMO
        return self.Estado.VIGENTE


class AnexoContrato(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    contrato = models.ForeignKey(ContratoLaboral, on_delete=models.PROTECT, related_name='anexos')
    tipo_modificacion = models.CharField(max_length=160)
    fecha_registro = models.DateTimeField(default=timezone.now, editable=False)
    fecha_vigencia = models.DateField()
    motivo = models.CharField(max_length=500)
    informacion_modificada = models.TextField(max_length=4000)
    documento = models.FileField(storage=private_document_storage, upload_to='anexos/%Y/%m/', blank=True, null=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='anexos_contrato_registrados')

    class Meta:
        ordering = ('-fecha_vigencia', '-fecha_registro')
        default_permissions = ()


class HistorialContrato(models.Model):
    contrato = models.ForeignKey(ContratoLaboral, on_delete=models.PROTECT, related_name='historial')
    anexo = models.ForeignKey(AnexoContrato, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now)
    accion = models.CharField(max_length=40)
    motivo = models.CharField(max_length=500, blank=True, default='')
    cambios = models.JSONField(default=dict)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class HorarioLaboral(models.Model):
    identificador = models.CharField(max_length=50, unique=True)
    nombre = models.CharField(max_length=120)
    dias_trabajo = models.JSONField(default=list)
    configuracion_dias = models.JSONField(default=dict, blank=True)
    hora_entrada = models.TimeField()
    hora_salida = models.TimeField()
    descanso_inicio = models.TimeField(null=True, blank=True)
    descanso_fin = models.TimeField(null=True, blank=True)
    descanso_computa = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)
    actualizado_en = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ('nombre', 'identificador')
        permissions = [('gestionar_jornadas', 'Gestionar jornadas laborales')]

    def clean(self):
        dias_validos = {'lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo'}
        self.identificador = self.identificador.strip().upper()
        self.nombre = self.nombre.strip()
        if not self.identificador or not self.nombre:
            raise ValidationError('El identificador y el nombre del horario son obligatorios.')
        if not self.dias_trabajo or any(dia not in dias_validos for dia in self.dias_trabajo):
            raise ValidationError({'dias_trabajo': 'Indica días de trabajo válidos.'})
        if self.descanso_inicio and not self.descanso_fin:
            raise ValidationError({'descanso_fin': 'Completa el período de descanso.'})
        if self.descanso_fin and not self.descanso_inicio:
            raise ValidationError({'descanso_inicio': 'Completa el período de descanso.'})
        if self.descanso_inicio and self.descanso_fin and self.descanso_inicio == self.descanso_fin:
            raise ValidationError('El descanso debe tener una duración mayor que cero.')

    @property
    def es_nocturno(self):
        return self.hora_salida < self.hora_entrada


class TurnoLaboral(models.Model):
    class Tipo(models.TextChoices):
        MANANA = 'manana', 'Mañana'
        TARDE = 'tarde', 'Tarde'
        NOCHE = 'noche', 'Noche'
        PERSONALIZADO = 'personalizado', 'Personalizado'

    identificador = models.CharField(max_length=50, unique=True)
    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.PERSONALIZADO)
    horario = models.ForeignKey(HorarioLaboral, on_delete=models.PROTECT, related_name='turnos')
    vigencia_desde = models.DateField()
    vigencia_hasta = models.DateField(null=True, blank=True)
    activo = models.BooleanField(default=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-vigencia_desde', 'nombre')
        default_permissions = ()

    def clean(self):
        self.identificador = self.identificador.strip().upper()
        self.nombre = self.nombre.strip()
        if self.vigencia_hasta and self.vigencia_hasta < self.vigencia_desde:
            raise ValidationError({'vigencia_hasta': 'La vigencia final no puede ser anterior a la inicial.'})


class AsignacionHorario(models.Model):
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='asignaciones_horario')
    horario = models.ForeignKey(HorarioLaboral, on_delete=models.PROTECT, related_name='asignaciones')
    turno = models.ForeignKey(TurnoLaboral, null=True, blank=True, on_delete=models.PROTECT, related_name='asignaciones')
    desde = models.DateField()
    hasta = models.DateField(null=True, blank=True)
    motivo = models.CharField(max_length=500, blank=True, default='')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-desde', 'trabajador__primer_apellido')
        default_permissions = ()

    def clean(self):
        if self.hasta and self.hasta < self.desde:
            raise ValidationError({'hasta': 'La fecha final no puede ser anterior a la inicial.'})
        if self.turno and (self.turno.vigencia_desde > self.desde or (self.turno.vigencia_hasta and self.hasta and self.turno.vigencia_hasta < self.hasta)):
            raise ValidationError('La asignación queda fuera de la vigencia del turno.')


class VacacionLaboral(models.Model):
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='vacaciones_laborales')
    desde = models.DateField()
    hasta = models.DateField()
    observaciones = models.TextField(blank=True, default='', max_length=2000)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    activa = models.BooleanField(default=True)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-desde',)
        default_permissions = ()

    def clean(self):
        if self.hasta < self.desde:
            raise ValidationError({'hasta': 'La fecha final no puede ser anterior a la inicial.'})


class PermisoLaboral(models.Model):
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='permisos_laborales')
    tipo = models.CharField(max_length=120)
    desde = models.DateTimeField()
    hasta = models.DateTimeField()
    motivo = models.CharField(max_length=500)
    estado = models.CharField(max_length=30, default='registrado', choices=(('registrado', 'Registrado'), ('cancelado', 'Cancelado')))
    observaciones = models.TextField(blank=True, default='', max_length=2000)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-desde',)
        default_permissions = ()

    def clean(self):
        if self.hasta <= self.desde:
            raise ValidationError({'hasta': 'El término debe ser posterior al inicio.'})


class LicenciaLaboral(models.Model):
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='licencias_laborales')
    desde = models.DateField()
    hasta = models.DateField()
    referencia_administrativa = models.CharField(max_length=160, blank=True, default='')
    estado = models.CharField(max_length=30, default='registrada', choices=(('registrada', 'Registrada'), ('cancelada', 'Cancelada')))
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-desde',)
        default_permissions = ()

    def clean(self):
        if self.hasta < self.desde:
            raise ValidationError({'hasta': 'La fecha final no puede ser anterior a la inicial.'})


class HistorialJornadaLaboral(models.Model):
    trabajador = models.ForeignKey(Trabajador, null=True, blank=True, on_delete=models.PROTECT, related_name='historial_jornada_laboral')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now)
    entidad = models.CharField(max_length=40)
    entidad_id = models.CharField(max_length=80, blank=True, default='')
    accion = models.CharField(max_length=40)
    motivo = models.CharField(max_length=500, blank=True, default='')
    valores_anteriores = models.JSONField(default=dict)
    valores_nuevos = models.JSONField(default=dict)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class CategoriaDocumento(models.Model):
    clave = models.CharField(max_length=80, unique=True)
    nombre = models.CharField(max_length=120)
    es_medica = models.BooleanField(default=False)
    activa = models.BooleanField(default=True)
    personalizada = models.BooleanField(default=False)

    class Meta:
        ordering = ('nombre',)
        default_permissions = ()

    def __str__(self):
        return self.nombre


class DocumentoTrabajador(models.Model):
    ESTADOS = (('pendiente', 'Pendiente'), ('vigente', 'Vigente'), ('proximo', 'Próximo a vencer'), ('vencido', 'Vencido'), ('archivado', 'Archivado'))
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='documentos')
    categoria = models.ForeignKey(CategoriaDocumento, on_delete=models.PROTECT, related_name='documentos')
    nombre = models.CharField(max_length=180)
    archivo = models.FileField(storage=private_document_storage, upload_to='trabajadores/%Y/%m/')
    hash_archivo = models.CharField(max_length=64)
    tamano = models.PositiveBigIntegerField(default=0)
    mime_type = models.CharField(max_length=100)
    fecha_emision = models.DateField(null=True, blank=True)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    contrato = models.ForeignKey('ContratoLaboral', null=True, blank=True, on_delete=models.PROTECT, related_name='documentos_integrados')
    anexo = models.ForeignKey('AnexoContrato', null=True, blank=True, on_delete=models.PROTECT, related_name='documentos_integrados')
    licencia = models.ForeignKey('LicenciaLaboral', null=True, blank=True, on_delete=models.PROTECT, related_name='documentos_administrativos')
    version_anterior = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='versiones_posteriores')
    archivado = models.BooleanField(default=False)
    observaciones = models.TextField(blank=True, default='', max_length=2000)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='documentos_trabajador_registrados')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-creado_en',)
        default_permissions = ()
        permissions = [('gestionar_documentacion', 'Gestionar documentación laboral')]

    def estado_vigencia(self, hoy=None):
        hoy = hoy or timezone.localdate()
        if self.archivado:
            return 'archivado'
        if not self.fecha_emision or self.fecha_emision > hoy:
            return 'pendiente'
        if not self.fecha_vencimiento:
            return 'vigente'
        if self.fecha_vencimiento < hoy:
            return 'vencido'
        if self.fecha_vencimiento <= hoy + timedelta(days=getattr(settings, 'DOCUMENTACION_PROXIMO_DIAS', 30)):
            return 'proximo'
        return 'vigente'

    def clean(self):
        if self.fecha_vencimiento and self.fecha_emision and self.fecha_vencimiento < self.fecha_emision:
            raise ValidationError({'fecha_vencimiento': 'El vencimiento no puede ser anterior a la emisión.'})
        if self.contrato_id and self.contrato.trabajador_id != self.trabajador_id:
            raise ValidationError('El contrato no pertenece al trabajador del expediente.')
        if self.anexo_id and self.anexo.contrato.trabajador_id != self.trabajador_id:
            raise ValidationError('El anexo no pertenece al trabajador del expediente.')
        if self.licencia_id and self.licencia.trabajador_id != self.trabajador_id:
            raise ValidationError('La licencia no pertenece al trabajador del expediente.')


class RequisitoDocumental(models.Model):
    categoria = models.ForeignKey(CategoriaDocumento, on_delete=models.PROTECT, related_name='requisitos')
    rol_laboral = models.CharField(max_length=30, blank=True, default='')
    obligatorio = models.BooleanField(default=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ('rol_laboral', 'categoria__nombre')
        default_permissions = ()


class HistorialDocumento(models.Model):
    documento = models.ForeignKey(DocumentoTrabajador, on_delete=models.PROTECT, related_name='historial')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now)
    accion = models.CharField(max_length=40)
    motivo = models.CharField(max_length=500, blank=True, default='')
    cambios = models.JSONField(default=dict)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class MarcacionQR(models.Model):
    id = models.UUIDField(primary_key=True, editable=False)
    asistencia = models.ForeignKey(Asistencia, on_delete=models.PROTECT, related_name='+')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='+')
    qr_uuid = models.UUIDField()
    accion = models.CharField(max_length=10)
    fecha = models.DateTimeField(default=timezone.now)

    class Meta:
        default_permissions = ()


class Planilla(models.Model):
    fecha = models.DateField(default=timezone.localdate)
    jornada_iniciada_en = models.DateTimeField(default=timezone.now, editable=False)
    jornada_finalizada_en = models.DateTimeField(null=True, blank=True, editable=False)
    cuartel = models.CharField(max_length=120)
    huerto = models.CharField('Huerto asignado', max_length=120, blank=True, default='')
    observaciones = models.TextField(blank=True, max_length=2000)
    cerrada = models.BooleanField(default=False)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    trabajadores = models.ManyToManyField(Trabajador, blank=True, related_name='planillas_asignadas')

    class Meta:
        ordering = ('-fecha', 'cuartel')
        constraints = [
            models.UniqueConstraint(fields=['fecha', 'creada_por', 'huerto'], condition=models.Q(huerto__gt=''), name='planilla_fecha_responsable_huerto'),
        ]

    def __str__(self):
        return f'{self.fecha:%d/%m/%Y} · {self.cuartel}'

    def clean(self):
        if self.fecha and self.fecha > timezone.localdate():
            raise ValidationError({'fecha': 'La planilla no puede registrarse en una fecha futura.'})
        self.cuartel = self.cuartel.strip()
        self.huerto = self.huerto.strip()
        if not self.cuartel:
            raise ValidationError({'cuartel': 'Indica el cuartel.'})


class VariedadManzana(models.Model):
    nombre = models.CharField('Variedad de manzana', max_length=100)
    clave = models.CharField(max_length=100, unique=True, editable=False)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.PROTECT, related_name='+')
    creada_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('nombre',)
        default_permissions = ()

    def __str__(self):
        return self.nombre

    @staticmethod
    def normalizar(nombre):
        return ' '.join(nombre.split()).casefold()

    def save(self, *args, **kwargs):
        self.nombre = ' '.join(self.nombre.split())
        self.clave = self.normalizar(self.nombre)
        super().save(*args, **kwargs)


class Cosecha(models.Model):
    class UnidadPago(models.TextChoices):
        KILOS = 'kilos', 'Kilo'
        CAJAS = 'cajas', 'Caja'
        BINS = 'bins', 'Bin'

    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='cosechas')
    planilla = models.ForeignKey(Planilla, on_delete=models.PROTECT, related_name='cosechas')
    cajas = models.PositiveIntegerField(default=0)
    bins = models.PositiveIntegerField(default=0)
    kilos = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    fruta = models.CharField('Fruta', max_length=100, blank=True, default='')
    variedad = models.ForeignKey(VariedadManzana, verbose_name='Variedad de manzana', null=True, blank=True,
                                  on_delete=models.PROTECT, related_name='cosechas')
    precio_kilo_produccion = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                                 editable=False, validators=[MinValueValidator(0)])
    valor_produccion = models.DecimalField(max_digits=22, decimal_places=0, null=True, blank=True, editable=False)
    version_precio = models.ForeignKey('HistorialPrecioFruta', null=True, blank=True, editable=False,
                                       on_delete=models.PROTECT, related_name='cosechas')
    unidad_pago = models.CharField('Pagar por', max_length=5, choices=UnidadPago.choices, default=UnidadPago.KILOS, blank=True)
    tarifa = models.DecimalField('Tarifa de pago (CLP por unidad)', max_digits=12, decimal_places=2,
                                 null=True, blank=True, validators=[MinValueValidator(0)])
    observaciones = models.TextField(blank=True, max_length=2000)
    predio = models.CharField('Predio', max_length=120, blank=True, default='')
    huerto = models.CharField('Huerto', max_length=120, blank=True, default='')
    registrada_en = models.DateTimeField(null=True, blank=True, editable=False)
    origen = models.CharField(max_length=10, choices=[('manual', 'Manual'), ('qr', 'QR')], default='manual', editable=False)
    estado = models.CharField(max_length=12, choices=[('registrado', 'Registrado'), ('corregido', 'Corregido')], default='registrado', editable=False)
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    actualizada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-planilla__fecha', '-pk')
        permissions = [('reporte_produccion', 'Consultar reportes de producción'),
                       ('registrar_cosecha_qr', 'Registrar cosechas mediante QR')]

    def clean(self):
        self.fruta = self.fruta.strip()
        self.unidad_pago = self.unidad_pago or self.UnidadPago.KILOS
        if self.tarifa is not None:
            errores = {}
            if not self.fruta:
                errores['fruta'] = 'Indica la fruta para calcular el pago.'
            if self.cantidad_pago <= 0:
                errores['unidad_pago'] = 'La unidad de pago elegida debe tener una cantidad positiva.'
            if errores:
                raise ValidationError(errores)
        if not any((self.cajas or 0, self.bins or 0, self.kilos or 0)):
            raise ValidationError('Registra al menos una caja, un bin o una cantidad de kilos positiva.')
        if self.planilla_id and self.planilla.cerrada:
            raise ValidationError({'planilla': 'La planilla está cerrada. El administrador debe reabrirla antes de corregir registros.'})

    @property
    def cantidad_pago(self):
        unidad = self.unidad_pago or self.UnidadPago.KILOS
        return Decimal(str(getattr(self, unidad, 0) or 0)) if unidad in self.UnidadPago.values else Decimal('0')

    @property
    def ganancia(self):
        if self.tarifa is None:
            return None
        return (self.cantidad_pago * self.tarifa).quantize(Decimal('1'), rounding=ROUND_HALF_UP)


class EntregaCapacho(models.Model):
    """Entrega individual de capachos de manzana identificada por QR."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='entregas_capachos')
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    registrada_en = models.DateTimeField(default=timezone.now, editable=False)
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    planilla = models.ForeignKey(Planilla, null=True, blank=True, on_delete=models.PROTECT, related_name='entregas_capachos')
    cosecha = models.ForeignKey(Cosecha, null=True, blank=True, on_delete=models.PROTECT, related_name='entregas_capachos')

    class Meta:
        ordering = ('-registrada_en', '-pk')
        default_permissions = ()
        permissions = [('registrar_capacho_qr', 'Registrar capachos mediante QR')]

    def clean(self):
        if self.cantidad <= 0:
            raise ValidationError({'cantidad': 'La cantidad de capachos debe ser un entero mayor que cero.'})
        if self.trabajador_id and self.trabajador.rol_laboral != Trabajador.RolLaboral.COSECHADOR:
            raise ValidationError({'trabajador': 'Solo se pueden registrar capachos para cosecheros.'})


class Collera(models.Model):
    """Pareja operativa de trabajadores de una misma cuadrilla.

    Las colleras son datos administrativos independientes de asistencia y
    producción; la pertenencia histórica se conserva en HistorialCollera.
    """
    codigo = models.CharField(max_length=40, unique=True)
    nombre = models.CharField(max_length=120)
    huerto = models.ForeignKey(Huerto, on_delete=models.PROTECT, related_name='colleras')
    cuadrilla = models.ForeignKey(Cuadrilla, on_delete=models.PROTECT, related_name='colleras')
    trabajador_a = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='colleras_a')
    trabajador_b = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='colleras_b')
    activa = models.BooleanField(default=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='colleras_gestionadas')
    motivo = models.CharField(max_length=500)
    creada_en = models.DateTimeField(default=timezone.now, editable=False)
    actualizada_en = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ('nombre', 'codigo')
        permissions = [('gestionar_colleras', 'Gestionar colleras agrícolas'), ('consultar_colleras', 'Consultar colleras agrícolas')]
        # SQLite conserva la garantía declarativa. El backend MongoDB no
        # soporta CheckConstraint; allí la regla se aplica en clean(), forms y
        # servicios antes de guardar, y la pertenencia activa se refuerza con
        # índices únicos parciales en ColleraIntegrante.
        constraints = [] if getattr(settings, 'MONGODB_ACTIVO', False) else [
            models.CheckConstraint(
                check=~models.Q(trabajador_a=models.F('trabajador_b')),
                name='collera_trabajadores_distintos',
            )
        ]

    def clean(self):
        self.codigo = self.codigo.strip().upper()
        self.nombre = self.nombre.strip()
        self.motivo = self.motivo.strip()
        errores = {}
        if not self.codigo or not self.nombre:
            errores['nombre'] = 'El código y nombre son obligatorios.'
        if not self.motivo:
            errores['motivo'] = 'El motivo es obligatorio.'
        if self.trabajador_a_id and self.trabajador_b_id and self.trabajador_a_id == self.trabajador_b_id:
            errores['trabajador_b'] = 'Una collera requiere dos trabajadores distintos.'
        if self.huerto_id and self.cuadrilla_id and self.cuadrilla.huerto_id not in (None, self.huerto_id):
            errores['cuadrilla'] = 'La cuadrilla no pertenece al huerto indicado.'
        for campo in ('trabajador_a', 'trabajador_b'):
            trabajador = getattr(self, campo, None)
            if trabajador and (not trabajador.activo or trabajador.cuadrilla_id != self.cuadrilla_id):
                errores[campo] = 'Los integrantes deben estar activos y pertenecer a la cuadrilla.'
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.actualizada_en = timezone.now()
        return super().save(*args, **kwargs)


class HistorialCollera(models.Model):
    collera = models.ForeignKey(Collera, on_delete=models.PROTECT, related_name='historial')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    accion = models.CharField(max_length=30)
    motivo = models.CharField(max_length=500)
    valores_anteriores = models.JSONField(default=dict)
    valores_nuevos = models.JSONField(default=dict)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class ColleraIntegrante(models.Model):
    """Índice de pertenencia activa para impedir carreras entre altas."""
    collera = models.ForeignKey(Collera, on_delete=models.PROTECT, related_name='integrantes')
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='integrantes_collidera')
    activo = models.BooleanField(default=True)
    agregado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=['trabajador'], condition=models.Q(activo=True), name='collera_integrante_activo_unico'),
            models.UniqueConstraint(fields=['collera', 'trabajador'], name='collera_integrante_historico_unico'),
        ]


class LaborAgricola(models.Model):
    class Tipo(models.TextChoices):
        COSECHA = 'cosecha', 'Cosecha'
        PODA = 'poda', 'Poda'
        RIEGO = 'riego', 'Riego'
        RALEO = 'raleo', 'Raleo'
        LIMPIEZA = 'limpieza', 'Limpieza de terreno'
        PLANTACION = 'plantacion', 'Plantación'
        FERTILIZACION = 'fertilizacion', 'Fertilización'
        MANTENIMIENTO = 'mantenimiento', 'Mantenimiento'
        OTRAS = 'otras', 'Otras labores'

    ESTADOS = (('pendiente', 'Pendiente'), ('en_progreso', 'En progreso'), ('completada', 'Completada'), ('cancelada', 'Cancelada'))
    titulo = models.CharField(max_length=160)
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    fecha = models.DateField(default=timezone.localdate)
    huerto = models.ForeignKey(Huerto, on_delete=models.PROTECT, related_name='labores_agricolas')
    cuadrilla = models.ForeignKey(Cuadrilla, on_delete=models.PROTECT, related_name='labores_agricolas')
    collera = models.ForeignKey(Collera, null=True, blank=True, on_delete=models.PROTECT, related_name='labores')
    trabajadores = models.ManyToManyField(Trabajador, through='AsignacionLaborAgricola', related_name='labores_agricolas')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='labores_agricolas_responsable')
    estado = models.CharField(max_length=15, choices=ESTADOS, default='pendiente')
    avance = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0)])
    observaciones = models.TextField(max_length=3000, blank=True, default='')
    fecha_inicio = models.DateTimeField(null=True, blank=True)
    fecha_finalizacion = models.DateTimeField(null=True, blank=True)
    tarea = models.ForeignKey('TareaLaboral', null=True, blank=True, on_delete=models.PROTECT, related_name='labores_integradas')
    creada_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-fecha', '-creada_en', '-pk')
        default_permissions = ()
        permissions = [('gestionar_labores_agricolas', 'Gestionar labores agrícolas'), ('consultar_labores_agricolas', 'Consultar labores agrícolas')]

    def clean(self):
        self.titulo = self.titulo.strip()
        self.observaciones = self.observaciones.strip()
        errores = {}
        if not self.titulo:
            errores['titulo'] = 'Indica el título de la labor.'
        if self.cuadrilla_id and self.cuadrilla.huerto_id not in (None, self.huerto_id):
            errores['cuadrilla'] = 'La cuadrilla no pertenece al huerto indicado.'
        if self.collera_id and (self.collera.cuadrilla_id != self.cuadrilla_id or not self.collera.activa):
            errores['collera'] = 'La collera debe estar activa y pertenecer a la cuadrilla.'
        if self.avance > 100:
            errores['avance'] = 'El avance debe estar entre 0 y 100.'
        if self.estado == 'completada' and self.avance != 100:
            errores['avance'] = 'Una labor completada debe tener 100% de avance.'
        if self.fecha_finalizacion and self.fecha_inicio and self.fecha_finalizacion < self.fecha_inicio:
            errores['fecha_finalizacion'] = 'La finalización no puede ser anterior al inicio.'
        if errores:
            raise ValidationError(errores)


class AsignacionLaborAgricola(models.Model):
    labor = models.ForeignKey(LaborAgricola, on_delete=models.PROTECT, related_name='asignaciones')
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='asignaciones_labores')
    asignado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    asignado_en = models.DateTimeField(default=timezone.now, editable=False)
    activo = models.BooleanField(default=True)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=['labor', 'trabajador'], name='labor_trabajador_unico')]


class TareaLaboral(models.Model):
    class Categoria(models.TextChoices):
        COSECHA = 'cosecha', 'Cosecha'
        PODA = 'poda', 'Poda'
        RIEGO = 'riego', 'Riego'
        LIMPIEZA = 'limpieza', 'Limpieza de terreno'
        MANTENIMIENTO = 'mantenimiento', 'Mantenimiento'
        HERRAMIENTAS = 'herramientas', 'Preparación de herramientas'
        TRASLADO = 'traslado', 'Traslado de materiales'
        OTRAS = 'otras', 'Otras actividades'

    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        EN_PROGRESO = 'en_progreso', 'En progreso'
        COMPLETADA = 'completada', 'Completada'
        CANCELADA = 'cancelada', 'Cancelada'

    class Prioridad(models.TextChoices):
        BAJA = 'baja', 'Baja'
        MEDIA = 'media', 'Media'
        ALTA = 'alta', 'Alta'
        URGENTE = 'urgente', 'Urgente'

    solicitud_id = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    titulo = models.CharField(max_length=160)
    descripcion = models.TextField(max_length=4000, blank=True, default='')
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    huerto = models.ForeignKey(Huerto, on_delete=models.PROTECT, related_name='tareas_laborales')
    cuadrilla = models.ForeignKey(Cuadrilla, on_delete=models.PROTECT, related_name='tareas_laborales')
    trabajadores = models.ManyToManyField(Trabajador, through='AsignacionTareaLaboral', related_name='tareas_laborales')
    jefe_responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='tareas_laborales_responsable')
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='tareas_laborales_creadas')
    fecha_creacion = models.DateTimeField(default=timezone.now, editable=False)
    fecha_programada_inicio = models.DateField()
    fecha_limite = models.DateField()
    fecha_inicio_real = models.DateTimeField(null=True, blank=True, editable=False)
    fecha_finalizacion_real = models.DateTimeField(null=True, blank=True, editable=False)
    prioridad = models.CharField(max_length=10, choices=Prioridad.choices, default=Prioridad.MEDIA)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.PENDIENTE)
    porcentaje_avance = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0)])
    observaciones_operativas = models.TextField(max_length=3000, blank=True, default='')
    motivo_cancelacion = models.TextField(max_length=1000, blank=True, default='')

    class Meta:
        ordering = ('fecha_limite', '-prioridad', '-fecha_creacion', '-pk')
        default_permissions = ()
        permissions = [('gestionar_tareas_laborales', 'Gestionar tareas laborales de cuadrilla')]

    def save(self, *args, **kwargs):
        if self.solicitud_id is None:
            self.solicitud_id = uuid.uuid4()
        return super().save(*args, **kwargs)

    def clean(self):
        self.titulo = self.titulo.strip()
        self.descripcion = self.descripcion.strip()
        self.observaciones_operativas = self.observaciones_operativas.strip()
        self.motivo_cancelacion = self.motivo_cancelacion.strip()
        errores = {}
        if not self.titulo:
            errores['titulo'] = 'Indica un título.'
        if self.fecha_programada_inicio and self.fecha_limite and self.fecha_limite < self.fecha_programada_inicio:
            errores['fecha_limite'] = 'La fecha límite no puede ser anterior al inicio programado.'
        if self.porcentaje_avance is not None and not 0 <= self.porcentaje_avance <= 100:
            errores['porcentaje_avance'] = 'El avance debe estar entre 0 y 100.'
        if self.estado == self.Estado.PENDIENTE and self.porcentaje_avance != 0:
            errores['porcentaje_avance'] = 'Una tarea pendiente debe comenzar en 0%.'
        if self.estado == self.Estado.COMPLETADA and self.porcentaje_avance != 100:
            errores['porcentaje_avance'] = 'Una tarea completada debe tener 100% de avance.'
        if self.estado == self.Estado.CANCELADA and not self.motivo_cancelacion:
            errores['motivo_cancelacion'] = 'Indica el motivo de cancelación.'
        if errores:
            raise ValidationError(errores)


class AsignacionTareaLaboral(models.Model):
    tarea = models.ForeignKey(TareaLaboral, on_delete=models.PROTECT, related_name='asignaciones')
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='asignaciones_tareas_laborales')
    asignado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    asignado_en = models.DateTimeField(default=timezone.now, editable=False)
    activo = models.BooleanField(default=True)
    retirado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    retirado_en = models.DateTimeField(null=True, blank=True)
    motivo_retiro = models.TextField(max_length=1000, blank=True, default='')

    class Meta:
        ordering = ('trabajador__primer_apellido', 'trabajador__primer_nombre', 'pk')
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=['tarea', 'trabajador'], name='tarea_trabajador_unico')]


class HistorialTareaLaboral(models.Model):
    tarea = models.ForeignKey(TareaLaboral, on_delete=models.PROTECT, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    accion = models.CharField(max_length=40)
    valores_anteriores = models.JSONField(default=dict)
    valores_nuevos = models.JSONField(default=dict)
    motivo = models.TextField(max_length=1000, blank=True, default='')

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class IncidenciaLaboral(models.Model):
    class Categoria(models.TextChoices):
        ASISTENCIA = 'asistencia', 'Asistencia'
        PRODUCCION = 'produccion', 'Producción'
        HERRAMIENTAS = 'herramientas', 'Herramientas'
        SEGURIDAD = 'seguridad', 'Seguridad laboral'
        ACCIDENTES = 'accidentes', 'Accidentes laborales'
        CLIMA = 'clima', 'Condiciones climáticas'
        INFRAESTRUCTURA = 'infraestructura', 'Infraestructura'
        TAREAS = 'tareas', 'Tareas laborales'
        MATERIALES = 'materiales', 'Materiales e insumos'
        OBSERVACIONES = 'observaciones', 'Observaciones generales'

    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        EN_REVISION = 'en_revision', 'En revisión'
        RESUELTA = 'resuelta', 'Resuelta'
        CANCELADA = 'cancelada', 'Cancelada'

    class Prioridad(models.TextChoices):
        BAJA = 'baja', 'Baja'
        MEDIA = 'media', 'Media'
        ALTA = 'alta', 'Alta'
        URGENTE = 'urgente', 'Urgente'

    solicitud_id = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    titulo = models.CharField(max_length=160)
    descripcion = models.TextField(max_length=5000)
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    huerto = models.ForeignKey(Huerto, on_delete=models.PROTECT, related_name='incidencias_laborales')
    cuadrilla = models.ForeignKey(Cuadrilla, on_delete=models.PROTECT, related_name='incidencias_laborales')
    trabajador = models.ForeignKey(Trabajador, null=True, blank=True, on_delete=models.PROTECT, related_name='incidencias_laborales')
    tarea = models.ForeignKey('TareaLaboral', null=True, blank=True, on_delete=models.PROTECT, related_name='incidencias_laborales')
    jefe_responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='incidencias_laborales_responsable')
    fecha_acontecimiento = models.DateTimeField()
    fecha_registro = models.DateTimeField(default=timezone.now, editable=False)
    prioridad = models.CharField(max_length=10, choices=Prioridad.choices, default=Prioridad.MEDIA)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.PENDIENTE)
    observaciones = models.TextField(max_length=4000, blank=True, default='')
    solucion_aplicada = models.TextField(max_length=4000, blank=True, default='')
    fecha_resolucion = models.DateTimeField(null=True, blank=True, editable=False)
    motivo_cancelacion = models.TextField(max_length=1000, blank=True, default='')

    class Meta:
        ordering = ('-fecha_acontecimiento', '-fecha_registro', '-pk')
        default_permissions = ()
        permissions = [('gestionar_incidencias_laborales', 'Gestionar incidencias laborales de cuadrilla')]

    def save(self, *args, **kwargs):
        if self.solicitud_id is None:
            self.solicitud_id = uuid.uuid4()
        return super().save(*args, **kwargs)

    def clean(self):
        self.titulo = self.titulo.strip()
        self.descripcion = self.descripcion.strip()
        self.observaciones = self.observaciones.strip()
        self.solucion_aplicada = self.solucion_aplicada.strip()
        self.motivo_cancelacion = self.motivo_cancelacion.strip()
        errores = {}
        if not self.titulo:
            errores['titulo'] = 'Indica un título.'
        if not self.descripcion:
            errores['descripcion'] = 'Describe la incidencia.'
        if self.estado == self.Estado.RESUELTA and not self.solucion_aplicada:
            errores['solucion_aplicada'] = 'Indica la solución aplicada.'
        if self.estado == self.Estado.CANCELADA and not self.motivo_cancelacion:
            errores['motivo_cancelacion'] = 'Indica el motivo de cancelación.'
        if errores:
            raise ValidationError(errores)


class SeguimientoIncidencia(models.Model):
    incidencia = models.ForeignKey(IncidenciaLaboral, on_delete=models.PROTECT, related_name='seguimientos')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    descripcion = models.TextField(max_length=3000)

    class Meta:
        ordering = ('fecha', 'pk')
        default_permissions = ()


class HistorialIncidencia(models.Model):
    incidencia = models.ForeignKey(IncidenciaLaboral, on_delete=models.PROTECT, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    accion = models.CharField(max_length=40)
    valores_anteriores = models.JSONField(default=dict)
    valores_nuevos = models.JSONField(default=dict)
    motivo = models.TextField(max_length=1000, blank=True, default='')

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class TransferenciaResponsabilidad(models.Model):
    """Evidencia inmutable de una transferencia administrativa explícita."""
    TIPO_TAREA = 'tarea'
    TIPO_INCIDENCIA = 'incidencia'
    TIPOS = ((TIPO_TAREA, 'Tarea'), (TIPO_INCIDENCIA, 'Incidencia'))

    solicitud_id = models.UUIDField(unique=True, editable=False)
    tipo = models.CharField(max_length=12, choices=TIPOS)
    tarea = models.ForeignKey(TareaLaboral, null=True, blank=True, on_delete=models.PROTECT, related_name='transferencias_responsabilidad')
    incidencia = models.ForeignKey(IncidenciaLaboral, null=True, blank=True, on_delete=models.PROTECT, related_name='transferencias_responsabilidad')
    responsable_anterior = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    responsable_nuevo = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    cuadrilla = models.ForeignKey(Cuadrilla, on_delete=models.PROTECT, related_name='transferencias_responsabilidad')
    huerto = models.ForeignKey(Huerto, null=True, blank=True, on_delete=models.PROTECT, related_name='transferencias_responsabilidad')
    administrador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='transferencias_administrativas')
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    motivo = models.TextField(max_length=2000)
    estado_anterior = models.CharField(max_length=20)
    estado_nuevo = models.CharField(max_length=20)
    asignaciones = models.JSONField(default=list)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()
        permissions = [('gestionar_transferencias_responsabilidad', 'Transferir tareas e incidencias laborales')]


class PrecioFruta(models.Model):
    variedad = models.OneToOneField(VariedadManzana, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name='precio_configurado')
    fruta = models.CharField('Fruta', max_length=100)
    clave = models.CharField(max_length=100, editable=False)
    unidad_pago = models.CharField('Unidad de pago', max_length=5, choices=Cosecha.UnidadPago.choices)
    precio = models.DecimalField('Precio (CLP por unidad)', max_digits=12, decimal_places=2,
                                 validators=[MinValueValidator(Decimal('0'))])
    actualizada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('fruta', 'unidad_pago')
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=['clave', 'unidad_pago'], name='precio_fruta_unidad')]

    @staticmethod
    def normalizar(fruta):
        return ' '.join(fruta.split()).casefold()

    def save(self, *args, **kwargs):
        self.fruta = ' '.join(self.fruta.split())
        self.clave = self.normalizar(self.fruta)
        super().save(*args, **kwargs)


class HistorialPrecioFruta(models.Model):
    precio = models.ForeignKey(PrecioFruta, on_delete=models.PROTECT, related_name='historial')
    fruta = models.CharField(max_length=100)
    precio_anterior = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    precio_nuevo = models.DecimalField(max_digits=12, decimal_places=2)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    accion = models.CharField(max_length=20, choices=[('crear', 'Precio inicial'), ('editar', 'Cambio de precio'),
                                                    ('anterior', 'Precio anterior a la activación del historial')])

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class PrecioFrutaVigencia(models.Model):
    """Snapshot administrativo de vigencia; no reemplaza precios usados."""
    variedad = models.ForeignKey(VariedadManzana, on_delete=models.PROTECT, related_name='vigencias_precio')
    unidad = models.CharField(max_length=12, default='kilos')
    moneda = models.CharField(max_length=3, default='CLP')
    valor = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0'))])
    desde = models.DateField()
    hasta = models.DateField(null=True, blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    motivo = models.CharField(max_length=500)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-desde', '-pk')
        default_permissions = ()

    def clean(self):
        if self.hasta and self.hasta < self.desde:
            raise ValidationError({'hasta': 'La fecha final debe ser posterior o igual a la inicial.'})


class TarifaProduccion(models.Model):
    UNIDADES = (('kilos', 'CLP por kilogramo'), ('capachos', 'CLP por capacho'), ('bins', 'CLP por bin'))
    unidad = models.CharField(max_length=12, choices=UNIDADES)
    moneda = models.CharField(max_length=3, default='CLP')
    valor = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0'))])
    desde = models.DateField()
    hasta = models.DateField(null=True, blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    motivo = models.CharField(max_length=500)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('unidad', '-desde', '-pk')
        default_permissions = ()

    def clean(self):
        if self.hasta and self.hasta < self.desde:
            raise ValidationError({'hasta': 'La fecha final debe ser posterior o igual a la inicial.'})


class HistorialCosecha(models.Model):
    cosecha = models.ForeignKey(Cosecha, on_delete=models.PROTECT, related_name='historial')
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(default=timezone.now)
    accion = models.CharField(max_length=30)
    cambios = models.JSONField(default=dict)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()


class HistorialTrabajador(models.Model):
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='historial')
    fecha = models.DateTimeField(auto_now_add=True)
    descripcion = models.CharField(max_length=200)
    cambios = models.JSONField(default=dict)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ('-fecha', '-pk')
        permissions = [('consultar_historial_rrhh', 'Consultar historial laboral de Recursos Humanos')]


class RecepcionBodega(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    producto = models.CharField(max_length=100)
    ubicacion = models.CharField('Ubicación en bodega', max_length=120)
    kilos = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    cajas = models.PositiveIntegerField(default=0)
    observaciones = models.TextField(blank=True, max_length=2000)
    fecha = models.DateTimeField(default=timezone.now, editable=False)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    # Nulos para conservar las recepciones antiguas sin inventar su origen.
    cosecha = models.ForeignKey(Cosecha, null=True, blank=True, on_delete=models.PROTECT, related_name='recepciones')
    trabajador = models.ForeignKey(Trabajador, null=True, blank=True, editable=False, on_delete=models.PROTECT, related_name='+')
    variedad = models.ForeignKey(VariedadManzana, null=True, blank=True, editable=False, on_delete=models.PROTECT, related_name='+')
    predio = models.CharField(max_length=120, blank=True, default='', editable=False)
    huerto = models.CharField(max_length=120, blank=True, default='', editable=False)
    cuartel = models.CharField(max_length=120, blank=True, default='', editable=False)
    calidad = models.CharField(max_length=20, default='sin_clasificar', choices=[
        ('sin_clasificar', 'Sin clasificar'), ('primera', 'Primera'), ('segunda', 'Segunda'), ('descarte', 'Descarte')])
    estado = models.CharField(max_length=20, default='recibido', choices=[('recibido', 'Recibido'), ('en_revision', 'En revisión')])
    bodega = models.ForeignKey('BodegaInventario', null=True, blank=True, on_delete=models.PROTECT, related_name='recepciones')

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()
        permissions = [('gestionar_bodega', 'Registrar y consultar recepciones de bodega')]


class BodegaInventario(models.Model):
    codigo = models.CharField(max_length=40, unique=True)
    nombre = models.CharField(max_length=120)
    ubicacion = models.CharField(max_length=240, blank=True, default='')
    descripcion = models.TextField(blank=True, default='', max_length=2000)
    activa = models.BooleanField(default=True)
    creada_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('nombre', 'codigo')
        default_permissions = ()

    def clean(self):
        self.codigo = self.codigo.strip().upper()
        self.nombre = self.nombre.strip()
        if not self.codigo or not self.nombre:
            raise ValidationError('Código y nombre de bodega son obligatorios.')

    def __str__(self):
        return f'{self.nombre} ({self.codigo})'


class CategoriaInventario(models.Model):
    clave = models.CharField(max_length=40, unique=True)
    nombre = models.CharField(max_length=120, unique=True)
    activa = models.BooleanField(default=True)

    class Meta:
        default_permissions = ()


class UnidadMedidaInventario(models.Model):
    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=80, unique=True)
    es_decimal = models.BooleanField(default=True)

    class Meta:
        default_permissions = ()


class ProductoInventario(models.Model):
    codigo = models.CharField(max_length=60, unique=True)
    nombre = models.CharField(max_length=160)
    categoria = models.ForeignKey(CategoriaInventario, on_delete=models.PROTECT, related_name='productos')
    descripcion = models.TextField(blank=True, default='', max_length=2000)
    unidad = models.ForeignKey(UnidadMedidaInventario, on_delete=models.PROTECT, related_name='productos')
    stock_minimo = models.DecimalField(max_digits=16, decimal_places=3, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    controla_lote = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    variedad = models.ForeignKey(VariedadManzana, null=True, blank=True, on_delete=models.PROTECT, related_name='productos_inventario')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('nombre', 'codigo')
        default_permissions = ()


class LoteInventario(models.Model):
    producto = models.ForeignKey(ProductoInventario, on_delete=models.PROTECT, related_name='lotes')
    codigo = models.CharField(max_length=80)
    vencimiento = models.DateField(null=True, blank=True)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('producto', 'codigo'), name='lote_producto_codigo_unico')]
        default_permissions = ()


class ExistenciaInventario(models.Model):
    bodega = models.ForeignKey(BodegaInventario, on_delete=models.PROTECT, related_name='existencias')
    producto = models.ForeignKey(ProductoInventario, on_delete=models.PROTECT, related_name='existencias')
    lote = models.ForeignKey(LoteInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='existencias')
    cantidad = models.DecimalField(max_digits=16, decimal_places=3, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    inicializado = models.BooleanField(default=False)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('bodega', 'producto', 'lote'), name='existencia_bodega_producto_lote_unica')]
        default_permissions = ()


class MovimientoInventario(models.Model):
    ENTRADA = 'entrada'
    SALIDA = 'salida'
    TIPOS = ((ENTRADA, 'Entrada'), (SALIDA, 'Salida'))
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotencia = models.UUIDField(unique=True)
    tipo = models.CharField(max_length=10, choices=TIPOS)
    bodega = models.ForeignKey(BodegaInventario, on_delete=models.PROTECT, related_name='movimientos')
    producto = models.ForeignKey(ProductoInventario, on_delete=models.PROTECT, related_name='movimientos')
    lote = models.ForeignKey(LoteInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='movimientos')
    cantidad = models.DecimalField(max_digits=16, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    saldo_anterior = models.DecimalField(max_digits=16, decimal_places=3)
    saldo_posterior = models.DecimalField(max_digits=16, decimal_places=3)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    motivo = models.CharField(max_length=500)
    referencia = models.CharField(max_length=160, blank=True, default='')
    recepcion = models.ForeignKey(RecepcionBodega, null=True, blank=True, on_delete=models.PROTECT, related_name='movimientos_inventario')
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-creado_en', '-id')
        default_permissions = ()


class DespachoInventario(models.Model):
    BORRADOR = 'borrador'
    CONFIRMADO = 'confirmado'
    CANCELADO = 'cancelado'
    ESTADOS = ((BORRADOR, 'Borrador'), (CONFIRMADO, 'Confirmado'), (CANCELADO, 'Cancelado'))
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    bodega = models.ForeignKey(BodegaInventario, on_delete=models.PROTECT, related_name='despachos')
    destino = models.CharField(max_length=240)
    estado = models.CharField(max_length=12, choices=ESTADOS, default=BORRADOR)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    motivo = models.CharField(max_length=500)
    observaciones = models.TextField(blank=True, default='', max_length=2000)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        default_permissions = ()


class DetalleDespachoInventario(models.Model):
    despacho = models.ForeignKey(DespachoInventario, on_delete=models.PROTECT, related_name='detalles')
    producto = models.ForeignKey(ProductoInventario, on_delete=models.PROTECT, related_name='+')
    lote = models.ForeignKey(LoteInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    cantidad = models.DecimalField(max_digits=16, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])

    class Meta:
        default_permissions = ()


class TransferenciaInventario(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotencia = models.UUIDField(unique=True)
    origen = models.ForeignKey(BodegaInventario, on_delete=models.PROTECT, related_name='transferencias_salida')
    destino = models.ForeignKey(BodegaInventario, on_delete=models.PROTECT, related_name='transferencias_entrada')
    producto = models.ForeignKey(ProductoInventario, on_delete=models.PROTECT, related_name='transferencias')
    lote = models.ForeignKey(LoteInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    cantidad = models.DecimalField(max_digits=16, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    motivo = models.CharField(max_length=500)
    confirmado = models.BooleanField(default=False)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        default_permissions = ()


class AjusteInventario(models.Model):
    TIPOS = (
        ('conteo', 'Diferencia de conteo'), ('merma', 'Merma'),
        ('deterioro', 'Deterioro'), ('perdida', 'Pérdida'),
        ('correccion', 'Corrección autorizada'),
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    existencia = models.ForeignKey(ExistenciaInventario, on_delete=models.PROTECT, related_name='ajustes')
    cantidad = models.DecimalField(max_digits=16, decimal_places=3)
    saldo_anterior = models.DecimalField(max_digits=16, decimal_places=3)
    saldo_posterior = models.DecimalField(max_digits=16, decimal_places=3)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    motivo = models.CharField(max_length=500)
    referencia = models.CharField(max_length=160, blank=True, default='')
    tipo = models.CharField(max_length=20, choices=TIPOS, default='conteo')
    confirmado = models.BooleanField(default=False)
    creado_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        default_permissions = ()


class PrestamoHerramientaInventario(models.Model):
    ESTADOS = (
        ('prestado', 'Prestado'), ('devuelto_parcialmente', 'Devuelto parcialmente'),
        ('devuelto', 'Devuelto'),
    )
    herramienta = models.ForeignKey(ProductoInventario, on_delete=models.PROTECT, related_name='prestamos')
    bodega = models.ForeignKey(BodegaInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='prestamos_herramientas')
    trabajador = models.ForeignKey(Trabajador, on_delete=models.PROTECT, related_name='prestamos_herramientas')
    cantidad = models.DecimalField(max_digits=16, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    devuelta = models.DecimalField(max_digits=16, decimal_places=3, default=Decimal('0'), validators=[MinValueValidator(Decimal('0'))])
    estado = models.CharField(max_length=24, choices=ESTADOS, default='prestado')
    estado_fisico = models.CharField(max_length=40, default='bueno')
    observaciones = models.TextField(blank=True, default='', max_length=2000)
    fecha_prevista_devolucion = models.DateField(null=True, blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    motivo = models.CharField(max_length=500)
    entregada_en = models.DateTimeField(default=timezone.now, editable=False)
    devuelta_en = models.DateTimeField(null=True, blank=True)
    movimiento_salida = models.ForeignKey(MovimientoInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='prestamos_entregados')
    movimiento_devolucion = models.ForeignKey(MovimientoInventario, null=True, blank=True, on_delete=models.PROTECT, related_name='prestamos_devueltos')

    class Meta:
        default_permissions = ()


class MovimientoFinanciero(models.Model):
    """Importes realmente registrados; nunca se generan desde precios estimados."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tipo = models.CharField(max_length=15, choices=[('venta', 'Ingreso por venta'), ('costo', 'Costo de producción'),
                                                  ('gasto', 'Gasto'), ('remuneracion', 'Remuneración pagada')])
    fecha = models.DateField(default=timezone.localdate)
    concepto = models.CharField(max_length=200)
    monto = models.DecimalField('Monto (CLP)', max_digits=18, decimal_places=0, validators=[MinValueValidator(1)])
    variedad = models.ForeignKey(VariedadManzana, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    predio = models.CharField(max_length=120, blank=True, default='')
    huerto = models.CharField(max_length=120, blank=True, default='')
    cuartel = models.CharField(max_length=120, blank=True, default='')
    observaciones = models.TextField(blank=True, max_length=2000)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    registrada_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-fecha', '-registrada_en', '-pk')
        default_permissions = ()

    def clean(self):
        if self.fecha and self.fecha > timezone.localdate():
            raise ValidationError({'fecha': 'No puedes registrar movimientos en una fecha futura.'})
        self.concepto = self.concepto.strip()
        if not self.concepto:
            raise ValidationError({'concepto': 'Indica el concepto del movimiento.'})


class OperacionOffline(models.Model):
    """Comprobante de sincronización: reintentar nunca duplica un registro."""

    id = models.UUIDField(primary_key=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    modulo = models.CharField(max_length=20)
    huella = models.CharField(max_length=64)
    resultado = models.JSONField(default=dict)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        default_permissions = ()


class AuditoriaAccion(models.Model):
    """Registro append-only de acciones de negocio atribuidas por el servidor."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    rol = models.CharField(max_length=80)
    trabajador_nombre = models.CharField(max_length=240, blank=True, default='')
    rut = models.CharField(max_length=20, blank=True, default='')
    accion = models.CharField(max_length=80)
    modulo = models.CharField(max_length=80)
    registro_id = models.CharField(max_length=80, blank=True, default='')
    huerto = models.CharField(max_length=120, blank=True, default='')
    cuadrilla = models.CharField(max_length=240, blank=True, default='')
    valores_anteriores = models.JSONField(default=dict)
    valores_nuevos = models.JSONField(default=dict)
    fecha = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ('-fecha', '-pk')
        default_permissions = ()
        permissions = [('view_auditoriaaccion', 'Consultar auditoria de acciones'),
                       ('consultar_reportes_generales', 'Consultar reportes generales del Administrador'),
                       ('consultar_auditoria_administrador', 'Consultar auditoria del Administrador'),
                       ('consultar_historial_centralizado', 'Consultar historial centralizado del Administrador'),
                       ('consultar_configuracion_sistema', 'Consultar configuracion segura del sistema')]
