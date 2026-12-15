"""IntegraciÃ³n del POST de login bajo HTTPS simulado y DEBUG=False."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase, override_settings
from django.urls import reverse


class LoginProduccionIntegracionTests(TestCase):
    perfiles = {
        '12121212-9': ('Cosechero', 'Cosechero_Abc1!/?&'),
        '13131313-6': ('Planillero', 'Planillero_Xyz2!/?&'),
        '14141414-3': ('Recursos Humanos', 'Recursos_Qwe3!/?&'),
        '15151515-0': ('Jefe de cuadrilla', 'Jefe_Rty4!/?&'),
        '16161616-8': ('Administrador', 'Admin_Uio5!/?&'),
        '17171717-5': ('Gerencia', 'Gerencia_Pas6!/?&'),
    }

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        for rut, (role, password) in cls.perfiles.items():
            user = User.objects.create_user(username=rut, password=password, is_active=True)
            user.groups.add(Group.objects.get_or_create(name=role)[0])

    @override_settings(CSRF_TRUSTED_ORIGINS=['https://testserver'])
    def test_post_login_https_conserva_rut_y_contrasenas_especiales(self):
        self.assertFalse(settings.DEBUG)
        for rut, (_, password) in self.perfiles.items():
            with self.subTest(rut=rut):
                cliente = Client(enforce_csrf_checks=True)
                cliente.get(reverse('login'), secure=True)
                csrf = cliente.cookies[settings.CSRF_COOKIE_NAME].value
                stored_hash_before = get_user_model().objects.get(username=rut).password
                with self.assertLogs('pagina.auth', level='INFO') as captured:
                    response = cliente.post(
                        reverse('login'),
                        {
                            'username': rut,
                            'password': password,
                            'csrfmiddlewaretoken': csrf,
                        },
                        secure=True,
                        HTTP_X_FORWARDED_PROTO='https',
                        HTTP_REFERER='https://testserver/login/',
                    )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, reverse('panel'))
                stored_hash_after = get_user_model().objects.get(username=rut).password
                self.assertEqual(stored_hash_after, stored_hash_before)
                logs = '\n'.join(captured.output)
                self.assertIn('login_stage=pre_authentication', logs)
                self.assertIn('database_public=False', logs)
                self.assertIn('atlas_host_expected=False', logs)
                self.assertIn('connection_vendor=sqlite', logs)
                self.assertIn('login_stage=check_password result=OK', logs)
                self.assertIn('login_stage=authentication result=OK', logs)
                self.assertIn('login_stage=session_creation result=OK', logs)
                self.assertNotIn(password, logs)
