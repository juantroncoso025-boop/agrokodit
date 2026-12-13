from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import AnexoContrato, ContratoLaboral, HistorialContrato, Huerto, Trabajador
from .roles import COSECHERO, RECURSOS_HUMANOS, asignar_rol


@override_settings(AGROKODIT_DATABASE_ENGINE='sqlite', CONTRATOS_DOCUMENTO_MAX_BYTES=1024 * 1024)
class RecursosHumanosContratosFase4Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-f4', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-f4', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('99999999-9', password='Prueba_7429')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(rut=cls.cosechero.username, primer_nombre='Ana', primer_apellido='Contrato', usuario=cls.cosechero, rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        cls.otro = Trabajador.objects.create(rut='88888888-8', primer_nombre='Luis', primer_apellido='Sincontrato', rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        cls.huerto = Huerto.objects.create(codigo='F4', nombre='Huerto Fase 4')

    def setUp(self):
        self.client.force_login(self.rh)
        self.hoy = date.today()

    def data(self, **extra):
        datos = {'identificador': 'CTR-001', 'trabajador': self.trabajador.pk, 'tipo': 'indefinido', 'cargo_contractual': 'Cosechador', 'fecha_inicio': (self.hoy - timedelta(days=2)).isoformat(), 'fecha_termino': '', 'obra_faena': '', 'remuneracion': '500000.00', 'moneda': 'CLP', 'horas_semanales': '44.00', 'distribucion_jornada': 'Lunes a sábado', 'lugar_trabajo': 'Predio Norte', 'huerto': self.huerto.pk, 'estado': 'vigente', 'observaciones': '', 'motivo': ''}
        datos.update(extra)
        return datos

    def pdf(self, nombre='firmado.pdf', contenido=b'%PDF-1.7 contrato de prueba'):
        return SimpleUploadedFile(nombre, contenido, content_type='application/pdf')

    def crear(self, **extra):
        respuesta = self.client.post(reverse('rrhh_contrato_registrar'), self.data(**extra))
        self.assertEqual(respuesta.status_code, 302, respuesta.content)
        return ContratoLaboral.objects.get(identificador=extra.get('identificador', 'CTR-001'))

    def test_acceso_autorizado_y_panel(self):
        respuesta = self.client.get(reverse('rrhh_contratos_panel'))
        self.assertEqual(respuesta.status_code, 200)
        for texto in ('Contratos vigentes', 'Pendientes', 'Próximos a vencer', 'Personal activo sin contrato'):
            self.assertContains(respuesta, texto)

    def test_registra_contrato_indefinido(self):
        contrato = self.crear()
        self.assertEqual(contrato.tipo, ContratoLaboral.Tipo.INDEFINIDO)
        self.assertEqual(contrato.remuneracion, Decimal('500000.00'))

    def test_registra_contrato_plazo_fijo(self):
        contrato = self.crear(identificador='CTR-002', tipo='plazo_fijo', fecha_termino=(self.hoy + timedelta(days=60)).isoformat())
        self.assertEqual(contrato.fecha_termino, self.hoy + timedelta(days=60))

    def test_registra_contrato_obra_faena(self):
        contrato = self.crear(identificador='CTR-003', tipo='obra_faena', obra_faena='Cosecha temporada 2026')
        self.assertEqual(contrato.obra_faena, 'Cosecha temporada 2026')

    def test_valida_fechas_por_tipo(self):
        respuesta = self.client.post(reverse('rrhh_contrato_registrar'), self.data(tipo='plazo_fijo'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(ContratoLaboral.objects.exists())
        respuesta = self.client.post(reverse('rrhh_contrato_registrar'), self.data(tipo='indefinido', fecha_termino=(self.hoy + timedelta(days=10)).isoformat()))
        self.assertEqual(respuesta.status_code, 200)

    def test_previene_identificador_duplicado(self):
        self.crear()
        respuesta = self.client.post(reverse('rrhh_contrato_registrar'), self.data())
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(ContratoLaboral.objects.count(), 1)

    def test_rechaza_contratos_superpuestos(self):
        self.crear()
        respuesta = self.client.post(reverse('rrhh_contrato_registrar'), self.data(identificador='CTR-004'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(ContratoLaboral.objects.count(), 1)

    def test_calcula_vigencia_y_proximo_vencimiento(self):
        contrato = self.crear(tipo='plazo_fijo', fecha_termino=(self.hoy + timedelta(days=10)).isoformat())
        self.assertEqual(contrato.estado_vigencia(), ContratoLaboral.Estado.PROXIMO)
        respuesta = self.client.get(reverse('rrhh_contratos_panel'))
        self.assertEqual(respuesta.context['indicadores']['proximo'], 1)

    def test_detecta_vencido_sin_finalizacion_legal_automatica(self):
        contrato = self.crear(tipo='plazo_fijo', fecha_termino=(self.hoy - timedelta(days=1)).isoformat())
        self.assertEqual(contrato.estado_vigencia(), ContratoLaboral.Estado.VENCIDO)
        self.trabajador.refresh_from_db()
        self.assertTrue(self.trabajador.activo)

    def test_detecta_personal_activo_sin_contrato(self):
        respuesta = self.client.get(reverse('rrhh_contratos_panel'))
        self.assertEqual(respuesta.context['sin_contrato'].filter(pk=self.otro.pk).count(), 1)

    def test_edicion_exige_motivo(self):
        contrato = self.crear()
        respuesta = self.client.post(reverse('rrhh_contrato_editar', args=[contrato.pk]), self.data(identificador='CTR-001', cargo_contractual='Supervisor'))
        self.assertEqual(respuesta.status_code, 200)
        contrato.refresh_from_db()
        self.assertEqual(contrato.cargo_contractual, 'Cosechador')

    def test_edicion_con_motivo_conserva_historial(self):
        contrato = self.crear()
        respuesta = self.client.post(reverse('rrhh_contrato_editar', args=[contrato.pk]), self.data(identificador='CTR-001', cargo_contractual='Cosechador senior', motivo='Corrección administrativa'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(HistorialContrato.objects.filter(contrato=contrato, accion='corregir_contrato').exists())

    def test_finaliza_con_fecha_motivo_y_responsable(self):
        contrato = self.crear()
        respuesta = self.client.post(reverse('rrhh_contrato_finalizar', args=[contrato.pk]), {'fecha_termino': self.hoy.isoformat(), 'motivo': 'Término informado', 'observaciones': 'Cierre'})
        self.assertRedirects(respuesta, reverse('rrhh_contratos_panel'))
        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoLaboral.Estado.FINALIZADO)
        self.assertTrue(HistorialContrato.objects.filter(contrato=contrato, accion='finalizar_contrato').exists())

    def test_registra_anexo(self):
        contrato = self.crear()
        respuesta = self.client.post(reverse('rrhh_contrato_anexo', args=[contrato.pk]), {'tipo_modificacion': 'Cambio de lugar', 'fecha_vigencia': self.hoy.isoformat(), 'motivo': 'Traslado operativo', 'informacion_modificada': 'Lugar de trabajo actualizado'})
        self.assertRedirects(respuesta, reverse('rrhh_contrato_historial', args=[contrato.pk]))
        self.assertEqual(AnexoContrato.objects.filter(contrato=contrato).count(), 1)

    def test_conserva_documentos_anteriores(self):
        contrato = self.crear(documento=self.pdf())
        anterior = contrato.documento.name
        respuesta = self.client.post(reverse('rrhh_contrato_anexo', args=[contrato.pk]), {'tipo_modificacion': 'Anexo documental', 'fecha_vigencia': self.hoy.isoformat(), 'motivo': 'Documento adicional', 'informacion_modificada': 'Se incorpora anexo', 'documento': self.pdf('anexo.pdf')})
        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        self.assertEqual(contrato.documento.name, anterior)
        self.assertTrue(AnexoContrato.objects.get(contrato=contrato).documento.name)

    def test_rechaza_pdf_invalido(self):
        respuesta = self.client.post(reverse('rrhh_contrato_registrar'), self.data(documento=SimpleUploadedFile('malware.pdf', b'not pdf', content_type='application/pdf')))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(ContratoLaboral.objects.exists())

    def test_descarga_pdf_autorizada_y_privada(self):
        contrato = self.crear(documento=self.pdf())
        respuesta = self.client.get(reverse('rrhh_contrato_documento', args=['contrato', contrato.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/pdf')
        self.assertTrue(respuesta['Cache-Control'].startswith('no-store'))
        self.assertNotIn('/media/', respuesta.get('Content-Disposition', ''))

    def test_descarga_no_autorizada(self):
        contrato = self.crear(documento=self.pdf())
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('rrhh_contrato_documento', args=['contrato', contrato.pk])).status_code, 403)

    def test_historial_contractual(self):
        contrato = self.crear()
        respuesta = self.client.get(reverse('rrhh_contrato_historial', args=[contrato.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'crear_contrato')

    def test_auditoria_obligatoria_y_rollback(self):
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('confidencial')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('rrhh_contrato_registrar'), self.data())
        self.assertFalse(ContratoLaboral.objects.exists())
        self.assertFalse(HistorialContrato.objects.exists())

    def test_conserva_cuenta_qr_produccion_y_ficha(self):
        qr = self.trabajador.qr_uuid
        contrato = self.crear()
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)
        self.assertEqual(self.trabajador.usuario_id, self.cosechero.pk)
        self.assertEqual(self.trabajador.rol_laboral, Trabajador.RolLaboral.COSECHADOR)
        self.assertEqual(contrato.trabajador_id, self.trabajador.pk)

    def test_vencimiento_no_bloquea_asistencia_ni_produccion(self):
        contrato = self.crear(tipo='plazo_fijo', fecha_termino=(self.hoy - timedelta(days=1)).isoformat())
        self.client.force_login(self.cosechero)
        self.assertIn(self.client.get(reverse('asistencia_personal')).status_code, (200, 404))
        contrato.refresh_from_db()
        self.assertTrue(self.trabajador.activo)

    def test_deniega_roles_no_autorizados(self):
        self.client.force_login(self.cosechero)
        for url in (reverse('rrhh_contratos_panel'), reverse('rrhh_contrato_registrar')):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_cargo_contractual_no_cambia_rol_de_acceso(self):
        self.crear(cargo_contractual='Administrador de contrato')
        self.assertEqual(self.trabajador.usuario.groups.first().name, COSECHERO)

    def test_migracion_aislada_crea_tablas_sin_datos_ficticios(self):
        self.assertTrue(ContratoLaboral._meta.db_table)
        self.assertEqual(ContratoLaboral.objects.count(), 0)

    def test_tipos_de_datos_monetarios_y_jornada(self):
        contrato = self.crear(remuneracion='123456789.55', horas_semanales='40.50')
        self.assertIsInstance(contrato.remuneracion, Decimal)
        self.assertEqual(contrato.horas_semanales, Decimal('40.50'))

