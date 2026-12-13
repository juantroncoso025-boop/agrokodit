from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CategoriaDocumento, DocumentoTrabajador, HistorialDocumento, RequisitoDocumental, Trabajador
from .roles import COSECHERO, RECURSOS_HUMANOS, asignar_rol


@override_settings(AGROKODIT_DATABASE_ENGINE='sqlite', DOCUMENTACION_MAX_BYTES=1024 * 1024)
class RecursosHumanosDocumentacionFase6Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-f6', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-f6', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Prueba_7429')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(rut=cls.cosechero.username, primer_nombre='Ana', primer_apellido='Documento', usuario=cls.cosechero, rol_laboral=Trabajador.RolLaboral.COSECHADOR)

    def setUp(self):
        self.client.force_login(self.rh)
        self.hoy = date.today()

    def pdf(self, nombre='identidad.pdf', contenido=None):
        if contenido is None:
            from pypdf import PdfWriter
            contenido_io = BytesIO()
            escritor = PdfWriter()
            escritor.add_metadata({'/Title': nombre})
            escritor.write(contenido_io)
            contenido = contenido_io.getvalue()
        return SimpleUploadedFile(nombre, contenido, content_type='application/pdf')

    def datos(self, **extra):
        categoria = CategoriaDocumento.objects.get_or_create(clave='identificacion', defaults={'nombre': 'Identificación'})[0]
        data = {'trabajador': self.trabajador.pk, 'categoria': categoria.pk, 'nombre': 'Cédula ficticia', 'fecha_emision': self.hoy.isoformat(), 'fecha_vencimiento': (self.hoy + timedelta(days=90)).isoformat(), 'observaciones': '', 'motivo': ''}
        data.update(extra)
        return data

    def subir(self, **extra):
        data = self.datos(**extra)
        data['archivo'] = extra.pop('archivo', self.pdf())
        respuesta = self.client.post(reverse('rrhh_documentacion_registrar'), data)
        self.assertRedirects(respuesta, reverse('rrhh_documentacion_panel'))
        return DocumentoTrabajador.objects.latest('creado_en')

    def test_panel_crea_categorias_y_muestra_indicadores(self):
        respuesta = self.client.get(reverse('rrhh_documentacion_panel'))
        self.assertEqual(respuesta.status_code, 200)
        for texto in ('Identificación', 'Contratos', 'Licencias médicas', 'Vigentes', 'Próximos a vencer'):
            self.assertContains(respuesta, texto)

    def test_subida_pdf_privada_y_hash(self):
        documento = self.subir()
        self.assertTrue(documento.archivo.name)
        self.assertEqual(len(documento.hash_archivo), 64)
        self.assertEqual(documento.mime_type, 'application/pdf')
        respuesta = self.client.get(reverse('rrhh_documentacion_descargar', args=[documento.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta['Cache-Control'].startswith('no-store, private'))
        self.assertNotIn('/media/', respuesta.get('Content-Disposition', ''))

    def test_rechaza_extension_mime_y_contenido_corrupto(self):
        for archivo in (SimpleUploadedFile('malware.exe', b'MZ executable', content_type='application/octet-stream'), SimpleUploadedFile('falso.pdf', b'not pdf', content_type='application/pdf')):
            respuesta = self.client.post(reverse('rrhh_documentacion_registrar'), {**self.datos(), 'archivo': archivo})
            self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(DocumentoTrabajador.objects.count(), 0)

    def test_rechaza_pdf_duplicado_por_hash(self):
        self.subir()
        respuesta = self.client.post(reverse('rrhh_documentacion_registrar'), {**self.datos(), 'archivo': self.pdf()})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(DocumentoTrabajador.objects.count(), 1)

    def test_vencimientos_y_filtros(self):
        vencido = self.subir(nombre='Vencido', fecha_emision=(self.hoy - timedelta(days=30)).isoformat(), fecha_vencimiento=(self.hoy - timedelta(days=1)).isoformat())
        respuesta = self.client.get(reverse('rrhh_documentacion_panel'), {'estado': 'vencido', 'buscar': self.trabajador.rut})
        self.assertContains(respuesta, 'Vencido')
        self.assertEqual(vencido.estado_vigencia(), 'vencido')

    def test_version_conserva_documento_anterior(self):
        anterior = self.subir()
        data = self.datos(nombre='Nueva versión', archivo=self.pdf('segunda.pdf'))
        respuesta = self.client.post(reverse('rrhh_documentacion_version', args=[anterior.pk]), data)
        self.assertRedirects(respuesta, reverse('rrhh_documentacion_panel'))
        nueva = DocumentoTrabajador.objects.exclude(pk=anterior.pk).get()
        self.assertEqual(nueva.version_anterior_id, anterior.pk)
        self.assertTrue(anterior.archivo.name)
        self.assertNotEqual(nueva.archivo.name, anterior.archivo.name)

    def test_archivado_exige_motivo_y_no_elimina(self):
        documento = self.subir()
        respuesta = self.client.post(reverse('rrhh_documentacion_archivar', args=[documento.pk]), {'motivo': 'Archivo administrativo'})
        self.assertRedirects(respuesta, reverse('rrhh_documentacion_panel'))
        documento.refresh_from_db()
        self.assertTrue(documento.archivado)
        self.assertTrue(documento.archivo.name)
        self.assertTrue(HistorialDocumento.objects.filter(documento=documento, accion='archivar_documento').exists())

    def test_categoria_personalizada_y_requisito(self):
        categoria = self.client.post(reverse('rrhh_documentacion_categoria'), {'clave': 'licencia_conducir', 'nombre': 'Licencia de conducir', 'activa': 'on'})
        self.assertRedirects(categoria, reverse('rrhh_documentacion_panel'))
        objeto = CategoriaDocumento.objects.get(clave='licencia_conducir')
        requisito = self.client.post(reverse('rrhh_documentacion_requisito'), {'categoria': objeto.pk, 'rol_laboral': 'cosechador', 'obligatorio': 'on', 'activo': 'on'})
        self.assertRedirects(requisito, reverse('rrhh_documentacion_panel'))
        self.assertTrue(RequisitoDocumental.objects.filter(categoria=objeto).exists())

    def test_medico_solo_rrhh_y_admin(self):
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('rrhh_documentacion_panel')).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('rrhh_documentacion_panel')).status_code, 200)

    def test_auditoria_obligatoria_revierte_subida(self):
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('fallo')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('rrhh_documentacion_registrar'), {**self.datos(), 'archivo': self.pdf()})
        self.assertEqual(DocumentoTrabajador.objects.count(), 0)
        self.assertEqual(HistorialDocumento.objects.count(), 0)

    def test_no_bloquea_trabajador_por_documento_vencido(self):
        self.subir(fecha_emision=(self.hoy - timedelta(days=30)).isoformat(), fecha_vencimiento=(self.hoy - timedelta(days=1)).isoformat())
        self.trabajador.refresh_from_db()
        self.assertTrue(self.trabajador.activo)
