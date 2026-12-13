import re
from datetime import datetime, timedelta
from smtplib import SMTPException
from unittest.mock import patch
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .roles import TRABAJADOR, asignar_rol, obtener_rol


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='agrokodit@example.test',
    PASSWORD_RESET_EMAIL_ENABLED=True,
    ALLOWED_HOSTS=['testserver'],
)
class RecuperacionContrasenaTests(TestCase):
    clave_anterior = 'Anterior_Segura_7429'
    clave_nueva = 'Nueva_Clave_5937_Campo!'

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password=cls.clave_anterior)
        cls.usuario = User.objects.create_user(
            '12345678-5', email='trabajador@example.test', password=cls.clave_anterior,
        )
        asignar_rol(cls.usuario, TRABAJADOR, actor=cls.admin)
        User.objects.create_user(
            'inactivo', email='inactivo@example.test', password=cls.clave_anterior,
            is_active=False,
        )
        User.objects.create_user('sin_clave', email='sin-clave@example.test', password=None)

    def solicitar(self, correo=None, **kwargs):
        return self.client.post(
            reverse('password_reset'), {'email': correo or self.usuario.email}, **kwargs,
        )

    def enlace_correo(self):
        return re.search(r'https?://[^\s]+', mail.outbox[-1].body).group(0)

    def test_enlace_en_ambas_pantallas_de_login(self):
        for ruta in ('/', '/login/'):
            respuesta = self.client.get(ruta)
            self.assertContains(respuesta, f'href="{reverse("password_reset")}"')
            self.assertContains(respuesta, '¿Olvidaste tu contraseña?')
            self.assertContains(respuesta, '¿Necesitas una cuenta? Contacta al administrador.')
            self.assertContains(respuesta, 'name="username"')
            self.assertContains(respuesta, 'data-rut')
            self.assertContains(respuesta, 'name="password"')

    def test_solicitud_y_respuesta_generica_no_revelan_cuentas(self):
        respuesta = self.solicitar(follow=True)
        self.assertRedirects(respuesta, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.usuario.email])
        self.assertNotIn(self.clave_anterior, mail.outbox[0].body)
        self.assertNotIn(self.usuario.username, mail.outbox[0].body)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(self.clave_anterior))
        generica = respuesta.content
        for correo in ('desconocido@example.test', 'inactivo@example.test', 'sin-clave@example.test'):
            with self.subTest(correo=correo):
                mail.outbox.clear()
                respuesta = self.solicitar(correo, follow=True)
                self.assertRedirects(respuesta, reverse('password_reset_done'))
                self.assertEqual(respuesta.content, generica)
                self.assertEqual(len(mail.outbox), 0)

    def test_correo_registrado_no_distingue_mayusculas(self):
        self.solicitar('TRABAJADOR@EXAMPLE.TEST')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.usuario.email])

    def test_flujo_completo_nueva_contrasena_y_login_con_rut(self):
        grupos = set(self.usuario.groups.values_list('name', flat=True))
        self.solicitar(secure=True)
        enlace = self.enlace_correo()
        self.assertTrue(enlace.startswith('https://testserver/'))
        ruta_original = urlsplit(enlace).path
        respuesta = self.client.get(ruta_original)
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('/set-password/', respuesta.url)
        formulario = self.client.get(respuesta.url)
        self.assertTrue(formulario.context['validlink'])
        self.assertContains(formulario, 'name="new_password1"')
        self.assertContains(formulario, 'name="new_password2"')
        self.assertIn('no-store', formulario['Cache-Control'])
        respuesta = self.client.post(respuesta.url, {
            'new_password1': self.clave_nueva, 'new_password2': self.clave_nueva,
        })
        self.assertRedirects(respuesta, reverse('password_reset_complete'))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(self.clave_nueva))
        self.assertFalse(self.usuario.check_password(self.clave_anterior))
        self.assertNotEqual(self.usuario.password, self.clave_nueva)
        self.assertEqual(set(self.usuario.groups.values_list('name', flat=True)), grupos)
        self.assertEqual(obtener_rol(self.usuario), TRABAJADOR)
        reutilizado = Client().get(ruta_original)
        self.assertFalse(reutilizado.context['validlink'])
        ingreso = self.client.post('/login/', {
            'username': '12.345.678-5', 'password': self.clave_nueva,
        }, follow=True)
        self.assertEqual(ingreso.status_code, 200)
        self.assertEqual(ingreso.redirect_chain[-1][0], '/cosechero/')
        anterior = Client().post('/login/', {
            'username': self.usuario.username, 'password': self.clave_anterior,
        })
        self.assertTrue(anterior.context['form'].errors)

    def test_claves_distintas_y_debiles_no_cambian_la_contrasena(self):
        self.solicitar()
        ruta = urlsplit(self.enlace_correo()).path
        destino = self.client.get(ruta).url
        for clave1, clave2 in ((self.clave_nueva, 'No_Coincide_7384'), ('123', '123')):
            with self.subTest(clave=clave1):
                respuesta = self.client.post(destino, {
                    'new_password1': clave1, 'new_password2': clave2,
                })
                self.assertEqual(respuesta.status_code, 200)
                self.assertTrue(respuesta.context['form'].errors)
                self.usuario.refresh_from_db()
                self.assertTrue(self.usuario.check_password(self.clave_anterior))

    def test_token_vencido_y_tokens_invalidos_son_rechazados(self):
        uid = urlsafe_base64_encode(force_bytes(self.usuario.pk))
        ahora = datetime.now()
        with patch.object(default_token_generator, '_now', return_value=ahora):
            token = default_token_generator.make_token(self.usuario)
        with patch.object(default_token_generator, '_now', return_value=ahora + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1)):
            respuesta = self.client.get(reverse('password_reset_confirm', args=[uid, token]))
            self.assertFalse(respuesta.context['validlink'])
            self.assertNotContains(respuesta, 'name="new_password1"')
        for identificador, token in ((uid, 'token-alterado'), ('usuario-invalido', token)):
            respuesta = self.client.get(reverse('password_reset_confirm', args=[identificador, token]))
            self.assertFalse(respuesta.context['validlink'])
            self.assertContains(respuesta, 'Solicitar otro enlace')
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(self.clave_anterior))

    def test_csrf_requerido_en_solicitud_y_en_confirmacion(self):
        cliente = Client(enforce_csrf_checks=True)
        respuesta = cliente.post(reverse('password_reset'), {'email': self.usuario.email})
        self.assertEqual(respuesta.status_code, 403)
        self.solicitar()
        ruta = urlsplit(self.enlace_correo()).path
        destino = cliente.get(ruta).url
        cliente.get(destino)
        respuesta = cliente.post(destino, {
            'new_password1': self.clave_nueva, 'new_password2': self.clave_nueva,
        })
        self.assertEqual(respuesta.status_code, 403)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(self.clave_anterior))

    @override_settings(PASSWORD_RESET_EMAIL_ENABLED=False)
    def test_sin_configuracion_no_simula_envios(self):
        respuesta = self.client.get(reverse('password_reset'))
        self.assertFalse(respuesta.context['recuperacion_disponible'])
        self.assertContains(respuesta, 'disabled')
        for correo in (self.usuario.email, 'desconocido@example.test'):
            respuesta = self.solicitar(correo)
            self.assertEqual(respuesta.status_code, 200)
            self.assertTrue(respuesta.context['form'].non_field_errors())
        self.assertEqual(len(mail.outbox), 0)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(self.clave_anterior))

    def test_error_de_smtp_no_revela_el_correo_registrado(self):
        with patch('django.contrib.auth.forms.PasswordResetForm.send_mail', side_effect=SMTPException('Fallo de transporte')):
            with self.assertLogs('pagina.views', level='ERROR') as registro:
                respuesta = self.solicitar(follow=True)
        self.assertRedirects(respuesta, reverse('password_reset_done'))
        self.assertNotIn(self.usuario.email, ''.join(registro.output))
        desconocido = self.solicitar('desconocido@example.test', follow=True)
        self.assertEqual(respuesta.content, desconocido.content)

    def test_correo_invalido_se_valida_sin_enviar(self):
        respuesta = self.solicitar('no-es-un-correo')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context['form'].errors.get('email'))
        self.assertEqual(len(mail.outbox), 0)
