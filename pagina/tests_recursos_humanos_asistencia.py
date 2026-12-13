import json
from datetime import time, timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, AuditoriaAccion, HistorialAsistencia, Trabajador
from .qr_asistencia import codigo_trabajador
from .roles import COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


@override_settings(SINCRONIZAR_ASISTENCIAS_ATLAS=False, CUENTAS_PRUEBA_PERMITIDAS=True, ATLAS_DESHABILITADO=True)
class RecursosHumanosAsistenciaFase2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-f2', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-f2', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('55555555-5', password='Prueba_7429')
        cls.planillero = User.objects.create_user('66666666-6', password='Prueba_7429')
        cls.supervisor = User.objects.create_user('77777777-7', password='Prueba_7429')
        for usuario, rol in ((cls.rh, RECURSOS_HUMANOS), (cls.cosechero, COSECHERO),
                             (cls.planillero, PLANILLERO), (cls.supervisor, SUPERVISOR)):
            asignar_rol(usuario, rol, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(
            rut=cls.cosechero.username, primer_nombre='Rosa', primer_apellido='Pérez',
            usuario=cls.cosechero, rol_laboral=Trabajador.RolLaboral.COSECHADOR,
            huerto_asignado='Norte', supervisor=cls.supervisor, planillera=cls.planillero,
        )
        cls.otro = Trabajador.objects.create(
            rut='88888888-8', primer_nombre='Juan', primer_apellido='Soto',
            rol_laboral=Trabajador.RolLaboral.PLANILLERO, huerto_asignado='Sur',
        )

    def setUp(self):
        self.client.force_login(self.rh)
        self.fecha = timezone.localdate()

    def datos(self, trabajador=None, estado='presente', entrada='08:00', salida='', fecha=None):
        return {'trabajador': (trabajador or self.trabajador).pk, 'fecha': (fecha or self.fecha).isoformat(),
                'estado': estado, 'entrada': entrada, 'salida': salida, 'observaciones': 'Registro de prueba'}

    def crear(self, **kwargs):
        obj = Asistencia(trabajador=kwargs.pop('trabajador', self.trabajador), fecha=kwargs.pop('fecha', self.fecha),
                         registrada_por=self.rh, **kwargs)
        obj.save()
        return obj

    def test_acceso_panel_especifico(self):
        respuesta = self.client.get(reverse('rrhh_asistencia_panel'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Presentes')

    def test_indicadores_usan_datos_reales(self):
        self.crear(estado='presente', entrada=time(8))
        self.crear(trabajador=self.otro, estado='atrasado', entrada=time(9))
        respuesta = self.client.get(reverse('rrhh_asistencia_panel'))
        self.assertEqual(respuesta.context['presentes'], 1)
        self.assertEqual(respuesta.context['atrasados'], 1)
        self.assertEqual(respuesta.context['sin_registro'], 0)
        self.assertEqual(respuesta.context['sin_salida'], 2)

    def test_registro_manual(self):
        respuesta = self.client.post(reverse('rrhh_asistencia_registrar'), self.datos())
        self.assertRedirects(respuesta, reverse('rrhh_asistencia_panel'))
        self.assertTrue(Asistencia.objects.filter(trabajador=self.trabajador, fecha=self.fecha).exists())

    def test_validacion_estado_y_horas(self):
        respuesta = self.client.post(reverse('rrhh_asistencia_registrar'), self.datos(estado='ausente', entrada='08:00'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Asistencia.objects.exists())

    def test_prevence_duplicado(self):
        self.crear(estado='presente', entrada=time(8))
        respuesta = self.client.post(reverse('rrhh_asistencia_registrar'), self.datos())
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Asistencia.objects.count(), 1)

    def test_qr_identifica_nombre_rut_y_estado(self):
        respuesta = self.client.post(reverse('identificar_qr'), data=json.dumps({'codigo': codigo_trabajador(self.trabajador)}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['rut'], self.trabajador.rut)
        self.assertEqual(respuesta.json()['estado_asistencia'], 'Sin registro')

    def test_qr_entrada(self):
        identificacion = self.client.post(reverse('identificar_qr'), data=json.dumps({'codigo': codigo_trabajador(self.trabajador)}), content_type='application/json').json()
        solicitud = '11111111-1111-1111-1111-111111111111'
        respuesta = self.client.post(reverse('registrar_qr'), data=json.dumps({'codigo': codigo_trabajador(self.trabajador), 'confirmacion': identificacion['confirmacion'], 'accion': 'entrada', 'solicitud': solicitud, 'identidad_confirmada': True}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Asistencia.objects.get().estado, 'presente')

    def test_qr_salida_requiere_entrada(self):
        identificacion = self.client.post(reverse('identificar_qr'), data=json.dumps({'codigo': codigo_trabajador(self.trabajador)}), content_type='application/json').json()
        payload = {'codigo': codigo_trabajador(self.trabajador), 'confirmacion': identificacion['confirmacion'], 'accion': 'salida', 'solicitud': '22222222-2222-2222-2222-222222222222', 'identidad_confirmada': True}
        self.assertEqual(self.client.post(reverse('registrar_qr'), data=json.dumps(payload), content_type='application/json').status_code, 409)

    def test_qr_repetido_no_duplica(self):
        identificacion = self.client.post(reverse('identificar_qr'), data=json.dumps({'codigo': codigo_trabajador(self.trabajador)}), content_type='application/json').json()
        payload = {'codigo': codigo_trabajador(self.trabajador), 'confirmacion': identificacion['confirmacion'], 'accion': 'entrada', 'solicitud': '33333333-3333-3333-3333-333333333333', 'identidad_confirmada': True}
        self.client.post(reverse('registrar_qr'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(self.client.post(reverse('registrar_qr'), data=json.dumps(payload), content_type='application/json').status_code, 200)
        self.assertEqual(Asistencia.objects.count(), 1)

    def test_qr_invalido(self):
        respuesta = self.client.post(reverse('identificar_qr'), data=json.dumps({'codigo': 'invalido'}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 400)

    def test_qr_inactivo(self):
        self.trabajador.activo = False
        self.trabajador.save(update_fields=['activo'])
        respuesta = self.client.post(reverse('identificar_qr'), data=json.dumps({'codigo': codigo_trabajador(self.trabajador)}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 400)

    def test_consulta_filtros(self):
        self.crear(estado='presente', entrada=time(8))
        respuesta = self.client.get(reverse('rrhh_asistencia_consulta'), {'buscar': 'Rosa', 'estado': 'presente', 'huerto': 'Norte'})
        self.assertEqual(len(respuesta.context['registros']), 1)

    def test_calendario_individual(self):
        self.crear(estado='atrasado', entrada=time(9))
        respuesta = self.client.get(reverse('rrhh_asistencia_calendario', args=[self.trabajador.pk]), {'anio': self.fecha.year, 'mes': self.fecha.month})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Atrasado')

    def test_correccion_exige_motivo(self):
        asistencia = self.crear(estado='presente', entrada=time(8))
        respuesta = self.client.post(reverse('rrhh_asistencia_corregir', args=[asistencia.pk]), self.datos(salida='17:00'))
        self.assertEqual(respuesta.status_code, 200)
        asistencia.refresh_from_db()
        self.assertIsNone(asistencia.salida)

    def test_correccion_guarda_historial_responsable_y_motivo(self):
        asistencia = self.crear(estado='presente', entrada=time(8))
        respuesta = self.client.post(reverse('rrhh_asistencia_corregir', args=[asistencia.pk]), {**self.datos(salida='17:00'), 'motivo': 'Corrección autorizada'})
        self.assertRedirects(respuesta, reverse('rrhh_asistencia_consulta'))
        historial = HistorialAsistencia.objects.get(asistencia=asistencia)
        self.assertEqual(historial.responsable, self.rh)
        self.assertEqual(historial.cambios['motivo']['despues'], 'Corrección autorizada')

    def test_correccion_reinicia_validacion(self):
        asistencia = self.crear(estado='presente', entrada=time(8))
        asistencia.validada = True
        asistencia.validada_por = self.admin
        asistencia.save(update_fields=['validada', 'validada_por'])
        self.client.post(reverse('rrhh_asistencia_corregir', args=[asistencia.pk]), {**self.datos(salida='17:00'), 'motivo': 'Corrección autorizada'})
        asistencia.refresh_from_db()
        self.assertFalse(asistencia.validada)
        self.assertIsNone(asistencia.validada_por)

    def test_rollback_si_falla_auditoria(self):
        asistencia = self.crear(estado='presente', entrada=time(8))
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('fallo simulado')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('rrhh_asistencia_corregir', args=[asistencia.pk]), {**self.datos(salida='17:00'), 'motivo': 'Corrección autorizada'})
        asistencia.refresh_from_db()
        self.assertIsNone(asistencia.salida)
        self.assertEqual(HistorialAsistencia.objects.filter(asistencia=asistencia).count(), 0)

    def test_auditoria_exitosa(self):
        self.client.post(reverse('rrhh_asistencia_registrar'), self.datos())
        self.assertTrue(AuditoriaAccion.objects.filter(usuario=self.rh, modulo='asistencia').exists())

    def test_no_puede_validar(self):
        asistencia = self.crear(estado='presente', entrada=time(8))
        self.assertEqual(self.client.post(reverse('validar_asistencia', args=[asistencia.pk])).status_code, 403)

    def test_no_puede_produccion_planillas_bodega_ni_auditoria(self):
        for url in (reverse('lista_modulo', args=['cosechas']), reverse('lista_modulo', args=['planillas']), reverse('bodega'), reverse('historial_auditoria')):
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (403, 405))

    def test_no_puede_renovar_qr(self):
        qr = self.trabajador.qr_uuid
        respuesta = self.client.post(reverse('cambiar_qr_trabajador', args=[self.trabajador.pk]), {'accion': 'renovar'})
        self.assertEqual(respuesta.status_code, 403)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)

    def test_planillera_personal_se_mantiene_separada(self):
        self.assertEqual(self.trabajador.planillera, self.planillero)
        self.client.post(reverse('rrhh_asistencia_registrar'), self.datos(trabajador=self.otro, estado='presente'))
        self.assertFalse(self.otro.planillas_asignadas.exists())

    def test_integracion_cosechero_consulta_su_asistencia(self):
        self.crear(estado='atrasado', entrada=time(9))
        self.client.force_login(self.cosechero)
        respuesta = self.client.get(reverse('asistencia_personal'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Atrasado')
