import json
import uuid
from datetime import time
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .capachos import guardar_produccion
from .models import Asistencia, AuditoriaAccion, Cosecha, EntregaCapacho, HistorialAsistencia, Planilla, Trabajador
from .qr_asistencia import codigo_trabajador
from .roles import COSECHERO, PLANILLERO, RECURSOS_HUMANOS, asignar_rol


class AsistenciaAutomaticaCosecheroPlanilleraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-auto', password='Prueba_7429')
        cls.planillero = User.objects.create_user('planillero-auto', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-auto', password='Prueba_7429')
        asignar_rol(cls.planillero, PLANILLERO, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        cls.planillera_ficha = Trabajador.objects.create(
            rut='planillero-auto', primer_nombre='Ana', primer_apellido='Planillera',
            usuario=cls.planillero, rol_laboral=Trabajador.RolLaboral.PLANILLERO,
            huerto_asignado='Huerto Norte',
        )
        cls.trabajador = Trabajador.objects.create(
            rut=cls.cosechero.username, primer_nombre='Juan', primer_apellido='Cosechero',
            usuario=cls.cosechero, rol_laboral=Trabajador.RolLaboral.COSECHADOR,
            huerto_asignado='Huerto Norte', planillera=cls.planillero,
        )

    def setUp(self):
        self.client.force_login(self.planillero)
        self.planilla = Planilla.objects.create(fecha=timezone.localdate(), huerto='Huerto Norte', cuartel='Norte', creada_por=self.planillero)
        self.planilla.trabajadores.add(self.trabajador)
        self.codigo = codigo_trabajador(self.trabajador)

    def qr_data(self, cantidad='1'):
        identificacion = self.client.post(reverse('identificar_capachos'), {'codigo': self.codigo}, content_type='application/json').json()
        return {'codigo': self.codigo, 'confirmacion': identificacion['confirmacion'], 'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True, 'cantidad': cantidad, 'planilla': str(self.planilla.pk)}

    def registrar_qr(self, cantidad='1'):
        return self.client.post(reverse('registrar_capachos'), json.dumps(self.qr_data(cantidad)), content_type='application/json')

    def test_primer_capacho_genera_asistencia_de_cosechero_y_planillera(self):
        momento = timezone.now().replace(microsecond=0)
        respuesta = self.registrar_qr('1')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        cosechero = Asistencia.objects.get(trabajador=self.trabajador, fecha=timezone.localdate())
        planillera = Asistencia.objects.get(trabajador=self.planillera_ficha, fecha=timezone.localdate())
        self.assertEqual(cosechero.estado, 'presente')
        self.assertEqual(planillera.estado, 'presente')
        self.assertEqual(cosechero.origen, 'automatico_produccion')
        self.assertTrue(cosechero.origen_produccion_id)
        self.assertIsNone(cosechero.salida)

    def test_diez_capachos_validos_generan_respaldo_y_nueve_no(self):
        respuesta = guardar_produccion(self.planillero, self.trabajador, capachos=9, kilos=0, bins=0, registrada_en=timezone.now(), planilla=self.planilla, origen='lista')
        self.assertFalse(Asistencia.objects.filter(trabajador=self.planillera_ficha).exists())
        guardar_produccion(self.planillero, self.trabajador, capachos=1, kilos=0, bins=0, registrada_en=timezone.now(), planilla=self.planilla, origen='lista')
        self.assertTrue(Asistencia.objects.filter(trabajador=self.planillera_ficha).exists())

    def test_capachos_posteriores_no_duplican_asistencias(self):
        self.registrar_qr('1')
        self.client.post(reverse('registrar_capachos'), json.dumps(self.qr_data('5')), content_type='application/json')
        self.assertEqual(Asistencia.objects.filter(trabajador=self.trabajador, fecha=timezone.localdate()).count(), 1)
        self.assertEqual(Asistencia.objects.filter(trabajador=self.planillera_ficha, fecha=timezone.localdate()).count(), 1)
        self.assertEqual(HistorialAsistencia.objects.filter(asistencia__trabajador=self.planillera_ficha).count(), 1)

    def test_qr_invalido_y_capacho_rechazado_no_generan_asistencia(self):
        self.assertEqual(self.client.post(reverse('identificar_capachos'), {'codigo': 'invalido'}, content_type='application/json').status_code, 400)
        self.assertFalse(Asistencia.objects.exists())
        datos = self.qr_data('0')
        self.assertEqual(self.client.post(reverse('registrar_capachos'), json.dumps(datos), content_type='application/json').status_code, 400)
        self.assertFalse(Asistencia.objects.exists())

    def test_conserva_retraso_y_correccion_manual(self):
        Asistencia.objects.create(trabajador=self.trabajador, fecha=timezone.localdate(), estado='atrasado', entrada=time(8, 30), registrada_por=self.rh)
        self.registrar_qr('1')
        self.assertEqual(Asistencia.objects.get(trabajador=self.trabajador).estado, 'atrasado')
        asistencia = Asistencia.objects.get(trabajador=self.trabajador)
        asistencia.estado = 'ausente'
        asistencia.actualizada_por = self.rh
        asistencia.save(update_fields=['estado', 'actualizada_por'])
        self.client.post(reverse('registrar_capachos'), json.dumps(self.qr_data('2')), content_type='application/json')
        asistencia.refresh_from_db()
        self.assertEqual(asistencia.estado, 'ausente')

    def test_offline_conserva_hora_es_idempotente_y_genera_asistencias(self):
        momento = timezone.now().replace(microsecond=0)
        solicitud = str(uuid.uuid4())
        datos = {'trabajador': self.trabajador.pk, 'planilla': self.planilla.pk, 'cantidad': '1', 'kilos': '0', 'bins': '0', 'registrada_en': momento.isoformat()}
        cuerpo = {'id': solicitud, 'modulo': 'capachos', 'datos': datos}
        primera = self.client.post(reverse('sincronizar_offline'), json.dumps(cuerpo), content_type='application/json')
        segunda = self.client.post(reverse('sincronizar_offline'), json.dumps(cuerpo), content_type='application/json')
        self.assertEqual(primera.status_code, 201, primera.content)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(EntregaCapacho.objects.count(), 1)
        self.assertEqual(Asistencia.objects.get(trabajador=self.trabajador).entrada, timezone.localtime(momento).time())
        self.assertEqual(Asistencia.objects.filter(trabajador=self.planillera_ficha).count(), 1)

    def test_asistencias_aparecen_en_rrhh_y_calendario_personal(self):
        self.registrar_qr('1')
        self.client.force_login(self.rh)
        panel = self.client.get(reverse('rrhh_asistencia_consulta'))
        self.assertContains(panel, self.trabajador.rut)
        self.assertContains(panel, self.planillera_ficha.rut)
        calendario = self.client.get(reverse('rrhh_asistencia_calendario', args=[self.trabajador.pk]))
        self.assertEqual(calendario.status_code, 200)

    def test_iniciar_sesion_y_jornada_no_generan_asistencia(self):
        self.client.logout()
        self.client.login(username=self.planillero.username, password='Prueba_7429')
        self.assertFalse(Asistencia.objects.exists())
        self.client.post(reverse('iniciar_jornada_planillero'))
        self.assertFalse(Asistencia.objects.exists())

    def test_fallo_de_auditoria_revierte_produccion_y_asistencias(self):
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('fallo simulado')):
            with self.assertRaises(RuntimeError):
                self.registrar_qr('1')
        self.assertFalse(EntregaCapacho.objects.exists())
        self.assertFalse(Cosecha.objects.exists())
        self.assertFalse(Asistencia.objects.exists())

    def test_no_amplia_permisos_ni_modifica_qr(self):
        qr = self.trabajador.qr_uuid
        self.assertIn(self.client.get(reverse('cambiar_qr_trabajador', args=[self.trabajador.pk])).status_code, (403, 405))
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)
