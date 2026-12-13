from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Cuadrilla, HistorialAsignacion, Huerto, Planilla, Trabajador
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, PLANILLERO, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
                   ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorHuertosCuadrillasFase101Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f101', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f101', password='Admin-12345!')
        cls.jefe = User.objects.create_user('jefe-f101', password='Jefe-12345!')
        cls.planillera = User.objects.create_user('planillera-f101', password='Plan-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.jefe, JEFE_CUADRILLA, actor=cls.root)
        asignar_rol(cls.planillera, PLANILLERO, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='F101-A', nombre='Huerto F101')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='C101-A', nombre='Cuadrilla F101', huerto=cls.huerto, responsable=cls.jefe)
        cls.worker = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Fase101')
        cls.worker2 = Trabajador.objects.create(rut='98765432-1', primer_nombre='Beto', primer_apellido='Fase101')

    def setUp(self):
        self.client.force_login(self.admin)

    def _post_multiple(self, **extra):
        data = {'trabajador': [self.worker.pk, self.worker2.pk], 'huerto': self.huerto.pk, 'cuadrilla': self.cuadrilla.pk, 'planillera': self.planillera.pk, 'motivo': 'Asignacion multiple valida', 'fecha_efectiva': date.today().isoformat()}
        data.update(extra)
        return self.client.post(reverse('administrador_asignaciones_multiples'), data)

    def test_asignacion_multiple_valida_y_referencia_comun(self):
        self.assertEqual(self._post_multiple().status_code, 302)
        self.worker.refresh_from_db(); self.worker2.refresh_from_db()
        self.assertEqual(self.worker.cuadrilla_id, self.cuadrilla.pk)
        self.assertEqual(HistorialAsignacion.objects.filter(motivo__contains='operacion:').count(), 2)

    def test_reasignacion_conserva_historial(self):
        self.assertEqual(self._post_multiple().status_code, 302)
        otro = Huerto.objects.create(codigo='F101-B', nombre='Huerto B')
        respuesta = self.client.post(reverse('administrador_asignacion'), {'trabajador': self.worker.pk, 'huerto': otro.pk, 'motivo': 'Cambio de huerto'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertGreaterEqual(HistorialAsignacion.objects.filter(trabajador=self.worker).count(), 2)

    def test_planillera_no_autorizada_se_rechaza(self):
        otro = User.objects.create_user('no-plan-f101', password='NoPlan-12345!')
        with self.assertRaises(ValidationError):
            self.client.post(reverse('administrador_planillera_asignar'), {'planillera': otro.pk, 'huerto': self.huerto.pk, 'motivo': 'Prueba rechazo'})

    def test_retirar_planillera_limpia_padron(self):
        self._post_multiple(); self.huerto.planilleras.add(self.planillera)
        respuesta = self.client.post(reverse('administrador_planillera_retirar'), {'planillera': self.planillera.pk, 'huerto': self.huerto.pk, 'motivo': 'Retiro autorizado'})
        self.assertEqual(respuesta.status_code, 302)
        self.worker.refresh_from_db(); self.assertIsNone(self.worker.planillera_id)

    def test_planilla_abierta_bloquea_reasignacion(self):
        planilla = Planilla.objects.create(fecha=date.today(), cuartel='F101', huerto=self.huerto.nombre, creada_por=self.admin)
        planilla.trabajadores.add(self.worker)
        otro = Huerto.objects.create(codigo='F101-C', nombre='Huerto C')
        respuesta = self.client.post(reverse('administrador_asignacion'), {'trabajador': self.worker.pk, 'huerto': otro.pk, 'motivo': 'Cambio bloqueado'})
        self.assertEqual(respuesta.status_code, 400)

    def test_auditoria_fallida_revierte_multiple(self):
        with patch('pagina.administrador_huertos_cuadrillas.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError): self._post_multiple()
        self.worker.refresh_from_db(); self.assertIsNone(self.worker.cuadrilla_id)

    def test_rutas_get_historial_y_multiple(self):
        self.assertEqual(self.client.get(reverse('administrador_asignaciones_multiples')).status_code, 200)
        self.assertEqual(self.client.get(reverse('administrador_huertos_cuadrillas_historial')).status_code, 200)

    @override_settings(MONGODB_ACTIVO=True, INVENTARIO_MONGODB_INTEGRIDAD_ACREDITADA=False)
    def test_integridad_inventario_bloquea_ruta_protegida(self):
        respuesta = self.client.post(reverse('administrador_recepcion_crear'), {})
        self.assertIn(respuesta.status_code, (400, 403, 404))

    def test_eliminacion_permanente_no_es_ofrecida(self):
        self.assertFalse(hasattr(Trabajador, 'delete_permanente'))
