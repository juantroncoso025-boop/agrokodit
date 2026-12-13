from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Cosecha, EntregaCapacho, Planilla, Trabajador, Huerto, Cuadrilla, VariedadManzana
from .roles import ADMINISTRADOR, COSECHERO, PLANILLERO, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorPlanillasFase8Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f8', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f8', password='Admin-12345!')
        cls.planillero = User.objects.create_user('planillero-f8', password='Plan-12345!')
        cls.cosechero = User.objects.create_user('cosechero-f8', password='Cos-12345!')
        sincronizar_roles(using='default')
        for user, role in ((cls.admin, ADMINISTRADOR), (cls.planillero, PLANILLERO), (cls.cosechero, COSECHERO)):
            asignar_rol(user, role, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='F8-H', nombre='Huerto Fase 8')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F8-C', nombre='Cuadrilla Fase 8', huerto=cls.huerto)
        cls.worker = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Planillas', rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero, huerto=cls.huerto, huerto_asignado=cls.huerto.nombre, cuadrilla=cls.cuadrilla, planillera=cls.planillero)
        cls.planilla = Planilla.objects.create(fecha=timezone.localdate(), cuartel='F8', huerto=cls.huerto.nombre, creada_por=cls.planillero)
        cls.planilla.trabajadores.add(cls.worker)
        cls.variedad = VariedadManzana.objects.create(nombre='Gala F8', creada_por=cls.admin)

    def setUp(self):
        self.client.force_login(self.admin)

    def _cosecha(self):
        cosecha = Cosecha.objects.create(trabajador=self.worker, planilla=self.planilla, cajas=2, bins=3, kilos=Decimal('12.50'), fruta='Gala', variedad=self.variedad, registrada_por=self.planillero, actualizada_por=self.planillero)
        EntregaCapacho.objects.create(trabajador=self.worker, planilla=self.planilla, cosecha=cosecha, cantidad=7, registrada_por=self.planillero)
        return cosecha

    def test_acceso_exclusivo_y_rutas(self):
        self.assertEqual(self.client.get(reverse('administrador_planillas')).status_code, 200)
        self.client.force_login(self.planillero)
        self.assertEqual(self.client.get(reverse('administrador_planillas')).status_code, 403)
        self.assertEqual(self.client.get(reverse('administrador_planilla_detalle', args=[self.planilla.pk])).status_code, 403)

    def test_indicadores_separan_capachos_kilos_bins(self):
        self._cosecha()
        response = self.client.get(reverse('administrador_planillas'))
        self.assertEqual(response.context['resumen']['capachos'], 7)
        self.assertEqual(response.context['resumen']['kilos'], Decimal('12.50'))
        self.assertEqual(response.context['resumen']['bins'], 3)
        self.assertNotContains(response, 'Registrar capacho')

    def test_filtros_backend_y_paginacion(self):
        for i in range(51):
            Planilla.objects.create(fecha=timezone.localdate(), cuartel=f'F8-{i}', huerto=f'{self.huerto.nombre}-{i}', creada_por=self.planillero)
        response = self.client.get(reverse('administrador_planillas'), {'rut': self.worker.rut, 'page': 2})
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(response.context['pagina'].object_list), 50)
        self.assertEqual(self.client.get(reverse('administrador_planillas'), {'desde': '2026-02-02', 'hasta': '2026-02-01'}).status_code, 200)

    def test_detalle_muestra_evidencia_y_no_privacidad(self):
        self._cosecha()
        response = self.client.get(reverse('administrador_planilla_detalle', args=[self.planilla.pk]))
        self.assertContains(response, '12,50')
        self.assertContains(response, '7')
        self.assertNotContains(response, 'password1')
        self.assertNotContains(response, 'QR privado')

    def test_planilla_cerrada_sigue_siendo_solo_lectura(self):
        self._cosecha()
        self.planilla.cerrada = True
        self.planilla.save(update_fields=['cerrada'])
        before = (Cosecha.objects.count(), EntregaCapacho.objects.count())
        self.assertEqual(self.client.get(reverse('administrador_planilla_detalle', args=[self.planilla.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('administrador_planilla_cierre', args=[self.planilla.pk]), {'confirmacion': '1'}).status_code, 403)
        self.planilla.refresh_from_db()
        self.assertTrue(self.planilla.cerrada)
        self.assertEqual(before, (Cosecha.objects.count(), EntregaCapacho.objects.count()))

    def test_cierre_administrativo_bloqueado_por_limitacion_offline(self):
        response = self.client.post(reverse('administrador_planilla_cierre', args=[self.planilla.pk]), {'confirmacion': '1'})
        self.assertEqual(response.status_code, 403)
        self.planilla.refresh_from_db()
        self.assertFalse(self.planilla.cerrada)

    def test_exportaciones_privadas(self):
        self._cosecha()
        for formato in ('csv', 'xlsx', 'pdf'):
            response = self.client.get(reverse('administrador_planillas_reporte'), {'formato': formato})
            self.assertEqual(response.status_code, 200)
            self.assertIn('no-store', response['Cache-Control'])

    def test_fallo_auditoria_impide_entrega(self):
        with patch('pagina.administrador_planillas.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                self.client.get(reverse('administrador_planillas_reporte'), {'formato': 'csv'})

    def test_consultas_no_crean_produccion_ni_asistencia(self):
        antes = (Cosecha.objects.count(), EntregaCapacho.objects.count())
        self.client.get(reverse('administrador_planillas'))
        self.client.get(reverse('administrador_planilla_detalle', args=[self.planilla.pk]))
        self.assertEqual(antes, (Cosecha.objects.count(), EntregaCapacho.objects.count()))

    def test_no_modifica_asistencia_automatica_ni_offline(self):
        before = Planilla.objects.get(pk=self.planilla.pk).cerrada
        self.client.get(reverse('administrador_planillas'), {'periodo': 'dia'})
        self.assertEqual(Planilla.objects.get(pk=self.planilla.pk).cerrada, before)
