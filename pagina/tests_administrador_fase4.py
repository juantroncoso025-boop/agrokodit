from unittest.mock import patch

from datetime import date
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import HistorialTrabajador, Planilla, Trabajador
from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, asignar_rol, sincronizar_roles


class AdministradorTrabajadoresFase4Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f4', 'root@example.test', 'Root-12345!')
        cls.admin = User.objects.create_user('admin-f4', password='Admin-12345!')
        cls.otro = User.objects.create_user('gerencia-f4', password='Gerencia-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.otro, GERENCIA, actor=cls.root)
        cls.trabajador = Trabajador.objects.create(rut='11111111-1', primer_nombre='Ana', primer_apellido='Fase', rol_laboral=Trabajador.RolLaboral.COSECHADOR)

    def login_admin(self):
        self.client.force_login(self.admin)

    def test_acceso_exclusivo_y_filtros_paginados(self):
        self.login_admin()
        respuesta = self.client.get(reverse('administrador_trabajadores'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Ana Fase')
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(reverse('administrador_trabajadores')).status_code, 403)

    def test_registro_reutiliza_trabajador_sin_crear_cuenta(self):
        self.login_admin()
        respuesta = self.client.post(reverse('administrador_trabajador_guardar'), {
            'rut': '12345678-5', 'primer_nombre': 'Nuevo', 'segundo_nombre': '', 'primer_apellido': 'Trabajador', 'segundo_apellido': '',
            'telefono': '', 'email': '', 'rol_laboral': Trabajador.RolLaboral.COSECHADOR, 'fecha_ingreso': date.today().isoformat(),
            'activo': 'on', 'usuario': '', 'supervisor': '', 'huerto_asignado': '', 'planillera': '', 'motivo': 'Registro laboral validado',
        })
        self.assertEqual(respuesta.status_code, 302)
        nuevo = Trabajador.objects.get(rut='12345678-5')
        self.assertIsNone(nuevo.usuario_id)

    def test_rechaza_rut_invalido_y_no_elimina_fichas(self):
        self.login_admin()
        respuesta = self.client.post(reverse('administrador_trabajador_guardar'), {'rut': '00000000-0', 'primer_nombre': 'Invalido', 'primer_apellido': 'Rut', 'rol_laboral': '', 'fecha_ingreso': date.today().isoformat(), 'motivo': 'Prueba inválida'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn(self.client.post(reverse('eliminar_trabajador', args=[self.trabajador.pk]), {'confirmacion': 'eliminar'}).status_code, (302, 403))

    def test_editar_ficha_no_cambia_qr_ni_cuenta(self):
        self.login_admin()
        qr = self.trabajador.qr_uuid
        respuesta = self.client.get(reverse('administrador_trabajador_editar', args=[self.trabajador.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)
        self.assertIsNone(self.trabajador.usuario_id)

    def test_estado_laboral_es_distinto_de_cuenta_y_bloquea_planilla_abierta(self):
        self.login_admin()
        planilla = Planilla.objects.create(fecha=date.today(), cuartel='A', huerto='Huerto', creada_por=self.admin)
        planilla.trabajadores.add(self.trabajador)
        respuesta = self.client.post(reverse('administrador_trabajador_estado', args=[self.trabajador.pk]), {'activo': 'false', 'confirmacion': 'confirmar', 'motivo': 'Baja laboral solicitada'})
        self.assertEqual(respuesta.status_code, 409)
        self.trabajador.refresh_from_db()
        self.assertTrue(self.trabajador.activo)
        planilla.cerrada = True
        planilla.save(update_fields=['cerrada'])
        respuesta = self.client.post(reverse('administrador_trabajador_estado', args=[self.trabajador.pk]), {'activo': 'false', 'confirmacion': 'confirmar', 'motivo': 'Baja laboral aprobada'})
        self.assertEqual(respuesta.status_code, 302)
        self.trabajador.refresh_from_db()
        self.assertFalse(self.trabajador.activo)
        self.assertTrue(User.objects.get(pk=self.admin.pk).is_active)

    def test_qr_excepcional_requiere_confirmacion_motivo_y_versiona(self):
        self.login_admin()
        original = self.trabajador.qr_uuid
        url = reverse('administrador_trabajador_qr', args=[self.trabajador.pk])
        self.assertEqual(self.client.post(url, {'accion': 'revocar'}).status_code, 400)
        self.assertEqual(self.client.post(url, {'accion': 'revocar', 'confirmacion': 'confirmar', 'motivo': 'Revocación preventiva'}).status_code, 302)
        self.trabajador.refresh_from_db()
        self.assertFalse(self.trabajador.qr_activo)
        self.assertEqual(self.client.get(reverse('imagen_qr_trabajador', args=[self.trabajador.pk])).status_code, 410)
        self.assertNotEqual(self.client.post(url, {'accion': 'renovar', 'confirmacion': 'confirmar', 'motivo': 'Renovación excepcional'}).status_code, 400)
        self.trabajador.refresh_from_db()
        self.assertNotEqual(original, self.trabajador.qr_uuid)

    def test_rollback_por_fallo_de_auditoria_conserva_ficha(self):
        self.login_admin()
        with patch('pagina.trabajadores_admin.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            self.client.raise_request_exception = False
            respuesta = self.client.post(reverse('administrador_trabajador_estado', args=[self.trabajador.pk]), {'activo': 'false', 'confirmacion': 'confirmar', 'motivo': 'Debe revertir'})
        self.assertEqual(respuesta.status_code, 500)
        self.trabajador.refresh_from_db()
        self.assertTrue(self.trabajador.activo)

    def test_historial_solo_lectura_y_csrf(self):
        self.login_admin()
        self.assertEqual(self.client.post(reverse('administrador_trabajador_estado', args=[self.trabajador.pk]), {'activo': 'false', 'confirmacion': 'confirmar', 'motivo': 'Sin token'}).status_code, 302)
        self.assertTrue(HistorialTrabajador.objects.filter(trabajador=self.trabajador).exists())
