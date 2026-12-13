from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Asistencia, Trabajador
from .roles import COSECHERO, asignar_rol


class AsistenciaPersonalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user('12345678-5', password='Prueba_7429')
        cls.admin = User.objects.create_superuser('admin-test', password='Prueba_7429')
        asignar_rol(cls.usuario, COSECHERO, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(
            rut=cls.usuario.username, primer_nombre='Ana', primer_apellido='Prueba',
            usuario=cls.usuario,
        )
        Asistencia.objects.create(
            trabajador=cls.trabajador, fecha=date(2026, 11, 5), estado='presente',
            entrada=time(8, 10), observaciones='Marcación de planilla', registrada_por=cls.admin,
        )
        Asistencia.objects.create(
            trabajador=cls.trabajador, fecha=date(2026, 11, 7), estado='atrasado',
            entrada=time(9, 2), registrada_por=cls.admin,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_calendario_muestra_mes_estados_y_detalle(self):
        respuesta = self.client.get(reverse('asistencia_personal'), {'mes': '2026-11'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Noviembre 2026')
        self.assertContains(respuesta, 'Presente')
        self.assertContains(respuesta, 'Atrasado')
        self.assertContains(respuesta, 'Sin registro')
        self.assertContains(respuesta, 'Marcación de planilla')
        self.assertContains(respuesta, '2026-12')
        self.assertContains(respuesta, '2026-10')

    def test_mes_sin_registros_muestra_estado_vacio(self):
        respuesta = self.client.get(reverse('asistencia_personal'), {'mes': '2099-01'})
        self.assertContains(respuesta, 'No hay registros de asistencia para este mes.')

    def test_no_marca_futuro_o_sin_registro_como_ausente(self):
        respuesta = self.client.get(reverse('asistencia_personal'), {'mes': '2099-01'})
        self.assertContains(respuesta, 'Sin registro')
        self.assertNotContains(respuesta, 'data-estado="Ausente"')

    def test_trabajador_no_accede_al_listado_anterior_ni_puede_escribir(self):
        listado = self.client.get(reverse('lista_modulo', args=['asistencias']))
        self.assertRedirects(listado, reverse('asistencia_personal'))
        self.assertEqual(self.client.post(reverse('asistencia_personal')).status_code, 405)

    def test_no_se_puede_consultar_otra_ficha_por_parametro(self):
        respuesta = self.client.get(reverse('asistencia_personal'), {'trabajador': '999999'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.trabajador.nombre_completo)
