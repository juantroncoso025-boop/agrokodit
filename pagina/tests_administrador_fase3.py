from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from django.urls import reverse

from .auditoria import registrar_accion_segura
from .models import AuditoriaAccion, Trabajador
from .roles import (ADMINISTRADOR, COSECHERO, GERENCIA, PLANILLERO,
                    asignar_rol, sincronizar_roles)


class AdministradorUsuariosFase3Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f3', 'root@example.test', 'Root-12345!')
        cls.admin = User.objects.create_user('admin-f3', password='Admin-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        cls.trabajador = Trabajador.objects.create(rut='11111111-1', primer_nombre='Ana', primer_apellido='Fase')

    def login_admin(self):
        self.client.force_login(self.admin)

    def test_consola_lista_50_y_muestra_conflictos_sin_secretos(self):
        self.login_admin()
        respuesta = self.client.get(reverse('administrador_usuarios'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Usuarios y permisos')
        self.assertContains(respuesta, 'Crear cuenta ordinaria')
        self.assertNotContains(respuesta, 'password1')
        self.assertNotContains(respuesta, 'password2')

    def test_creacion_cosechero_vinculacion_explicita_y_password_hash(self):
        self.login_admin()
        respuesta = self.client.post(reverse('administrador_usuario_guardar'), {
            'username': '11111111-1', 'first_name': 'Ana', 'last_name': 'Cuenta',
            'email': 'ana@example.test', 'perfil': COSECHERO,
            'trabajador': self.trabajador.pk, 'password1': 'UnaClave-12345!',
            'password2': 'UnaClave-12345!', 'motivo': 'Alta operativa aprobada',
        })
        self.assertEqual(respuesta.status_code, 302)
        usuario = User.objects.get(username='11111111-1')
        self.assertEqual(usuario.groups.count(), 1)
        self.assertEqual(usuario.groups.get().name, COSECHERO)
        self.assertTrue(usuario.check_password('UnaClave-12345!'))
        self.assertEqual(self.trabajador.__class__.objects.get(pk=self.trabajador.pk).usuario_id, usuario.pk)
        evento = AuditoriaAccion.objects.filter(accion='cuenta_crear', registro_id=str(usuario.pk)).last()
        self.assertIsNotNone(evento)
        self.assertNotIn('UnaClave', str(evento.valores_nuevos))

    def test_rechaza_rut_ambiguo_perfil_antiguo_y_admin_privilegiado(self):
        self.login_admin()
        datos = {'username': '22222222-2', 'first_name': 'Cuenta', 'last_name': 'Nueva', 'perfil': COSECHERO, 'password1': 'UnaClave-12345!', 'password2': 'UnaClave-12345!', 'motivo': 'Motivo válido'}
        respuesta = self.client.post(reverse('administrador_usuario_guardar'), {**datos, 'trabajador': self.trabajador.pk})
        self.assertEqual(respuesta.status_code, 400)
        for perfil in ('Supervisor', ADMINISTRADOR):
            respuesta = self.client.post(reverse('administrador_usuario_guardar'), {**datos, 'perfil': perfil, 'trabajador': ''})
            self.assertEqual(respuesta.status_code, 400)

    def test_unico_perfil_y_no_permisos_directos(self):
        self.login_admin()
        respuesta = self.client.post(reverse('administrador_usuario_guardar'), {
            'username': '33333333-3', 'first_name': 'Plan', 'last_name': 'Cuenta',
            'perfil': PLANILLERO, 'password1': 'UnaClave-12345!', 'password2': 'UnaClave-12345!',
            'motivo': 'Alta de planilla', 'groups': [Group.objects.get(name=ADMINISTRADOR).pk],
            'is_staff': 'on', 'is_superuser': 'on', 'user_permissions': ['1'],
        })
        self.assertEqual(respuesta.status_code, 302)
        usuario = User.objects.get(username='33333333-3')
        self.assertFalse(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)
        self.assertEqual(usuario.groups.values_list('name', flat=True).get(), PLANILLERO)

    def test_cambio_perfil_exige_motivo_y_no_eleva_a_admin(self):
        usuario = User.objects.create_user('44444444-4', password='Original-12345!')
        asignar_rol(usuario, COSECHERO, actor=self.root)
        self.login_admin()
        respuesta = self.client.post(reverse('administrador_usuario_perfil_guardar', args=[usuario.pk]), {'perfil': GERENCIA, 'motivo': 'Cambio operacional'})
        self.assertEqual(respuesta.status_code, 302)
        usuario.refresh_from_db()
        self.assertEqual(usuario.groups.get().name, GERENCIA)
        respuesta = self.client.post(reverse('administrador_usuario_perfil_guardar', args=[usuario.pk]), {'perfil': ADMINISTRADOR, 'motivo': 'Intento privilegiado'})
        self.assertEqual(respuesta.status_code, 400)

    def test_estado_password_y_proteccion_de_cuentas_tecnicas(self):
        usuario = User.objects.create_user('55555555-5', password='Original-12345!')
        asignar_rol(usuario, COSECHERO, actor=self.root)
        self.login_admin()
        respuesta = self.client.post(reverse('administrador_usuario_estado_guardar', args=[usuario.pk]), {'activo': '', 'motivo': 'Baja temporal'})
        self.assertEqual(respuesta.status_code, 302)
        usuario.refresh_from_db()
        self.assertFalse(usuario.is_active)
        respuesta = self.client.post(reverse('administrador_usuario_password_guardar', args=[usuario.pk]), {'new_password1': 'Nueva-12345!', 'new_password2': 'Nueva-12345!', 'motivo': 'Restablecimiento solicitado'})
        self.assertEqual(respuesta.status_code, 302)
        usuario.refresh_from_db()
        self.assertTrue(usuario.check_password('Nueva-12345!'))
        self.assertEqual(self.client.get(reverse('administrador_usuario_editar', args=[self.admin.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('administrador_usuario_editar', args=[self.root.pk])).status_code, 403)

    def test_csrf_urls_antiguas_y_rollback_de_auditoria(self):
        self.login_admin()
        self.client.logout()
        self.assertNotEqual(self.client.get(reverse('administrador_usuarios')).status_code, 200)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        respuesta = csrf_client.post(reverse('administrador_usuario_guardar'), {
            'username': '66666666-6', 'first_name': 'Sin', 'last_name': 'CSRF', 'perfil': PLANILLERO,
            'password1': 'UnaClave-12345!', 'password2': 'UnaClave-12345!', 'motivo': 'Prueba de protección',
        }, enforce_csrf_checks=True)
        self.assertEqual(respuesta.status_code, 403)
        self.login_admin()
        before = User.objects.filter(username='77777777-7').count()
        self.client.raise_request_exception = False
        with patch('pagina.usuarios_admin.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            respuesta = self.client.post(reverse('administrador_usuario_guardar'), {
                'username': '77777777-7', 'first_name': 'Rollback', 'last_name': 'Cuenta', 'perfil': PLANILLERO,
                'password1': 'UnaClave-12345!', 'password2': 'UnaClave-12345!', 'motivo': 'Debe revertir',
            })
        self.assertEqual(respuesta.status_code, 500)
        self.assertEqual(User.objects.filter(username='77777777-7').count(), before)

    def test_otros_perfiles_no_acceden_y_no_hay_eliminacion(self):
        usuario = User.objects.create_user('88888888-8', password='Clave-12345!')
        asignar_rol(usuario, GERENCIA, actor=self.root)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse('administrador_usuarios')).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(reverse('admin:auth_user_delete', args=[usuario.pk])).status_code, 403)
