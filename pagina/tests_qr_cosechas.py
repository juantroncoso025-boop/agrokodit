import json
import uuid
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Cosecha, OperacionOffline, Planilla, Trabajador, VariedadManzana
from .precios import guardar_precio
from .qr_asistencia import codigo_trabajador
from .qr_cosechas import codigo_cosecha
from .roles import COSECHERO, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class QRCosechasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.produccion = User.objects.create_user('66666666-6')
        cls.planillero = User.objects.create_user('planillero')
        cls.rh = User.objects.create_user('rrhh')
        cls.cosechero = User.objects.create_user('11111111-1')
        for usuario, rol in ((cls.produccion, SUPERVISOR), (cls.planillero, PLANILLERO),
                             (cls.rh, RECURSOS_HUMANOS), (cls.cosechero, COSECHERO)):
            asignar_rol(usuario, rol, actor=cls.admin)
        cls.persona = Trabajador.objects.create(
            rut='11111111-1', primer_nombre='Juan', primer_apellido='Pérez',
            rol_laboral='cosechador', usuario=cls.cosechero, supervisor=cls.produccion,
        )
        Trabajador.objects.create(rut='66666666-6', primer_nombre='Encargado', primer_apellido='Producción',
                                  rol_laboral='encargado_produccion')
        cls.ajeno = Trabajador.objects.create(rut='22222222-2', primer_nombre='Luis', primer_apellido='Soto')
        cls.planilla = Planilla.objects.create(cuartel='Cuartel norte', creada_por=cls.admin)
        cls.variedad, _ = VariedadManzana.objects.get_or_create(clave='manzana gala', defaults={'nombre': 'Manzana Gala'})

    def setUp(self):
        self.client.force_login(self.produccion)
        self.codigo = codigo_trabajador(self.persona)

    def post(self, nombre, datos):
        return self.client.post(reverse(nombre), json.dumps(datos), content_type='application/json')

    def solicitud(self, **cambios):
        respuesta = self.post('identificar_cosecha_qr', {'codigo': self.codigo})
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        datos = {
            'codigo': self.codigo, 'confirmacion': respuesta.json()['confirmacion'],
            'solicitud': str(uuid.uuid4()), 'identidad_confirmada': True,
            'cosecha': {'fecha': timezone.localdate().isoformat(), 'predio': 'Fundo norte', 'huerto': 'Manzanos',
                        'cuartel': self.planilla.cuartel, 'variedad': str(self.variedad.pk), 'kilos': '25.50', 'observaciones': ''},
        }
        datos.update(cambios)
        return datos

    def crear(self):
        respuesta = self.post('registrar_cosecha_qr', self.solicitud())
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        return Cosecha.objects.get()

    def test_encargado_registra_y_cosecha_tiene_qr_consultable(self):
        self.assertContains(self.client.get(reverse('panel_supervisor')), reverse('escanear_cosecha_qr'))
        self.assertContains(self.client.get(reverse('escanear_cosecha_qr')), 'Verifiqué la identidad del cosechador')
        cosecha = self.crear()
        self.assertEqual(cosecha.trabajador, self.persona)
        self.assertEqual(cosecha.registrada_por, self.produccion)
        self.assertEqual(cosecha.actualizada_por, self.produccion)
        self.assertEqual(cosecha.kilos, Decimal('25.50'))
        self.assertEqual(cosecha.predio, 'Fundo norte')
        self.assertEqual(cosecha.huerto, 'Manzanos')
        self.assertEqual(cosecha.origen, 'qr')
        self.assertEqual(cosecha.estado, 'registrado')
        self.assertIsNotNone(cosecha.registrada_en)
        self.assertEqual(cosecha.historial.get().accion, 'qr_crear')
        self.assertContains(self.client.get(reverse('ficha_cosecha', args=[cosecha.pk])), 'Código QR de esta cosecha')
        imagen = self.client.get(reverse('imagen_qr_cosecha', args=[cosecha.pk]))
        self.assertEqual(imagen['Content-Type'], 'image/svg+xml')
        self.assertEqual(imagen['Cache-Control'].find('no-store') >= 0, True)
        consulta = self.post('identificar_cosecha_qr', {'codigo': codigo_cosecha(cosecha)})
        self.assertEqual(consulta.json(), {'tipo': 'cosecha', 'url': reverse('ficha_cosecha', args=[cosecha.pk])})
        self.assertEqual(Cosecha.objects.count(), 1)

    def test_reintento_no_duplica_y_rechaza_cambio_del_mismo_envio(self):
        datos = self.solicitud()
        primera = self.post('registrar_cosecha_qr', datos)
        self.assertEqual(primera.status_code, 200, primera.content)
        self.assertEqual(self.post('registrar_cosecha_qr', datos).json(), primera.json())
        datos['cosecha']['kilos'] = '9'
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 409)
        self.assertEqual(Cosecha.objects.count(), 1)
        self.assertEqual(OperacionOffline.objects.count(), 1)

    def test_qr_aplica_precio_administrado_a_los_kilos(self):
        guardar_precio(self.variedad, Decimal('150'), self.admin)
        cosecha = self.crear()
        self.assertEqual(cosecha.precio_kilo_produccion, Decimal('150'))
        self.assertEqual(cosecha.valor_produccion, Decimal('3825'))
        self.assertIsNone(cosecha.ganancia)

    def test_scope_asignado_y_codigo_firmado_revocado_o_inactivo(self):
        codigos = [codigo_trabajador(self.ajeno), self.codigo[:-1] + '!', 'AGROCOSECHA1:invalido']
        for codigo in codigos:
            self.assertEqual(self.post('identificar_cosecha_qr', {'codigo': codigo}).status_code, 400)
        datos = self.solicitud()
        Trabajador.objects.filter(pk=self.persona.pk).update(qr_activo=False)
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        Trabajador.objects.filter(pk=self.persona.pk).update(qr_activo=True, activo=False)
        self.assertEqual(self.post('identificar_cosecha_qr', {'codigo': self.codigo}).status_code, 400)
        self.assertEqual(Cosecha.objects.count(), 0)

    def test_no_permite_usar_confirmacion_de_asistencia_ni_otro_usuario(self):
        datos = self.solicitud()
        self.client.force_login(self.planillero)
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        self.client.force_login(self.produccion)
        datos['confirmacion'] = 'sin firma'
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        datos['identidad_confirmada'] = False
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_confirmacion_vencida_y_trabajador_reasignado(self):
        datos = self.solicitud()
        with patch('django.core.signing.time.time', return_value=9999999999):
            self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        Trabajador.objects.filter(pk=self.persona.pk).update(supervisor=None, rol_laboral='operario_agricola')
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        self.assertEqual(Cosecha.objects.count(), 0)

    def test_planilla_cerrada_cantidades_y_campos_no_autorizados(self):
        datos = self.solicitud()
        datos['cosecha']['kilos'] = '-1'
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        datos['cosecha']['kilos'] = '25'
        datos['cosecha']['trabajador'] = str(self.ajeno.pk)
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        del datos['cosecha']['trabajador']
        Planilla.objects.filter(pk=self.planilla.pk).update(cerrada=True)
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        self.assertEqual(Cosecha.objects.count(), 0)
        self.assertEqual(OperacionOffline.objects.count(), 0)

    def test_cosechero_ve_su_qr_y_su_cosecha_sin_registrar_ni_ver_ajenas(self):
        cosecha = self.crear()
        self.client.force_login(self.cosechero)
        self.assertContains(self.client.get(reverse('panel_cosechero')), 'Mi código QR')
        self.assertEqual(self.client.get(reverse('imagen_qr_trabajador', args=[self.persona.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('ficha_cosecha', args=[cosecha.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('escanear_cosecha_qr')).status_code, 403)
        otra = Cosecha.objects.create(trabajador=self.ajeno, planilla=self.planilla, cajas=1,
                                      registrada_por=self.admin, actualizada_por=self.admin)
        for nombre in ('ficha_cosecha', 'imagen_qr_cosecha'):
            self.assertEqual(self.client.get(reverse(nombre, args=[otra.pk])).status_code, 404)
        self.client.force_login(self.produccion)
        self.assertEqual(self.post('identificar_cosecha_qr', {'codigo': codigo_cosecha(otra)}).status_code, 400)

    def test_permiso_qr_no_da_edicion_general_ni_asistencia(self):
        self.assertEqual(self.client.get(reverse('crear_modulo', args=['cosechas'])).status_code, 403)
        self.assertEqual(self.client.get(reverse('escanear_qr')).status_code, 403)
        self.client.force_login(self.rh)
        self.assertEqual(self.client.get(reverse('escanear_cosecha_qr')).status_code, 403)
        self.assertEqual(self.post('registrar_cosecha_qr', {}).status_code, 403)
        for usuario in (self.planillero, self.admin):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('escanear_cosecha_qr')).status_code, 200)

    def test_csrf_y_login(self):
        cliente = Client(enforce_csrf_checks=True)
        self.assertEqual(cliente.get(reverse('escanear_cosecha_qr')).status_code, 302)
        cliente.force_login(self.produccion)
        self.assertEqual(cliente.post(reverse('registrar_cosecha_qr'), '{}', content_type='application/json').status_code, 403)

    def test_qr_cosecha_distinto_del_personal_y_sin_datos_personales(self):
        cosecha = self.crear()
        codigo = codigo_cosecha(cosecha)
        self.assertNotEqual(codigo, self.codigo)
        self.assertNotIn(self.persona.rut, codigo)
        self.assertNotIn(self.persona.nombre_completo, codigo)

    def test_solo_encargado_produccion_habilita_escaner_en_supervisores(self):
        otro = User.objects.create_user('supervisor_comun')
        asignar_rol(otro, SUPERVISOR, actor=self.admin)
        self.client.force_login(otro)
        self.assertEqual(self.client.get(reverse('escanear_cosecha_qr')).status_code, 403)
        self.assertNotContains(self.client.get(reverse('panel_supervisor')), 'Escanear QR de cosecha')

    def test_prod_puede_identificar_cosechadores_de_otras_cuadrillas(self):
        Trabajador.objects.filter(pk=self.persona.pk).update(supervisor=None)
        self.assertEqual(self.post('identificar_cosecha_qr', {'codigo': self.codigo}).status_code, 200)
        self.crear()

    def test_historial_filtros_totales_y_correccion_auditada_solo_con_permiso(self):
        cosecha = self.crear()
        datos = self.solicitud()
        datos['cosecha'].update(huerto='Huerto sur', cuartel='Sur', kilos='10')
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 200)
        historial = self.client.get(reverse('historial_cosechas'))
        self.assertEqual(historial.context['total_kilos'], Decimal('35.50'))
        self.assertEqual(historial.context['por_dia'][0]['kilos'], Decimal('35.50'))
        filtrado = self.client.get(reverse('historial_cosechas'), {'huerto': 'Manzanos', 'cuartel': 'norte', 'trabajador': self.persona.pk})
        self.assertEqual(filtrado.context['total_kilos'], Decimal('25.50'))
        self.assertEqual(self.client.get(reverse('editar_modulo', args=['cosechas', cosecha.pk])).status_code, 403)
        self.client.force_login(self.admin)
        correccion = self.client.patch(reverse('api_detalle', args=['cosechas', cosecha.pk]),
                                      json.dumps({'kilos': '30'}), content_type='application/json')
        self.assertEqual(correccion.status_code, 200, correccion.content)
        cosecha.refresh_from_db()
        self.assertEqual(cosecha.estado, 'corregido')
        self.assertEqual(cosecha.historial.count(), 2)
        cambio = cosecha.historial.first()
        self.assertEqual(cambio.responsable, self.admin)
        self.assertEqual(cambio.cambios['kilos']['despues'], '30')
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.patch(reverse('api_detalle', args=['cosechas', cosecha.pk]),
                                          json.dumps({'kilos': '999'}), content_type='application/json').status_code, 403)
        panel = self.client.get(reverse('panel_cosechero'))
        self.assertEqual(panel.context['produccion_personal']['total'], Decimal('40'))
        self.assertContains(panel, 'Descargar QR')
        self.assertEqual(self.client.get(reverse('historial_cosechas'), {'huerto': 'Manzanos'}).context['total_kilos'], Decimal('30'))

    def test_nueva_fecha_cuartel_reutiliza_planillas_y_no_acepta_futuro_o_cero(self):
        from datetime import timedelta
        datos = self.solicitud()
        datos['cosecha']['cuartel'] = 'Nuevo'
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 200)
        self.assertTrue(Planilla.objects.filter(cuartel='Nuevo').exists())
        datos['solicitud'] = str(uuid.uuid4())
        datos['cosecha']['kilos'] = '0'
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        datos['cosecha'].update(kilos='1', fecha=(timezone.localdate() + timedelta(days=1)).isoformat())
        self.assertEqual(self.post('registrar_cosecha_qr', datos).status_code, 400)
        self.assertEqual(Cosecha.objects.count(), 1)

    def test_error_de_transaccion_atlas_ofrece_reintentar_sin_exponer_conexion(self):
        from pymongo.errors import AutoReconnect
        datos = self.solicitud()
        with patch('pagina.qr_cosechas.guardar', side_effect=AutoReconnect('conexion_privada')):
            respuesta = self.post('registrar_cosecha_qr', datos)
        self.assertEqual(respuesta.status_code, 503)
        self.assertNotIn('conexion_privada', respuesta.content.decode())
        self.assertEqual(Cosecha.objects.count(), 0)
