from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from config.atlas import base_de_datos
from .cuentas_prueba import CUENTAS, PERFILES, MARCADOR, actualizar_datos_prueba, crear_cuentas, eliminar_cuentas, es_base_demo, verificar_cuentas
from .models import Asistencia, HistorialTrabajador, Trabajador
from .roles import ADMINISTRADOR, PERMISOS_ROL, obtener_rol


@override_settings(DEBUG=True, CUENTAS_PRUEBA_PERMITIDAS=True, ATLAS_DESHABILITADO=True,
                   ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class CuentasPruebaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_cuentas()

    def test_diez_cargos_cinco_accesos_y_solo_admin_es_staff_sin_superusuarios(self):
        self.assertEqual(User.objects.count(), 10)
        self.assertEqual(Trabajador.objects.count(), 10)
        self.assertFalse(User.objects.filter(is_superuser=True).exists())
        self.assertEqual(list(User.objects.filter(is_staff=True).values_list('username', flat=True)), ['10101010-4'])
        self.assertEqual(Group.objects.get(name=MARCADOR).permissions.count(), 0)
        self.assertEqual(Trabajador.objects.filter(usuario__isnull=False).count(), 3)
        for cargo, _, rut, clave, acceso in CUENTAS:
            usuario = User.objects.get(username=rut)
            trabajador = Trabajador.objects.get(rut=rut)
            self.assertTrue(usuario.check_password(clave))
            self.assertNotEqual(usuario.password, clave)
            self.assertEqual(trabajador.rol_laboral, cargo)
            self.assertEqual(obtener_rol(usuario), acceso)
            self.assertEqual(usuario.get_all_permissions(), PERMISOS_ROL[acceso])

    def test_login_real_csrf_paneles_y_permisos_para_las_diez_cuentas(self):
        salida = StringIO()
        with patch('pagina.cuentas_prueba.es_base_demo', return_value=True):
            call_command('cuentas_prueba', 'verificar', stdout=salida)
        self.assertEqual(salida.getvalue().count('Inicio de sesión, panel y permisos: OK.'), 10)

    def test_repetir_no_duplica_no_sobrescribe_claves_y_detecta_modificaciones(self):
        antes = dict(User.objects.values_list('username', 'password'))
        self.assertEqual(crear_cuentas(), 0)
        self.assertEqual(dict(User.objects.values_list('username', 'password')), antes)
        cuenta = User.objects.get(username='11111111-1')
        cuenta.set_password('Otra_clave_de_prueba')
        cuenta.save(update_fields=['password'])
        hash_actual = cuenta.password
        self.assertEqual(crear_cuentas(), 0)
        with self.assertRaises(CommandError):
            verificar_cuentas()
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.password, hash_actual)

    def test_cuenta_o_ficha_existentes_no_se_adoptan_ni_se_modifican(self):
        usuario = User.objects.get(username='11111111-1')
        usuario.groups.remove(Group.objects.get(name=MARCADOR))
        antes = list(User.objects.order_by('pk').values())
        trabajadores = list(Trabajador.objects.order_by('pk').values())
        with self.assertRaises(CommandError):
            crear_cuentas()
        self.assertEqual(list(User.objects.order_by('pk').values()), antes)
        self.assertEqual(list(Trabajador.objects.order_by('pk').values()), trabajadores)

    def test_eliminar_solo_cuentas_y_fichas_que_creo_el_comando(self):
        ajeno = User.objects.create_user('cuenta_existente', password='Clave_intacta_123')
        ficha = Trabajador.objects.create(rut='6-K', primer_nombre='Otra', primer_apellido='Ficha')
        hash_original = ajeno.password
        permisos = {g.name: set(g.permissions.values_list('pk', flat=True)) for g in Group.objects.exclude(name=MARCADOR)}
        self.assertEqual(eliminar_cuentas(), 10)
        self.assertEqual(list(User.objects.values_list('pk', flat=True)), [ajeno.pk])
        self.assertEqual(list(Trabajador.objects.values_list('pk', flat=True)), [ficha.pk])
        self.assertEqual(User.objects.get(pk=ajeno.pk).password, hash_original)
        self.assertFalse(Group.objects.filter(name=MARCADOR).exists())
        self.assertEqual({g.name: set(g.permissions.values_list('pk', flat=True)) for g in Group.objects.all()}, permisos)
        self.assertEqual(eliminar_cuentas(), 0)

    def test_limpiar_no_elimina_asistencias_ni_datos_relacionados(self):
        registro = Asistencia.objects.create(trabajador=Trabajador.objects.get(rut='11111111-1'),
                                             registrada_por=User.objects.get(username='44444444-4'), entrada='08:00')
        with self.assertRaises(CommandError):
            eliminar_cuentas()
        self.assertEqual(User.objects.count(), 10)
        self.assertEqual(Trabajador.objects.count(), 10)
        self.assertEqual(HistorialTrabajador.objects.count(), 10)
        self.assertTrue(Asistencia.objects.filter(pk=registro.pk).exists())

    def test_comando_bloqueado_sin_entorno_explicito_y_fuera_del_archivo_aislado(self):
        with override_settings(CUENTAS_PRUEBA_PERMITIDAS=False):
            with self.assertRaises(CommandError):
                call_command('cuentas_prueba', 'crear', stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('cuentas_prueba', 'eliminar', stdout=StringIO())
        self.assertEqual(User.objects.count(), 10)
        with patch.object(connection, 'settings_dict', {**connection.settings_dict, 'NAME': settings.BASE_DIR / 'db.sqlite3'}):
            self.assertFalse(es_base_demo())
        with patch.object(connection, 'settings_dict', {**connection.settings_dict, 'NAME': settings.BASE_DIR / 'pruebas' / 'cuentas_prueba.sqlite3'}):
            self.assertTrue(es_base_demo())

    def test_atlas_no_se_contacta_en_entorno_demo(self):
        with patch('config.atlas.cliente') as cliente:
            with self.assertRaises(ImproperlyConfigured):
                base_de_datos()
        cliente.assert_not_called()

    def test_nombres_correos_y_telefonos_guardados_en_las_fichas(self):
        for rut, (primero, segundo, paterno, materno, correo, telefono) in PERFILES.items():
            usuario = User.objects.get(username=rut)
            ficha = Trabajador.objects.get(rut=rut)
            self.assertEqual(usuario.get_full_name(), f'{primero} {segundo} {paterno} {materno}')
            self.assertEqual(ficha.nombre_completo, usuario.get_full_name())
            self.assertEqual(usuario.email, correo)
            self.assertEqual(ficha.email, correo)
            self.assertEqual(ficha.telefono, telefono)

    def test_qr_personal_se_muestra_en_los_roles_excepto_administrador(self):
        for _, _, rut, _, rol in CUENTAS:
            usuario = User.objects.get(username=rut)
            ficha = Trabajador.objects.get(rut=rut)
            self.client.force_login(usuario)
            respuesta = self.client.get(reverse('panel'), follow=True)
            if rol == ADMINISTRADOR:
                self.assertNotContains(respuesta, 'titulo-asistencia-personal')
                self.assertNotContains(respuesta, 'titulo-qr-personal')
            else:
                self.assertContains(respuesta, 'titulo-qr-personal')
                self.assertContains(respuesta, reverse('imagen_qr_trabajador', args=[ficha.pk]))
            self.assertContains(respuesta, '/static/cartelera/css/panel-qr.css')
            self.assertEqual(self.client.get(reverse('imagen_qr_trabajador', args=[ficha.pk])).status_code, 200)
            for ajena in Trabajador.objects.exclude(pk=ficha.pk):
                self.assertNotContains(respuesta, reverse('imagen_qr_trabajador', args=[ajena.pk]))
        self.client.force_login(User.objects.get(username='22222222-2'))
        ajena = Trabajador.objects.get(rut='33333333-3')
        self.assertEqual(self.client.get(reverse('imagen_qr_trabajador', args=[ajena.pk])).status_code, 404)

    def test_login_distingue_visiblemente_el_entorno_aislado(self):
        from django.urls import reverse
        respuesta = self.client.get(reverse('login'))
        self.assertContains(respuesta, 'Entorno de pruebas')
        with override_settings(CUENTAS_PRUEBA_PERMITIDAS=False):
            respuesta = self.client.get(reverse('login'))
            self.assertNotContains(respuesta, 'Entorno de pruebas')

    def test_actualiza_datos_anteriores_sin_cambiar_claves_accesos_ni_qr(self):
        usuario = User.objects.get(username='11111111-1')
        ficha = Trabajador.objects.get(rut=usuario.username)
        original = (usuario.password, usuario.is_staff, usuario.is_superuser, list(usuario.groups.values_list('pk', flat=True)), ficha.qr_uuid)
        usuario.first_name = 'Prueba'
        usuario.last_name = usuario.email = ''
        usuario.save(update_fields=['first_name', 'last_name', 'email'])
        ficha.primer_nombre, ficha.segundo_nombre, ficha.primer_apellido = 'Cuenta', 'de prueba', 'Cosechador'
        ficha.segundo_apellido = ficha.email = ficha.telefono = ''
        ficha.save()
        self.assertEqual(actualizar_datos_prueba(), 1)
        self.assertEqual(actualizar_datos_prueba(), 0)
        usuario.refresh_from_db()
        ficha.refresh_from_db()
        self.assertEqual(ficha.nombre_completo, 'Juan Pablo Pérez Soto')
        self.assertEqual(ficha.telefono, '000000001')
        self.assertEqual((usuario.password, usuario.is_staff, usuario.is_superuser, list(usuario.groups.values_list('pk', flat=True)), ficha.qr_uuid), original)

    def test_actualizacion_no_adopta_una_cuenta_ajena(self):
        usuario = User.objects.get(username='11111111-1')
        usuario.groups.remove(Group.objects.get(name=MARCADOR))
        antes = list(User.objects.order_by('pk').values())
        fichas = list(Trabajador.objects.order_by('pk').values())
        with self.assertRaises(CommandError):
            actualizar_datos_prueba()
        self.assertEqual(list(User.objects.order_by('pk').values()), antes)
        self.assertEqual(list(Trabajador.objects.order_by('pk').values()), fichas)
