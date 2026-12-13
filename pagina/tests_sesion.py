"""Regresiones de login real y recuperación de la sesión mediante cookies."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Trabajador
from .roles import COSECHERO, SUPERVISOR, asignar_rol


class SesionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.supervisor = User.objects.create_user('22222222-2', password='Prueba_7429')
        asignar_rol(cls.supervisor, SUPERVISOR, actor=cls.admin)
        cls.cosechero = User.objects.create_user('11111111-1', password='Prueba_7429')
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        cls.propia = Trabajador.objects.create(
            rut=cls.cosechero.username, primer_nombre='Ana', primer_apellido='Pérez',
            usuario=cls.cosechero, supervisor=cls.supervisor,
        )
        cls.ajena = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Otra', primer_apellido='Persona',
        )

    def ingresar_formulario(self, usuario):
        cliente = Client(enforce_csrf_checks=True)
        login = cliente.get(reverse('login'))
        self.assertEqual(login.status_code, 200)
        respuesta = cliente.post(reverse('login'), {
            'username': usuario.username, 'password': 'Prueba_7429',
            'csrfmiddlewaretoken': cliente.cookies[settings.CSRF_COOKIE_NAME].value,
        })
        self.assertRedirects(respuesta, reverse('panel'), fetch_redirect_response=False)
        return cliente

    def test_login_publico_no_carga_la_aplicacion_que_descarga_datos_protegidos(self):
        for vista in ('inicio', 'login'):
            with self.subTest(vista=vista):
                respuesta = self.client.get(reverse(vista))
                self.assertContains(respuesta, 'action="/login/" method="post"')
                self.assertContains(respuesta, 'data-usuario-actual=""')
                self.assertContains(respuesta, 'data-solo-online="false"')
                self.assertNotContains(respuesta, '/api/v1/sesion/')
                self.assertNotContains(respuesta, 'js/offline.js')
                self.assertNotIn(settings.SESSION_COOKIE_NAME, respuesta.cookies)

    def test_login_formulario_persiste_cookie_y_django_recupera_usuario_y_permisos(self):
        cliente = self.ingresar_formulario(self.supervisor)
        cookie = cliente.cookies[settings.SESSION_COOKIE_NAME]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['path'], '/')
        sesion = Session.objects.get(session_key=cookie.value)
        self.assertEqual(sesion.get_decoded()[SESSION_KEY], str(self.supervisor.pk))

        # Un cliente nuevo solo recibe la cookie, sin force_login ni estado en memoria.
        siguiente = Client(enforce_csrf_checks=True)
        siguiente.cookies[settings.SESSION_COOKIE_NAME] = cookie.value
        respuesta = siguiente.get(reverse('api_sesion'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.wsgi_request.user.pk, self.supervisor.pk)
        self.assertEqual(respuesta.json()['usuario']['id'], self.supervisor.pk)
        self.assertEqual(respuesta.json()['usuario']['rol'], SUPERVISOR)
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertEqual(
            respuesta.json()['permisos']['trabajadores']['consultar'],
            self.supervisor.has_perm('pagina.view_trabajador'),
        )
        registros = siguiente.get(reverse('api_coleccion', args=['trabajadores']))
        self.assertEqual(registros.status_code, 200)
        self.assertEqual([fila['id'] for fila in registros.json()['resultados']], [self.propia.pk])
        self.assertEqual(siguiente.get(reverse('api_detalle', args=['trabajadores', self.ajena.pk])).status_code, 404)
        self.assertEqual(Client().get(reverse('api_sesion')).status_code, 401)

    def test_login_correcto_no_concede_permisos_adicionales(self):
        cliente = self.ingresar_formulario(self.cosechero)
        self.assertEqual(cliente.get(reverse('api_sesion')).status_code, 200)
        self.assertEqual(cliente.get(reverse('api_coleccion', args=['trabajadores'])).status_code, 403)

    def test_rut_22222222_2_vuelve_a_su_panel_aunque_login_pida_modo_offline(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.get(reverse('login'))
        respuesta = cliente.post(reverse('login'), {
            'username': self.supervisor.username, 'password': 'Prueba_7429',
            'next': reverse('aplicacion_offline'),
            'csrfmiddlewaretoken': cliente.cookies[settings.CSRF_COOKIE_NAME].value,
        }, follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, 'pagina/jefe_cuadrilla.html')
        self.assertNotContains(respuesta, 'Trabajo sin conexión')
        self.assertNotContains(respuesta, 'Usar sin conexión')
        self.assertContains(respuesta, 'data-solo-online="true"')
        self.assertEqual(cliente.get(reverse('api_sesion')).status_code, 200)

    def test_rut_22222222_2_no_abre_el_documento_offline_por_url_directa(self):
        cliente = self.ingresar_formulario(self.supervisor)
        respuesta = cliente.get(reverse('aplicacion_offline'))
        self.assertRedirects(respuesta, reverse('panel'), fetch_redirect_response=False)
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertIn('Cookie', respuesta['Vary'])
        self.assertTemplateUsed(cliente.get(respuesta.url, follow=True), 'pagina/jefe_cuadrilla.html')

    def test_otras_cuentas_conservan_el_acceso_al_modo_offline(self):
        cliente = self.ingresar_formulario(self.cosechero)
        self.assertContains(cliente.get(reverse('aplicacion_offline')), 'Trabajo sin conexión')
        self.assertContains(cliente.get(reverse('panel'), follow=True), 'Usar sin conexión')

    def test_cookie_ausente_inventada_vencida_o_revocada_no_autentica(self):
        self.client.cookies[settings.SESSION_COOKIE_NAME] = 'cookie-inventada'
        self.assertEqual(self.client.get(reverse('api_sesion')).status_code, 401)
        for estado in ('vencida', 'revocada'):
            with self.subTest(estado=estado):
                cliente = self.ingresar_formulario(self.supervisor)
                llave = cliente.cookies[settings.SESSION_COOKIE_NAME].value
                consulta = Session.objects.filter(session_key=llave)
                if estado == 'vencida':
                    consulta.update(expire_date=timezone.now() - timedelta(seconds=1))
                else:
                    consulta.delete()
                self.assertEqual(cliente.get(reverse('api_sesion')).status_code, 401)

    def test_logout_con_csrf_revoca_cookie_en_otro_cliente(self):
        cliente = self.ingresar_formulario(self.supervisor)
        otro = Client()
        otro.cookies[settings.SESSION_COOKIE_NAME] = cliente.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertEqual(cliente.post(reverse('logout')).status_code, 403)
        self.assertEqual(otro.get(reverse('api_sesion')).status_code, 200)
        respuesta = cliente.post(reverse('logout'), {
            'csrfmiddlewaretoken': cliente.cookies[settings.CSRF_COOKIE_NAME].value,
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(otro.get(reverse('api_sesion')).status_code, 401)

    def test_cuenta_desactivada_o_sin_rol_no_obtiene_datos(self):
        cliente = self.ingresar_formulario(self.supervisor)
        self.supervisor.groups.clear()
        self.assertEqual(cliente.get(reverse('api_sesion')).status_code, 403)
        User.objects.filter(pk=self.supervisor.pk).update(is_active=False)
        self.assertEqual(cliente.get(reverse('api_sesion')).status_code, 401)
