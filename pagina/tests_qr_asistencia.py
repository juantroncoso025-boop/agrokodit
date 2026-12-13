from copy import deepcopy
from datetime import datetime
import json
from unittest.mock import patch
import uuid
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from pymongo.errors import DuplicateKeyError

from .asistencias_atlas import documento_asistencia, sincronizar_asistencia
from .models import Asistencia, HistorialAsistencia, MarcacionQR, Trabajador
from .qr_asistencia import codigo_trabajador, confirmar_identificacion
from .roles import COSECHERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class ColeccionPrueba:
    def __init__(self):
        self.documentos = {}

    def update_one(self, filtro, cambio, upsert):
        pk = filtro['_id']
        version = filtro['revision']['$lte']
        actual = self.documentos.get(pk)
        if actual and actual['revision'] > version:
            raise DuplicateKeyError('version mas reciente')
        datos = {'_id': pk, **deepcopy(cambio['$set'])}
        if any(d['_id'] != pk and (d['trabajador_id'], d['fecha']) == (datos['trabajador_id'], datos['fecha']) for d in self.documentos.values()):
            raise DuplicateKeyError('jornada repetida')
        self.documentos[pk] = datos

    def find_one(self, filtro, campos):
        return self.documentos.get(filtro['_id'])


@override_settings(SINCRONIZAR_ASISTENCIAS_ATLAS=True, ATLAS_DESHABILITADO=False)
class QRAsistenciaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.rh = User.objects.create_user('rrhh')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        cls.supervisor = User.objects.create_user('supervisor')
        asignar_rol(cls.supervisor, SUPERVISOR, actor=cls.admin)
        cls.cuenta = User.objects.create_user('12345678-5')
        asignar_rol(cls.cuenta, COSECHERO, actor=cls.admin)
        cls.persona = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', segundo_nombre='María',
            primer_apellido='Pérez', rol_laboral='cosechador', usuario=cls.cuenta)
        cls.ajena = Trabajador.objects.create(rut='6-K', primer_nombre='Luis', primer_apellido='Soto')

    def setUp(self):
        self.client.force_login(self.rh)
        self.coleccion = ColeccionPrueba()
        self.parche = patch('pagina.asistencias_atlas.coleccion_asistencias', return_value=self.coleccion)
        self.parche.start()
        self.addCleanup(self.parche.stop)
        self.codigo = codigo_trabajador(self.persona)

    def post(self, nombre, datos):
        return self.client.post(reverse(nombre), json.dumps(datos), content_type='application/json')

    def solicitud(self, accion='entrada', **extras):
        identificacion = self.post('identificar_qr', {'codigo': self.codigo})
        self.assertEqual(identificacion.status_code, 200, identificacion.content)
        datos = {'codigo': self.codigo, 'confirmacion': identificacion.json()['confirmacion'], 'accion': accion,
                 'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True}
        datos.update(extras)
        return datos

    def test_qr_unico_sin_datos_personales_descarga_y_ficha(self):
        self.assertNotEqual(self.persona.qr_uuid, self.ajena.qr_uuid)
        self.assertNotIn(self.persona.rut, self.codigo)
        self.assertNotIn(self.persona.primer_nombre, self.codigo)
        self.assertNotIn(self.persona.primer_apellido, self.codigo)
        respuesta = self.client.get(reverse('imagen_qr_trabajador', args=[self.persona.pk]), {'descargar': 1})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'image/svg+xml')
        self.assertNotIn('Content-Disposition', respuesta)
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertIn(b'<svg', respuesta.content)
        respuesta = self.client.get(reverse('ficha_trabajador', args=[self.persona.pk]))
        self.assertContains(respuesta, 'Ana María Pérez')
        self.assertContains(respuesta, 'Descargar QR')
        self.assertContains(respuesta, 'Imprimir QR')

    def test_cosechero_ve_su_qr_en_el_panel_y_no_el_de_otro_trabajador(self):
        self.client.force_login(self.cuenta)
        respuesta = self.client.get(reverse('panel_cosechero'))
        self.assertContains(respuesta, 'Mi código QR')
        self.assertContains(respuesta, 'Ana María Pérez')
        self.assertNotContains(respuesta, 'descargar o imprimir')
        self.assertContains(respuesta, 'Descargar QR')
        self.assertNotContains(respuesta, 'Imprimir QR')
        self.assertNotContains(respuesta, 'Escanear QR')
        self.assertContains(respuesta, reverse('imagen_qr_trabajador', args=[self.persona.pk]))
        self.assertNotContains(respuesta, reverse('imagen_qr_trabajador', args=[self.ajena.pk]))
        self.persona.qr_activo = False
        self.persona.save(update_fields=['qr_activo'])
        respuesta = self.client.get(reverse('panel_cosechero'))
        self.assertContains(respuesta, 'Tu código está revocado')
        self.assertNotContains(respuesta, '<img src="' + reverse('imagen_qr_trabajador', args=[self.persona.pk]) + '"')

    def test_boton_escaner_y_recursos_se_muestran_al_encargado_autorizado(self):
        self.assertContains(self.client.get(reverse('panel_recursos_humanos')), 'Escanear QR')
        respuesta = self.client.get(reverse('lista_modulo', args=['asistencias']))
        self.assertContains(respuesta, 'Escanear QR')
        respuesta = self.client.get(reverse('escanear_qr'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Abrir cámara')
        self.assertContains(respuesta, 'Verifiqué que la persona presente')
        self.assertContains(respuesta, 'html5-qrcode-2.3.8.min.js')

    def test_identificar_no_registra_antes_de_confirmar_y_rechaza_falsificaciones(self):
        respuesta = self.post('identificar_qr', {'codigo': self.codigo})
        self.assertEqual(respuesta.json()['nombre'], 'Ana María Pérez')
        self.assertEqual(respuesta.json()['rol'], 'Cosechador')
        self.assertFalse(Asistencia.objects.exists())
        for codigo in (self.codigo[:-1] + ('a' if self.codigo[-1] != 'a' else 'b'), 'AGROKODIT1:' + uuid.uuid4().hex, self.persona.rut):
            self.assertEqual(self.post('identificar_qr', {'codigo': codigo}).status_code, 400)

    def test_entrada_salida_hora_servidor_atlas_auditoria_y_duplicados(self):
        entrada = self.solicitud()
        ahora = datetime.now(ZoneInfo('America/Santiago')).replace(hour=8, minute=5, second=42, microsecond=0)
        with patch('pagina.qr_asistencia.timezone.localtime', return_value=ahora):
            respuesta = self.post('registrar_qr', entrada)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(respuesta.json()['mensaje'], 'Asistencia registrada correctamente')
        self.assertEqual(respuesta.json()['entrada'], '08:05:42')
        registro = Asistencia.objects.get()
        self.assertEqual(registro.registrada_por, self.rh)
        self.assertEqual(registro.revision_atlas, registro.revision)
        documento = self.coleccion.documentos[str(registro.atlas_id)]
        self.assertEqual(documento['trabajador_id'], str(self.persona.pk))
        self.assertEqual(documento['fecha'], ahora.date().isoformat())
        self.assertEqual(documento['registrada_por_id'], str(self.rh.pk))
        self.assertEqual(documento['zona_horaria'], 'America/Santiago')
        self.assertEqual(self.post('registrar_qr', entrada).status_code, 200)
        self.assertEqual(self.post('registrar_qr', self.solicitud()).status_code, 409)
        salida = self.solicitud('salida')
        with patch('pagina.qr_asistencia.timezone.localtime', return_value=ahora.replace(hour=17)):
            respuesta = self.post('registrar_qr', salida)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(respuesta.json()['salida'], '17:05:42')
        self.assertEqual(self.post('registrar_qr', self.solicitud('salida')).status_code, 409)
        self.assertEqual(Asistencia.objects.count(), 1)
        self.assertEqual(HistorialAsistencia.objects.count(), 2)
        self.assertEqual(MarcacionQR.objects.count(), 2)
        self.assertEqual(len(self.coleccion.documentos), 1)
        self.assertEqual(self.coleccion.documentos[str(registro.atlas_id)]['salida'], '17:05:42')

    def test_qr_permite_registrar_salida_de_asistencia_atrasada(self):
        Asistencia.objects.create(
            trabajador=self.persona, fecha=datetime.now(ZoneInfo('America/Santiago')).date(), estado='atrasado',
            entrada=datetime.now(ZoneInfo('America/Santiago')).replace(hour=9, minute=0).time(),
            registrada_por=self.rh,
        )
        ahora = datetime.now(ZoneInfo('America/Santiago')).replace(hour=17, minute=0, second=0, microsecond=0)
        with patch('pagina.qr_asistencia.timezone.localtime', return_value=ahora):
            respuesta = self.post('registrar_qr', self.solicitud('salida'))
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(Asistencia.objects.get().estado, 'atrasado')
        self.assertEqual(Asistencia.objects.get().salida.isoformat(), '17:00:00')

    def test_no_admite_salida_sin_entrada_ni_confirmacion_o_reloj_del_navegador(self):
        self.assertEqual(self.post('registrar_qr', self.solicitud('salida')).status_code, 409)
        self.assertEqual(self.post('registrar_qr', self.solicitud(identidad_confirmada=False)).status_code, 400)
        self.assertEqual(self.post('registrar_qr', self.solicitud(confirmacion='inventada')).status_code, 400)
        self.assertEqual(self.post('registrar_qr', {**self.solicitud(), 'entrada': '01:00'}).status_code, 400)
        self.assertFalse(Asistencia.objects.exists())

    def test_codigo_revocado_inactivo_y_confirmacion_vencida_no_marcan(self):
        solicitud = self.solicitud()
        url = reverse('cambiar_qr_trabajador', args=[self.persona.pk])
        self.assertEqual(self.client.post(url, {'accion': 'revocar'}).status_code, 302)
        self.assertEqual(self.post('registrar_qr', solicitud).status_code, 400)
        self.assertEqual(self.client.post(url, {'accion': 'renovar'}).status_code, 302)
        self.assertEqual(self.post('identificar_qr', {'codigo': self.codigo}).status_code, 400)
        self.persona.refresh_from_db()
        self.codigo = codigo_trabajador(self.persona)
        with patch('django.core.signing.time.time', return_value=0):
            vencida = confirmar_identificacion(self.rh, self.persona)
        self.assertEqual(self.post('registrar_qr', {**solicitud, 'codigo': self.codigo, 'confirmacion': vencida}).status_code, 400)
        self.persona.activo = False
        self.persona.save(update_fields=['activo'])
        self.assertEqual(self.post('identificar_qr', {'codigo': self.codigo}).status_code, 400)
        self.assertFalse(Asistencia.objects.exists())

    def test_permisos_propios_no_otorga_privilegios_por_cargo_laboral(self):
        self.client.force_login(self.cuenta)
        self.persona.rol_laboral = 'encargado_asistencia'
        self.persona.save(update_fields=['rol_laboral'])
        self.assertEqual(self.client.get(reverse('escanear_qr')).status_code, 403)
        self.assertEqual(self.post('identificar_qr', {'codigo': self.codigo}).status_code, 403)
        self.assertEqual(self.client.get(reverse('ficha_trabajador', args=[self.persona.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('ficha_trabajador', args=[self.ajena.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('cambiar_qr_trabajador', args=[self.persona.pk]), {'accion': 'renovar'}).status_code, 403)

    def test_exige_csrf_y_confirmacion_ligada_a_la_cuenta(self):
        solicitud = self.solicitud()
        self.client.force_login(self.admin)
        self.assertEqual(self.post('registrar_qr', solicitud).status_code, 400)
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        self.assertEqual(cliente.post(reverse('identificar_qr'), json.dumps({'codigo': self.codigo}), content_type='application/json').status_code, 403)

    def test_fallo_de_atlas_conserva_marcacion_y_reintento_no_duplica(self):
        solicitud = self.solicitud()
        with patch('pagina.asistencias_atlas.coleccion_asistencias', side_effect=RuntimeError('mongodb://usuario:clave_privada@servidor')):
            respuesta = self.post('registrar_qr', solicitud)
        self.assertEqual(respuesta.status_code, 503)
        self.assertTrue(respuesta.json()['pendiente_atlas'])
        registro = Asistencia.objects.get()
        self.assertEqual(registro.revision_atlas, 0)
        self.assertNotIn('clave_privada', registro.error_atlas)
        self.assertEqual(self.post('registrar_qr', solicitud).status_code, 200)
        self.assertEqual(Asistencia.objects.count(), 1)
        self.assertEqual(MarcacionQR.objects.count(), 1)

    @override_settings(CUENTAS_PRUEBA_PERMITIDAS=True, ATLAS_DESHABILITADO=True)
    def test_encargado_puede_probar_entrada_y_salida_sin_contactar_atlas(self):
        self.assertContains(self.client.get(reverse('panel_recursos_humanos')), 'titulo-control-asistencia')
        solicitud = self.solicitud()
        with patch('pagina.qr_views.sincronizar_asistencia', side_effect=AssertionError('No contactar Atlas en pruebas')):
            respuesta = self.post('registrar_qr', solicitud)
            self.assertEqual(respuesta.status_code, 200, respuesta.content)
            self.assertTrue(respuesta.json()['modo_prueba'])
            self.assertEqual(respuesta.json()['atlas'], 'Registro local de prueba')
            self.assertEqual(self.post('registrar_qr', solicitud).status_code, 200)
            self.assertEqual(self.post('registrar_qr', self.solicitud()).status_code, 409)
            respuesta = self.post('registrar_qr', self.solicitud('salida'))
            self.assertEqual(respuesta.status_code, 200, respuesta.content)
        registro = Asistencia.objects.get()
        self.assertEqual(registro.registrada_por, self.rh)
        self.assertIsNotNone(registro.entrada)
        self.assertIsNotNone(registro.salida)
        self.assertEqual(registro.revision_atlas, 0)
        self.assertEqual(registro.historial.count(), 2)

    def test_correccion_manual_se_audita_y_se_envia_sin_perder_la_entrada(self):
        self.post('registrar_qr', self.solicitud())
        registro = Asistencia.objects.get()
        respuesta = self.client.patch(reverse('api_detalle', args=['asistencias', registro.pk]),
            json.dumps({'observaciones': 'Corrección autorizada'}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        registro.refresh_from_db()
        self.assertEqual(registro.actualizada_por, self.rh)
        self.assertEqual(registro.revision, 2)
        self.assertTrue(sincronizar_asistencia(registro.pk))
        remoto = self.coleccion.documentos[str(registro.atlas_id)]
        self.assertEqual(remoto['observaciones'], 'Corrección autorizada')
        self.assertEqual(len(remoto['historial']), 2)
        self.client.force_login(self.cuenta)
        respuesta = self.client.get(reverse('historial_asistencia', args=[registro.pk]))
        self.assertContains(respuesta, 'Corrección autorizada')

    def test_revision_antigua_no_sobrescribe_una_copia_mas_reciente(self):
        self.post('registrar_qr', self.solicitud())
        registro = Asistencia.objects.get()
        remoto = self.coleccion.documentos[str(registro.atlas_id)]
        remoto['revision'] = 99
        remoto['observaciones'] = 'Más reciente'
        Asistencia.objects.filter(pk=registro.pk).update(revision_atlas=0)
        self.assertTrue(sincronizar_asistencia(registro.pk))
        self.assertEqual(remoto['observaciones'], 'Más reciente')


class MigracionQRTests(TransactionTestCase):
    def test_registros_anteriores_reciben_qr_y_uuid_distintos_sin_perder_asistencias(self):
        executor = MigrationExecutor(connection)
        anterior = [('pagina', '0006_nombres_separados')]
        try:
            executor.migrate(anterior)
            apps = executor.loader.project_state(anterior).apps
            usuario = apps.get_model('auth', 'User').objects.create(username='original', password='hash_original')
            modelo = apps.get_model('pagina', 'Trabajador')
            a = modelo.objects.create(rut='6-K', primer_nombre='Ana', primer_apellido='Pérez')
            b = modelo.objects.create(rut='12345678-5', primer_nombre='Juan', primer_apellido='Soto')
            asistencia = apps.get_model('pagina', 'Asistencia')
            ids = [asistencia.objects.create(trabajador=p, entrada='08:00', registrada_por=usuario).pk for p in (a, b)]
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            self.assertEqual(Trabajador.objects.count(), 2)
            self.assertEqual(len(set(Trabajador.objects.values_list('qr_uuid', flat=True))), 2)
            self.assertEqual(len(set(Asistencia.objects.values_list('atlas_id', flat=True))), 2)
            self.assertEqual(list(Asistencia.objects.order_by('pk').values_list('pk', flat=True)), ids)
            self.assertTrue(all(a.actualizada_por_id == usuario.pk for a in Asistencia.objects.all()))
            self.assertEqual(User.objects.get(pk=usuario.pk).password, 'hash_original')
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
