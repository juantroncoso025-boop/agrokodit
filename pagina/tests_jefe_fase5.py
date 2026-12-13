from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, AuditoriaAccion, Cosecha, Cuadrilla, HistorialAsignacion, HistorialTareaLaboral, Huerto, Trabajador, TareaLaboral
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, SUPERVISOR, sincronizar_roles


class JefeFase5Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()

        def cuenta(nombre, rol=None):
            usuario = User.objects.create_user(nombre, password='Prueba_7429')
            if rol:
                usuario.groups.add(Group.objects.get(name=rol))
            return usuario

        cls.jefe = cuenta('jefe-f5', JEFE_CUADRILLA)
        cls.otro = cuenta('otro-jefe-f5', JEFE_CUADRILLA)
        cls.supervisor = cuenta('supervisor-f5', SUPERVISOR)
        cls.admin = cuenta('admin-f5', ADMINISTRADOR)
        cls.huerto = Huerto.objects.create(codigo='F5', nombre='Huerto Tareas')
        cls.inicio = timezone.now() - timedelta(days=3)
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F5-A', nombre='Cuadrilla Tareas', responsable=cls.jefe,
                                                 huerto=cls.huerto, creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.segunda = Cuadrilla.objects.create(codigo='F5-B', nombre='Cuadrilla Segunda', responsable=cls.jefe,
                                               huerto=cls.huerto, creado_en=cls.inicio, actualizado_en=cls.inicio)
        cls.ajena = Cuadrilla.objects.create(codigo='F5-C', nombre='Cuadrilla Ajena', responsable=cls.otro,
                                             huerto=cls.huerto, creado_en=cls.inicio, actualizado_en=cls.inicio)

        def trabajador(rut, nombre, cuadrilla, activo=True):
            persona = Trabajador.objects.create(rut=rut, primer_nombre=nombre, primer_apellido='Tarea',
                                                segundo_apellido='Cinco', cuadrilla=cuadrilla, huerto=cls.huerto,
                                                activo=activo)
            HistorialAsignacion.objects.create(trabajador=persona, usuario_responsable=cls.admin,
                                               fecha=cls.inicio, asignacion_nueva={'cuadrilla': cuadrilla.pk})
            return persona

        cls.ana = trabajador('50-1', 'Ana', cls.cuadrilla)
        cls.bruno = trabajador('51-8', 'Bruno', cls.cuadrilla)
        cls.inactivo = trabajador('52-5', 'Inactivo', cls.cuadrilla, activo=False)
        cls.ajeno = trabajador('53-2', 'Ajeno', cls.ajena)

    def setUp(self):
        self.client.force_login(self.jefe)

    def tasks_url(self, **params):
        query = '&'.join(f'{key}={value}' for key, value in params.items())
        return reverse('jefe_tareas') + (f'?{query}' if query else '')

    def create_task(self, **extra):
        data = {
            'solicitud_id': str(uuid4()), 'cuadrilla': self.cuadrilla.pk,
            'titulo': 'Revisar sur', 'descripcion': 'Instrucciones operativas',
            'categoria': 'mantenimiento', 'prioridad': 'alta',
            'fecha_programada_inicio': timezone.localdate().isoformat(),
            'fecha_limite': (timezone.localdate() + timedelta(days=2)).isoformat(),
            'trabajadores': [self.ana.pk, self.bruno.pk],
            'observaciones_operativas': 'Observar seguridad',
        }
        data.update(extra)
        return self.client.post(reverse('jefe_tarea_crear'), data)

    def test_acceso_panel_roles_cuadrillas_y_estado_vacio(self):
        respuesta = self.client.get(self.tasks_url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Crear tarea')
        self.assertContains(respuesta, 'Tareas laborales')
        for usuario in (self.supervisor, self.admin):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('jefe_tareas')).status_code, 403)
        Cuadrilla.objects.filter(responsable=self.jefe).update(activo=False)
        self.client.force_login(self.jefe)
        self.assertContains(self.client.get(self.tasks_url()), 'No tienes cuadrillas activas autorizadas')

    def test_creacion_individual_grupal_y_rechazos(self):
        respuesta = self.create_task(trabajadores=[self.ana.pk])
        self.assertEqual(respuesta.status_code, 302)
        tarea = TareaLaboral.objects.get()
        self.assertEqual(tarea.asignaciones.filter(activo=True).count(), 1)
        self.assertEqual(HistorialTareaLaboral.objects.filter(tarea=tarea, accion='creacion').count(), 1)
        self.assertTrue(AuditoriaAccion.objects.filter(accion='tarea_crear').exists())
        self.assertEqual(self.create_task(solicitud_id=str(uuid4()), trabajadores=[self.ana.pk, self.ajeno.pk]).status_code, 400)
        self.assertEqual(self.create_task(solicitud_id=str(uuid4()), trabajadores=[self.inactivo.pk]).status_code, 400)
        self.assertEqual(self.create_task(solicitud_id=str(uuid4()), trabajadores=[self.ana.pk, self.ana.pk]).status_code, 400)

    def test_validaciones_fechas_prioridades_idempotencia_y_paginacion(self):
        self.assertEqual(self.create_task(fecha_limite='2020-01-01').status_code, 400)
        self.assertEqual(self.create_task(prioridad='inventada').status_code, 400)
        token = str(uuid4())
        data = {'solicitud_id': token, 'cuadrilla': self.cuadrilla.pk, 'titulo': 'Idempotente', 'descripcion': '',
                'categoria': 'riego', 'prioridad': 'baja', 'fecha_programada_inicio': timezone.localdate().isoformat(),
                'fecha_limite': timezone.localdate().isoformat(), 'trabajadores': [self.ana.pk]}
        primera = self.client.post(reverse('jefe_tarea_crear'), data)
        segunda = self.client.post(reverse('jefe_tarea_crear'), data)
        self.assertEqual(primera.status_code, 302)
        self.assertEqual(segunda.status_code, 302)
        self.assertEqual(TareaLaboral.objects.filter(solicitud_id=token).count(), 1)
        for indice in range(51):
            self.create_task(solicitud_id=str(uuid4()), titulo=f'Tarea {indice}', trabajadores=[self.ana.pk])
        respuesta = self.client.get(self.tasks_url())
        self.assertEqual(respuesta.context['pagina'].paginator.per_page, 50)
        self.assertTrue(respuesta.context['pagina'].has_next())

    def test_transiciones_avance_finalizacion_cancelacion_y_bloqueo(self):
        self.create_task()
        tarea = TareaLaboral.objects.get()
        self.assertEqual(self.client.post(reverse('jefe_tarea_estado', args=[tarea.pk]), {'accion': 'completar', 'confirmacion': 'si'}).status_code, 400)
        self.assertEqual(self.client.post(reverse('jefe_tarea_estado', args=[tarea.pk]), {'accion': 'iniciar'}).status_code, 302)
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, 'en_progreso')
        self.assertEqual(self.client.post(reverse('jefe_tarea_editar', args=[tarea.pk]), {'descripcion': '', 'prioridad': 'media', 'fecha_programada_inicio': tarea.fecha_programada_inicio, 'fecha_limite': tarea.fecha_limite, 'porcentaje_avance': 100, 'trabajadores': [self.ana.pk], 'motivo': 'avance'}).status_code, 400)
        self.assertEqual(self.client.post(reverse('jefe_tarea_estado', args=[tarea.pk]), {'accion': 'completar'}).status_code, 400)
        self.assertEqual(self.client.post(reverse('jefe_tarea_estado', args=[tarea.pk]), {'accion': 'completar', 'confirmacion': 'si'}).status_code, 302)
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, 'completada')
        self.assertEqual(tarea.porcentaje_avance, 100)
        self.assertEqual(self.client.get(reverse('jefe_tarea_editar', args=[tarea.pk])).status_code, 403)

        respuesta = self.create_task(solicitud_id=str(uuid4()), titulo='Cancelar')
        cancelable = TareaLaboral.objects.get(titulo='Cancelar')
        self.assertEqual(self.client.post(reverse('jefe_tarea_estado', args=[cancelable.pk]), {'accion': 'cancelar'}).status_code, 400)
        self.assertEqual(self.client.post(reverse('jefe_tarea_estado', args=[cancelable.pk]), {'accion': 'cancelar', 'motivo': 'Clima'}).status_code, 302)
        cancelable.refresh_from_db()
        self.assertEqual(cancelable.estado, 'cancelada')
        self.assertTrue(cancelable.motivo_cancelacion)

    def test_filtros_indicadores_y_cuadrillas_multiples(self):
        self.create_task()
        tarea = TareaLaboral.objects.get()
        self.assertContains(self.client.get(self.tasks_url(q='Ana')), 'Revisar sur')
        self.assertContains(self.client.get(self.tasks_url(categoria='mantenimiento', prioridad='alta')), 'Revisar sur')
        self.assertEqual(self.client.get(self.tasks_url(cuadrilla=self.ajena.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.tasks_url(trabajador=self.ajeno.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.tasks_url(foo='1')).status_code, 404)
        indicadores = dict(self.client.get(self.tasks_url()).context['indicadores'])
        self.assertEqual(indicadores['Total de tareas'], 1)
        self.assertEqual(indicadores['Pendientes'], 1)
        self.assertEqual(indicadores['Trabajadores con tareas'], 2)
        self.assertEqual(self.client.get(self.tasks_url(cuadrilla=self.segunda.pk)).status_code, 200)

    def test_historial_auditoria_y_rollback_obligatorios(self):
        with patch('pagina.jefe.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            respuesta = self.create_task()
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(TareaLaboral.objects.exists())
        self.create_task()
        tarea = TareaLaboral.objects.get()
        antes_historial = HistorialTareaLaboral.objects.filter(tarea=tarea).count()
        self.assertEqual(self.client.post(reverse('jefe_tarea_estado', args=[tarea.pk]), {'accion': 'iniciar'}).status_code, 302)
        self.assertGreater(HistorialTareaLaboral.objects.filter(tarea=tarea).count(), antes_historial)
        self.assertTrue(AuditoriaAccion.objects.filter(accion='tarea_iniciar').exists())

    def test_traslado_responsable_identificadores_y_asistencia_produccion_inmutables(self):
        self.create_task()
        tarea = TareaLaboral.objects.get()
        asistencia = Asistencia.objects.create(trabajador=self.ana, estado='presente', registrada_por=self.admin)
        produccion_antes = Cosecha.objects.count()
        self.ana.cuadrilla = self.ajena
        self.ana.save(update_fields=['cuadrilla'])
        self.assertEqual(self.client.get(reverse('jefe_tarea_detalle', args=[tarea.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('jefe_tarea_editar', args=[tarea.pk]), {'trabajadores': [self.ana.pk], 'descripcion': '', 'prioridad': 'alta', 'fecha_programada_inicio': timezone.localdate(), 'fecha_limite': timezone.localdate(), 'porcentaje_avance': 0}).status_code, 400)
        self.cuadrilla.responsable = self.otro
        self.cuadrilla.save(update_fields=['responsable'])
        self.assertEqual(self.client.get(reverse('jefe_tarea_detalle', args=[tarea.pk])).status_code, 404)
        self.assertEqual(Asistencia.objects.get(pk=asistencia.pk).estado, 'presente')
        self.assertEqual(Cosecha.objects.count(), produccion_antes)

    def test_permisos_otros_roles_y_no_incidencias(self):
        self.assertContains(self.client.get(reverse('panel_jefe')), 'Incidencias')
        self.assertEqual(self.client.post(reverse('jefe_tarea_crear'), {}).status_code, 400)
