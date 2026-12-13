from datetime import time, timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (AsignacionHorario, Asistencia, Cuadrilla, HistorialAsistencia,
                     HistorialAsignacion, HorarioLaboral, Huerto, Trabajador)
from .jornadas import DIAS_SEMANA
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, PLANILLERO, SUPERVISOR, sincronizar_roles


class JefeFase3Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()

        def cuenta(nombre, rol=None):
            usuario = User.objects.create_user(nombre, password='Prueba_7429')
            if rol:
                usuario.groups.add(Group.objects.get(name=rol))
            return usuario

        cls.jefe = cuenta('jefe-f3', JEFE_CUADRILLA)
        cls.otro = cuenta('otro-jefe-f3', JEFE_CUADRILLA)
        cls.supervisor = cuenta('supervisor-f3', SUPERVISOR)
        cls.admin = cuenta('admin-f3', ADMINISTRADOR)
        cls.planillera = cuenta('planillera-f3', PLANILLERO)
        cls.huerto = Huerto.objects.create(codigo='F3', nombre='Huerto Asistencia')
        cls.inicio = timezone.now() - timedelta(days=14)
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F3-A', nombre='Cuadrilla Asistencia',
                                                 responsable=cls.jefe, huerto=cls.huerto,
                                                 creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.segunda = Cuadrilla.objects.create(codigo='F3-B', nombre='Cuadrilla Segunda',
                                               responsable=cls.jefe, huerto=cls.huerto,
                                               creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.ajena = Cuadrilla.objects.create(codigo='F3-C', nombre='Cuadrilla Ajena',
                                             responsable=cls.otro, huerto=cls.huerto,
                                             creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.horario = HorarioLaboral.objects.create(
            identificador='F3-H', nombre='Jornada Fase 3', dias_trabajo=list(DIAS_SEMANA),
            hora_entrada=time(8), hora_salida=time(16), creado_por=cls.admin,
        )

        def trabajador(rut, nombre, cuadrilla, evidencia=True):
            persona = Trabajador.objects.create(rut=rut, primer_nombre=nombre, primer_apellido='Asistencia',
                                                cuadrilla=cuadrilla, huerto=cls.huerto,
                                                supervisor=cls.supervisor, planillera=cls.planillera)
            if evidencia:
                HistorialAsignacion.objects.create(trabajador=persona, usuario_responsable=cls.admin,
                                                   fecha=cls.inicio, asignacion_nueva={'cuadrilla': cuadrilla.pk})
                AsignacionHorario.objects.create(trabajador=persona, horario=cls.horario,
                                                 desde=cls.inicio.date(), responsable=cls.admin)
            return persona

        cls.presente = trabajador('20-8', 'Presente', cls.cuadrilla)
        cls.ausente = trabajador('21-5', 'Ausente', cls.cuadrilla)
        cls.sin_registro = trabajador('22-2', 'SinRegistro', cls.segunda)
        cls.sin_evidencia = trabajador('23-9', 'SinEvidencia', cls.cuadrilla, evidencia=False)
        cls.ajeno = trabajador('24-6', 'Ajeno', cls.ajena)
        hoy = timezone.localdate()
        cls.registro = Asistencia.objects.create(trabajador=cls.presente, fecha=hoy, estado='presente',
                                                 entrada=time(8, 0), salida=time(16, 0), origen='automatico_produccion',
                                                 registrada_por=cls.planillera)
        cls.registro_ayer = Asistencia.objects.create(trabajador=cls.presente, fecha=hoy - timedelta(days=1),
                                                      estado='atrasado', entrada=time(8, 30), origen='offline',
                                                      registrada_por=cls.planillera)
        Asistencia.objects.create(trabajador=cls.ausente, fecha=hoy, estado='ausente', registrada_por=cls.admin)
        HistorialAsistencia.objects.create(asistencia=cls.registro, responsable=cls.admin, accion='crear',
                                           cambios={'estado': 'presente', 'entrada': '08:00', 'salida': '16:00',
                                                    'observaciones': 'privada', 'validada': False})

    def setUp(self):
        self.client.force_login(self.jefe)

    def asistencia_url(self, **params):
        query = '&'.join(f'{key}={value}' for key, value in params.items())
        return reverse('jefe_asistencia') + (f'?{query}' if query else '')

    def test_acceso_roles_y_cuadrillas(self):
        respuesta = self.client.get(self.asistencia_url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Presente Asistencia')
        self.assertContains(respuesta, 'Cuadrilla Asistencia')
        self.assertNotContains(respuesta, 'Ajeno Asistencia')
        self.client.force_login(self.otro)
        self.assertContains(self.client.get(self.asistencia_url()), 'Cuadrilla Ajena')
        for usuario in (self.supervisor, self.admin, self.planillera):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('jefe_asistencia')).status_code, 403)
        self.client.force_login(self.jefe)

    def test_jefe_sin_cuadrillas_y_diferencia_estados(self):
        Cuadrilla.objects.filter(responsable=self.jefe).update(activo=False)
        respuesta = self.client.get(self.asistencia_url())
        self.assertContains(respuesta, 'No tienes cuadrillas activas autorizadas')
        self.assertEqual(dict(respuesta.context['indicadores'])['Trabajadores asignados'], 0)
        Cuadrilla.objects.filter(responsable=self.jefe).update(activo=True)
        indicadores = dict(self.client.get(self.asistencia_url()).context['indicadores'])
        self.assertEqual(indicadores['Presentes'], 1)
        self.assertEqual(indicadores['Ausentes'], 1)
        self.assertEqual(indicadores['Sin registro'], 1)
        self.assertEqual(indicadores['Registros sin evidencia suficiente'], 1)

    def test_periodos_diario_semanal_mensual_y_limites(self):
        for periodo in ('dia', 'semana', 'mes'):
            respuesta = self.client.get(self.asistencia_url(periodo=periodo))
            self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self.client.get(self.asistencia_url(desde='2000-01-01', hasta='2026-12-31')).status_code, 404)
        self.assertEqual(self.client.get(self.asistencia_url(desde='2026-12-10', hasta='2025-12-10')).status_code, 404)
        self.assertEqual(self.client.get(self.asistencia_url(periodo='invalido')).status_code, 404)

    def test_filtros_opciones_autorizadas_y_paginacion(self):
        self.assertContains(self.client.get(self.asistencia_url(q='20-8')), 'Presente Asistencia')
        self.assertContains(self.client.get(self.asistencia_url(q='Presente')), 'Presente Asistencia')
        self.assertContains(self.client.get(self.asistencia_url(estado='ausente')), 'Ausente Asistencia')
        self.assertContains(self.client.get(self.asistencia_url(periodo='semana', origen='offline')), 'Presente Asistencia')
        self.assertEqual(self.client.get(self.asistencia_url(cuadrilla=self.ajena.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.asistencia_url(trabajador=self.ajeno.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.asistencia_url(foo='1')).status_code, 404)
        for indice in range(51):
            persona = Trabajador.objects.create(rut=f'8{indice:07d}', primer_nombre=f'Lista{indice}',
                                                primer_apellido='Asistencia', cuadrilla=self.cuadrilla, huerto=self.huerto)
            HistorialAsignacion.objects.create(trabajador=persona, usuario_responsable=self.admin,
                                               fecha=self.inicio, asignacion_nueva={'cuadrilla': self.cuadrilla.pk})
            AsignacionHorario.objects.create(trabajador=persona, horario=self.horario,
                                             desde=self.inicio.date(), responsable=self.admin)
            Asistencia.objects.create(trabajador=persona, fecha=timezone.localdate(), estado='presente',
                                      entrada=time(8), registrada_por=self.planillera)
        respuesta = self.client.get(self.asistencia_url())
        self.assertEqual(respuesta.context['pagina'].paginator.per_page, 50)
        self.assertTrue(respuesta.context['pagina'].has_next())

    def test_calendario_individual_y_detalle_historial(self):
        calendario = self.client.get(reverse('jefe_asistencia_calendario', args=[self.presente.pk]))
        self.assertEqual(calendario.status_code, 200)
        self.assertContains(calendario, 'Presente')
        detalle = self.client.get(reverse('jefe_asistencia_detalle', args=[self.registro.pk]))
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, 'Automático por producción')
        self.assertContains(detalle, 'estado')
        self.assertNotContains(detalle, 'privada')
        self.assertEqual(self.client.get(reverse('jefe_asistencia_calendario', args=[self.ajeno.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('jefe_asistencia_detalle', args=[self.ajeno.pk])).status_code, 404)

    def test_traslado_responsable_y_falta_de_evidencia(self):
        self.presente.cuadrilla = self.ajena
        self.presente.save(update_fields=['cuadrilla'])
        self.assertEqual(self.client.get(reverse('jefe_asistencia_calendario', args=[self.presente.pk])).status_code, 404)
        self.cuadrilla.responsable = self.otro
        self.cuadrilla.save(update_fields=['responsable'])
        self.assertNotContains(self.client.get(self.asistencia_url()), 'Ausente Asistencia')

    def test_denegacion_de_escrituras_y_privacidad(self):
        self.client.force_login(self.jefe)
        for ruta in (
            reverse('validar_asistencia', args=[self.registro.pk]),
            '/gestion/asistencias/registrar/', '/asistencia/escanear/', '/auditoria/',
            '/ganancias/', '/recursos-humanos/contratos/', '/recursos-humanos/documentacion/',
        ):
            self.assertEqual(self.client.get(ruta).status_code, 403)
            self.assertEqual(self.client.post(ruta).status_code, 403)

    def test_asistencia_automatica_no_se_modifica(self):
        antes = Asistencia.objects.values().get(pk=self.registro.pk)
        self.client.get(self.asistencia_url())
        self.client.get(reverse('jefe_asistencia_detalle', args=[self.registro.pk]))
        self.assertEqual(Asistencia.objects.values().get(pk=self.registro.pk), antes)
