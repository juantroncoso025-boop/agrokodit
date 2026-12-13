from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Cosecha, Cuadrilla, EntregaCapacho, HistorialAsignacion, Huerto, Planilla, Trabajador
from .roles import ADMINISTRADOR, COSECHERO, JEFE_CUADRILLA, PLANILLERO, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
                   ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorHuertosCuadrillasFase10Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f10', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f10', password='Admin-12345!')
        cls.jefe = User.objects.create_user('jefe-f10', password='Jefe-12345!')
        cls.planillera = User.objects.create_user('planillera-f10', password='Plan-12345!')
        cls.cosechero = User.objects.create_user('cosechero-f10', password='Cosecha-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.jefe, JEFE_CUADRILLA, actor=cls.root)
        asignar_rol(cls.planillera, PLANILLERO, actor=cls.root)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='F10-A', nombre='Huerto F10')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='C10-A', nombre='Cuadrilla F10', huerto=cls.huerto, responsable=cls.jefe)
        cls.worker = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Fase10', rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero)

    def setUp(self):
        self.client.force_login(self.admin)

    def test_panel_exclusivo_y_menu_integrado(self):
        response = self.client.get(reverse('administrador_huertos_cuadrillas'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Huerto F10')
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('administrador_huertos_cuadrillas')).status_code, 403)

    def test_crea_huerto_y_cuadrilla_con_auditoria(self):
        self.assertEqual(self.client.post(reverse('administrador_huerto_crear'), {'codigo': 'F10-B', 'nombre': 'Huerto B', 'activo': 'on'}).status_code, 302)
        self.assertEqual(self.client.post(reverse('administrador_cuadrilla_crear'), {'codigo': 'C10-B', 'nombre': 'Cuadrilla B', 'huerto': Huerto.objects.get(codigo='F10-B').pk, 'responsable': self.jefe.pk, 'activo': 'on'}).status_code, 302)
        self.assertTrue(Huerto.objects.filter(codigo='F10-B').exists())

    def test_asignacion_reutiliza_historial_y_conserva_qr(self):
        qr = self.worker.qr_uuid
        response = self.client.post(reverse('administrador_asignacion'), {'trabajador': self.worker.pk, 'huerto': self.huerto.pk, 'cuadrilla': self.cuadrilla.pk, 'planillera': self.planillera.pk, 'motivo': 'Asignación Fase 10'})
        self.assertEqual(response.status_code, 302)
        self.worker.refresh_from_db()
        self.assertEqual(self.worker.qr_uuid, qr)
        self.assertEqual(self.worker.cuadrilla_id, self.cuadrilla.pk)
        self.assertTrue(HistorialAsignacion.objects.filter(trabajador=self.worker, motivo='Asignación Fase 10').exists())

    def test_rechaza_responsable_no_jefe_efectivo(self):
        respuesta = self.client.post(reverse('administrador_cuadrilla_crear'), {'codigo': 'C10-X', 'nombre': 'No autorizada', 'huerto': self.huerto.pk, 'responsable': self.admin.pk, 'activo': 'on'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Cuadrilla.objects.filter(codigo='C10-X').exists())

    def test_bloquea_desactivar_huerto_con_trabajadores_activos(self):
        self.worker.huerto = self.huerto; self.worker.cuadrilla = self.cuadrilla; self.worker.save(update_fields=['huerto', 'cuadrilla'])
        self.assertTrue(Trabajador.objects.filter(huerto=self.huerto, activo=True).exists())
        Planilla.objects.create(fecha=date.today(), cuartel='C10', huerto=self.huerto.nombre, creada_por=self.admin)
        respuesta = self.client.post(reverse('administrador_huerto_editar', args=[self.huerto.pk]), {'codigo': self.huerto.codigo, 'nombre': self.huerto.nombre, 'activo': ''})
        self.assertIn(respuesta.status_code, (200, 302))
        self.huerto.refresh_from_db(); self.assertTrue(self.huerto.activo)

    def test_bloquea_reasignacion_con_planilla_abierta(self):
        planilla = Planilla.objects.create(fecha=date.today(), cuartel='C10', huerto=self.huerto.nombre, creada_por=self.admin)
        planilla.trabajadores.add(self.worker)
        otro = Huerto.objects.create(codigo='F10-C', nombre='Huerto C')
        respuesta = self.client.post(reverse('administrador_asignacion'), {'trabajador': self.worker.pk, 'huerto': otro.pk, 'motivo': 'Cambio bloqueado'})
        self.assertEqual(respuesta.status_code, 400)
        self.worker.refresh_from_db(); self.assertNotEqual(self.worker.huerto_id, otro.pk)

    def test_mantiene_produccion_decimal_y_separa_capachos(self):
        self.worker.huerto = self.huerto; self.worker.cuadrilla = self.cuadrilla; self.worker.save(update_fields=['huerto', 'cuadrilla'])
        planilla = Planilla.objects.create(fecha=date.today(), cuartel='C10', huerto=self.huerto.nombre, creada_por=self.admin)
        cosecha = Cosecha.objects.create(trabajador=self.worker, planilla=planilla, kilos=Decimal('12.35'), bins=2, registrada_por=self.admin, actualizada_por=self.admin)
        EntregaCapacho.objects.create(trabajador=self.worker, cantidad=4, planilla=planilla, cosecha=cosecha, registrada_por=self.admin)
        response = self.client.get(reverse('administrador_cuadrilla_detalle', args=[self.cuadrilla.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '12,350'); self.assertContains(response, '4')

    def test_exportaciones_privadas_y_auditadas(self):
        response = self.client.get(reverse('administrador_huertos_cuadrillas_reporte'), {'tipo': 'cuadrillas', 'formato': 'csv'})
        self.assertEqual(response.status_code, 200); self.assertIn('no-store', response['Cache-Control']); self.assertIn('Huerto F10', response.content.decode('utf-8-sig'))
        self.assertEqual(self.client.get(reverse('administrador_huertos_cuadrillas_reporte'), {'formato': 'xml'}).status_code, 400)

    def test_rollback_si_falla_auditoria(self):
        with patch('pagina.administrador_huertos_cuadrillas.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('administrador_huerto_crear'), {'codigo': 'F10-R', 'nombre': 'Rollback', 'activo': 'on'})
        self.assertFalse(Huerto.objects.filter(codigo='F10-R').exists())

    def test_no_hay_eliminacion_de_historial_ni_transferencia_automatica(self):
        self.assertFalse(hasattr(HistorialAsignacion, 'delete_permanente'))
        self.assertNotContains(self.client.get(reverse('administrador_huertos_cuadrillas')), 'transferir tareas')

