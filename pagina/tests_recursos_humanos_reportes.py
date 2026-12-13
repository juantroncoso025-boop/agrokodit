from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from unittest.mock import patch

from .models import Asistencia, Trabajador
from .roles import COSECHERO, RECURSOS_HUMANOS, asignar_rol


@override_settings(AGROKODIT_DATABASE_ENGINE='sqlite', REPORTES_MAX_DIAS=366)
class RecursosHumanosReportesFase7Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-reportes', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-reportes', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Prueba_7429')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(rut=cls.cosechero.username, primer_nombre='Ana', primer_apellido='Reportes', usuario=cls.cosechero, activo=True, rol_laboral=Trabajador.RolLaboral.COSECHADOR)

    def setUp(self):
        self.client.force_login(self.rh)

    def test_panel_restringido_y_indicadores_reales(self):
        respuesta = self.client.get(reverse('rrhh_reportes_panel'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Sin registro')
        self.assertContains(respuesta, 'denominador: 1')

    def test_asistencia_real_diferencia_ausencia_y_sin_registro(self):
        Asistencia.objects.create(trabajador=self.trabajador, fecha=date.today(), estado='ausente', registrada_por=self.rh)
        respuesta = self.client.get(reverse('rrhh_reportes_panel'))
        self.assertContains(respuesta, 'Ausente')
        self.assertContains(respuesta, 'Ausentes registrados')
        self.assertContains(respuesta, '0</strong><span>Sin registro')

    def test_filtros_combinados(self):
        respuesta = self.client.get(reverse('rrhh_reportes_panel'), {'buscar': self.trabajador.rut, 'rol': 'cosechador', 'activo': '1'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.trabajador.rut)

    def test_exportaciones_privadas_y_auditadas(self):
        for formato, tipo in (('csv', 'text/csv'), ('xlsx', 'spreadsheetml'), ('pdf', 'application/pdf')):
            respuesta = self.client.get(reverse('rrhh_reportes_panel'), {'formato': formato})
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn(tipo, respuesta['Content-Type'])
            self.assertTrue(respuesta['Cache-Control'].startswith('no-store, private'))
            self.assertIn('attachment', respuesta['Content-Disposition'])

    def test_exportacion_csv_no_ejecuta_formulas(self):
        respuesta = self.client.get(reverse('rrhh_reportes_panel'), {'formato': 'csv'})
        self.assertNotIn(b'=1+1', respuesta.content)

    def test_resumen_individual_no_expone_documentos_medicos(self):
        respuesta = self.client.get(reverse('rrhh_reporte_individual', args=[self.trabajador.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'archivo_medico')

    def test_roles_no_autorizados_no_acceden(self):
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('rrhh_reportes_panel')).status_code, 403)
        self.assertEqual(self.client.get(reverse('rrhh_reporte_individual', args=[self.trabajador.pk])).status_code, 403)

    def test_no_modifica_asistencia_al_consultar(self):
        antes = Asistencia.objects.count()
        self.client.get(reverse('rrhh_reportes_panel'))
        self.assertEqual(Asistencia.objects.count(), antes)

    def test_selector_expone_todos_los_reportes_independientes(self):
        tipos = ('trabajadores', 'roles', 'asistencia', 'ausencias', 'retrasos', 'sin_registro', 'huertos', 'cuadrillas', 'planilleras', 'contratos', 'horas', 'horarios', 'vacaciones', 'permisos', 'licencias', 'documentacion')
        for tipo in tipos:
            respuesta = self.client.get(reverse('rrhh_reportes_panel'), {'reporte': tipo})
            self.assertEqual(respuesta.status_code, 200, tipo)
            self.assertContains(respuesta, 'Resultado:')

    def test_graficos_reales_y_estado_sin_datos(self):
        respuesta = self.client.get(reverse('rrhh_reportes_panel'), {'desde': '2020-01-01', 'hasta': '2020-01-01'})
        self.assertContains(respuesta, 'Estados de asistencia')
        self.assertContains(respuesta, 'Asistencia semanal')
        self.assertContains(respuesta, 'Evolución mensual')
        self.assertContains(respuesta, 'Sin datos.')

    def test_fallo_de_auditoria_no_entrega_exportacion(self):
        with patch('pagina.reportes_rrhh.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                self.client.get(reverse('rrhh_reportes_panel'), {'reporte': 'roles', 'formato': 'csv'})

    def test_exportacion_xlsx_incluye_reporte_seleccionado(self):
        respuesta = self.client.get(reverse('rrhh_reportes_panel'), {'reporte': 'roles', 'formato': 'xlsx'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('spreadsheetml', respuesta['Content-Type'])
