from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, Cosecha, Cuadrilla, EntregaCapacho, HistorialAsignacion, Huerto, Planilla, Trabajador
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, PLANILLERO, SUPERVISOR, SUPERVISOR_CAMPO, sincronizar_roles


class JefeFase1Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()
        def cuenta(nombre, rol):
            u = User.objects.create_user(nombre)
            u.groups.add(Group.objects.get(name=rol))
            return u
        cls.j = cuenta('jefa', JEFE_CUADRILLA)
        cls.otro = cuenta('otro', JEFE_CUADRILLA)
        cls.supervisor = cuenta('supervisor1', SUPERVISOR)
        cls.campo = cuenta('campo1', SUPERVISOR_CAMPO)
        cls.admin = cuenta('admin1', ADMINISTRADOR)
        cls.planillera = cuenta('planillera1', PLANILLERO)
        huerto = Huerto.objects.create(codigo='H', nombre='Común')
        cls.inicio = timezone.now() - timedelta(days=6)
        def grupo(codigo, responsable):
            return Cuadrilla.objects.create(codigo=codigo, nombre=codigo, responsable=responsable,
                                           huerto=huerto, creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.a = grupo('Primera', cls.j)
        cls.b = grupo('Segunda', cls.j)
        cls.c = grupo('Vecina', cls.otro)
        def persona(rut, nombre, cuadrilla, supervisor):
            t = Trabajador.objects.create(rut=rut, primer_nombre=nombre, primer_apellido='Campo',
                                          cuadrilla=cuadrilla, supervisor=supervisor, huerto=huerto)
            HistorialAsignacion.objects.create(trabajador=t, usuario_responsable=cls.admin, fecha=cls.inicio,
                                              asignacion_nueva={'cuadrilla': cuadrilla.pk})
            return t
        cls.t = persona('1-9', 'Propia', cls.a, cls.otro)
        cls.u = persona('2-7', 'Otra', cls.c, cls.j)
        cls.v = persona('3-5', 'SegundaPersona', cls.b, None)
        cls.p = Planilla.objects.create(cuartel='Mixta', creada_por=cls.planillera)
        for trabajador, kilos, bins, capachos in [(cls.t, '1.25', 1, 2), (cls.u, '98.75', 9, 80)]:
            Cosecha.objects.create(trabajador=trabajador, planilla=cls.p, kilos=kilos, bins=bins,
                                   registrada_por=cls.planillera, actualizada_por=cls.planillera, tarifa=98765)
            EntregaCapacho.objects.create(trabajador=trabajador, planilla=cls.p, cantidad=capachos,
                                          registrada_por=cls.planillera)

    def setUp(self):
        self.client.force_login(self.j)

    def panel(self, **query):
        return self.client.get(reverse('panel_jefe'), query)

    def test_destino_y_roles(self):
        self.assertRedirects(self.client.get('/panel/'), reverse('panel_jefe'))
        # Fase 5 activa Tareas laborales; solo Incidencias y Mi asistencia
        # permanecen pendientes en el panel exclusivo.
        # Tareas, incidencias y Mi asistencia tienen módulos propios habilitados.
        self.assertNotContains(self.panel(), 'Pendiente de implementación')
        self.assertContains(self.panel(), 'Consultar tareas laborales')
        for u in [self.supervisor, self.campo, self.admin, self.planillera]:
            self.client.force_login(u)
            self.assertEqual(self.panel().status_code, 403)
        self.client.force_login(self.supervisor)
        self.assertEqual(self.client.get('/supervisor/').status_code, 200)
        self.assertEqual(self.client.get('/ganancias/').status_code, 200)

    def test_alcance_formal_y_selector(self):
        for query, total in [({}, 2), ({'cuadrilla': self.a.pk}, 1)]:
            r = self.panel(seccion='equipo', **query)
            self.assertEqual(dict(r.context['indicadores'])['Trabajadores asignados'], total)
            self.assertContains(r, 'Propia Campo')
            self.assertNotContains(r, 'Otra Campo')
            self.assertNotContains(r, 'Vecina')
        Cuadrilla.objects.filter(responsable=self.j).update(activo=False)
        self.assertContains(self.panel(), 'No tienes cuadrillas')
        self.assertEqual(self.panel(cuadrilla=self.a.pk).status_code, 404)

    def test_identificadores_y_filtros(self):
        for url in ['/jefe-cuadrilla/', '/gestion/cosechas/', '/reportes/produccion/']:
            for params in [{'cuadrilla': self.c.pk}, {'trabajador': self.u.pk}, {'cuadrilla': 'abc'}]:
                self.assertEqual(self.client.get(url, params).status_code, 404)
        self.assertEqual(self.client.get('/jefe-cuadrilla/?cuadrilla=1&cuadrilla=2').status_code, 404)

    def test_planilla_mixta_html_y_exportaciones(self):
        for url in [reverse('detalle_planilla', args=[self.p.pk]), '/gestion/cosechas/',
                    '/reportes/produccion/', '/cosechas/historial/']:
            r = self.client.get(url)
            indicadores = dict(r.context['indicadores'])
            self.assertEqual([indicadores[k] for k in ('Kilos', 'Bines', 'Capachos')], [Decimal('1.25'), 1, 2])
            for respuesta in (r, self.client.get(url, {'formato': 'csv'})):
                contenido = respuesta.content.decode().lower()
                for prohibido in ('otra campo', 'tarifa', 'ganancia', 'remuneraci', '98765', '98.75'):
                    self.assertNotIn(prohibido, contenido)
            archivo = self.client.get(url, {'formato': 'csv'}).content.decode().splitlines()
            self.assertEqual(archivo[0], 'Trabajador,Kilos,Bines,Capachos')
            self.assertEqual(len(archivo), 3)

    def test_traslado_responsable_y_falta_de_evidencia(self):
        HistorialAsignacion.objects.filter(trabajador=self.t).delete()
        self.assertEqual(dict(self.panel().context['indicadores'])['Kilos'], 0)
        self.t.cuadrilla = self.c
        self.t.save(update_fields=['cuadrilla'])
        self.assertNotContains(self.panel(seccion='equipo'), 'Propia Campo')
        self.c.responsable = self.j
        self.c.save(update_fields=['responsable'])
        self.assertContains(self.panel(seccion='equipo'), 'Otra Campo')
        self.assertEqual(dict(self.panel().context['indicadores'])['Capachos'], 0)
        self.assertEqual(self.client.get(reverse('detalle_planilla', args=[self.p.pk])).status_code, 404)

    def test_indicadores_y_no_escritura(self):
        Asistencia.objects.create(trabajador=self.t, estado='ausente', registrada_por=self.admin)
        indicadores = dict(self.panel().context['indicadores'])
        self.assertEqual((indicadores['Ausentes'], indicadores['Sin registro']), (1, 1))
        registro = Asistencia.objects.get()
        for ruta in ['/ganancias/', '/auditoria/', '/bodega/', '/recursos-humanos/contratos/',
                     '/recursos-humanos/documentacion/', '/supervisor/', '/api/offline/sincronizar/',
                     reverse('validar_asistencia', args=[registro.pk]), '/gestion/cosechas/registrar/',
                     '/capachos/qr/registrar/', '/planillero/produccion/guardar/', '/planillero/jornada/iniciar/',
                     reverse('finalizar_jornada_planillero', args=[self.p.pk]), '/recursos-humanos/asignaciones/aplicar/',
                     '/admin/auth/user/add/', '/admin/auth/group/', '/frutas/precios/']:
            self.assertEqual(self.client.get(ruta).status_code, 403)
            self.assertEqual(self.client.post(ruta).status_code, 403)
        self.assertEqual(self.client.post('/jefe-cuadrilla/').status_code, 405)
        registro.refresh_from_db()
        self.assertFalse(registro.validada)

    def test_eventos_previos_y_vigencia_futura_quedan_fuera(self):
        # Una entrega posterior al cambio sí tiene hora demostrable; el peso
        # diario sin hora no puede atribuirse por la nueva asignación.
        instante = timezone.now()
        HistorialAsignacion.objects.filter(trabajador=self.t).update(fecha=instante)
        EntregaCapacho.objects.create(trabajador=self.t, cantidad=3, planilla=self.p,
                                      registrada_por=self.planillera)
        indicadores = dict(self.panel().context['indicadores'])
        self.assertEqual((indicadores['Capachos'], indicadores['Kilos']), (3, 0))
        Cosecha.objects.filter(trabajador=self.t).update(registrada_en=self.inicio - timedelta(days=1))
        self.assertEqual(dict(self.panel().context['indicadores'])['Kilos'], 0)
        fecha_antigua = timezone.localdate() - timedelta(days=10)
        self.p.fecha = fecha_antigua
        self.p.save(update_fields=['fecha'])
        self.assertEqual(self.client.get(reverse('detalle_planilla', args=[self.p.pk])).status_code, 404)
        self.assertNotContains(self.panel(seccion='historial', fecha=fecha_antigua.isoformat()), 'Propia Campo')
        HistorialAsignacion.objects.filter(trabajador=self.t).update(fecha_vigencia=timezone.localdate() + timedelta(days=3))
        self.assertEqual(dict(self.panel().context['indicadores'])['Capachos'], 0)

    def test_seleccion_se_aplica_a_totales_y_archivos(self):
        r = self.panel(cuadrilla=self.b.pk, seccion='reporte_produccion')
        self.assertEqual(dict(r.context['indicadores'])['Capachos'], 0)
        csv = self.panel(cuadrilla=self.b.pk, seccion='reporte_produccion', formato='csv')
        self.assertEqual(csv.content.decode().splitlines(), ['Trabajador,Kilos,Bines,Capachos'])

    def test_solo_lectura_de_asistencia_automatica(self):
        registro = Asistencia.objects.create(trabajador=self.t, registrada_por=self.planillera,
                                            estado='atrasado', origen='automatico_produccion')
        antes = Asistencia.objects.values().get(pk=registro.pk)
        r = self.panel(seccion='asistencia')
        self.assertContains(r, 'Atrasado')
        self.assertEqual(dict(r.context['indicadores'])['Retrasos'], 1)
        self.assertEqual(Asistencia.objects.values().get(pk=registro.pk), antes)
