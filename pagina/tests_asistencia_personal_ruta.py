from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Trabajador
from .roles import PLANILLERO, asignar_rol, sincronizar_roles


class AsistenciaPersonalRutaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()
        cls.admin = User.objects.create_superuser('admin-asistencia-ruta')
        cls.planillero = User.objects.create_user('planillero-sin-ficha')
        asignar_rol(cls.planillero, PLANILLERO, actor=cls.admin)

    def test_planillero_sin_ficha_no_recibe_enlace_a_ruta_inutilizable(self):
        self.client.force_login(self.planillero)
        respuesta = self.client.get(reverse('panel_planillero'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'href="/trabajador/asistencia/"')
        self.assertEqual(self.client.get(reverse('asistencia_personal')).status_code, 404)

    def test_planillero_con_ficha_recibe_enlace_y_calendario(self):
        Trabajador.objects.create(
            rut=self.planillero.username,
            primer_nombre='Planillero',
            primer_apellido='Demo',
            usuario=self.planillero,
            rol_laboral=Trabajador.RolLaboral.PLANILLERO,
        )
        self.client.force_login(self.planillero)
        panel = self.client.get(reverse('panel_planillero'))
        self.assertContains(panel, 'href="/trabajador/asistencia/"')
        self.assertEqual(self.client.get(reverse('asistencia_personal')).status_code, 200)
