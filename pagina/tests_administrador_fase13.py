from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Asistencia, Cosecha, Cuadrilla, EntregaCapacho, Huerto, Planilla, Trabajador, VariedadManzana
from .roles import ADMINISTRADOR, COSECHERO, JEFE_CUADRILLA, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorReportesGeneralesFase13Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f13', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f13', password='Admin-12345!')
        cls.other = User.objects.create_user('jefe-f13', password='Jefe-12345!')
        cls.worker_user = User.objects.create_user('11111111-1', password='Worker-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.other, JEFE_CUADRILLA, actor=cls.root)
        asignar_rol(cls.worker_user, COSECHERO, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='F13-A', nombre='Huerto F13')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F13-A', nombre='Cuadrilla F13', huerto=cls.huerto, responsable=cls.other)
        cls.worker = Trabajador.objects.create(rut='11111111-1', primer_nombre='=Formula', primer_apellido='Fase13', usuario=cls.worker_user, huerto=cls.huerto, cuadrilla=cls.cuadrilla)
        cls.planilla = Planilla.objects.create(fecha=date.today(), cuartel='F13', huerto=cls.huerto.nombre, creada_por=cls.admin)
        cls.variedad = VariedadManzana.objects.create(nombre='Gala F13', creada_por=cls.admin)

    def setUp(self):
        self.client.force_login(self.admin)

    def test_acceso_exclusivo_y_usuario_inactivo(self):
        self.assertEqual(self.client.get(reverse('administrador_reportes_generales')).status_code, 200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('administrador_reportes_generales')).status_code, 403)
        self.admin.is_active = False; self.admin.save(update_fields=['is_active'])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('administrador_reportes_generales')).status_code, 403)

    def test_indicadores_reales_y_separacion_de_unidades(self):
        Asistencia.objects.create(trabajador=self.worker, fecha=date.today(), estado='presente', entrada='08:00', registrada_por=self.admin)
        Cosecha.objects.create(trabajador=self.worker, planilla=self.planilla, kilos=Decimal('12.35'), bins=2, variedad=self.variedad, fruta='Gala', registrada_por=self.admin, actualizada_por=self.admin)
        EntregaCapacho.objects.create(trabajador=self.worker, cantidad=3, planilla=self.planilla, registrada_por=self.admin)
        response = self.client.get(reverse('administrador_reportes_generales'), {'reporte': 'resumen'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '12.35')
        self.assertContains(response, '3')
        self.assertContains(response, 'kg; Cosecha')

    def test_filtros_invalidos_y_paginacion(self):
        self.assertEqual(self.client.get(reverse('administrador_reportes_generales'), {'reporte': 'trabajadores', 'desde': 'no-fecha'}).status_code, 404)
        self.assertEqual(self.client.get(reverse('administrador_reportes_generales'), {'reporte': 'trabajadores', 'page': '1'}).status_code, 200)

    def test_exportaciones_reales_privadas_y_formula_segura(self):
        for formato, encabezado in (('csv', b'Trabajador'), ('xlsx', b'PK'), ('pdf', b'%PDF')):
            response = self.client.get(reverse('administrador_reportes_generales_exportar'), {'reporte': 'trabajadores', 'formato': formato})
            self.assertEqual(response.status_code, 200)
            self.assertIn(encabezado, response.content[:100] if formato != 'csv' else response.content)
            self.assertIn('private', response['Cache-Control'])
            self.assertIn('no-store', response['Cache-Control'])
        csv_response = self.client.get(reverse('administrador_reportes_generales_exportar'), {'reporte': 'trabajadores', 'formato': 'csv'})
        self.assertIn(b"'=Formula", csv_response.content)

    def test_auditoria_fallida_bloquea_entrega(self):
        with patch('pagina.administrador_reportes_generales.registrar_accion_segura', side_effect=RuntimeError('audit')):
            with self.assertRaises(RuntimeError):
                self.client.get(reverse('administrador_reportes_generales_exportar'), {'reporte': 'resumen', 'formato': 'csv'})

    def test_reportes_no_escriben_produccion_ni_asistencia(self):
        antes = (Cosecha.objects.count(), Asistencia.objects.count(), EntregaCapacho.objects.count())
        self.client.get(reverse('administrador_reportes_generales'), {'reporte': 'produccion'})
        self.client.get(reverse('administrador_reportes_generales'), {'reporte': 'asistencia'})
        self.assertEqual(antes, (Cosecha.objects.count(), Asistencia.objects.count(), EntregaCapacho.objects.count()))

    def test_historico_de_exportaciones_solo_consulta(self):
        self.client.get(reverse('administrador_reportes_generales_exportar'), {'reporte': 'resumen', 'formato': 'csv'})
        response = self.client.get(reverse('administrador_reportes_generales'), {'reporte': 'exportaciones'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'exportar_reporte_general')
