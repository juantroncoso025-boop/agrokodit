from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import TrabajadorForm
from .models import Trabajador
from .operaciones import guardar_formulario
from .roles import ADMINISTRADOR, COSECHERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class RolesLaboralesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.raiz = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.admin = User.objects.create_user('22222222-2')
        cls.rh = User.objects.create_user('rrhh')
        cls.cuenta = User.objects.create_user('12345678-5')
        cls.supervisor = User.objects.create_user('supervisor')
        for usuario, rol in (
            (cls.admin, ADMINISTRADOR), (cls.rh, RECURSOS_HUMANOS),
            (cls.cuenta, COSECHERO), (cls.supervisor, SUPERVISOR),
        ):
            asignar_rol(usuario, rol, actor=cls.raiz)
        cls.trabajador = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Ana', primer_apellido='Pérez',
            usuario=cls.cuenta, supervisor=cls.supervisor,
            rol_laboral=Trabajador.RolLaboral.COSECHADOR,
        )
        cls.sin_rol = Trabajador.objects.create(rut='11111111-1', primer_nombre='Juan', primer_apellido='Soto')

    def datos(self, **extras):
        datos = {
            'rut': self.trabajador.rut, 'primer_nombre': 'Ana', 'primer_apellido': 'Pérez',
            'telefono': '912345678', 'email': 'ana@example.com',
            'rol_laboral': Trabajador.RolLaboral.COSECHADOR,
            'fecha_ingreso': timezone.localdate().isoformat(), 'activo': 'on',
            'usuario': self.cuenta.pk, 'supervisor': self.supervisor.pk,
        }
        datos.update(extras)
        return datos

    def editar(self, trabajador=None):
        return reverse('editar_modulo', args=['trabajadores', (trabajador or self.trabajador).pk])

    def estado_acceso(self):
        return (
            list(User.objects.order_by('pk').values()),
            list(Group.objects.order_by('pk').values()),
            list(User.groups.through.objects.order_by('pk').values()),
            list(User.user_permissions.through.objects.order_by('pk').values()),
            list(Group.permissions.through.objects.order_by('pk').values()),
        )

    def test_formulario_muestra_diez_roles_ordenados_despues_de_datos_personales(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('crear_modulo', args=['trabajadores']))
        self.assertContains(respuesta, 'Rol del trabajador')
        formulario = respuesta.context['formulario']
        self.assertEqual(list(formulario.fields).index('rol_laboral'), list(formulario.fields).index('telefono') + 1)
        opciones = list(formulario.fields['rol_laboral'].choices)[1:]
        self.assertEqual([etiqueta for _, etiqueta in opciones], [
            'Cosechador', 'Jefe de cuadrilla', 'Supervisor de campo',
            'Encargado de asistencia', 'Encargado de cosecha', 'Encargado de producción',
            'Planillero', 'Encargado de bodega', 'Operario agrícola', 'Administrador',
        ])
        self.assertEqual(len({valor for valor, _ in opciones}), 10)
        for campo in ('rut', 'primer_nombre', 'primer_apellido', 'telefono'):
            self.assertIn(campo, formulario.fields)

    def test_admin_registra_con_rol_y_conserva_datos_personales(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse('crear_modulo', args=['trabajadores']), self.datos(
            rut='6-K', usuario='', rol_laboral=Trabajador.RolLaboral.JEFE_CUADRILLA,
        ))
        self.assertEqual(respuesta.status_code, 302)
        nuevo = Trabajador.objects.get(rut='6-K')
        self.assertEqual(nuevo.rol_laboral, Trabajador.RolLaboral.JEFE_CUADRILLA)
        self.assertEqual(nuevo.telefono, '912345678')
        self.assertEqual(nuevo.email, 'ana@example.com')
        self.assertEqual(nuevo.historial.get().cambios['rol_laboral']['despues'], 'jefe_cuadrilla')

    def test_admin_puede_modificar_a_cualquiera_de_los_diez_roles_sin_alterar_acceso(self):
        self.client.force_login(self.admin)
        antes = self.estado_acceso()
        for rol in Trabajador.RolLaboral.values:
            with self.subTest(rol=rol):
                respuesta = self.client.post(self.editar(), self.datos(rol_laboral=rol))
                self.assertEqual(respuesta.status_code, 302)
                self.trabajador.refresh_from_db()
                self.assertEqual(self.trabajador.rol_laboral, rol)
        self.assertEqual(self.estado_acceso(), antes)

    def test_rol_requerido_y_validacion_de_valores_manipulados(self):
        self.client.force_login(self.admin)
        for rol in ('', 'superusuario', '<script>'):
            with self.subTest(rol=rol):
                respuesta = self.client.post(self.editar(), self.datos(rol_laboral=rol))
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn('rol_laboral', respuesta.context['formulario'].errors)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.rol_laboral, Trabajador.RolLaboral.COSECHADOR)

    def test_rh_conserva_edicion_personal_sin_poder_cambiar_rol(self):
        self.client.force_login(self.rh)
        respuesta = self.client.post(self.editar(), self.datos(primer_nombre='Ana María', rol_laboral='administrador'))
        self.assertEqual(respuesta.status_code, 302)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.primer_nombre, 'Ana María')
        self.assertEqual(self.trabajador.rol_laboral, Trabajador.RolLaboral.COSECHADOR)

    def test_rh_no_asigna_rol_al_registrar_incluso_con_permiso_directo(self):
        self.rh.user_permissions.add(Permission.objects.get(codename='change_trabajador'))
        self.client.force_login(self.rh)
        respuesta = self.client.post(reverse('crear_modulo', args=['trabajadores']), self.datos(
            rut='6-K', usuario='', rol_laboral='administrador',
        ))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Trabajador.objects.get(rut='6-K').rol_laboral, '')

    def test_trabajador_no_puede_editarse_ni_registrarse_por_post(self):
        self.client.force_login(self.cuenta)
        for url in (self.editar(), reverse('crear_modulo', args=['trabajadores'])):
            self.assertEqual(self.client.post(url, self.datos(rol_laboral='administrador')).status_code, 403)

    def test_admin_no_puede_cambiar_su_propio_rol_identificado_por_rut(self):
        propia = Trabajador.objects.create(
            rut=self.admin.username, primer_nombre='Admin', primer_apellido='Propio', rol_laboral='planillero',
        )
        self.client.force_login(self.admin)
        respuesta = self.client.get(self.editar(propia))
        self.assertTrue(respuesta.context['formulario'].fields['rol_laboral'].disabled)
        respuesta = self.client.post(self.editar(propia), self.datos(
            rut=propia.rut, usuario='', rol_laboral='administrador',
        ))
        self.assertEqual(respuesta.status_code, 302)
        propia.refresh_from_db()
        self.assertEqual(propia.rol_laboral, 'planillero')

    def test_admin_no_puede_asignarse_rol_al_crear_su_ficha(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse('crear_modulo', args=['trabajadores']), self.datos(
            rut=self.admin.username, usuario='', rol_laboral='administrador',
        ))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('rol_laboral', respuesta.context['formulario'].errors)
        self.assertFalse(Trabajador.objects.filter(rut=self.admin.username).exists())

    def test_guardado_revalida_rol_y_bloquea_manipulacion_de_instancia(self):
        formulario = TrabajadorForm(self.datos(), actor=self.rh, instance=self.trabajador)
        self.assertTrue(formulario.is_valid(), formulario.errors)
        formulario.instance.rol_laboral = 'administrador'
        with self.assertRaises(PermissionDenied):
            guardar_formulario(formulario, self.rh)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.rol_laboral, 'cosechador')

    def test_guardado_revalida_autorizacion_revocada(self):
        formulario = TrabajadorForm(self.datos(rol_laboral='planillero'), actor=self.admin, instance=self.trabajador)
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.admin.groups.clear()
        with self.assertRaises(PermissionDenied):
            guardar_formulario(formulario, self.admin)

    def test_guardado_impide_eludir_proteccion_propia_cambiando_rut(self):
        propia = Trabajador.objects.create(
            rut=self.admin.username, primer_nombre='Admin', primer_apellido='Propio', rol_laboral='planillero',
        )
        formulario = TrabajadorForm(self.datos(rut=propia.rut, usuario=''), actor=self.admin, instance=propia)
        self.assertTrue(formulario.is_valid(), formulario.errors)
        formulario.instance.rut = '6-K'
        formulario.instance.rol_laboral = 'administrador'
        with self.assertRaises(PermissionDenied):
            guardar_formulario(formulario, self.admin)
        propia.refresh_from_db()
        self.assertEqual(propia.rol_laboral, 'planillero')
        self.assertEqual(propia.rut, self.admin.username)

    def test_lista_muestra_rol_filtro_y_registros_sin_asignar(self):
        self.client.force_login(self.admin)
        url = reverse('lista_modulo', args=['trabajadores'])
        respuesta = self.client.get(url)
        self.assertContains(respuesta, '<th scope="col">Rol del trabajador</th>', html=True)
        self.assertContains(respuesta, '<td>Cosechador</td>', html=True)
        self.assertContains(respuesta, '<td>Sin asignar</td>', html=True)
        for rol, esperado in (('cosechador', self.trabajador), ('sin_asignar', self.sin_rol)):
            respuesta = self.client.get(url, {'rol_laboral': rol})
            self.assertEqual(list(respuesta.context['pagina'].object_list), [esperado])
        respuesta = self.client.get(url, {'rol_laboral': 'invalido'})
        self.assertTrue(respuesta.context['filtro'].errors)
        self.assertEqual(respuesta.context['pagina'].paginator.count, 0)

    def test_filtro_respeta_visibilidad_del_supervisor(self):
        self.sin_rol.rol_laboral = 'cosechador'
        self.sin_rol.save()
        self.client.force_login(self.supervisor)
        respuesta = self.client.get(reverse('lista_modulo', args=['trabajadores']), {'rol_laboral': 'cosechador'})
        self.assertEqual(list(respuesta.context['pagina'].object_list), [self.trabajador])

    def test_paginacion_conserva_filtro_de_rol(self):
        Trabajador.objects.bulk_create([
            Trabajador(rut=f'prueba{i}', primer_nombre='Persona', primer_apellido=f'Apellido {i:02}', rol_laboral='cosechador')
            for i in range(41)
        ])
        self.client.force_login(self.admin)
        url = reverse('lista_modulo', args=['trabajadores'])
        respuesta = self.client.get(url, {'rol_laboral': 'cosechador'})
        self.assertContains(respuesta, '?rol_laboral=cosechador&amp;page=2')
        respuesta = self.client.get(url, {'rol_laboral': 'cosechador', 'page': 2})
        self.assertEqual(respuesta.context['pagina'].number, 2)
        self.assertEqual(respuesta.context['pagina'].paginator.count, 42)
