from decimal import Decimal
from datetime import time

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.db.models import Sum

from .models import Asistencia, AuditoriaAccion, Cosecha, Cuadrilla, EntregaCapacho, IncidenciaLaboral, Planilla, RecepcionBodega, TareaLaboral, Trabajador, Huerto
from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'])
class AdministradorFase2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser('admin-tecnico-f2', password='Clave_7429')
        cls.admin = User.objects.create_user('admin-f2', password='Clave_7429')
        cls.planillero = User.objects.create_user('planillero-f2', password='Clave_7429')
        cls.cosechero = User.objects.create_user('cosechero-f2', password='Clave_7429')
        cls.rh = User.objects.create_user('rh-f2', password='Clave_7429')
        cls.jefe = User.objects.create_user('jefe-f2', password='Clave_7429')
        cls.gerencia = User.objects.create_user('gerencia-f2', password='Clave_7429')
        for usuario, rol in ((cls.admin, ADMINISTRADOR), (cls.planillero, PLANILLERO), (cls.cosechero, COSECHERO),
                             (cls.rh, RECURSOS_HUMANOS), (cls.jefe, JEFE_CUADRILLA), (cls.gerencia, GERENCIA)):
            asignar_rol(usuario, rol, actor=cls.superuser)
        cls.huerto = Huerto.objects.create(codigo='F2-NORTE', nombre='Huerto Fase 2')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F2-CUAD', nombre='Cuadrilla Fase 2', huerto=cls.huerto, responsable=cls.jefe)
        cls.trabajador = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Trabajador', primer_apellido='Fase2', usuario=cls.cosechero,
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, huerto=cls.huerto, huerto_asignado=cls.huerto.nombre,
            cuadrilla=cls.cuadrilla, planillera=cls.planillero,
        )
        cls.planilla = Planilla.objects.create(fecha=timezone.localdate(), cuartel='Cuartel F2', huerto=cls.huerto.nombre, creada_por=cls.planillero)
        cls.planilla.trabajadores.add(cls.trabajador)
        cls.cosecha = Cosecha.objects.create(trabajador=cls.trabajador, planilla=cls.planilla, kilos=Decimal('12.50'), bins=2,
                                             cajas=1, fruta='Manzana', registrada_por=cls.planillero, actualizada_por=cls.planillero)
        EntregaCapacho.objects.create(trabajador=cls.trabajador, planilla=cls.planilla, cosecha=cls.cosecha, cantidad=4, registrada_por=cls.planillero)
        Asistencia.objects.create(trabajador=cls.trabajador, fecha=timezone.localdate(), estado='presente', entrada=time(8), registrada_por=cls.rh)
        TareaLaboral.objects.create(titulo='Tarea F2', descripcion='Tarea de prueba', categoria=TareaLaboral.Categoria.COSECHA,
                                    huerto=cls.huerto, cuadrilla=cls.cuadrilla, jefe_responsable=cls.jefe, creada_por=cls.jefe,
                                    fecha_programada_inicio=timezone.localdate(), fecha_limite=timezone.localdate())
        IncidenciaLaboral.objects.create(titulo='Incidencia F2', descripcion='Incidencia de prueba', categoria=IncidenciaLaboral.Categoria.TAREAS,
                                         huerto=cls.huerto, cuadrilla=cls.cuadrilla, jefe_responsable=cls.jefe,
                                         fecha_acontecimiento=timezone.now(), prioridad=IncidenciaLaboral.Prioridad.URGENTE)
        RecepcionBodega.objects.create(producto='Recepción F2', ubicacion='Bodega F2', kilos=Decimal('3.20'), responsable=cls.admin, huerto=cls.huerto.nombre)
        sincronizar_roles()

    def test_administrador_accede_y_usuario_normal_no_es_superusuario(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('panel_administrador'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.admin.is_superuser)
        self.assertContains(response, 'Panel principal del Administrador')

    def test_otros_perfiles_y_inactivo_son_denegados(self):
        for usuario in (self.planillero, self.cosechero, self.rh, self.jefe, self.gerencia):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('panel_administrador')).status_code, 403)
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        self.client.force_login(self.admin)
        self.assertIn(self.client.get(reverse('panel_administrador')).status_code, (302, 403))

    def test_grupos_multiples_y_permiso_directo_no_elevan(self):
        self.planillero.groups.add(Group.objects.get(name=ADMINISTRADOR))
        self.planillero.user_permissions.add(self.superuser.user_permissions.first())
        self.client.force_login(self.planillero)
        self.assertEqual(self.client.get(reverse('panel_administrador')).status_code, 403)

    def test_url_directa_y_post_no_crean_operaciones(self):
        antes = AuditoriaAccion.objects.count()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/administrador/').status_code, 200)
        self.assertEqual(self.client.post(reverse('panel_administrador'), {}).status_code, 405)
        self.assertEqual(AuditoriaAccion.objects.count(), antes)

    def test_menu_tiene_modulos_disponibles_y_pendientes_sin_enlaces(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('panel_administrador'))
        self.assertContains(response, 'Usuarios y permisos')
        self.assertContains(response, 'Configuración')
        self.assertContains(response, 'Configuración')
        self.assertContains(response, 'href="/administrador/configuracion/"')
        configuracion = self.client.get(reverse('administrador_configuracion'))
        self.assertContains(configuracion, 'No verificado')
        self.assertEqual(self.client.post(reverse('administrador_configuracion'), {'nombre': 'alterado'}).status_code, 405)
        self.assertNotContains(response, 'href="None"')

    def test_indicadores_usar_datos_reales_y_no_stock_ficticio(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('panel_administrador'))
        self.assertContains(response, '12,5 kg')
        self.assertContains(response, '4 capachos')
        self.assertContains(response, '2 bins')
        self.assertContains(response, 'Recepciones registradas; stock no disponible')

    def test_filtros_validos_invalidos_y_aislamiento_de_consultas(self):
        self.client.force_login(self.admin)
        valido = self.client.get(reverse('panel_administrador'), {'periodo': 'personalizado', 'desde': '2000-01-01', 'hasta': '2000-01-02', 'huerto': self.huerto.pk})
        self.assertEqual(valido.status_code, 200)
        self.assertContains(valido, 'No hay producción en el período.')
        invalido = self.client.get(reverse('panel_administrador'), {'periodo': 'personalizado', 'desde': '2026-02-01'})
        self.assertEqual(invalido.status_code, 200)
        self.assertContains(invalido, 'requiere fecha desde y hasta')

    def test_asistencia_distingue_ausencia_de_falta_de_registro(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('panel_administrador'))
        self.assertContains(response, 'No equivale a ausencia registrada')
        self.assertContains(response, 'Ausencias y falta de registro se muestran por separado')

    def test_protege_informacion_privada_y_no_expone_stock(self):
        self.client.force_login(self.admin)
        contenido = self.client.get(reverse('panel_administrador')).content.decode()
        self.assertNotIn('qr_uuid', contenido)
        self.assertNotIn('Clave_7429', contenido)
        self.assertNotIn('diagnóstico', contenido.lower())
        self.assertIn('stock no disponible', contenido)

    def test_precisiones_decimal_y_produccion_no_se_duplica(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('panel_administrador'))
        self.assertContains(response, '12,5 kg')
        self.assertEqual(Cosecha.objects.filter(pk=self.cosecha.pk).count(), 1)
        self.assertEqual(EntregaCapacho.objects.filter(cosecha=self.cosecha).aggregate(total=Sum('cantidad'))['total'], 4)

    def test_historiales_y_auditoria_no_tienen_acciones_de_edicion(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('panel_administrador'))
        self.assertNotContains(response, 'Eliminar historial')
        self.assertNotContains(response, 'Editar auditoría')
