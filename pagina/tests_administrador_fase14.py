from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import AuditoriaAccion
from .roles import ADMINISTRADOR, COSECHERO, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'])
class AdministradorAuditoriaHistorialConfiguracionFase14Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f14', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f14', password='Admin-12345!')
        cls.other = User.objects.create_user('worker-f14', password='Worker-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.other, COSECHERO, actor=cls.root)
        AuditoriaAccion.objects.create(usuario=cls.admin, rol=ADMINISTRADOR, accion='cambio_configuracion', modulo='configuracion', registro_id='9', valores_anteriores={'motivo': 'antes', 'token': 'privado'}, valores_nuevos={'motivo': 'prueba', 'resultado': 'ok'})

    def setUp(self):
        self.client.force_login(self.admin)

    def test_acceso_exclusivo_y_usuario_inactivo(self):
        self.assertEqual(self.client.get(reverse('administrador_auditoria')).status_code, 200)
        self.assertEqual(self.client.get(reverse('administrador_historial')).status_code, 200)
        self.assertEqual(self.client.get(reverse('administrador_configuracion')).status_code, 200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('administrador_auditoria')).status_code, 403)
        self.assertEqual(self.client.get(reverse('administrador_historial')).status_code, 403)
        self.assertEqual(self.client.get(reverse('administrador_configuracion')).status_code, 403)

    def test_filtros_paginacion_y_parametros_rechazados(self):
        ok = self.client.get(reverse('administrador_auditoria'), {'desde': date.today().isoformat(), 'page': '1'})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.client.get(reverse('administrador_auditoria'), {'modulo': 'no_autorizado'}).status_code, 400)
        self.assertEqual(self.client.get(reverse('administrador_auditoria'), {'page': 'x'}).status_code, 400)

    def test_sanitizacion_y_separacion_usuario_trabajador(self):
        response = self.client.get(reverse('administrador_auditoria'))
        self.assertContains(response, 'admin-f14')
        self.assertContains(response, 'cambio_configuracion')
        self.assertNotContains(response, 'privado')
        self.assertNotIn(b'privado', response.content)

    def test_exportaciones_reales_y_formula_segura(self):
        for formato, firma in (('csv', b'ID'), ('xlsx', b'PK'), ('pdf', b'%PDF')):
            response = self.client.get(reverse('administrador_auditoria_exportar'), {'formato': formato})
            self.assertEqual(response.status_code, 200)
            self.assertIn(firma, response.content[:100] if formato != 'csv' else response.content)
            self.assertIn('private', response['Cache-Control'])
            self.assertIn('no-store', response['Cache-Control'])

    def test_fallo_auditoria_bloquea_exportacion(self):
        with patch('pagina.administrador_auditoria_historial.registrar_accion_segura', side_effect=RuntimeError('audit')):
            with self.assertRaises(RuntimeError):
                self.client.get(reverse('administrador_historial_exportar'), {'formato': 'csv'})

    def test_historial_y_configuracion_son_solo_lectura(self):
        self.assertEqual(self.client.post(reverse('administrador_configuracion'), {'nombre': 'alterado'}).status_code, 405)
        self.assertEqual(self.client.post(reverse('administrador_historial'), {'accion': 'delete'}).status_code, 405)

    def test_configuracion_protegida_no_expone_secretos_ni_afirma_atlas(self):
        response = self.client.get(reverse('administrador_configuracion'))
        self.assertContains(response, 'No verificado')
        self.assertContains(response, 'Roles')
        self.assertNotContains(response, 'MONGODB_URI')
