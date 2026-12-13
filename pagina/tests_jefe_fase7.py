from datetime import date, time, timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (AsignacionHorario, Asistencia, HistorialAsignacion, HistorialAsistencia,
                     HorarioLaboral, Huerto, PermisoLaboral, Trabajador, TurnoLaboral,
                     VacacionLaboral)
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, SUPERVISOR, sincronizar_roles


class JefeFase7Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()
        cls.admin = User.objects.create_superuser('admin-f7', password='Prueba_7429')
        cls.jefe = User.objects.create_user('70-1', password='Prueba_7429')
        cls.jefe.groups.add(Group.objects.get(name=JEFE_CUADRILLA))
        cls.otro = User.objects.create_user('jefe-otro-f7', password='Prueba_7429')
        cls.otro.groups.add(Group.objects.get(name=JEFE_CUADRILLA))
        cls.supervisor = User.objects.create_user('supervisor-f7', password='Prueba_7429')
        cls.supervisor.groups.add(Group.objects.get(name=SUPERVISOR))
        cls.huerto = Huerto.objects.create(codigo='F7', nombre='Huerto Personal')
        cls.trabajador = Trabajador.objects.create(rut='70-1', primer_nombre='Jefe', primer_apellido='Personal', huerto=cls.huerto)
        cls.ajeno = Trabajador.objects.create(rut='71-8', primer_nombre='Otro', primer_apellido='Personal', huerto=cls.huerto)
        cls.inicio = timezone.now() - timedelta(days=30)
        HistorialAsignacion.objects.create(trabajador=cls.trabajador, usuario_responsable=cls.admin,
                                           fecha=cls.inicio, asignacion_nueva={})
        cls.horario = HorarioLaboral.objects.create(identificador='F7-H', nombre='Jornada F7',
                                                     dias_trabajo=['lunes', 'martes', 'miercoles', 'jueves', 'viernes'],
                                                     hora_entrada=time(8), hora_salida=time(17),
                                                     descanso_inicio=time(12), descanso_fin=time(13),
                                                     creado_por=cls.admin)
        cls.turno = TurnoLaboral.objects.create(identificador='F7-T', nombre='Turno F7', horario=cls.horario,
                                                 vigencia_desde=timezone.localdate() - timedelta(days=30), creado_por=cls.admin)
        AsignacionHorario.objects.create(trabajador=cls.trabajador, horario=cls.horario, turno=cls.turno,
                                         desde=timezone.localdate() - timedelta(days=30), responsable=cls.admin)

    def setUp(self):
        self.client.force_login(self.jefe)

    def test_acceso_identificacion_panel_y_sin_cuadrillas(self):
        respuesta = self.client.get(reverse('jefe_mi_asistencia'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Jefe Personal')
        self.assertContains(self.client.get(reverse('panel_jefe')), 'Mi asistencia')
        self.client.force_login(self.supervisor)
        self.assertEqual(self.client.get(reverse('jefe_mi_asistencia')).status_code, 403)
        self.client.force_login(self.otro)
        self.assertContains(self.client.get(reverse('jefe_mi_asistencia')), 'No existe una ficha laboral')

    def test_indicadores_calendario_horas_nocturnas_y_privacidad(self):
        hoy = timezone.localdate()
        Asistencia.objects.create(trabajador=self.trabajador, fecha=hoy, estado='presente', entrada=time(22), salida=time(6),
                                  origen='manual', registrada_por=self.admin)
        Asistencia.objects.create(trabajador=self.trabajador, fecha=hoy - timedelta(days=1), estado='ausente', registrada_por=self.admin)
        HistorialAsistencia.objects.create(asistencia=Asistencia.objects.get(trabajador=self.trabajador, fecha=hoy),
                                           responsable=self.admin, accion='rrhh_correccion', cambios={'estado': 'presente'})
        respuesta = self.client.get(reverse('jefe_mi_asistencia'), {'mes': hoy.strftime('%Y-%m')})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Ausentes registrados')
        self.assertContains(respuesta, 'Registro incompleto')
        self.assertContains(respuesta, 'Vacaciones')
        self.assertContains(respuesta, 'Jornada F7')
        self.assertContains(respuesta, 'Correcciones históricas autorizadas')
        self.assertNotContains(respuesta, 'remuneraci')
        self.assertNotContains(respuesta, 'diagnóstico')
        detalle = self.client.get(reverse('jefe_mi_asistencia'), {'mes': hoy.strftime('%Y-%m'), 'detalle': hoy.isoformat()})
        self.assertContains(detalle, 'Horas trabajadas: 8,0')

    def test_filtros_periodos_paginacion_y_bloqueo_de_trabajador(self):
        hoy = timezone.localdate()
        for i in range(51):
            Asistencia.objects.create(trabajador=self.trabajador, fecha=hoy - timedelta(days=i + 1), estado='presente',
                                      entrada=time(8), salida=time(16), registrada_por=self.admin)
        self.assertEqual(self.client.get(reverse('jefe_mi_asistencia'), {'periodo': 'semana'}).status_code, 200)
        self.assertEqual(self.client.get(reverse('jefe_mi_asistencia'), {'periodo': 'intervalo', 'desde': (hoy - timedelta(days=3)).isoformat(), 'hasta': hoy.isoformat(), 'estado': 'presente', 'origen': 'manual'}).status_code, 200)
        respuesta = self.client.get(reverse('jefe_mi_asistencia'), {'periodo': 'mes'})
        self.assertEqual(respuesta.context['pagina'].paginator.per_page, 50)
        self.assertEqual(self.client.get(reverse('jefe_mi_asistencia'), {'trabajador': self.ajeno.pk}).status_code, 404)
        self.assertEqual(self.client.get(reverse('jefe_mi_asistencia'), {'filtro': 'ajeno'}).status_code, 404)

    def test_qr_propio_solo_lectura_y_no_escrituras(self):
        self.assertEqual(self.client.get(reverse('ficha_trabajador', args=[self.trabajador.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('imagen_qr_trabajador', args=[self.trabajador.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('ficha_trabajador', args=[self.ajeno.pk])).status_code, 404)
        for metodo in ('post', 'put', 'patch', 'delete'):
            self.assertEqual(getattr(self.client, metodo)(reverse('jefe_mi_asistencia')).status_code, 405)
        self.assertEqual(self.client.post(reverse('rrhh_asistencia_registrar'), {}).status_code, 403)

    def test_vacaciones_permisos_y_no_generacion_automatica(self):
        hoy = timezone.localdate()
        VacacionLaboral.objects.create(trabajador=self.trabajador, desde=hoy, hasta=hoy, responsable=self.admin)
        PermisoLaboral.objects.create(trabajador=self.trabajador, tipo='Personal', desde=timezone.now(),
                                      hasta=timezone.now() + timedelta(hours=2), motivo='Consulta', responsable=self.admin)
        antes = Asistencia.objects.count()
        respuesta = self.client.get(reverse('jefe_mi_asistencia'), {'mes': hoy.strftime('%Y-%m')})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Asistencia.objects.count(), antes)
        self.assertContains(respuesta, 'Vacaciones')
        self.assertContains(respuesta, 'Permiso')
