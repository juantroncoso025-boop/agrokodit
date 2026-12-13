from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (Asistencia, Cuadrilla, HistorialAsistencia, HistorialAsignacion, Huerto,
                     HistorialJornadaLaboral, HistorialTrabajador, Trabajador)
from .roles import COSECHERO, RECURSOS_HUMANOS, asignar_rol


@override_settings(AGROKODIT_DATABASE_ENGINE='sqlite', HISTORIAL_MAX_EVENTOS=5000)
class RecursosHumanosHistorialFase8Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-historial', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-historial', password='Prueba_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Prueba_7429')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(rut=cls.cosechero.username, primer_nombre='Ana', primer_apellido='Historial', usuario=cls.cosechero, activo=True, rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        cls.huerto = Huerto.objects.create(codigo='HIST-1', nombre='Huerto Historial')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='C-HIST', nombre='Cuadrilla Historial', huerto=cls.huerto)
        cls.planillera = User.objects.create_user('planillera-historial', password='Prueba_7429')
        cls.trabajador.huerto = cls.huerto
        cls.trabajador.huerto_asignado = cls.huerto.nombre
        cls.trabajador.cuadrilla = cls.cuadrilla
        cls.trabajador.planillera = cls.planillera
        cls.trabajador.save(update_fields=['huerto', 'huerto_asignado', 'cuadrilla', 'planillera'])
        HistorialTrabajador.objects.create(trabajador=cls.trabajador, responsable=cls.rh, descripcion='Ficha creada', cambios={'estado': 'activo'})

    def setUp(self):
        self.client.force_login(self.rh)

    def test_acceso_autorizado_y_panel(self):
        respuesta = self.client.get(reverse('rrhh_historial_panel'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Ficha creada')
        self.assertContains(respuesta, 'trabajadores')
        self.assertContains(respuesta, 'Modificaciones últimos 30 días')

    def test_otro_rol_denegado_y_no_hay_edicion(self):
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('rrhh_historial_panel')).status_code, 403)
        self.client.force_login(self.rh)
        self.assertEqual(self.client.post(reverse('rrhh_historial_panel'), {'accion': 'borrar'}).status_code, 200)
        self.assertEqual(HistorialTrabajador.objects.count(), 1)

    def test_historial_asistencia_origen_y_referencia_produccion(self):
        asistencia = Asistencia.objects.create(trabajador=self.trabajador, fecha=date.today(), estado='presente', entrada='08:00', registrada_por=self.rh, origen='automatico_produccion', origen_produccion_id='cosecha-1')
        HistorialAsistencia.objects.create(asistencia=asistencia, responsable=self.rh, accion='automatico_produccion', cambios={'estado': {'antes': '', 'despues': 'presente'}})
        respuesta = self.client.get(reverse('rrhh_historial_panel'), {'modulo': 'asistencia'})
        self.assertContains(respuesta, 'automatico_produccion')
        self.assertContains(respuesta, 'cosecha-1')

    def test_historial_asignaciones_jornadas_y_linea_individual(self):
        HistorialAsignacion.objects.create(trabajador=self.trabajador, usuario_responsable=self.rh, motivo='Cambio operacional', asignacion_anterior={'huerto': 1}, asignacion_nueva={'huerto': 2})
        HistorialJornadaLaboral.objects.create(trabajador=self.trabajador, responsable=self.rh, entidad='LicenciaLaboral', accion='crear_licencia', motivo='Administrativo')
        respuesta = self.client.get(reverse('rrhh_historial_trabajador', args=[self.trabajador.pk]))
        self.assertContains(respuesta, 'cambiar_asignacion')
        self.assertContains(respuesta, 'crear_licencia')

    def test_filtros_combinados_y_orden_cronologico(self):
        for i in range(3):
            HistorialTrabajador.objects.create(trabajador=self.trabajador, responsable=self.rh, descripcion=f'Evento {i}', cambios={})
        respuesta = self.client.get(reverse('rrhh_historial_panel'), {'buscar': self.trabajador.rut, 'modulo': 'trabajadores', 'responsable': self.rh.username, 'desde': '2000-01-01', 'hasta': '2100-01-01'})
        self.assertEqual(respuesta.status_code, 200)
        contenido = respuesta.content.decode()
        self.assertLess(contenido.find('Evento 2'), contenido.find('Evento 0'))

    def test_filtros_laborales_pendientes(self):
        for parametros in ({'rol_laboral': 'cosechador'}, {'huerto': 'Huerto Historial'}, {'cuadrilla': 'Cuadrilla Historial'}, {'planillera': self.planillera.username}):
            respuesta = self.client.get(reverse('rrhh_historial_panel'), parametros)
            self.assertEqual(respuesta.status_code, 200)
            self.assertContains(respuesta, 'Ficha creada')

    def test_ficha_trabajador_enlaza_historial_individual(self):
        respuesta = self.client.get(reverse('ficha_trabajador', args=[self.trabajador.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse('rrhh_historial_trabajador', args=[self.trabajador.pk]))

    def test_paginacion(self):
        for i in range(55):
            HistorialTrabajador.objects.create(trabajador=self.trabajador, responsable=self.rh, descripcion=f'Página {i}', cambios={})
        respuesta = self.client.get(reverse('rrhh_historial_panel'))
        self.assertContains(respuesta, 'Página 1 de 2')

    def test_comparacion_y_filtrado_de_datos_sensibles(self):
        HistorialTrabajador.objects.create(trabajador=self.trabajador, responsable=self.rh, descripcion='Cambio sensible', cambios={'remuneracion': '999', 'estado': 'activo'})
        respuesta = self.client.get(reverse('rrhh_historial_panel'))
        self.assertContains(respuesta, 'estado')
        self.assertNotContains(respuesta, '999')

    def test_exportaciones_pdf_xlsx_csv_privadas(self):
        for formato, mime in (('pdf', 'application/pdf'), ('xlsx', 'spreadsheetml'), ('csv', 'text/csv')):
            respuesta = self.client.get(reverse('rrhh_historial_panel'), {'formato': formato})
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn(mime, respuesta['Content-Type'])
            self.assertTrue(respuesta['Cache-Control'].startswith('no-store, private'))

    def test_fallo_auditoria_no_entrega_archivo(self):
        with patch('pagina.historial_rrhh.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                self.client.get(reverse('rrhh_historial_panel'), {'formato': 'csv'})

    def test_conserva_registros_y_no_modifica_asistencia(self):
        antes = HistorialTrabajador.objects.count(), Asistencia.objects.count()
        self.client.get(reverse('rrhh_historial_panel'))
        self.assertEqual(antes, (HistorialTrabajador.objects.count(), Asistencia.objects.count()))
