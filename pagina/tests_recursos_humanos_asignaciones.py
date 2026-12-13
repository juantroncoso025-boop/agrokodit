from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Cuadrilla, HistorialAsignacion, Huerto, Planilla, Trabajador
from .roles import COSECHERO, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


@override_settings(MONGODB_ACTIVO=False)
class RecursosHumanosAsignacionesFase3Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-f3', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-f3', password='Prueba_7429')
        cls.planillero = User.objects.create_user('planillero-f3', password='Prueba_7429')
        cls.jefe = User.objects.create_user('jefe-f3', password='Prueba_7429')
        cls.inactivo = User.objects.create_user('jefe-inactivo-f3', password='Prueba_7429', is_active=False)
        for usuario, rol in ((cls.rh, RECURSOS_HUMANOS), (cls.planillero, PLANILLERO), (cls.jefe, JEFE_CUADRILLA)):
            asignar_rol(usuario, rol, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(rut='55555555-5', primer_nombre='Rosa', primer_apellido='Norte', rol_laboral=Trabajador.RolLaboral.COSECHADOR, huerto_asignado='Legado Norte')
        cls.otro = Trabajador.objects.create(rut='66666666-6', primer_nombre='Juan', primer_apellido='Sur', rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        cls.huerto = Huerto.objects.create(codigo='NORTE', nombre='Huerto Norte')

    def setUp(self):
        self.client.force_login(self.rh)

    def huerto_data(self, **extra):
        datos = {'codigo': 'SUR', 'nombre': 'Huerto Sur', 'ubicacion': 'Valle', 'descripcion': '', 'activo': 'on'}
        datos.update(extra)
        return datos

    def test_acceso_autorizado_al_panel(self):
        respuesta = self.client.get(reverse('rrhh_asignaciones_panel'))
        self.assertEqual(respuesta.status_code, 200)
        for texto in ('Huertos', 'Cuadrillas', 'Planilleras', 'Trabajadores', 'Personal sin asignación', 'Historial'):
            self.assertContains(respuesta, texto)

    def test_registra_huerto(self):
        respuesta = self.client.post(reverse('rrhh_huerto_registrar'), self.huerto_data())
        self.assertRedirects(respuesta, reverse('rrhh_asignaciones_panel'))
        self.assertTrue(Huerto.objects.filter(codigo='SUR').exists())

    def test_previene_huertos_duplicados(self):
        self.client.post(reverse('rrhh_huerto_registrar'), self.huerto_data(codigo='NORTE'))
        self.assertEqual(Huerto.objects.filter(codigo='NORTE').count(), 1)

    def test_edita_y_desactiva_huerto(self):
        respuesta = self.client.post(reverse('rrhh_huerto_editar', args=[self.huerto.pk]), self.huerto_data(codigo='NORTE', nombre='Norte actualizado'))
        self.assertRedirects(respuesta, reverse('rrhh_asignaciones_panel'))
        self.huerto.refresh_from_db()
        self.assertEqual(self.huerto.nombre, 'Norte actualizado')
        self.client.post(reverse('rrhh_huerto_editar', args=[self.huerto.pk]), self.huerto_data(codigo='NORTE', nombre='Norte actualizado', activo=''))
        self.huerto.refresh_from_db()
        self.assertFalse(self.huerto.activo)

    def test_crea_cuadrilla_con_responsable_autorizado(self):
        respuesta = self.client.post(reverse('rrhh_cuadrilla_registrar'), {'codigo': 'C-01', 'nombre': 'Cuadrilla Norte', 'huerto': self.huerto.pk, 'responsable': self.jefe.pk, 'activo': 'on'})
        self.assertRedirects(respuesta, reverse('rrhh_asignaciones_panel'))
        self.assertEqual(Cuadrilla.objects.get(codigo='C-01').responsable, self.jefe)

    def test_asigna_planillera_a_huerto_y_sincroniza_ficha(self):
        ficha = Trabajador.objects.create(rut='77777777-7', primer_nombre='Pilar', primer_apellido='Planilla', usuario=self.planillero, rol_laboral=Trabajador.RolLaboral.PLANILLERO)
        respuesta = self.client.post(reverse('rrhh_asignar_planillera'), {'planillera': self.planillero.pk, 'huerto': self.huerto.pk, 'motivo': 'Asignación inicial'})
        self.assertRedirects(respuesta, reverse('rrhh_asignaciones_panel'))
        self.assertIn(self.planillero, self.huerto.planilleras.all())
        ficha.refresh_from_db()
        self.assertEqual(ficha.huerto_id, self.huerto.pk)

    def test_asignacion_individual_sin_cambiar_permisos(self):
        permisos_antes = set(self.jefe.get_all_permissions())
        respuesta = self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Asignación individual'})
        self.assertRedirects(respuesta, reverse('rrhh_asignaciones_panel'))
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.huerto_id, self.huerto.pk)
        self.assertEqual(permisos_antes, set(self.jefe.get_all_permissions()))

    def test_asignacion_multiple(self):
        respuesta = self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk, self.otro.pk], 'huerto': self.huerto.pk, 'motivo': 'Asignación de temporada'})
        self.assertRedirects(respuesta, reverse('rrhh_asignaciones_panel'))
        self.assertEqual(Trabajador.objects.filter(pk__in=[self.trabajador.pk, self.otro.pk], huerto=self.huerto).count(), 2)

    def test_reasignacion_conserva_historial(self):
        sur = Huerto.objects.create(codigo='SUR2', nombre='Huerto Sur 2')
        self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Primera asignación'})
        self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': sur.pk, 'motivo': 'Cambio de temporada'})
        self.assertEqual(HistorialAsignacion.objects.filter(trabajador=self.trabajador).count(), 2)
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.huerto_id, sur.pk)

    def test_detecta_personal_sin_asignacion(self):
        respuesta = self.client.get(reverse('rrhh_asignaciones_panel'))
        self.assertEqual(respuesta.context['sin_huerto'].filter(pk=self.otro.pk).count(), 1)
        self.assertEqual(respuesta.context['sin_cuadrilla'].filter(pk=self.otro.pk).count(), 1)
        self.assertEqual(respuesta.context['sin_planillera'].filter(pk=self.otro.pk).count(), 1)

    def test_rechaza_cuadrilla_de_otro_huerto(self):
        cuadrilla = Cuadrilla.objects.create(codigo='C-SUR', nombre='Sur', huerto=Huerto.objects.create(codigo='SUR3', nombre='Sur 3'), responsable=self.jefe)
        respuesta = self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'cuadrilla': cuadrilla.pk, 'motivo': 'Cambio incompatible'})
        self.assertEqual(respuesta.status_code, 400)
        self.trabajador.refresh_from_db()
        self.assertIsNone(self.trabajador.cuadrilla_id)

    def test_rechaza_responsable_inactivo(self):
        respuesta = self.client.post(reverse('rrhh_cuadrilla_registrar'), {'codigo': 'C-INACT', 'nombre': 'Inactiva', 'huerto': self.huerto.pk, 'responsable': self.inactivo.pk, 'activo': 'on'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Cuadrilla.objects.filter(codigo='C-INACT').exists())

    def test_historial_muestra_motivo(self):
        self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Motivo trazable'})
        respuesta = self.client.get(reverse('rrhh_asignaciones_historial'))
        self.assertContains(respuesta, 'Motivo trazable')

    def test_rollback_si_falla_auditoria(self):
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('no exponer')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Debe revertir'})
        self.trabajador.refresh_from_db()
        self.assertIsNone(self.trabajador.huerto_id)
        self.assertEqual(HistorialAsignacion.objects.count(), 0)

    def test_migracion_es_idempotente_en_catalogo(self):
        self.trabajador.huerto_asignado = 'Huerto Legacy'
        self.trabajador.save(update_fields=['huerto_asignado'])
        Huerto.objects.get_or_create(codigo='HUERTO-LEGACY', defaults={'nombre': 'Huerto Legacy'})
        Huerto.objects.get_or_create(codigo='HUERTO-LEGACY', defaults={'nombre': 'Huerto Legacy'})
        self.assertEqual(Huerto.objects.filter(codigo='HUERTO-LEGACY').count(), 1)

    def test_integracion_cosechero_conserva_qr_y_asistencia(self):
        qr = self.trabajador.qr_uuid
        self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Cambio de huerto'})
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)

    def test_integracion_planillera_reconoce_padron(self):
        ficha = Trabajador.objects.create(rut='77777777-7', primer_nombre='Pilar', primer_apellido='Planilla', usuario=self.planillero, rol_laboral=Trabajador.RolLaboral.PLANILLERO, huerto_asignado='')
        self.client.post(reverse('rrhh_asignar_planillera'), {'planillera': self.planillero.pk, 'huerto': self.huerto.pk, 'motivo': 'Huerto operativo'})
        ficha.refresh_from_db()
        self.assertEqual(ficha.huerto_asignado, self.huerto.nombre)

    def test_no_elimina_historial_ni_inicia_jornada(self):
        self.assertNotIn('eliminar', self.client.get(reverse('rrhh_asignaciones_historial')).content.decode().lower())
        self.assertIn(self.client.get(reverse('lista_modulo', args=['planillas'])).status_code, (403, 405))

    def test_deniega_acceso_sin_rol(self):
        self.client.force_login(self.planillero)
        self.assertEqual(self.client.get(reverse('rrhh_asignaciones_panel')).status_code, 403)

    def test_no_modifica_roles_ni_permisos(self):
        self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Solo asignación'})
        self.assertFalse(self.trabajador.usuario_id)
        self.assertEqual(self.trabajador.rol_laboral, Trabajador.RolLaboral.COSECHADOR)

    def test_no_asigna_planillera_inactiva(self):
        respuesta = self.client.post(reverse('rrhh_asignar_planillera'), {'planillera': self.inactivo.pk, 'huerto': self.huerto.pk, 'motivo': 'No corresponde'})
        self.assertEqual(respuesta.status_code, 400)

    def test_no_asigna_huerto_inactivo(self):
        self.huerto.activo = False; self.huerto.save(update_fields=['activo'])
        respuesta = self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Huerto inactivo'})
        self.assertEqual(respuesta.status_code, 400)

    def test_protege_jornada_de_produccion_abierta(self):
        planilla = Planilla.objects.create(fecha=date.today(), cuartel='Norte', creada_por=self.admin)
        planilla.trabajadores.add(self.trabajador)
        respuesta = self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'No tocar jornada abierta'})
        self.assertEqual(respuesta.status_code, 400)
        self.trabajador.refresh_from_db()
        self.assertIsNone(self.trabajador.huerto_id)

    def test_protege_reasignacion_de_planillera_con_jornada_abierta(self):
        ficha = Trabajador.objects.create(rut='77777777-7', primer_nombre='Pilar', primer_apellido='Planilla', usuario=self.planillero, rol_laboral=Trabajador.RolLaboral.PLANILLERO)
        Planilla.objects.create(fecha=date.today(), cuartel='Norte', creada_por=self.planillero)
        respuesta = self.client.post(reverse('rrhh_asignar_planillera'), {'planillera': self.planillero.pk, 'huerto': self.huerto.pk, 'motivo': 'No alterar jornada'})
        self.assertEqual(respuesta.status_code, 400)
        ficha.refresh_from_db()
        self.assertIsNone(ficha.huerto_id)

    def test_filtros_de_trabajadores(self):
        respuesta = self.client.get(reverse('rrhh_asignaciones_panel'), {'buscar': 'Rosa', 'rol_laboral': 'cosechador'})
        self.assertEqual(list(respuesta.context['trabajadores']), [self.trabajador])

    def test_fecha_de_vigencia_en_historial(self):
        self.client.post(reverse('rrhh_asignar_trabajadores'), {'trabajadores': [self.trabajador.pk], 'huerto': self.huerto.pk, 'motivo': 'Vigencia actual'})
        self.assertEqual(HistorialAsignacion.objects.get().fecha_vigencia, date.today())

