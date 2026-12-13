from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .asistencias_atlas import guardar_con_historial
from .models import Asistencia, HistorialAsistencia, HistorialTrabajador, Trabajador
from .roles import COSECHERO, RECURSOS_HUMANOS, asignar_rol


@override_settings(AGROKODIT_DATABASE_ENGINE='sqlite', SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class IntegracionRecursosHumanosFase9Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-integracion', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-integracion', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('11111111-1', password='Prueba_7429')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(rut=cls.cosechero.username, primer_nombre='Cosechero', primer_apellido='Integración', usuario=cls.cosechero, rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        HistorialTrabajador.objects.create(trabajador=cls.trabajador, responsable=cls.rh, descripcion='Registro de integración', cambios={})

    def setUp(self):
        self.client.force_login(self.rh)

    def test_integracion_asistencia_reportes_historial(self):
        asistencia = Asistencia(trabajador=self.trabajador, fecha=date.today(), estado='presente', entrada=time(8), registrada_por=self.rh, origen='automatico_produccion', origen_produccion_id='integracion-1')
        guardar_con_historial(asistencia, self.rh, origen='automatico_produccion', origen_produccion='integracion-1')
        self.assertEqual(Asistencia.objects.filter(trabajador=self.trabajador, fecha=date.today()).count(), 1)
        self.assertEqual(HistorialAsistencia.objects.filter(asistencia=asistencia).count(), 1)
        self.assertEqual(self.client.get(reverse('rrhh_reportes_panel')).status_code, 200)
        historial = self.client.get(reverse('rrhh_historial_trabajador', args=[self.trabajador.pk]))
        self.assertContains(historial, 'integracion-1')

    def test_rrhh_no_accede_a_auditoria_global_ni_produccion(self):
        self.assertEqual(self.client.get(reverse('historial_auditoria')).status_code, 403)
        self.assertEqual(self.client.get(reverse('lista_modulo', args=['cosechas'])).status_code, 403)

    def test_reintento_no_duplica_asistencia(self):
        asistencia = Asistencia(trabajador=self.trabajador, fecha=date.today(), estado='presente', entrada=time(8), registrada_por=self.rh)
        guardar_con_historial(asistencia, self.rh, origen='automatico_produccion', origen_produccion='idempotente')
        self.assertEqual(Asistencia.objects.filter(trabajador=self.trabajador, fecha=date.today()).count(), 1)
