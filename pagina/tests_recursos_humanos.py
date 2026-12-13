from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, AuditoriaAccion, HistorialTrabajador, Trabajador
from .roles import (ADMINISTRADOR, COSECHERO, JEFE_CUADRILLA, PLANILLERO,
                    RECURSOS_HUMANOS, SUPERVISOR, asignar_rol)


class RecursosHumanosFase1Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.rh = User.objects.create_user('22222222-2', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Prueba_7429')
        cls.planillero = User.objects.create_user('33333333-3', password='Prueba_7429')
        cls.supervisor = User.objects.create_user('44444444-4', password='Prueba_7429')
        for usuario, rol in (
            (cls.rh, RECURSOS_HUMANOS), (cls.cosechero, COSECHERO),
            (cls.planillero, PLANILLERO), (cls.supervisor, SUPERVISOR),
        ):
            asignar_rol(usuario, rol, actor=cls.root)
        cls.trabajador = Trabajador.objects.create(
            rut=cls.cosechero.username, primer_nombre='Ana', primer_apellido='Pérez',
            email='ana@example.com', usuario=cls.cosechero,
            rol_laboral=Trabajador.RolLaboral.COSECHADOR,
            huerto_asignado='Huerto Norte', supervisor=cls.supervisor,
            planillera=cls.planillero,
        )
        cls.inactivo = Trabajador.objects.create(
            rut='11111111-1', primer_nombre='Luis', primer_apellido='Soto',
            activo=False, huerto_asignado='Huerto Sur',
        )

    def setUp(self):
        self.client.force_login(self.rh)

    def datos_trabajador(self, **extras):
        datos = {
            'rut': '6-K', 'primer_nombre': 'Nuevo', 'segundo_nombre': '',
            'primer_apellido': 'Trabajador', 'segundo_apellido': '',
            'telefono': '912345678', 'email': 'nuevo@example.com',
            'rol_laboral': '', 'fecha_ingreso': timezone.localdate().isoformat(),
            'activo': 'on', 'usuario': '', 'supervisor': '',
            'huerto_asignado': '', 'planillera': '',
        }
        datos.update(extras)
        return datos

    def test_login_redirige_al_panel_de_recursos_humanos(self):
        self.client.logout()
        respuesta = self.client.post(reverse('login'), {
            'username': self.rh.username, 'password': 'Prueba_7429',
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], reverse('panel'))
        panel = self.client.get(reverse('panel'))
        self.assertRedirects(panel, reverse('panel_recursos_humanos'))

    def test_panel_muestra_exactamente_los_ocho_modulos(self):
        respuesta = self.client.get(reverse('panel_recursos_humanos'))
        self.assertEqual(respuesta.status_code, 200)
        for titulo in ('Trabajadores', 'Asistencia', 'Asignaciones', 'Contratos',
                       'Jornadas laborales', 'Documentación', 'Reportes', 'Historial'):
            self.assertContains(respuesta, titulo)
        self.assertEqual(respuesta.content.decode().count('class="modulo-panel tarjeta-modulo'), 8)
        self.assertContains(respuesta, 'Escanear QR')
        self.assertNotContains(respuesta, 'Usuarios y roles')

    def test_registra_trabajador_sin_crear_cuenta(self):
        antes = User.objects.count()
        respuesta = self.client.post(reverse('crear_modulo', args=['trabajadores']), self.datos_trabajador())
        self.assertRedirects(respuesta, reverse('lista_modulo', args=['trabajadores']))
        trabajador = Trabajador.objects.get(rut='6-K')
        self.assertIsNone(trabajador.usuario)
        self.assertEqual(User.objects.count(), antes)

    def test_rut_invalido_y_rut_duplicado_se_rechazan(self):
        respuesta = self.client.post(reverse('crear_modulo', args=['trabajadores']), self.datos_trabajador(rut='123'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('rut', respuesta.context['formulario'].errors)
        respuesta = self.client.post(reverse('crear_modulo', args=['trabajadores']), self.datos_trabajador(rut=self.trabajador.rut))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('rut', respuesta.context['formulario'].errors)

    def test_edita_ficha_conserva_asignaciones_y_qr(self):
        qr = self.trabajador.qr_uuid
        respuesta = self.client.post(
            reverse('editar_modulo', args=['trabajadores', self.trabajador.pk]),
            self.datos_trabajador(rut=self.trabajador.rut, primer_nombre='Ana María',
                                  primer_apellido='Pérez', email='cambiado@example.com',
                                  usuario=self.cosechero.pk, supervisor=self.supervisor.pk,
                                  planillera=self.planillero.pk, huerto_asignado='Huerto Norte'),
        )
        self.assertRedirects(respuesta, reverse('lista_modulo', args=['trabajadores']))
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.primer_nombre, 'Ana María')
        self.assertEqual(self.trabajador.qr_uuid, qr)
        self.assertEqual(self.trabajador.supervisor_id, self.supervisor.pk)
        self.assertEqual(self.trabajador.planillera_id, self.planillero.pk)
        self.assertEqual(self.trabajador.huerto_asignado, 'Huerto Norte')

    def test_busqueda_y_filtros_de_trabajadores(self):
        url = reverse('lista_modulo', args=['trabajadores'])
        self.assertEqual(self.client.get(url, {'buscar': 'Ana'}).context['pagina'].paginator.count, 1)
        self.assertEqual(self.client.get(url, {'estado': 'inactivo'}).context['pagina'].paginator.count, 1)
        self.assertEqual(self.client.get(url, {'huerto': 'Norte'}).context['pagina'].paginator.count, 1)
        self.assertEqual(self.client.get(url, {'supervisor': self.supervisor.pk}).context['pagina'].paginator.count, 1)
        self.assertEqual(self.client.get(url, {'planillera': self.planillero.pk}).context['pagina'].paginator.count, 1)

    def test_activa_y_desactiva_ficha_sin_desactivar_cuenta(self):
        url = reverse('editar_modulo', args=['trabajadores', self.inactivo.pk])
        datos = self.datos_trabajador(rut=self.inactivo.rut, primer_nombre='Luis', primer_apellido='Soto')
        respuesta = self.client.post(url, datos)
        self.assertRedirects(respuesta, reverse('lista_modulo', args=['trabajadores']))
        self.inactivo.refresh_from_db()
        self.assertTrue(self.inactivo.activo)
        self.assertTrue(self.rh.is_active)
        datos.pop('activo')
        self.client.post(url, datos)
        self.inactivo.refresh_from_db()
        self.assertFalse(self.inactivo.activo)

    def test_ficha_y_descarga_qr_son_visibles_pero_qr_no_cambia(self):
        qr = self.trabajador.qr_uuid
        ficha = self.client.get(reverse('ficha_trabajador', args=[self.trabajador.pk]))
        self.assertEqual(ficha.status_code, 200)
        self.assertContains(ficha, 'Descargar QR')
        imagen = self.client.get(reverse('imagen_qr_trabajador', args=[self.trabajador.pk]))
        self.assertEqual(imagen.status_code, 200)
        self.assertEqual(imagen['Content-Type'], 'image/svg+xml')
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)

    def test_historial_de_trabajador_se_muestra(self):
        self.client.post(reverse('editar_modulo', args=['trabajadores', self.trabajador.pk]),
                         self.datos_trabajador(rut=self.trabajador.rut, primer_nombre='Cambio',
                                               primer_apellido='Pérez', usuario=self.cosechero.pk))
        respuesta = self.client.get(reverse('historial_trabajador', args=[self.trabajador.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Información del trabajador actualizada')

    def test_auditoria_obligatoria_revierte_edicion(self):
        nombre = self.trabajador.primer_nombre
        historial = HistorialTrabajador.objects.filter(trabajador=self.trabajador).count()
        datos = self.datos_trabajador(rut=self.trabajador.rut, primer_nombre='No debe guardar',
                                      primer_apellido='Pérez', usuario=self.cosechero.pk)
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('fallo simulado')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('editar_modulo', args=['trabajadores', self.trabajador.pk]), datos)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.primer_nombre, nombre)
        self.assertEqual(HistorialTrabajador.objects.filter(trabajador=self.trabajador).count(), historial)

    def test_no_puede_crear_cuentas_ni_modificar_grupos(self):
        self.assertEqual(self.client.get(reverse('admin:auth_user_add')).status_code, 302)
        self.assertEqual(self.client.get(reverse('admin:auth_group_changelist')).status_code, 302)
        respuesta = self.client.post(reverse('editar_modulo', args=['trabajadores', self.trabajador.pk]),
                                     self.datos_trabajador(rut=self.trabajador.rut, primer_nombre='Ana',
                                                           primer_apellido='Pérez', rol_laboral='administrador',
                                                           usuario=self.cosechero.pk))
        self.assertRedirects(respuesta, reverse('lista_modulo', args=['trabajadores']))
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.rol_laboral, Trabajador.RolLaboral.COSECHADOR)

    def test_no_puede_eliminar_validar_produccion_bodega_ni_auditoria(self):
        self.assertEqual(self.client.post(reverse('eliminar_trabajador', args=[self.trabajador.pk]),
                                          {'confirmacion': 'eliminar'}).status_code, 403)
        asistencia = Asistencia.objects.create(
            trabajador=self.trabajador, fecha=timezone.localdate(), estado='presente',
            entrada='08:00', registrada_por=self.rh,
        )
        self.assertEqual(self.client.post(reverse('validar_asistencia', args=[asistencia.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('lista_modulo', args=['cosechas'])).status_code, 403)
        self.assertEqual(self.client.get(reverse('bodega')).status_code, 403)
        self.assertEqual(self.client.get(reverse('historial_auditoria')).status_code, 403)

    def test_no_puede_renovar_ni_revocar_qr_por_url_directa(self):
        qr = self.trabajador.qr_uuid
        respuesta = self.client.post(reverse('cambiar_qr_trabajador', args=[self.trabajador.pk]), {'accion': 'renovar'})
        self.assertEqual(respuesta.status_code, 403)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)

    def test_no_puede_acceder_a_planillas_produccion_privada_ni_bodega_por_url(self):
        for url in (
            reverse('lista_modulo', args=['planillas']),
            reverse('registrar_cosecha_qr'),
            reverse('registrar_capachos'),
            reverse('ganancias'),
            reverse('precios_frutas'),
        ):
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (403, 405))

    def test_auditoria_exitosa_conserva_accion_de_ficha(self):
        self.client.post(reverse('editar_modulo', args=['trabajadores', self.trabajador.pk]),
                         self.datos_trabajador(rut=self.trabajador.rut, primer_nombre='Auditada',
                                               primer_apellido='Pérez', usuario=self.cosechero.pk))
        self.assertTrue(AuditoriaAccion.objects.filter(
            usuario=self.rh, modulo='trabajador', registro_id=str(self.trabajador.pk),
        ).exists())

