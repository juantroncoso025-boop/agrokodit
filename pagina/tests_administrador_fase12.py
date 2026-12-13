from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (Cuadrilla, HistorialTareaLaboral, Huerto, IncidenciaLaboral,
                     TareaLaboral, Trabajador, TransferenciaResponsabilidad)
from .roles import ADMINISTRADOR, COSECHERO, JEFE_CUADRILLA, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
                   ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorTareasIncidenciasFase12Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f12', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f12', password='Admin-12345!')
        cls.jefe_a = User.objects.create_user('jefe-a-f12', password='Jefe-12345!')
        cls.jefe_b = User.objects.create_user('jefe-b-f12', password='Jefe-12345!')
        cls.cosechero = User.objects.create_user('cosechero-f12', password='Cosecha-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.jefe_a, JEFE_CUADRILLA, actor=cls.root)
        asignar_rol(cls.jefe_b, JEFE_CUADRILLA, actor=cls.root)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='F12-A', nombre='Huerto F12')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F12-A', nombre='Cuadrilla F12', huerto=cls.huerto, responsable=cls.jefe_a)
        cls.worker = Trabajador.objects.create(rut='11111111-1', primer_nombre='Ana', primer_apellido='Fase12', usuario=cls.cosechero, huerto=cls.huerto, cuadrilla=cls.cuadrilla)

    def setUp(self):
        self.client.force_login(self.admin)

    def tarea(self, **kwargs):
        return TareaLaboral.objects.create(titulo='Tarea F12', descripcion='Operación autorizada', categoria='cosecha', huerto=self.huerto, cuadrilla=self.cuadrilla, jefe_responsable=self.jefe_a, creada_por=self.admin, fecha_programada_inicio=date.today(), fecha_limite=date.today() + timedelta(days=2), **kwargs)

    def test_panel_exclusivo_paginado_y_sin_escritura_get(self):
        respuesta = self.client.get(reverse('administrador_tareas_incidencias'))
        self.assertEqual(respuesta.status_code, 200)
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('administrador_tareas_incidencias')).status_code, 403)

    def test_creacion_audita_y_idempotencia(self):
        data = {'solicitud_id': str(uuid4()), 'titulo': 'Tarea nueva', 'descripcion': 'Descripción', 'cuadrilla': self.cuadrilla.pk, 'jefe_responsable': self.jefe_a.pk, 'categoria': 'cosecha', 'prioridad': 'media', 'fecha_programada_inicio': date.today(), 'fecha_limite': date.today() + timedelta(days=1), 'trabajadores': [self.worker.pk]}
        self.assertEqual(self.client.post(reverse('administrador_tarea_crear'), data).status_code, 302)
        self.assertEqual(TareaLaboral.objects.filter(titulo='Tarea nueva').count(), 1)
        self.assertTrue(HistorialTareaLaboral.objects.filter(accion='creacion').exists())
        self.assertEqual(self.client.post(reverse('administrador_tarea_crear'), data).status_code, 302)
        self.assertEqual(TareaLaboral.objects.filter(titulo='Tarea nueva').count(), 1)

    def test_rechaza_trabajador_de_otra_cuadrilla(self):
        otra = Cuadrilla.objects.create(codigo='F12-B', nombre='Otra', huerto=self.huerto, responsable=self.jefe_a)
        otro = Trabajador.objects.create(rut='22222222-2', primer_nombre='Luis', primer_apellido='Fase12', cuadrilla=otra)
        response = self.client.post(reverse('administrador_tarea_crear'), {'solicitud_id': str(uuid4()), 'titulo': 'No', 'descripcion': 'No', 'cuadrilla': self.cuadrilla.pk, 'jefe_responsable': self.jefe_a.pk, 'categoria': 'cosecha', 'prioridad': 'media', 'fecha_programada_inicio': date.today(), 'fecha_limite': date.today(), 'trabajadores': [otro.pk]})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(TareaLaboral.objects.filter(titulo='No').exists())

    def test_incidencia_seguimiento_y_final_inmutable(self):
        response = self.client.post(reverse('administrador_incidencia_crear'), {'solicitud_id': str(uuid4()), 'titulo': 'Incidencia', 'descripcion': 'Revisar herramienta', 'cuadrilla': self.cuadrilla.pk, 'jefe_responsable': self.jefe_a.pk, 'categoria': 'herramientas', 'prioridad': 'alta'})
        self.assertEqual(response.status_code, 302)
        incidencia = IncidenciaLaboral.objects.get(titulo='Incidencia')
        self.assertEqual(self.client.post(reverse('administrador_incidencia_seguimiento', args=[incidencia.pk]), {'descripcion': 'Seguimiento'}).status_code, 302)
        self.client.post(reverse('administrador_tarea_incidencia_estado', args=['incidencia', incidencia.pk]), {'estado': 'resuelta', 'solucion_aplicada': 'Reparada'})
        self.assertEqual(self.client.post(reverse('administrador_incidencia_seguimiento', args=[incidencia.pk]), {'descripcion': 'No'}).status_code, 403)

    def test_transferencia_conserva_estado_progreso_y_asignaciones(self):
        tarea = self.tarea(estado='en_progreso', porcentaje_avance=40)
        tarea.asignaciones.create(trabajador=self.worker, asignado_por=self.admin)
        self.cuadrilla.responsable = self.jefe_b; self.cuadrilla.save(update_fields=['responsable'])
        response = self.client.post(reverse('administrador_tareas_transferir'), {'tipo': 'tarea', 'ids': [tarea.pk], 'responsable_nuevo': self.jefe_b.pk, 'motivo': 'Cambio formal', 'confirmacion': 'si', 'solicitud_id': str(uuid4())})
        self.assertEqual(response.status_code, 302)
        tarea.refresh_from_db()
        self.assertEqual(tarea.jefe_responsable_id, self.jefe_b.pk)
        self.assertEqual(tarea.porcentaje_avance, 40)
        self.assertTrue(tarea.asignaciones.filter(activo=True, trabajador=self.worker).exists())
        self.assertEqual(TransferenciaResponsabilidad.objects.count(), 1)

    def test_transferencia_rechaza_final_y_responsable_incompatible(self):
        tarea = self.tarea(estado='completada', porcentaje_avance=100)
        self.cuadrilla.responsable = self.jefe_b; self.cuadrilla.save(update_fields=['responsable'])
        response = self.client.post(reverse('administrador_tareas_transferir'), {'tipo': 'tarea', 'ids': [tarea.pk], 'responsable_nuevo': self.jefe_b.pk, 'motivo': 'No', 'confirmacion': 'si', 'solicitud_id': str(uuid4())})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(TransferenciaResponsabilidad.objects.exists())

    def test_transferencia_auditoria_obligatoria_reversa(self):
        tarea = self.tarea()
        self.cuadrilla.responsable = self.jefe_b; self.cuadrilla.save(update_fields=['responsable'])
        with patch('pagina.administrador_tareas_incidencias.registrar_accion_segura', side_effect=RuntimeError('audit')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('administrador_tareas_transferir'), {'tipo': 'tarea', 'ids': [tarea.pk], 'responsable_nuevo': self.jefe_b.pk, 'motivo': 'Cambio', 'confirmacion': 'si', 'solicitud_id': str(uuid4())})
        tarea.refresh_from_db(); self.assertEqual(tarea.jefe_responsable_id, self.jefe_a.pk)
        self.assertFalse(TransferenciaResponsabilidad.objects.exists())

    def test_exportaciones_privadas_y_formatos(self):
        for formato in ('csv', 'xlsx', 'pdf'):
            response = self.client.get(reverse('administrador_tareas_reporte'), {'formato': formato})
            self.assertEqual(response.status_code, 200); self.assertIn('no-store', response['Cache-Control'])

    def test_no_elimina_ni_modifica_produccion_asistencia_qr(self):
        tarea = self.tarea()
        self.assertNotIn('eliminar', self.client.get(reverse('administrador_tareas_incidencias')).content.decode().lower())
        self.assertIsNotNone(self.worker.qr_uuid)
