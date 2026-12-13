from datetime import time
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, Cosecha, Cuadrilla, EntregaCapacho, HistorialCosecha, Huerto, Planilla, Trabajador, VariedadManzana
from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorProduccionFase7Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f7', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f7', password='Admin-12345!')
        cls.planillero = User.objects.create_user('planillero-f7', password='Plan-12345!')
        cls.cosechero = User.objects.create_user('cosechero-f7', password='Cos-12345!')
        cls.rh = User.objects.create_user('rh-f7', password='Rh-12345!')
        cls.jefe = User.objects.create_user('jefe-f7', password='Jefe-12345!')
        cls.gerencia = User.objects.create_user('gerencia-f7', password='Ger-12345!')
        sincronizar_roles(using='default')
        for user, role in ((cls.admin, ADMINISTRADOR), (cls.planillero, PLANILLERO), (cls.cosechero, COSECHERO), (cls.rh, RECURSOS_HUMANOS), (cls.jefe, JEFE_CUADRILLA), (cls.gerencia, GERENCIA)):
            asignar_rol(user, role, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='F7-H', nombre='Huerto Fase 7')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F7-C', nombre='Cuadrilla Fase 7', huerto=cls.huerto, responsable=cls.jefe)
        cls.worker = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Rendimiento', rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero, huerto=cls.huerto, huerto_asignado=cls.huerto.nombre, cuadrilla=cls.cuadrilla, planillera=cls.planillero)
        cls.planilla = Planilla.objects.create(fecha=timezone.localdate(), cuartel='Cuartel F7', huerto=cls.huerto.nombre, creada_por=cls.planillero)
        cls.planilla.trabajadores.add(cls.worker)
        cls.variedad = VariedadManzana.objects.create(nombre='Gala F7', creada_por=cls.admin)

    def setUp(self):
        self.client.force_login(self.admin)

    def cosecha(self):
        return Cosecha.objects.create(trabajador=self.worker, planilla=self.planilla, cajas=2, bins=3, kilos=Decimal('20.50'), fruta='Gala', variedad=self.variedad, registrada_por=self.planillero, actualizada_por=self.planillero)

    def test_acceso_exclusivo_y_paginacion(self):
        self.assertEqual(self.client.get(reverse('administrador_produccion')).status_code, 200)
        for user in (self.planillero, self.cosechero, self.rh, self.jefe, self.gerencia):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('administrador_produccion')).status_code, 403)

    def test_indicadores_separan_unidades_y_no_registran_capachos(self):
        cosecha = self.cosecha()
        EntregaCapacho.objects.create(trabajador=self.worker, planilla=self.planilla, cosecha=cosecha, cantidad=7, registrada_por=self.planillero)
        response = self.client.get(reverse('administrador_produccion'))
        resumen = response.context['resumen']
        self.assertEqual(resumen['capachos'], 7)
        self.assertEqual(resumen['kilos'], Decimal('20.50'))
        self.assertEqual(resumen['bins'], 3)
        self.assertNotContains(response, 'Registrar capacho')

    def test_filtros_backend_y_decimal(self):
        self.cosecha()
        response = self.client.get(reverse('administrador_produccion'), {'rut': self.worker.rut, 'variedad': self.variedad.pk, 'desde': timezone.localdate().isoformat(), 'hasta': timezone.localdate().isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['resumen']['kilos'], Decimal('20.50'))
        invalido = self.client.get(reverse('administrador_produccion'), {'desde': '2030-01-02', 'hasta': '2030-01-01'})
        self.assertEqual(invalido.status_code, 200)
        self.assertTrue(invalido.context['error_filtros'])

    def test_rendimiento_por_hora_solo_horas_reales(self):
        cosecha = self.cosecha()
        Asistencia.objects.create(trabajador=self.worker, fecha=self.planilla.fecha, estado='presente', entrada=time(8), salida=time(16), registrada_por=self.rh)
        response = self.client.get(reverse('administrador_produccion'))
        self.assertEqual(response.context['resumen']['horas'], Decimal('8.00'))
        self.assertEqual(response.context['resumen']['kilos_hora'], Decimal('2.56'))

    def test_horas_faltantes_nd_y_no_division_por_cero(self):
        self.cosecha()
        response = self.client.get(reverse('administrador_produccion'))
        self.assertIsNone(response.context['resumen']['kilos_hora'])
        self.assertEqual(response.context['resumen']['cobertura_horas'], 0)

    def test_trabajador_individual_e_historial_sin_privacidad(self):
        cosecha = self.cosecha()
        HistorialCosecha.objects.create(cosecha=cosecha, responsable=self.planillero, accion='consulta_f7', cambios={'kilos': '20.50'})
        response = self.client.get(reverse('administrador_produccion_trabajador', args=[self.worker.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.worker.rut)
        self.assertNotContains(response, 'precio_kilo')
        self.assertNotContains(response, 'Tarifa')
        self.assertNotContains(response, 'password1')
        self.assertNotContains(response, 'password2')

    def test_exportaciones_privadas_auditadas_y_sin_formulas(self):
        self.cosecha()
        for formato in ('csv', 'xlsx', 'pdf'):
            response = self.client.get(reverse('administrador_produccion_reporte'), {'formato': formato})
            self.assertEqual(response.status_code, 200)
            self.assertIn('no-store', response['Cache-Control'])
            self.assertNotIn('precio', response.content.decode('utf-8', errors='ignore').lower())

    def test_fallo_auditoria_impide_entrega(self):
        self.cosecha()
        with patch('pagina.administrador_produccion.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                self.client.get(reverse('administrador_produccion_reporte'), {'formato': 'csv'})

    def test_consultas_no_crean_asistencia_ni_produccion(self):
        antes = (Cosecha.objects.count(), Asistencia.objects.count())
        self.client.get(reverse('administrador_produccion'))
        self.client.get(reverse('administrador_produccion_reporte'), {'formato': 'csv'})
        self.assertEqual((Cosecha.objects.count(), Asistencia.objects.count()), antes)

    def test_planilla_cerrada_se_consulta_sin_reabrir(self):
        self.cosecha()
        self.planilla.cerrada = True
        self.planilla.save(update_fields=['cerrada'])
        self.assertEqual(self.client.get(reverse('administrador_produccion')).status_code, 200)
        self.planilla.refresh_from_db()
        self.assertTrue(self.planilla.cerrada)
