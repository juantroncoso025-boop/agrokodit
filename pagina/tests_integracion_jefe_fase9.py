from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (AsignacionHorario, Asistencia, Cosecha, Cuadrilla,
                     EntregaCapacho, HistorialAsignacion, HorarioLaboral,
                     Huerto, Planilla, VacacionLaboral, Trabajador)
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, sincronizar_roles


class IntegracionJefeFase9Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()
        cls.admin = User.objects.create_superuser('admin-f9', password='Prueba_7429')
        cls.jefe = User.objects.create_user('jefe-f9', password='Prueba_7429')
        cls.jefe.groups.add(Group.objects.get(name=JEFE_CUADRILLA))
        cls.huerto = Huerto.objects.create(codigo='F9', nombre='Huerto F9')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F9-A', nombre='Cuadrilla F9', huerto=cls.huerto, responsable=cls.jefe)
        Cuadrilla.objects.filter(pk=cls.cuadrilla.pk).update(
            creado_en=timezone.make_aware(datetime(2026, 12, 1)),
            actualizado_en=timezone.make_aware(datetime(2026, 12, 1)),
        )
        cls.trabajador = Trabajador.objects.create(rut='90-2', primer_nombre='Trabajador', primer_apellido='Integración', huerto=cls.huerto, cuadrilla=cls.cuadrilla)
        HistorialAsignacion.objects.create(trabajador=cls.trabajador, usuario_responsable=cls.admin,
                                           fecha=timezone.make_aware(datetime(2026, 12, 1)),
                                           asignacion_nueva={'cuadrilla': cls.cuadrilla.pk})
        cls.horario = HorarioLaboral.objects.create(
            identificador='F9-H', nombre='Lunes a viernes',
            dias_trabajo=['lunes', 'martes', 'miercoles', 'jueves', 'viernes'],
            hora_entrada=time(8), hora_salida=time(17), creado_por=cls.admin,
        )
        AsignacionHorario.objects.create(trabajador=cls.trabajador, horario=cls.horario,
                                         desde=date(2026, 12, 1), responsable=cls.admin)

    def setUp(self):
        self.client.force_login(self.jefe)

    def test_denominador_usa_jornadas_programadas_y_justificaciones(self):
        inicio, fin = date(2026, 12, 7), date(2026, 12, 11)
        VacacionLaboral.objects.create(trabajador=self.trabajador, desde=date(2026, 12, 9), hasta=date(2026, 12, 9), responsable=self.admin)
        Asistencia.objects.create(trabajador=self.trabajador, fecha=date(2026, 12, 8), estado='presente', entrada=time(8), registrada_por=self.admin)
        Asistencia.objects.create(trabajador=self.trabajador, fecha=date(2026, 12, 11), estado='ausente', registrada_por=self.admin)
        respuesta = self.client.get(reverse('jefe_reportes'), {'tipo': 'asistencia', 'desde': inicio, 'hasta': fin})
        self.assertEqual(respuesta.status_code, 200)
        indicadores = respuesta.context['indicadores']
        self.assertEqual(indicadores['denominador_asistencia'], 4)
        self.assertEqual(indicadores['dias_sin_registro'], 2)
        self.assertEqual(indicadores['ausencias_justificadas'], 1)
        self.assertEqual(indicadores['porcentaje_asistencia'], Decimal('25.00'))

    def test_denominador_cero_es_nd_y_no_inventa_sin_registro(self):
        respuesta = self.client.get(reverse('jefe_reportes'), {'tipo': 'asistencia', 'desde': '2026-12-12', 'hasta': '2026-12-13'})
        self.assertEqual(respuesta.status_code, 200)
        indicadores = respuesta.context['indicadores']
        self.assertEqual(indicadores['denominador_asistencia'], 0)
        self.assertEqual(indicadores['porcentaje_asistencia'], 'N/D')
        self.assertEqual(indicadores['dias_sin_registro'], 0)

    def test_asistencia_supervisada_usa_el_mismo_denominador_autorizado(self):
        VacacionLaboral.objects.create(trabajador=self.trabajador, desde=date(2026, 12, 9), hasta=date(2026, 12, 9), responsable=self.admin)
        Asistencia.objects.create(trabajador=self.trabajador, fecha=date(2026, 12, 8), estado='presente', entrada=time(8), registrada_por=self.admin)
        respuesta = self.client.get(reverse('jefe_asistencia'), {
            'periodo': 'dia', 'desde': '2026-12-07', 'hasta': '2026-12-11',
        })
        self.assertEqual(respuesta.status_code, 200)
        indicadores = dict(respuesta.context['indicadores'])
        self.assertEqual(indicadores['Sin registro'], 3)
        self.assertEqual(indicadores['Días no laborables'], 0)
        self.assertEqual(indicadores['Ausencias justificadas'], 1)

    def test_produccion_separa_entrega_y_cosecha_y_exporta_privado(self):
        planilla = Planilla.objects.create(fecha=date(2026, 12, 8), cuartel='F9', creada_por=self.admin)
        Cosecha.objects.create(trabajador=self.trabajador, planilla=planilla, kilos=Decimal('1.25'), bins=2,
                               registrada_por=self.admin, actualizada_por=self.admin)
        EntregaCapacho.objects.create(trabajador=self.trabajador, planilla=planilla, cantidad=3, registrada_por=self.admin)
        respuesta = self.client.get(reverse('jefe_reportes'), {'tipo': 'produccion', 'desde': '2026-12-08', 'hasta': '2026-12-08', 'formato': 'csv'})
        self.assertEqual(respuesta.status_code, 200)
        contenido = respuesta.content.decode()
        self.assertIn('1.25', contenido)
        self.assertIn('3', contenido)
        self.assertNotIn('tarifa', contenido.lower())
        self.assertNotIn('ganancia', contenido.lower())

    def test_jefe_sin_cuadrilla_ajena_y_escrituras_bloqueadas(self):
        Cuadrilla.objects.filter(pk=self.cuadrilla.pk).update(responsable=None)
        self.assertEqual(self.client.get(reverse('jefe_reportes')).status_code, 200)
        for metodo in ('post', 'put', 'patch', 'delete'):
            self.assertEqual(getattr(self.client, metodo)(reverse('jefe_reportes')).status_code, 405)
