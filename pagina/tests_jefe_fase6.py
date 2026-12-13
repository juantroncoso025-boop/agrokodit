from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (Asistencia, AuditoriaAccion, Cuadrilla, HistorialAsignacion,
                     HistorialIncidencia, Huerto, IncidenciaLaboral, Trabajador)
from .roles import ADMINISTRADOR, JEFE_CUADRILLA, SUPERVISOR, sincronizar_roles


class JefeFase6Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()

        def cuenta(nombre, rol=None):
            usuario = User.objects.create_user(nombre, password='Prueba_7429')
            if rol:
                usuario.groups.add(Group.objects.get(name=rol))
            return usuario

        cls.jefe = cuenta('jefe-f6', JEFE_CUADRILLA)
        cls.otro = cuenta('otro-jefe-f6', JEFE_CUADRILLA)
        cls.supervisor = cuenta('supervisor-f6', SUPERVISOR)
        cls.admin = cuenta('admin-f6', ADMINISTRADOR)
        cls.huerto = Huerto.objects.create(codigo='F6', nombre='Huerto Incidencias')
        inicio = timezone.now() - timedelta(days=10)
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F6-A', nombre='Cuadrilla Incidencias', responsable=cls.jefe,
                                                  huerto=cls.huerto, creado_en=inicio, actualizado_en=inicio)
        cls.segunda = Cuadrilla.objects.create(codigo='F6-B', nombre='Cuadrilla Segunda', responsable=cls.jefe,
                                                huerto=cls.huerto, creado_en=inicio, actualizado_en=inicio)
        cls.ajena = Cuadrilla.objects.create(codigo='F6-C', nombre='Cuadrilla Ajena', responsable=cls.otro,
                                              huerto=cls.huerto, creado_en=inicio, actualizado_en=inicio)

        def persona(rut, nombre, cuadrilla, activo=True):
            trabajador = Trabajador.objects.create(rut=rut, primer_nombre=nombre, primer_apellido='Incidencia',
                                                   segundo_apellido='Seis', cuadrilla=cuadrilla, huerto=cls.huerto,
                                                   activo=activo)
            HistorialAsignacion.objects.create(trabajador=trabajador, usuario_responsable=cls.admin,
                                               fecha=inicio, asignacion_nueva={'cuadrilla': cuadrilla.pk})
            return trabajador

        cls.ana = persona('60-1', 'Ana', cls.cuadrilla)
        cls.bruno = persona('61-8', 'Bruno', cls.cuadrilla)
        cls.inactivo = persona('62-5', 'Inactivo', cls.cuadrilla, False)
        cls.ajeno = persona('63-2', 'Ajeno', cls.ajena)

    def setUp(self):
        self.client.force_login(self.jefe)

    def crear(self, **extra):
        data = {'solicitud_id': str(uuid4()), 'cuadrilla': self.cuadrilla.pk, 'titulo': 'Herramienta dañada',
                'descripcion': 'Revisar herramienta de la cuadrilla', 'categoria': 'herramientas',
                'prioridad': 'alta', 'fecha_acontecimiento': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
                'trabajador': self.ana.pk, 'observaciones': 'Registro operativo'}
        data.update(extra)
        return self.client.post(reverse('jefe_incidencia_crear'), data)

    def test_acceso_roles_cuadrillas_y_estado_vacio(self):
        self.assertEqual(self.client.get(reverse('jefe_incidencias')).status_code, 200)
        self.assertContains(self.client.get(reverse('panel_jefe')), 'Incidencias')
        for usuario in (self.supervisor, self.admin):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('jefe_incidencias')).status_code, 403)
        Cuadrilla.objects.filter(responsable=self.jefe).update(activo=False)
        self.client.force_login(self.jefe)
        self.assertContains(self.client.get(reverse('jefe_incidencias')), 'No tienes cuadrillas activas autorizadas')

    def test_creacion_general_individual_rechazos_y_idempotencia(self):
        respuesta = self.crear()
        self.assertEqual(respuesta.status_code, 302, respuesta.content.decode())
        incidencia = IncidenciaLaboral.objects.get()
        self.assertEqual(incidencia.trabajador_id, self.ana.pk)
        self.assertTrue(HistorialIncidencia.objects.filter(incidencia=incidencia, accion='creacion').exists())
        self.assertTrue(AuditoriaAccion.objects.filter(accion='incidencia_crear').exists())
        token = str(uuid4())
        data = {'solicitud_id': token, 'cuadrilla': self.cuadrilla.pk, 'titulo': 'General', 'descripcion': 'Observación',
                'categoria': 'observaciones', 'prioridad': 'media', 'fecha_acontecimiento': timezone.localtime().strftime('%Y-%m-%dT%H:%M')}
        self.assertEqual(self.client.post(reverse('jefe_incidencia_crear'), data).status_code, 302)
        self.assertEqual(self.client.post(reverse('jefe_incidencia_crear'), data).status_code, 302)
        self.assertEqual(IncidenciaLaboral.objects.filter(solicitud_id=token).count(), 1)
        self.assertEqual(self.crear(trabajador=self.ajeno.pk).status_code, 400)
        self.assertEqual(self.crear(trabajador=self.inactivo.pk).status_code, 400)
        self.assertEqual(self.client.get(reverse('jefe_incidencias') + f'?cuadrilla={self.ajena.pk}').status_code, 404)

    def test_filtros_indicadores_paginacion_y_privacidad(self):
        for i in range(51):
            self.crear(solicitud_id=str(uuid4()), titulo=f'Incidencia {i}')
        response = self.client.get(reverse('jefe_incidencias') + '?q=Ana&categoria=herramientas&prioridad=alta')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['pagina'].paginator.per_page, 50)
        self.assertContains(response, 'Urgentes sin resolver')
        html = response.content.decode()
        self.assertNotIn('remuneraci', html.lower())
        self.assertNotIn('diagnóstico', html.lower())
        self.assertEqual(self.client.get(reverse('jefe_incidencias') + '?trabajador=' + str(self.ajeno.pk)).status_code, 404)
        self.assertEqual(self.client.get(reverse('jefe_incidencias') + '?filtro=1').status_code, 404)

    def test_transiciones_seguimiento_resolucion_cancelacion_y_bloqueo(self):
        self.crear()
        incidencia = IncidenciaLaboral.objects.get()
        self.assertEqual(self.client.post(reverse('jefe_incidencia_seguimiento', args=[incidencia.pk]), {'descripcion': 'Se revisó'}).status_code, 302)
        self.assertEqual(self.client.post(reverse('jefe_incidencia_estado', args=[incidencia.pk]), {'accion': 'revision'}).status_code, 302)
        self.assertEqual(self.client.post(reverse('jefe_incidencia_estado', args=[incidencia.pk]), {'accion': 'resolver', 'confirmacion': 'si'}).status_code, 400)
        self.assertEqual(self.client.post(reverse('jefe_incidencia_estado', args=[incidencia.pk]), {'accion': 'resolver', 'confirmacion': 'si', 'solucion_aplicada': 'Se reemplazó'}).status_code, 302)
        incidencia.refresh_from_db()
        self.assertEqual(incidencia.estado, IncidenciaLaboral.Estado.RESUELTA)
        self.assertGreater(incidencia.historial.count(), 2)
        self.assertEqual(self.client.post(reverse('jefe_incidencia_seguimiento', args=[incidencia.pk]), {'descripcion': 'No'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('jefe_incidencia_editar', args=[incidencia.pk])).status_code, 403)

    def test_cancelacion_motivo_y_validaciones(self):
        self.crear()
        incidencia = IncidenciaLaboral.objects.get()
        self.assertEqual(self.client.post(reverse('jefe_incidencia_estado', args=[incidencia.pk]), {'accion': 'cancelar'}).status_code, 400)
        self.assertEqual(self.client.post(reverse('jefe_incidencia_estado', args=[incidencia.pk]), {'accion': 'cancelar', 'motivo': 'Duplicada'}).status_code, 302)
        incidencia.refresh_from_db()
        self.assertEqual(incidencia.estado, IncidenciaLaboral.Estado.CANCELADA)
        self.assertTrue(incidencia.motivo_cancelacion)
        self.assertEqual(self.crear(categoria='inventada').status_code, 400)
        self.assertEqual(self.crear(prioridad='inventada').status_code, 400)

    def test_auditoria_obligatoria_con_rollback(self):
        with patch('pagina.jefe.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            self.assertEqual(self.crear().status_code, 400)
        self.assertFalse(IncidenciaLaboral.objects.exists())

    def test_traslado_responsable_identificador_y_sin_efectos_colaterales(self):
        self.crear()
        incidencia = IncidenciaLaboral.objects.get()
        asistencia = Asistencia.objects.create(trabajador=self.ana, estado='presente', entrada='08:00', registrada_por=self.admin)
        self.ana.cuadrilla = self.ajena
        self.ana.save(update_fields=['cuadrilla'])
        self.assertEqual(self.client.get(reverse('jefe_incidencia_detalle', args=[incidencia.pk])).status_code, 200)
        self.cuadrilla.responsable = self.otro
        self.cuadrilla.save(update_fields=['responsable'])
        self.assertEqual(self.client.get(reverse('jefe_incidencia_detalle', args=[incidencia.pk])).status_code, 404)
        self.assertEqual(Asistencia.objects.get(pk=asistencia.pk).estado, 'presente')
        self.assertEqual(self.client.get(reverse('jefe_incidencia_detalle', args=[999999])).status_code, 404)
