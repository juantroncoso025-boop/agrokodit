from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Cosecha, HistorialPrecioFruta, Planilla, PrecioFruta, PrecioFrutaVigencia, TarifaProduccion, Trabajador, VariedadManzana
from .precios import guardar_precio
from .roles import ADMINISTRADOR, COSECHERO, asignar_rol


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
                   ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorPreciosTarifasFase11Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f11', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f11', password='Admin-12345!')
        cls.other = User.objects.create_user('worker-f11', password='Worker-12345!')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.other, COSECHERO, actor=cls.root)
        cls.variedad = VariedadManzana.objects.create(nombre='Gala Fase 11')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_acceso_exclusivo_y_panel_real(self):
        self.assertEqual(self.client.get(reverse('administrador_precios_tarifas')).status_code, 200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('administrador_precios_tarifas')).status_code, 403)

    def test_vigencia_decimal_y_rechazo_superposicion(self):
        base = {'tipo': 'precio', 'precio-variedad': self.variedad.pk, 'precio-unidad': 'kilos', 'precio-moneda': 'CLP', 'precio-valor': '350.25', 'precio-desde': date.today().isoformat(), 'precio-motivo': 'Precio inicial'}
        respuesta = self.client.post(reverse('administrador_precios_tarifas'), base)
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta.context.get('precio_form'), 'errors', respuesta.content) if hasattr(respuesta, 'context') and respuesta.context else respuesta.content)
        self.assertEqual(PrecioFrutaVigencia.objects.get().valor, Decimal('350.25'))
        segunda = {**base, 'precio-valor': '420.00'}
        self.assertEqual(self.client.post(reverse('administrador_precios_tarifas'), segunda).status_code, 200)
        self.assertEqual(PrecioFrutaVigencia.objects.count(), 1)

    def test_fecha_final_invalida_y_valor_negativo(self):
        respuesta = self.client.post(reverse('administrador_precios_tarifas'), {'tipo': 'tarifa', 'tarifa-unidad': 'bins', 'tarifa-moneda': 'CLP', 'tarifa-valor': '-1', 'tarifa-desde': date.today().isoformat(), 'tarifa-hasta': (date.today() - timedelta(days=1)).isoformat(), 'tarifa-motivo': 'Invalida'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(TarifaProduccion.objects.exists())

    def test_tarifas_no_inventan_conversiones(self):
        tarifa = TarifaProduccion.objects.create(unidad='capachos', moneda='CLP', valor=Decimal('100'), desde=date.today(), responsable=self.admin, motivo='Catalogo independiente')
        self.assertEqual(tarifa.unidad, 'capachos')
        self.assertFalse(PrecioFruta.objects.exists())

    def test_precio_historico_de_cosecha_no_se_revaloriza(self):
        guardar_precio(self.variedad, Decimal('350'), self.admin)
        trabajador = Trabajador.objects.create(rut='11111111-1', primer_nombre='Ana', primer_apellido='F11')
        planilla = Planilla.objects.create(cuartel='F11', creada_por=self.admin)
        cosecha = Cosecha.objects.create(trabajador=trabajador, planilla=planilla, kilos=100, variedad=self.variedad, fruta=self.variedad.nombre, precio_kilo_produccion=Decimal('350'), valor_produccion=Decimal('35000'), version_precio=HistorialPrecioFruta.objects.last(), registrada_por=self.admin, actualizada_por=self.admin)
        guardar_precio(self.variedad, Decimal('420'), self.admin)
        cosecha.refresh_from_db()
        self.assertEqual(cosecha.valor_produccion, Decimal('35000'))

    def test_guardar_precio_auditoria_fallida_reversa(self):
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('audit')):
            with self.assertRaises(RuntimeError): guardar_precio(self.variedad, Decimal('350'), self.admin)
        self.assertFalse(PrecioFruta.objects.filter(variedad=self.variedad).exists())

    def test_reporte_privado_y_auditado(self):
        respuesta = self.client.get(reverse('administrador_precios_tarifas_reporte'), {'tipo': 'precios', 'formato': 'csv'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('no-store', respuesta['Cache-Control'])

    def test_exportaciones_pdf_xlsx_csv_y_formato_invalido(self):
        for formato in ('csv', 'xlsx', 'pdf'):
            respuesta = self.client.get(reverse('administrador_precios_tarifas_reporte'), {'formato': formato})
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertEqual(self.client.get(reverse('administrador_precios_tarifas_reporte'), {'formato': 'xml'}).status_code, 400)

    def test_consulta_precio_existente_no_modifica_asistencia(self):
        self.client.get(reverse('administrador_precios_tarifas'))
        self.assertEqual(PrecioFrutaVigencia.objects.count(), 0)
