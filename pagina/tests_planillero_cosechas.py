from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
import uuid

from .models import Asistencia, AuditoriaAccion, Cosecha, EntregaCapacho, Planilla, Trabajador
from .roles import COSECHERO, PLANILLERO, asignar_rol


class RegistroCosechaPlanilleroTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.planillero = User.objects.create_user('99999999-9', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Prueba_7429')
        asignar_rol(cls.planillero, PLANILLERO, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        cls.ficha_planillero = Trabajador.objects.create(
            rut='99999999-9', primer_nombre='Ana', primer_apellido='Planillera',
            rol_laboral='planillero', huerto_asignado='Huerto Norte',
        )
        cls.trabajador = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Juan', primer_apellido='Pérez',
            rol_laboral='cosechador', usuario=cls.cosechero, huerto_asignado='Huerto Norte',
        )

    def setUp(self):
        self.client.force_login(self.planillero)
        self.client.post(reverse('iniciar_jornada_planillero'))

    def test_busca_por_rut_con_formato_y_nombre(self):
        respuesta = self.client.get(reverse('buscar_trabajador_cosecha_planillero'), {'q': '12.345.678-5'})
        self.assertEqual(respuesta.json()['trabajadores'][0]['rut'], '12345678-5')
        respuesta = self.client.get(reverse('buscar_trabajador_cosecha_planillero'), {'q': 'Pérez'})
        self.assertEqual(len(respuesta.json()['trabajadores']), 1)

    def test_primera_y_segunda_entrega_reutilizan_planilla_y_suman_registros(self):
        datos = {'trabajador': self.trabajador.pk, 'cajas': 2, 'bins': 1, 'kilos': '10.50', 'observaciones': ''}
        self.assertRedirects(self.client.post(reverse('guardar_cosecha_planillero'), datos), reverse('registrar_cosecha_planillero'))
        self.assertRedirects(self.client.post(reverse('guardar_cosecha_planillero'), {**datos, 'cajas': 3}), reverse('registrar_cosecha_planillero'))
        self.assertEqual(Planilla.objects.filter(creada_por=self.planillero, huerto='Huerto Norte').count(), 1)
        self.assertEqual(Cosecha.objects.filter(trabajador=self.trabajador).count(), 2)

    def test_sin_huerto_bloquea_el_registro(self):
        self.ficha_planillero.huerto_asignado = ''
        self.ficha_planillero.save(update_fields=['huerto_asignado'])
        respuesta = self.client.get(reverse('registrar_cosecha_planillero'))
        self.assertContains(respuesta, 'No tienes un huerto asignado')

    def test_listado_guarda_capachos_kilos_y_bines_sin_reemplazar(self):
        datos = {
            'trabajador': self.trabajador.pk, 'capachos': 4, 'cajas': 0,
            'bins': 2, 'kilos': '12.50', 'observaciones': '',
        }
        respuesta = self.client.post(reverse('guardar_cosecha_planillero'), datos)

        self.assertRedirects(respuesta, reverse('registrar_cosecha_planillero'))
        self.assertEqual(EntregaCapacho.objects.get(trabajador=self.trabajador).cantidad, 4)
        cosecha = Cosecha.objects.get(trabajador=self.trabajador)
        self.assertEqual(cosecha.kilos, 12.50)
        self.assertEqual(cosecha.bins, 2)

    def test_listado_reintenta_la_misma_solicitud_sin_duplicar(self):
        solicitud = str(uuid.uuid4())
        datos = {
            'solicitud': solicitud, 'trabajador': self.trabajador.pk, 'capachos': 3,
            'cajas': 0, 'bins': 1, 'kilos': '4.25', 'observaciones': '',
        }
        self.client.post(reverse('guardar_cosecha_planillero'), datos)
        self.client.post(reverse('guardar_cosecha_planillero'), datos)

        self.assertEqual(EntregaCapacho.objects.filter(trabajador=self.trabajador).count(), 1)
        self.assertEqual(Cosecha.objects.filter(trabajador=self.trabajador).count(), 1)

    def test_cosechero_ve_cajas_acumuladas_y_entregas_del_dia(self):
        datos = {'trabajador': self.trabajador.pk, 'cajas': 2, 'bins': 0, 'kilos': '10', 'observaciones': ''}
        self.client.post(reverse('guardar_cosecha_planillero'), datos)
        self.client.post(reverse('guardar_cosecha_planillero'), {**datos, 'cajas': 3})

        self.client.force_login(self.cosechero)
        respuesta = self.client.get(reverse('resumen_produccion_personal'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['hoy'], 5)
        self.assertEqual(respuesta.json()['total'], 5)
        self.assertEqual(len(respuesta.json()['dias']), 1)
        self.assertEqual(len(respuesta.json()['dias'][0]['entregas']), 2)
        self.assertEqual(respuesta.json()['dias'][0]['fecha'], timezone.localdate().strftime('%d/%m/%Y'))

    def test_endpoint_produccion_personal_rechaza_otros_roles(self):
        respuesta = self.client.get(reverse('resumen_produccion_personal'))
        self.assertEqual(respuesta.status_code, 403)

    def test_cierre_requiere_confirmacion_guarda_termino_y_bloquea_registros(self):
        planilla = Planilla.objects.get(creada_por=self.planillero)
        url = reverse('finalizar_jornada_planillero', args=[planilla.pk])
        self.assertRedirects(self.client.post(url), reverse('cierre_jornada_planillero', args=[planilla.pk]))
        planilla.refresh_from_db()
        self.assertFalse(planilla.cerrada)
        self.client.post(url, {'confirmar': 'on'})
        planilla.refresh_from_db()
        self.assertTrue(planilla.cerrada)
        self.assertIsNotNone(planilla.jornada_finalizada_en)
        respuesta = self.client.post(reverse('guardar_cosecha_planillero'), {
            'trabajador': self.trabajador.pk, 'cajas': 1, 'bins': 0, 'kilos': '1', 'observaciones': '',
        })
        self.assertEqual(respuesta.status_code, 400)

    def test_correccion_exige_motivo_y_audita_valor_original(self):
        self.client.post(reverse('guardar_cosecha_planillero'), {
            'trabajador': self.trabajador.pk, 'cajas': 1, 'bins': 1, 'kilos': '10', 'observaciones': '',
        })
        cosecha = Cosecha.objects.get(trabajador=self.trabajador)
        respuesta = self.client.post(reverse('corregir_entrega_planillero', args=[cosecha.pk]), {
            'cajas': 2, 'bins': 1, 'kilos': '12', 'motivo': 'Se digitó mal la entrega',
        })
        self.assertRedirects(respuesta, reverse('detalle_planilla', args=[cosecha.planilla_id]))
        cosecha.refresh_from_db()
        self.assertEqual(cosecha.kilos, 12)
        self.assertEqual(cosecha.historial.first().cambios['kilos']['antes'], '10.00')
        self.assertEqual(cosecha.historial.first().cambios['motivo'], 'Se digitó mal la entrega')
        self.assertTrue(AuditoriaAccion.objects.filter(accion='corregir_entrega', registro_id=str(cosecha.pk)).exists())

    def test_historial_planillas_filtra_por_fecha(self):
        respuesta = self.client.get(reverse('historial_planillas_planillero'), {'fecha': timezone.localdate().isoformat()})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(list(respuesta.context['planillas']), list(Planilla.objects.filter(creada_por=self.planillero)))

    def test_detalle_planilla_muestra_asistencia_de_sus_trabajadores(self):
        planilla = Planilla.objects.get(creada_por=self.planillero)
        planilla.trabajadores.add(self.trabajador)
        Asistencia.objects.create(trabajador=self.trabajador, fecha=planilla.fecha,
                                  estado='presente', entrada='08:00', registrada_por=self.planillero)
        respuesta = self.client.get(reverse('detalle_planilla', args=[planilla.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Presente')
