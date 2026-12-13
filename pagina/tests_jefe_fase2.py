from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, Cosecha, Cuadrilla, EntregaCapacho, HistorialAsignacion, Huerto, Planilla, Trabajador
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, SUPERVISOR, sincronizar_roles


class JefeFase2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()

        def cuenta(nombre, rol):
            usuario = User.objects.create_user(nombre, password='Prueba_7429')
            usuario.groups.add(Group.objects.get(name=rol))
            return usuario

        cls.jefe = cuenta('jefe-f2', JEFE_CUADRILLA)
        cls.otro_jefe = cuenta('otro-jefe-f2', JEFE_CUADRILLA)
        cls.supervisor = cuenta('supervisor-f2', SUPERVISOR)
        cls.admin = cuenta('admin-f2', ADMINISTRADOR)
        cls.planillera = User.objects.create_user('planillera-f2')
        cls.huerto = Huerto.objects.create(codigo='F2', nombre='Huerto Fase 2')
        cls.otro_huerto = Huerto.objects.create(codigo='F2B', nombre='Otro huerto')
        inicio = timezone.now() - timedelta(days=5)
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F2-A', nombre='Cuadrilla A', responsable=cls.jefe,
                                                 huerto=cls.huerto, creado_en=inicio, actualizado_en=inicio)
        cls.segunda = Cuadrilla.objects.create(codigo='F2-B', nombre='Cuadrilla B', responsable=cls.jefe,
                                               huerto=cls.huerto, creado_en=inicio, actualizado_en=inicio)
        cls.ajena = Cuadrilla.objects.create(codigo='F2-C', nombre='Cuadrilla ajena', responsable=cls.otro_jefe,
                                             huerto=cls.huerto, creado_en=inicio, actualizado_en=inicio)
        cls.inactiva = Cuadrilla.objects.create(codigo='F2-D', nombre='Cuadrilla inactiva', responsable=cls.jefe,
                                                huerto=cls.otro_huerto, activo=False, creado_en=inicio, actualizado_en=inicio)

        def trabajador(rut, nombre, cuadrilla, activo=True, rol=Trabajador.RolLaboral.COSECHADOR):
            persona = Trabajador.objects.create(rut=rut, primer_nombre=nombre, primer_apellido='Fase',
                                                segundo_apellido='Dos', cuadrilla=cuadrilla, huerto=cuadrilla.huerto,
                                                supervisor=cls.supervisor, planillera=cls.planillera,
                                                activo=activo, rol_laboral=rol)
            HistorialAsignacion.objects.create(trabajador=persona, usuario_responsable=cls.admin,
                                               fecha=inicio, asignacion_nueva={'cuadrilla': cuadrilla.pk})
            return persona

        cls.trabajador = trabajador('10-1', 'Ana', cls.cuadrilla)
        cls.inactivo = trabajador('11-8', 'Inactivo', cls.cuadrilla, activo=False)
        cls.segunda_persona = trabajador('12-5', 'Bruno', cls.segunda)
        cls.ajeno = trabajador('13-2', 'Ajeno', cls.ajena)
        cls.asistencia = Asistencia.objects.create(trabajador=cls.trabajador, estado='presente',
                                                   entrada=timezone.datetime(2026, 1, 1, 8, tzinfo=timezone.get_current_timezone()).time(),
                                                   registrada_por=cls.admin)
        Asistencia.objects.create(trabajador=cls.inactivo, estado='ausente', registrada_por=cls.admin)
        cls.planilla = Planilla.objects.create(cuartel='F2', creada_por=cls.planillera)
        Cosecha.objects.create(trabajador=cls.trabajador, planilla=cls.planilla, kilos='4.25', bins=2,
                               registrada_por=cls.planillera, actualizada_por=cls.planillera, tarifa=9999)
        EntregaCapacho.objects.create(trabajador=cls.trabajador, planilla=cls.planilla, cantidad=3,
                                      registrada_por=cls.planillera)

    def setUp(self):
        self.client.force_login(self.jefe)

    def url(self, **params):
        return reverse('jefe_mi_cuadrilla') + ('?' + '&'.join(f'{k}={v}' for k, v in params.items()) if params else '')

    def test_acceso_panel_vacio_y_cuadrillas_autorizadas(self):
        respuesta = self.client.get(self.url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Cuadrilla A')
        self.assertContains(respuesta, 'Cuadrilla B')
        self.assertNotContains(respuesta, 'Cuadrilla ajena')
        self.assertNotContains(respuesta, 'Cuadrilla inactiva')
        self.client.force_login(self.otro_jefe)
        self.assertContains(self.client.get(self.url()), 'Ajeno Fase Dos')

    def test_sin_cuadrillas_no_entrega_trabajadores(self):
        Cuadrilla.objects.filter(responsable=self.jefe).update(activo=False)
        respuesta = self.client.get(self.url())
        self.assertContains(respuesta, 'No tienes cuadrillas activas autorizadas')
        self.assertNotContains(respuesta, 'Ana Fase Dos')
        self.assertEqual(dict(respuesta.context['indicadores'])['Trabajadores asignados'], 0)

    def test_indicadores_estados_y_evidencia(self):
        indicadores = self.client.get(self.url()).context['indicadores']
        indicadores = dict(indicadores)
        self.assertEqual(indicadores['Cuadrillas autorizadas'], 2)
        self.assertEqual(indicadores['Trabajadores asignados'], 3)
        self.assertEqual(indicadores['Trabajadores activos'], 2)
        self.assertEqual(indicadores['Trabajadores inactivos'], 1)
        self.assertEqual(indicadores['Presentes'], 1)
        self.assertEqual(indicadores['Ausentes'], 1)
        self.assertEqual(indicadores['Sin registro'], 1)
        self.assertEqual(indicadores['Registros sin evidencia suficiente'], 0)

    def test_busqueda_filtros_y_selector_ajenos(self):
        self.assertContains(self.client.get(self.url(q='10-1')), 'Ana Fase Dos')
        self.assertNotContains(self.client.get(self.url(q='Ajeno')), 'Ajeno Fase Dos')
        self.assertContains(self.client.get(self.url(rol=Trabajador.RolLaboral.COSECHADOR, estado='inactivo')), 'Inactivo Fase Dos')
        self.assertContains(self.client.get(self.url(asistencia='ausente')), 'Inactivo Fase Dos')
        self.assertEqual(self.client.get(self.url(cuadrilla=self.ajena.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.url(rol='inventado')).status_code, 404)
        self.assertEqual(self.client.get(self.url(foo='1')).status_code, 404)

    def test_ficha_autorizada_solo_lectura_y_sin_datos_privados(self):
        respuesta = self.client.get(reverse('jefe_trabajador', args=[self.trabajador.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Ana Fase Dos')
        self.assertContains(respuesta, '4,25')
        self.assertNotContains(respuesta, '9999')
        self.assertNotContains(respuesta, 'tarifa')
        self.assertNotContains(respuesta, 'ganancia')
        self.assertNotContains(respuesta, 'qr_uuid')
        self.assertEqual(self.client.post(reverse('jefe_trabajador', args=[self.trabajador.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse('jefe_trabajador', args=[self.ajeno.pk])).status_code, 404)

    def test_traslado_y_cambio_responsable_retiran_acceso_actual(self):
        self.trabajador.cuadrilla = self.ajena
        self.trabajador.save(update_fields=['cuadrilla'])
        self.assertEqual(self.client.get(reverse('jefe_trabajador', args=[self.trabajador.pk])).status_code, 404)
        self.cuadrilla.responsable = self.otro_jefe
        self.cuadrilla.save(update_fields=['responsable'])
        self.assertNotContains(self.client.get(self.url()), 'Ana Fase Dos')

    def test_asistencia_automatica_se_conserva(self):
        antes = Asistencia.objects.values().get(pk=self.asistencia.pk)
        self.client.get(self.url())
        self.assertEqual(Asistencia.objects.values().get(pk=self.asistencia.pk), antes)

    def test_paginacion_de_50_y_ficha_sin_evidencia(self):
        for indice in range(51):
            persona = Trabajador.objects.create(rut=f'9{indice:07d}', primer_nombre=f'Persona{indice}',
                                                primer_apellido='Paginada', cuadrilla=self.segunda,
                                                huerto=self.huerto, planillera=self.planillera)
        respuesta = self.client.get(self.url())
        self.assertEqual(respuesta.context['pagina'].paginator.per_page, 50)
        self.assertTrue(respuesta.context['pagina'].has_next())
        sin_evidencia = Trabajador.objects.get(primer_nombre='Persona0')
        ficha = self.client.get(reverse('jefe_trabajador', args=[sin_evidencia.pk]))
        self.assertContains(ficha, 'Sin evidencia suficiente')
        self.assertNotContains(ficha, 'Kilos')
