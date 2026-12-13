import json
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .forms import TrabajadorForm
from .models import HistorialTrabajador, Trabajador
from .roles import ADMINISTRADOR, COSECHERO, SUPERVISOR, asignar_rol


class NombresTrabajadorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.supervisor = User.objects.create_user('supervisor')
        asignar_rol(cls.supervisor, SUPERVISOR, actor=cls.admin)
        cls.cuenta = User.objects.create_user('12345678-5')
        asignar_rol(cls.cuenta, COSECHERO, actor=cls.admin)
        cls.persona = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Ana', segundo_nombre='María',
            primer_apellido='Pérez', segundo_apellido='Soto', rol_laboral='cosechador',
            usuario=cls.cuenta, supervisor=cls.supervisor,
        )
        cls.ajena = Trabajador.objects.create(
            rut='11111111-1', primer_nombre='Luis', primer_apellido='Fuentes',
            segundo_apellido='Soto', rol_laboral='cosechador',
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def datos(self, **cambios):
        datos = {
            'rut': '6-K', 'primer_nombre': 'Juan', 'segundo_nombre': 'Pablo',
            'primer_apellido': 'De la Cruz', 'segundo_apellido': 'Gómez',
            'telefono': '912345678', 'rol_laboral': 'cosechador',
            'email': 'juan@example.com', 'fecha_ingreso': timezone.localdate().isoformat(), 'activo': True,
        }
        datos.update(cambios)
        return datos

    def test_formulario_en_orden_con_solo_dos_nombres_obligatorios(self):
        respuesta = self.client.get(reverse('crear_modulo', args=['trabajadores']))
        formulario = respuesta.context['formulario']
        self.assertEqual(list(formulario.fields)[:7], [
            'rut', 'primer_nombre', 'segundo_nombre', 'primer_apellido', 'segundo_apellido', 'telefono', 'rol_laboral',
        ])
        for nombre in ('primer_nombre', 'primer_apellido'):
            self.assertTrue(formulario.fields[nombre].required)
        for nombre in ('segundo_nombre', 'segundo_apellido'):
            self.assertFalse(formulario.fields[nombre].required)
        contenido = respuesta.content.decode()
        posiciones = [contenido.index(f'name="{nombre}"') for nombre in list(formulario.fields)[:7]]
        self.assertEqual(posiciones, sorted(posiciones))
        self.assertNotContains(respuesta, 'name="nombres"')
        self.assertNotContains(respuesta, 'name="apellidos"')

    def test_registro_y_edicion_guardan_cuatro_campos_e_historial_sin_cambiar_accesos(self):
        antes = (list(User.objects.order_by('pk').values()), list(Group.permissions.through.objects.order_by('pk').values()))
        respuesta = self.client.post(reverse('crear_modulo', args=['trabajadores']), self.datos())
        self.assertEqual(respuesta.status_code, 302)
        trabajador = Trabajador.objects.get(rut='6-K')
        self.assertEqual(trabajador.nombre_completo, 'Juan Pablo De la Cruz Gómez')
        self.assertEqual(trabajador.segundo_nombre, 'Pablo')
        self.assertEqual(trabajador.segundo_apellido, 'Gómez')
        url = reverse('editar_modulo', args=['trabajadores', trabajador.pk])
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.context['formulario'].initial['segundo_apellido'], 'Gómez')
        respuesta = self.client.post(url, self.datos(segundo_nombre='', segundo_apellido='Rojas'))
        self.assertEqual(respuesta.status_code, 302)
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.nombre_completo, 'Juan De la Cruz Rojas')
        self.assertEqual(str(trabajador), 'Juan De la Cruz Rojas (6-K)')
        cambio = trabajador.historial.first().cambios
        self.assertEqual(cambio['segundo_nombre'], {'antes': 'Pablo', 'despues': ''})
        self.assertEqual(cambio['segundo_apellido'], {'antes': 'Gómez', 'despues': 'Rojas'})
        self.assertEqual(antes, (list(User.objects.order_by('pk').values()), list(Group.permissions.through.objects.order_by('pk').values())))

    def test_opcionales_se_pueden_omitir_y_obligatorios_no_aceptan_espacios(self):
        datos = self.datos()
        datos.pop('segundo_nombre')
        datos.pop('segundo_apellido')
        formulario = TrabajadorForm(datos, actor=self.admin)
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertEqual(formulario.instance.nombre_completo, 'Juan De la Cruz')
        for campo in ('primer_nombre', 'primer_apellido'):
            formulario = TrabajadorForm({**datos, campo: '   '}, actor=self.admin)
            self.assertFalse(formulario.is_valid())
            self.assertIn(campo, formulario.errors)

    def test_lista_historial_y_busqueda_por_cualquier_parte_del_nombre(self):
        url = reverse('lista_modulo', args=['trabajadores'])
        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'Ana María Pérez Soto')
        respuesta = self.client.get(reverse('historial_trabajador', args=[self.persona.pk]))
        self.assertContains(respuesta, 'Historial de Ana María Pérez Soto')
        for texto in ('Ana', 'María', 'Pérez', 'Ana Pérez', 'Soto Ana', '12345678'):
            respuesta = self.client.get(url, {'buscar': texto})
            self.assertEqual(list(respuesta.context['pagina'].object_list), [self.persona], texto)
        respuesta = self.client.get(url, {'buscar': 'inexistente'})
        self.assertEqual(respuesta.context['pagina'].paginator.count, 0)

    def test_busqueda_combinada_con_rol_respeta_la_visibilidad(self):
        self.client.force_login(self.supervisor)
        respuesta = self.client.get(reverse('lista_modulo', args=['trabajadores']), {'buscar': 'Soto', 'rol_laboral': 'cosechador'})
        self.assertEqual(list(respuesta.context['pagina'].object_list), [self.persona])
        respuesta = self.client.get(reverse('api_coleccion', args=['trabajadores']), {'buscar': 'Soto'})
        self.assertEqual([r['id'] for r in respuesta.json()['resultados']], [self.persona.pk])

    def test_api_crea_edita_y_descarga_los_cuatro_campos(self):
        respuesta = self.client.post(reverse('api_coleccion', args=['trabajadores']), json.dumps(self.datos()), content_type='application/json')
        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        pk = respuesta.json()['registro']['id']
        respuesta = self.client.patch(reverse('api_detalle', args=['trabajadores', pk]),
                                     json.dumps({'segundo_nombre': 'Ignacio', 'segundo_apellido': ''}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(respuesta.json()['datos']['segundo_nombre'], 'Ignacio')
        opciones = self.client.get(reverse('descargar_offline')).json()['opciones']['trabajadores']
        trabajador = next(r for r in opciones if r['id'] == pk)
        self.assertEqual(trabajador['primer_nombre'], 'Juan')
        self.assertEqual(trabajador['segundo_nombre'], 'Ignacio')
        self.assertEqual(trabajador['primer_apellido'], 'De la Cruz')
        self.assertEqual(trabajador['segundo_apellido'], '')

    def test_pendientes_anteriores_sincronizan_sin_perder_datos_ni_duplicarse(self):
        datos = self.datos()
        for campo in ('primer_nombre', 'segundo_nombre', 'primer_apellido', 'segundo_apellido'):
            datos.pop(campo)
        datos.update(nombres='Juan Pablo', apellidos='De la Cruz Gómez')
        solicitud = {'id': str(uuid4()), 'modulo': 'trabajadores', 'datos': datos}
        for estado in (201, 200):
            respuesta = self.client.post(reverse('sincronizar_offline'), json.dumps(solicitud), content_type='application/json')
            self.assertEqual(respuesta.status_code, estado, respuesta.content)
        trabajador = Trabajador.objects.get(rut='6-K')
        self.assertEqual(trabajador.primer_nombre, 'Juan Pablo')
        self.assertEqual(trabajador.primer_apellido, 'De la Cruz Gómez')
        self.assertEqual(trabajador.nombre_completo, 'Juan Pablo De la Cruz Gómez')
        self.assertEqual(HistorialTrabajador.objects.filter(trabajador=trabajador).count(), 1)


class MigracionNombresTests(TransactionTestCase):
    anterior = [('pagina', '0005_operacion_offline')]
    actual = [('pagina', '0006_nombres_separados')]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def setUp(self):
        super().setUp()
        self.apps_anteriores = self.migrar(self.anterior)

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_conserva_texto_exacto_claves_registros_relacionados_y_cuenta(self):
        UserAnterior = self.apps_anteriores.get_model('auth', 'User')
        usuario = UserAnterior.objects.create(username='cuenta_original', password='hash_sin_cambios')
        persona = self.apps_anteriores.get_model('pagina', 'Trabajador').objects.create(
            rut='6-K', nombres='María del Carmen', apellidos='De la Cruz Pérez', telefono='912345678', rol_laboral='planillero',
        )
        asistencia = self.apps_anteriores.get_model('pagina', 'Asistencia').objects.create(
            trabajador=persona, registrada_por=usuario, entrada='08:00',
        )
        apps_nuevas = self.migrar(self.actual)
        nueva = apps_nuevas.get_model('pagina', 'Trabajador').objects.get(pk=persona.pk)
        self.assertEqual(nueva.primer_nombre, 'María del Carmen')
        self.assertEqual(nueva.primer_apellido, 'De la Cruz Pérez')
        self.assertEqual(nueva.segundo_nombre, '')
        self.assertEqual(nueva.segundo_apellido, '')
        self.assertEqual(nueva.telefono, '912345678')
        self.assertEqual(nueva.rol_laboral, 'planillero')
        self.assertEqual(apps_nuevas.get_model('pagina', 'Asistencia').objects.get(pk=asistencia.pk).trabajador_id, persona.pk)
        self.assertEqual(apps_nuevas.get_model('auth', 'User').objects.get(pk=usuario.pk).password, 'hash_sin_cambios')

    def test_reversion_reune_los_cuatro_campos_sin_perder_informacion(self):
        apps_nuevas = self.migrar(self.actual)
        persona = apps_nuevas.get_model('pagina', 'Trabajador').objects.create(
            rut='6-K', primer_nombre='Juan', segundo_nombre='Pablo', primer_apellido='Pérez', segundo_apellido='Soto',
        )
        apps_anteriores = self.migrar(self.anterior)
        anterior = apps_anteriores.get_model('pagina', 'Trabajador').objects.get(pk=persona.pk)
        self.assertEqual(anterior.nombres, 'Juan Pablo')
        self.assertEqual(anterior.apellidos, 'Pérez Soto')
