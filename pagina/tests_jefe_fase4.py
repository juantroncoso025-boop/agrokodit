from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, Cosecha, Cuadrilla, EntregaCapacho, HistorialAsignacion, Huerto, Planilla, Trabajador
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, SUPERVISOR, sincronizar_roles


class JefeFase4Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()

        def cuenta(nombre, rol=None):
            usuario = User.objects.create_user(nombre, password='Prueba_7429')
            if rol:
                usuario.groups.add(Group.objects.get(name=rol))
            return usuario

        cls.jefe = cuenta('jefe-f4', JEFE_CUADRILLA)
        cls.otro = cuenta('otro-jefe-f4', JEFE_CUADRILLA)
        cls.supervisor = cuenta('supervisor-f4', SUPERVISOR)
        cls.admin = cuenta('admin-f4', ADMINISTRADOR)
        cls.planillera = cuenta('planillera-f4')
        cls.huerto = Huerto.objects.create(codigo='F4', nombre='Huerto Produccion')
        cls.inicio = timezone.now() - timedelta(days=7)
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F4-A', nombre='Cuadrilla Productiva', responsable=cls.jefe,
                                                 huerto=cls.huerto, creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.segunda = Cuadrilla.objects.create(codigo='F4-B', nombre='Cuadrilla Segunda', responsable=cls.jefe,
                                               huerto=cls.huerto, creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.ajena = Cuadrilla.objects.create(codigo='F4-C', nombre='Cuadrilla Ajena', responsable=cls.otro,
                                             huerto=cls.huerto, creado_en=cls.inicio, actualizado_en=cls.inicio)

        def trabajador(rut, nombre, cuadrilla, evidencia=True):
            persona = Trabajador.objects.create(rut=rut, primer_nombre=nombre, primer_apellido='Produccion',
                                                segundo_apellido='Fase4', cuadrilla=cuadrilla, huerto=cls.huerto,
                                                supervisor=cls.supervisor, activo=True)
            if evidencia:
                HistorialAsignacion.objects.create(trabajador=persona, usuario_responsable=cls.admin,
                                                   fecha=cls.inicio, asignacion_nueva={'cuadrilla': cuadrilla.pk})
            return persona

        cls.trabajador = trabajador('40-1', 'Ana', cls.cuadrilla)
        cls.sin_produccion = trabajador('41-8', 'Bruno', cls.segunda)
        cls.sin_evidencia = trabajador('42-5', 'Carla', cls.cuadrilla, evidencia=False)
        cls.ajeno = trabajador('43-2', 'Ajeno', cls.ajena)
        hoy = timezone.localdate()
        cls.planilla = Planilla.objects.create(fecha=hoy, cuartel='F4', huerto='Huerto Produccion', creada_por=cls.planillera)
        cosecha = Cosecha.objects.create(trabajador=cls.trabajador, planilla=cls.planilla, kilos='12.35', bins=2,
                                         registrada_por=cls.planillera, actualizada_por=cls.planillera, tarifa=9999)
        EntregaCapacho.objects.create(trabajador=cls.trabajador, planilla=cls.planilla, cosecha=cosecha,
                                      cantidad=4, registrada_por=cls.planillera)
        Asistencia.objects.create(trabajador=cls.trabajador, fecha=hoy, estado='presente', registrada_por=cls.planillera)

    def setUp(self):
        self.client.force_login(self.jefe)

    def production_url(self, **params):
        query = '&'.join(f'{key}={value}' for key, value in params.items())
        return reverse('jefe_produccion') + (f'?{query}' if query else '')

    def test_acceso_roles_cuadrillas_y_estado_vacio(self):
        respuesta = self.client.get(self.production_url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Cuadrilla Productiva')
        self.assertNotContains(respuesta, 'Cuadrilla Ajena')
        self.client.force_login(self.otro)
        self.assertContains(self.client.get(self.production_url()), 'Cuadrilla Ajena')
        for usuario in (self.supervisor, self.admin, self.planillera):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('jefe_produccion')).status_code, 403)
        Cuadrilla.objects.filter(responsable=self.jefe).update(activo=False)
        self.client.force_login(self.jefe)
        vacio = self.client.get(self.production_url())
        self.assertContains(vacio, 'No tienes cuadrillas activas autorizadas')
        self.assertEqual(vacio.context['resumen']['total_kilos'], Decimal('0'))

    def test_indicadores_precision_y_no_doble_contabilizacion(self):
        respuesta = self.client.get(self.production_url())
        resumen = respuesta.context['resumen']
        self.assertEqual(resumen['total_capachos'], 4)
        self.assertEqual(resumen['total_bines'], 2)
        self.assertEqual(resumen['total_kilos'], Decimal('12.35'))
        self.assertEqual(resumen['trabajadores_con'], 1)
        self.assertEqual(resumen['trabajadores_sin'], 1)
        self.assertEqual(resumen['sin_evidencia'], 1)
        self.assertNotContains(respuesta, '9999')
        self.assertNotContains(respuesta, 'ganancia')
        self.assertNotContains(respuesta, 'remuner')

    def test_periodos_filtros_planilla_y_paginacion(self):
        for periodo in ('dia', 'semana', 'mes'):
            self.assertEqual(self.client.get(self.production_url(periodo=periodo)).status_code, 200)
        self.assertEqual(self.client.get(self.production_url(desde='2000-01-01', hasta='2026-12-31')).status_code, 404)
        self.assertEqual(self.client.get(self.production_url(cuadrilla=self.ajena.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.production_url(planilla=self.planilla.pk)).status_code, 200)
        self.assertEqual(self.client.get(self.production_url(estado_planilla='inventado')).status_code, 404)
        self.assertEqual(self.client.get(self.production_url(foo='1')).status_code, 404)
        for indice in range(51):
            persona = Trabajador.objects.create(rut=f'7{indice:07d}', primer_nombre=f'Lista{indice}',
                                                primer_apellido='Paginada', cuadrilla=self.cuadrilla, huerto=self.huerto)
            HistorialAsignacion.objects.create(trabajador=persona, usuario_responsable=self.admin,
                                               fecha=self.inicio, asignacion_nueva={'cuadrilla': self.cuadrilla.pk})
        pagina = self.client.get(self.production_url()).context['pagina']
        self.assertEqual(pagina.paginator.per_page, 50)

    def test_ficha_graficos_y_detalle_planilla_solo_autorizados(self):
        ficha = self.client.get(reverse('jefe_produccion_trabajador', args=[self.trabajador.pk]))
        self.assertEqual(ficha.status_code, 200)
        self.assertContains(ficha, '12,35')
        self.assertEqual(self.client.get(reverse('jefe_produccion_trabajador', args=[self.ajeno.pk])).status_code, 404)
        detalle = self.client.get(reverse('jefe_produccion_planilla', args=[self.planilla.pk]))
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, 'Ana Produccion')
        self.assertNotContains(detalle, '9999')

    def test_traslado_responsable_evidencia_historica(self):
        self.trabajador.cuadrilla = self.ajena
        self.trabajador.save(update_fields=['cuadrilla'])
        self.assertEqual(self.client.get(reverse('jefe_produccion_trabajador', args=[self.trabajador.pk])).status_code, 404)
        self.cuadrilla.responsable = self.otro
        self.cuadrilla.save(update_fields=['responsable'])
        self.assertNotContains(self.client.get(self.production_url()), 'Ana Produccion')

    def test_denegacion_escrituras_y_asistencia_inmutable(self):
        antes = Asistencia.objects.values().get(trabajador=self.trabajador.pk)
        for ruta in ('/gestion/cosechas/registrar/', '/planillero/produccion/guardar/', '/asistencia/escanear/',
                     '/ganancias/', '/auditoria/'):
            self.assertEqual(self.client.get(ruta).status_code, 403)
            self.assertEqual(self.client.post(ruta).status_code, 403)
        self.client.get(self.production_url())
        self.assertEqual(Asistencia.objects.values().get(trabajador=self.trabajador.pk), antes)

    def test_integracion_rrhh_y_cuadrilla_inactiva(self):
        self.assertEqual(self.client.get(self.production_url(trabajador=self.trabajador.pk)).status_code, 200)
        self.assertEqual(self.client.get(self.production_url(trabajador=self.ajeno.pk)).status_code, 404)
        self.segunda.activo = False
        self.segunda.save(update_fields=['activo'])
        respuesta = self.client.get(self.production_url())
        self.assertNotContains(respuesta, 'Bruno Produccion')

    def test_preserva_offline_y_no_habilita_exportacion_nueva(self):
        respuesta = self.client.get(self.production_url())
        self.assertNotContains(respuesta, 'Descargar')
        self.assertNotContains(respuesta, 'Registrar')
        self.assertEqual(self.client.get('/sin-conexion/').status_code, 403)
