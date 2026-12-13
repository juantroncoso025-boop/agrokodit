from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'])
class AdministradorIntegracionFase15Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f15', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f15', password='Admin-12345!')
        cls.worker = User.objects.create_user('worker-f15', password='Worker-12345!')
        cls.gerencia = User.objects.create_user('gerencia-f15', password='Gerencia-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.worker, COSECHERO, actor=cls.root)
        asignar_rol(cls.gerencia, GERENCIA, actor=cls.root)

    def setUp(self):
        self.client.force_login(self.admin)

    def test_menu_contiene_los_trece_modulos_con_rutas_existentes(self):
        response = self.client.get(reverse('panel_administrador'))
        rutas = ('administrador_usuarios', 'administrador_trabajadores', 'administrador_asistencia',
                 'administrador_cosechas', 'administrador_produccion', 'administrador_planillas',
                 'administrador_bodega', 'administrador_huertos_cuadrillas',
                 'administrador_precios_tarifas', 'administrador_tareas_incidencias',
                 'administrador_reportes_generales', 'administrador_auditoria',
                 'administrador_historial', 'administrador_configuracion')
        for nombre in rutas:
            self.assertTrue(reverse(nombre))
        self.assertContains(response, reverse('administrador_configuracion'))
        self.assertContains(response, reverse('administrador_auditoria'))
        self.assertContains(response, reverse('administrador_historial'))

    def test_rutas_de_consulta_integradas_y_sin_escritura(self):
        for nombre in ('administrador_reportes_generales', 'administrador_auditoria',
                       'administrador_historial', 'administrador_configuracion'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)
        self.assertEqual(self.client.post(reverse('administrador_configuracion'), {'nombre': 'falso'}).status_code, 405)
        self.assertEqual(self.client.post(reverse('administrador_historial'), {'accion': 'delete'}).status_code, 405)

    def test_aislamiento_de_perfiles_y_usuario_inactivo(self):
        for usuario in (self.worker, self.gerencia):
            self.client.force_login(usuario)
            for nombre in ('administrador_reportes_generales', 'administrador_auditoria', 'administrador_historial', 'administrador_configuracion'):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 403)
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('administrador_auditoria')).status_code, 403)

    def test_configuracion_no_afirma_atlas_ni_expone_secretos(self):
        response = self.client.get(reverse('administrador_configuracion'))
        self.assertContains(response, 'No verificado')
        self.assertNotContains(response, 'MONGODB_URI')
        self.assertNotContains(response, 'SECRET_KEY')

    def test_rutas_protegidas_no_conceden_acceso_por_url_directa(self):
        self.client.force_login(self.worker)
        for path in ('/administrador/', '/administrador/usuarios/', '/administrador/bodega/', '/administrador/auditoria/'):
            self.assertEqual(self.client.get(path).status_code, 403)
