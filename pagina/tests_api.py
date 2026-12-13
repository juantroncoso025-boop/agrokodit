import json
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Trabajador
from .roles import ADMINISTRADOR, COSECHERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.rh = User.objects.create_user('rrhh')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        cls.cuenta = User.objects.create_user('12345678-5', password='Prueba_7429')
        asignar_rol(cls.cuenta, COSECHERO, actor=cls.admin)
        cls.supervisor = User.objects.create_user('supervisor')
        asignar_rol(cls.supervisor, SUPERVISOR, actor=cls.admin)
        cls.persona = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Pérez',
            usuario=cls.cuenta, supervisor=cls.supervisor, rol_laboral='cosechador')
        cls.ajena = Trabajador.objects.create(rut='11111111-1', primer_nombre='Otra', primer_apellido='Persona')

    def url(self, nombre, *args):
        return reverse(nombre, args=args)

    def test_sesion_json_conserva_permisos_y_no_expone_credenciales(self):
        self.assertEqual(self.client.get(self.url('api_sesion')).status_code, 401)
        self.client.force_login(self.admin)
        respuesta = self.client.get(self.url('api_sesion'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertTrue(respuesta.json()['permisos']['trabajadores']['registrar'])
        self.assertNotIn('password', respuesta.content.decode())

    def test_consulta_paginacion_y_filtro_de_rol(self):
        self.client.force_login(self.admin)
        url = self.url('api_coleccion', 'trabajadores')
        respuesta = self.client.get(url, {'limite': 1})
        self.assertEqual(respuesta.json()['total'], 2)
        self.assertEqual(len(respuesta.json()['resultados']), 1)
        respuesta = self.client.get(url, {'rol_laboral': 'cosechador'})
        self.assertEqual([item['id'] for item in respuesta.json()['resultados']], [self.persona.pk])
        for datos in ({'limite': 500}, {'pagina': 'texto'}, {'rol_laboral': 'superuser'}):
            self.assertEqual(self.client.get(url, datos).status_code, 400)
        self.assertEqual(self.client.get(url, {'pagina': 100}).status_code, 404)

    def test_consulta_respeta_visibilidad_y_no_revela_registros_ajenos(self):
        self.client.force_login(self.supervisor)
        respuesta = self.client.get(self.url('api_coleccion', 'trabajadores'))
        self.assertEqual([item['id'] for item in respuesta.json()['resultados']], [self.persona.pk])
        self.assertEqual(self.client.get(self.url('api_detalle', 'trabajadores', self.ajena.pk)).status_code, 404)
        self.client.force_login(self.cuenta)
        self.assertEqual(self.client.get(self.url('api_coleccion', 'trabajadores')).status_code, 403)

    def test_post_idempotente_compartido_con_la_sincronizacion(self):
        self.client.force_login(self.admin)
        identificador = str(uuid4())
        datos = {'rut': '6-K', 'primer_nombre': 'Nueva', 'primer_apellido': 'Persona', 'rol_laboral': 'planillero',
                 'fecha_ingreso': timezone.localdate().isoformat(), 'activo': True}
        for estado in (201, 200):
            respuesta = self.client.post(self.url('api_coleccion', 'trabajadores'), json.dumps(datos),
                content_type='application/json', HTTP_IDEMPOTENCY_KEY=identificador)
            self.assertEqual(respuesta.status_code, estado, respuesta.content)
        self.assertEqual(Trabajador.objects.filter(rut='6-K').count(), 1)
        respuesta = self.client.post(self.url('sincronizar_offline'), json.dumps({'id': identificador, 'modulo': 'trabajadores', 'datos': datos}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)

    def test_patch_parcial_conserva_cuenta_asociada_y_demas_campos(self):
        self.client.force_login(self.admin)
        respuesta = self.client.patch(self.url('api_detalle', 'trabajadores', self.persona.pk),
            json.dumps({'telefono': '912345678', 'rol_laboral': 'administrador'}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.usuario_id, self.cuenta.pk)
        self.assertEqual(self.persona.primer_nombre, 'Ana')
        self.assertEqual(self.persona.rol_laboral, 'administrador')
        self.cuenta.refresh_from_db()
        self.assertFalse(self.cuenta.is_staff)

    def test_patch_no_da_a_rh_permiso_para_roles_y_rechaza_campos_de_acceso(self):
        self.client.force_login(self.rh)
        url = self.url('api_detalle', 'trabajadores', self.persona.pk)
        respuesta = self.client.patch(url, json.dumps({'primer_nombre': 'Ana María', 'rol_laboral': 'administrador'}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.rol_laboral, 'cosechador')
        for datos in ({'is_staff': True}, {'usuario': self.admin.pk}, {'rol_laboral': {'$ne': ''}}):
            self.assertEqual(self.client.patch(url, json.dumps(datos), content_type='application/json').status_code, 400)

    def test_api_login_y_logout_con_csrf_y_rut_normalizado(self):
        cliente = Client(enforce_csrf_checks=True)
        url = self.url('api_ingresar')
        datos = json.dumps({'username': '12.345.678-5', 'password': 'Prueba_7429'})
        self.assertEqual(cliente.post(url, datos, content_type='application/json').status_code, 403)
        token = cliente.get(self.url('api_csrf')).json()['csrf']
        respuesta = cliente.post(url, datos, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['usuario']['id'], self.cuenta.pk)
        self.assertEqual(cliente.get(self.url('api_sesion')).status_code, 200)
        respuesta = cliente.post(self.url('api_salir'), HTTP_X_CSRFTOKEN=respuesta.json()['csrf'])
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(cliente.get(self.url('api_sesion')).status_code, 401)

    def test_login_invalido_no_autentica_y_no_cambia_clave(self):
        clave = self.cuenta.password
        respuesta = self.client.post(self.url('api_ingresar'), json.dumps({'username': self.cuenta.username, 'password': 'incorrecta'}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(self.client.get(self.url('api_sesion')).status_code, 401)
        self.cuenta.refresh_from_db()
        self.assertEqual(self.cuenta.password, clave)
