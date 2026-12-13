from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .jornadas import horas_efectivas, segundos_jornada
from .models import (AsignacionHorario, Asistencia, Cuadrilla, HistorialJornadaLaboral,
                     HorarioLaboral, LicenciaLaboral, PermisoLaboral,
                     Huerto, Trabajador, TurnoLaboral, VacacionLaboral)
from .roles import COSECHERO, RECURSOS_HUMANOS, asignar_rol


@override_settings(AGROKODIT_DATABASE_ENGINE='sqlite')
class RecursosHumanosJornadasFase5Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-f5', password='Prueba_7429')
        cls.rh = User.objects.create_user('rh-f5', password='Prueba_7429')
        cls.otro = User.objects.create_user('cosechero-f5', password='Prueba_7429')
        asignar_rol(cls.rh, RECURSOS_HUMANOS, actor=cls.admin)
        asignar_rol(cls.otro, COSECHERO, actor=cls.admin)
        cls.trabajador = Trabajador.objects.create(rut='55555555-5', primer_nombre='Rosa', primer_apellido='Jornada', usuario=cls.otro, rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        cls.otro_trabajador = Trabajador.objects.create(rut='66666666-6', primer_nombre='Luis', primer_apellido='Turno', rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        cls.huerto = Huerto.objects.create(codigo='F5', nombre='Huerto Fase 5')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='C-F5', nombre='Cuadrilla Fase 5', huerto=cls.huerto, responsable=cls.admin)
        cls.trabajador.huerto = cls.huerto
        cls.trabajador.cuadrilla = cls.cuadrilla
        cls.trabajador.save(update_fields=['huerto', 'cuadrilla'])
        cls.otro_trabajador.huerto = cls.huerto
        cls.otro_trabajador.cuadrilla = cls.cuadrilla
        cls.otro_trabajador.save(update_fields=['huerto', 'cuadrilla'])

    def setUp(self):
        self.client.force_login(self.rh)
        self.hoy = date.today()
        self.horario = HorarioLaboral.objects.create(identificador='H-01', nombre='Diurno', dias_trabajo=['lunes', 'martes', 'miercoles', 'jueves', 'viernes'], hora_entrada=time(8), hora_salida=time(17), descanso_inicio=time(13), descanso_fin=time(14), creado_por=self.rh)

    def horario_data(self, **extra):
        data = {'identificador': 'H-02', 'nombre': 'Nocturno', 'dias_trabajo': ['lunes', 'martes'], 'hora_entrada': '22:00', 'hora_salida': '06:00', 'descanso_inicio': '', 'descanso_fin': '', 'descanso_computa': '', 'activo': 'on'}
        data.update(extra)
        return data

    def test_acceso_panel_indicadores_y_modulos(self):
        respuesta = self.client.get(reverse('rrhh_jornadas_panel'))
        self.assertEqual(respuesta.status_code, 200)
        for texto in ('Horarios laborales', 'Turnos', 'Vacaciones', 'Permisos', 'Licencias', 'Historial', 'Jornadas incompletas'):
            self.assertContains(respuesta, texto)

    def test_crea_horario_y_rechaza_descanso_invalido(self):
        respuesta = self.client.post(reverse('rrhh_horario_registrar'), self.horario_data())
        self.assertRedirects(respuesta, reverse('rrhh_jornadas_panel'))
        self.assertTrue(HorarioLaboral.objects.filter(identificador='H-02').exists())
        respuesta = self.client.post(reverse('rrhh_horario_registrar'), self.horario_data(identificador='H-03', descanso_inicio='10:00', descanso_fin='10:00'))
        self.assertEqual(respuesta.status_code, 200)

    def test_jornada_nocturna_y_horas_efectivas(self):
        self.assertEqual(segundos_jornada(time(22), time(6)), 8 * 3600)
        self.assertEqual(horas_efectivas(time(8), time(17), time(13), time(14)), 8.0)
        self.assertTrue(self.horario.es_nocturno is False)

    def test_crea_turno_y_asignacion_individual(self):
        self.client.post(reverse('rrhh_turno_registrar'), {'identificador': 'T-01', 'nombre': 'Turno mañana', 'tipo': 'manana', 'horario': self.horario.pk, 'vigencia_desde': self.hoy.isoformat(), 'vigencia_hasta': '' , 'activo': 'on'})
        turno = TurnoLaboral.objects.get(identificador='T-01')
        respuesta = self.client.post(reverse('rrhh_asignacion_horario_registrar'), {'trabajador': self.trabajador.pk, 'horario': self.horario.pk, 'turno': turno.pk, 'desde': self.hoy.isoformat(), 'hasta': '', 'motivo': ''})
        self.assertRedirects(respuesta, reverse('rrhh_jornadas_panel'))
        self.assertTrue(AsignacionHorario.objects.filter(trabajador=self.trabajador).exists())

    def test_asignacion_multiple_se_puede_representar_sin_perder_trabajadores(self):
        for trabajador in (self.trabajador, self.otro_trabajador):
            AsignacionHorario.objects.create(trabajador=trabajador, horario=self.horario, desde=self.hoy, responsable=self.rh)
        self.assertEqual(AsignacionHorario.objects.count(), 2)

    def test_previene_superposicion_de_horarios(self):
        AsignacionHorario.objects.create(trabajador=self.trabajador, horario=self.horario, desde=self.hoy, responsable=self.rh)
        respuesta = self.client.post(reverse('rrhh_asignacion_horario_registrar'), {'trabajador': self.trabajador.pk, 'horario': self.horario.pk, 'desde': self.hoy.isoformat(), 'hasta': '', 'motivo': ''})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(AsignacionHorario.objects.count(), 1)

    def test_asignacion_multiple_muestra_resumen_y_confirma_horario_y_turno(self):
        turno = TurnoLaboral.objects.create(identificador='T-MULTI', nombre='Turno múltiple', horario=self.horario, vigencia_desde=self.hoy, creado_por=self.rh)
        datos = {'trabajadores': [self.trabajador.pk, self.otro_trabajador.pk], 'huerto': self.huerto.pk, 'cuadrilla': self.cuadrilla.pk, 'horario': self.horario.pk, 'turno': turno.pk, 'desde': self.hoy.isoformat(), 'hasta': '', 'motivo': 'Asignación de temporada'}
        resumen = self.client.post(reverse('rrhh_asignaciones_multiples'), datos)
        self.assertEqual(resumen.status_code, 200)
        self.assertContains(resumen, 'Resumen previo a confirmar')
        self.assertContains(resumen, self.trabajador.nombre_completo)
        confirmado = self.client.post(reverse('rrhh_asignaciones_multiples'), {**datos, 'confirmar': '1'})
        self.assertRedirects(confirmado, reverse('rrhh_jornadas_panel'))
        self.assertEqual(AsignacionHorario.objects.filter(trabajador__in=[self.trabajador, self.otro_trabajador]).count(), 2)
        self.assertEqual(HistorialJornadaLaboral.objects.filter(accion='asignar_horario_multiple').count(), 2)

    def test_filtro_por_huerto_y_cuadrilla_rechaza_seleccion_incompatible(self):
        otro_huerto = Huerto.objects.create(codigo='OTRO-F5', nombre='Otro huerto')
        respuesta = self.client.post(reverse('rrhh_asignaciones_multiples'), {'trabajadores': [self.trabajador.pk], 'huerto': otro_huerto.pk, 'cuadrilla': '', 'horario': self.horario.pk, 'desde': self.hoy.isoformat(), 'hasta': '', 'motivo': 'Prueba filtro'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(AsignacionHorario.objects.count(), 0)

    def test_fallo_de_auditoria_revierte_toda_la_asignacion_multiple(self):
        datos = {'trabajadores': [self.trabajador.pk, self.otro_trabajador.pk], 'huerto': self.huerto.pk, 'cuadrilla': self.cuadrilla.pk, 'horario': self.horario.pk, 'desde': self.hoy.isoformat(), 'hasta': '', 'motivo': 'Rollback masivo'}
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('fallo')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('rrhh_asignaciones_multiples'), {**datos, 'confirmar': '1'})
        self.assertEqual(AsignacionHorario.objects.count(), 0)
        self.assertEqual(HistorialJornadaLaboral.objects.count(), 0)

    def test_contrato_se_consulta_sin_bloquear_sin_horario(self):
        self.assertFalse(self.trabajador.contratos.exists())
        self.assertEqual(self.client.get(reverse('rrhh_jornadas_panel')).status_code, 200)

    def test_calendario_y_asistencia_real_se_mantienen_separadas(self):
        AsignacionHorario.objects.create(trabajador=self.trabajador, horario=self.horario, desde=self.hoy, responsable=self.rh)
        Asistencia.objects.create(trabajador=self.trabajador, fecha=self.hoy, estado='atrasado', entrada=time(8, 30), registrada_por=self.rh)
        respuesta = self.client.get(reverse('rrhh_jornadas_calendario'), {'trabajador': self.trabajador.pk, 'anio': self.hoy.year, 'mes': self.hoy.month})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Asistencia.objects.get(trabajador=self.trabajador).estado, 'atrasado')

    def test_indicador_jornada_incompleta(self):
        Asistencia.objects.create(trabajador=self.trabajador, fecha=self.hoy, estado='presente', entrada=time(8), registrada_por=self.rh)
        respuesta = self.client.get(reverse('rrhh_jornadas_panel'), {'fecha': self.hoy.isoformat()})
        self.assertEqual(respuesta.context['indicadores']['incompletas'], 1)

    def test_registra_vacaciones_permiso_y_licencia(self):
        self.assertEqual(self.client.post(reverse('rrhh_vacacion_registrar'), {'trabajador': self.trabajador.pk, 'desde': self.hoy.isoformat(), 'hasta': (self.hoy + timedelta(days=2)).isoformat(), 'observaciones': 'Descanso'}).status_code, 302)
        self.assertEqual(self.client.post(reverse('rrhh_permiso_registrar'), {'trabajador': self.trabajador.pk, 'tipo': 'Personal', 'desde': f'{self.hoy}T08:00', 'hasta': f'{self.hoy}T10:00', 'motivo': 'Trámite', 'estado': 'registrado', 'observaciones': ''}).status_code, 302)
        self.assertEqual(self.client.post(reverse('rrhh_licencia_registrar'), {'trabajador': self.trabajador.pk, 'desde': self.hoy.isoformat(), 'hasta': (self.hoy + timedelta(days=1)).isoformat(), 'referencia_administrativa': 'REF-1', 'estado': 'registrada'}).status_code, 302)
        self.assertEqual(VacacionLaboral.objects.count(), 1)
        self.assertEqual(PermisoLaboral.objects.count(), 1)
        self.assertEqual(LicenciaLaboral.objects.count(), 1)

    def test_detecta_periodos_incompatibles(self):
        VacacionLaboral.objects.create(trabajador=self.trabajador, desde=self.hoy, hasta=self.hoy + timedelta(days=2), responsable=self.rh)
        respuesta = self.client.post(reverse('rrhh_vacacion_registrar'), {'trabajador': self.trabajador.pk, 'desde': (self.hoy + timedelta(days=1)).isoformat(), 'hasta': (self.hoy + timedelta(days=3)).isoformat(), 'observaciones': ''})
        self.assertEqual(respuesta.status_code, 200)

    def test_licencia_no_exhibe_diagnostico(self):
        licencia = LicenciaLaboral.objects.create(trabajador=self.trabajador, desde=self.hoy, hasta=self.hoy, referencia_administrativa='REF-2', responsable=self.rh)
        self.assertFalse(hasattr(licencia, 'diagnostico'))

    def test_auditoria_obligatoria_y_rollback(self):
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('sensible')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('rrhh_horario_registrar'), self.horario_data(identificador='ROLLBACK'))
        self.assertFalse(HorarioLaboral.objects.filter(identificador='ROLLBACK').exists())
        self.assertFalse(HistorialJornadaLaboral.objects.filter(accion='crear_horario').exists())

    def test_historial_obligatorio_conserva_qr_y_produccion(self):
        qr = self.trabajador.qr_uuid
        self.client.post(reverse('rrhh_horario_registrar'), self.horario_data(identificador='H-AUDIT'))
        self.assertTrue(HistorialJornadaLaboral.objects.filter(accion='crear_horario').exists())
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.qr_uuid, qr)

    def test_usuario_no_autorizado_no_accede(self):
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(reverse('rrhh_jornadas_panel')).status_code, 403)
        self.assertEqual(self.client.post(reverse('rrhh_horario_registrar'), self.horario_data()).status_code, 403)

    def test_no_inicia_planilla_ni_modifica_asistencia_al_planificar(self):
        antes = Asistencia.objects.count()
        self.client.post(reverse('rrhh_horario_registrar'), self.horario_data(identificador='H-INDEPENDIENTE'))
        self.assertEqual(Asistencia.objects.count(), antes)
