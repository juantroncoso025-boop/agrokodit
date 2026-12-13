import json
import uuid
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .capachos import confirmar_identificacion
from .models import Asistencia, AuditoriaAccion, Cosecha, EntregaCapacho, HistorialAsistencia, Planilla, Trabajador
from .qr_asistencia import codigo_trabajador
from .roles import ADMINISTRADOR, COSECHERO, PLANILLERO, asignar_rol


class CapachosQRTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-capachos', password='Prueba_7429')
        cls.planillero = User.objects.create_user('planillero-capachos', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Prueba_7429')
        asignar_rol(cls.planillero, PLANILLERO, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        Trabajador.objects.create(
            rut='planillero-capachos', primer_nombre='Planillera', primer_apellido='Ana',
            rol_laboral=Trabajador.RolLaboral.PLANILLERO, huerto_asignado='Huerto Norte',
        )
        cls.trabajador = Trabajador.objects.create(
            rut=cls.cosechero.username, primer_nombre='Ana', primer_apellido='Cosechera',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero, huerto_asignado='Huerto Norte',
        )
        cls.codigo = codigo_trabajador(cls.trabajador)

    def post_json(self, nombre, datos):
        return self.client.post(reverse(nombre), json.dumps(datos), content_type='application/json')

    def solicitud(self, cantidad='12'):
        self.client.force_login(self.planillero)
        self.client.post(reverse('iniciar_jornada_planillero'))
        identificada = self.post_json('identificar_capachos', {'codigo': self.codigo}).json()
        return {
            'codigo': self.codigo,
            'confirmacion': identificada['confirmacion'],
            'solicitud': str(uuid.uuid4()),
            'identidad_confirmada': True,
            'cantidad': cantidad,
        }

    def test_qr_permanente_se_muestra_y_no_expone_datos(self):
        self.client.force_login(self.cosechero)
        self.assertContains(self.client.get(reverse('panel_cosechero')), 'QR de cosechero')
        self.assertEqual(self.client.get(reverse('imagen_qr_trabajador', args=[self.trabajador.pk])).status_code, 200)
        self.assertNotIn(self.trabajador.rut, self.codigo)
        self.assertNotIn(self.trabajador.nombre_completo, self.codigo)
        self.assertEqual(self.trabajador.qr_uuid, Trabajador.objects.get(pk=self.trabajador.pk).qr_uuid)

    def test_planillero_registra_entregas_idempotentes_y_cosechero_ve_su_total(self):
        datos = self.solicitud()
        primera = self.post_json('registrar_capachos', datos)
        self.assertEqual(primera.status_code, 200, primera.content)
        self.assertEqual(self.post_json('registrar_capachos', datos).json(), primera.json())
        self.assertEqual(EntregaCapacho.objects.count(), 1)
        self.assertEqual(AuditoriaAccion.objects.filter(modulo='produccion', registro_id=str(EntregaCapacho.objects.get().pk)).count(), 1)

        segunda = self.solicitud('5')
        self.assertEqual(self.post_json('registrar_capachos', segunda).status_code, 200)
        self.assertEqual(EntregaCapacho.objects.count(), 2)
        self.client.force_login(self.cosechero)
        produccion = self.client.get(reverse('historial_cosechas'))
        self.assertContains(produccion, 'Total del d&iacute;a')
        self.assertContains(produccion, '>17<')
        self.assertContains(produccion, '>12<')
        self.assertContains(produccion, '>5<')

    def test_cantidad_invalida_y_permisos_se_validan_en_servidor(self):
        for cantidad in ('0', '-1', '1.5', ''):
            self.assertEqual(self.post_json('registrar_capachos', self.solicitud(cantidad)).status_code, 400)
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('escanear_capachos')).status_code, 403)
        self.assertEqual(self.post_json('identificar_capachos', {'codigo': self.codigo}).status_code, 403)

    def test_qr_guarda_capachos_kilos_y_bines_en_la_misma_entrega(self):
        datos = self.solicitud('7')
        datos.update(kilos='12.50', bins='2')
        respuesta = self.post_json('registrar_capachos', datos)

        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        cosecha = Cosecha.objects.get(trabajador=self.trabajador)
        self.assertEqual(cosecha.kilos, 12.50)
        self.assertEqual(cosecha.bins, 2)
        self.assertEqual(EntregaCapacho.objects.get(trabajador=self.trabajador).cantidad, 7)

    def test_planillera_ve_su_listado_y_resumen_diario(self):
        self.client.force_login(self.planillero)
        pagina = self.client.get(reverse('escanear_capachos'))
        self.assertContains(pagina, self.trabajador.rut)
        datos = self.solicitud('4')
        datos.update(kilos='8.25', bins='1')
        self.assertEqual(self.post_json('registrar_capachos', datos).status_code, 200)
        resumen = self.client.get(reverse('resumen_planillera'))
        self.assertEqual(resumen.status_code, 200)
        fila = resumen.json()['filas'][0]
        self.assertEqual(fila['rut'], self.trabajador.rut)
        self.assertEqual(fila['capachos'], 4)
        self.assertEqual(fila['kilos'], '8.25')
        self.assertEqual(fila['bines'], 1)

    def test_planillera_no_puede_identificar_cosechero_de_otro_huerto(self):
        ajeno = Trabajador.objects.create(
            rut='22222222-2', primer_nombre='Otro', primer_apellido='Huerto',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, huerto_asignado='Huerto Sur',
        )
        self.client.force_login(self.planillero)
        respuesta = self.post_json('identificar_capachos', {'codigo': codigo_trabajador(ajeno)})
        self.assertEqual(respuesta.status_code, 400)

    def test_entrega_confirmada_marca_presente_y_no_duplica_asistencia(self):
        datos = self.solicitud('1')
        respuesta = self.post_json('registrar_capachos', datos)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        asistencia = Asistencia.objects.get(trabajador=self.trabajador, fecha=timezone.localdate())
        self.assertEqual(asistencia.estado, 'presente')
        self.assertEqual(HistorialAsistencia.objects.filter(asistencia=asistencia).count(), 1)
        self.assertEqual(self.post_json('registrar_capachos', datos).status_code, 200)
        self.assertEqual(Asistencia.objects.filter(trabajador=self.trabajador, fecha=timezone.localdate()).count(), 1)
        self.assertEqual(HistorialAsistencia.objects.filter(asistencia=asistencia).count(), 1)

    def test_capacho_cambia_ausente_pero_conserva_atrasado(self):
        ausente = Asistencia.objects.create(
            trabajador=self.trabajador, fecha=timezone.localdate(), estado='ausente',
            registrada_por=self.planillero,
        )
        self.assertEqual(self.post_json('registrar_capachos', self.solicitud('1')).status_code, 200)
        ausente.refresh_from_db()
        self.assertEqual(ausente.estado, 'presente')
        self.assertEqual(HistorialAsistencia.objects.filter(asistencia=ausente).count(), 1)

        atrasado = Asistencia.objects.create(
            trabajador=self.trabajador, fecha=timezone.localdate() - timedelta(days=1),
            estado='atrasado', entrada='08:30', registrada_por=self.planillero,
        )
        datos = self.solicitud('1')
        Planilla.objects.create(fecha=atrasado.fecha, creada_por=self.planillero,
                               huerto='Huerto Norte', cuartel='Huerto Norte')
        datos['registrada_en'] = (timezone.now() - timedelta(days=1)).isoformat()
        self.assertEqual(self.post_json('registrar_capachos', datos).status_code, 200)
        atrasado.refresh_from_db()
        self.assertEqual(atrasado.estado, 'atrasado')

    def test_qr_historico_sin_huerto_requiere_asignacion_en_jornada(self):
        self.client.force_login(self.planillero)
        self.trabajador.huerto_asignado = ''
        self.trabajador.save(update_fields=['huerto_asignado'])
        def identificar():
            return self.post_json('identificar_capachos', {'codigo': self.codigo})
        self.assertIn('no está asignado', identificar().json()['error'])
        self.trabajador.planillera = self.planillero
        self.trabajador.save(update_fields=['planillera'])
        self.client.post(reverse('iniciar_jornada_planillero'))
        self.assertEqual(identificar().json()['rut'], self.trabajador.rut)
        respuesta = self.post_json('registrar_capachos', self.solicitud('1'))
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(EntregaCapacho.objects.get().planilla.creada_por, self.planillero)
        self.assertEqual(Asistencia.objects.get().estado, 'presente')
        otra = User.objects.create_user('otra-planillera')
        asignar_rol(otra, PLANILLERO, actor=self.admin)
        Trabajador.objects.create(rut=otra.username, primer_nombre='Otra', primer_apellido='Planillera',
                                  rol_laboral='planillero', huerto_asignado='Huerto Norte')
        self.client.force_login(otra)
        self.assertEqual(identificar().status_code, 400)
        self.assertFalse(self.client.get(reverse('buscar_trabajador_cosecha_planillero')).json()['trabajadores'])
        self.client.force_login(self.planillero)
        self.trabajador.qr_activo = False
        self.trabajador.save(update_fields=['qr_activo'])
        self.assertIn('revocado', identificar().json()['error'])
