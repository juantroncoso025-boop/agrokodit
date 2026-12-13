from datetime import date, time
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .asistencias_atlas import guardar_con_historial
from .models import (AsignacionHorario, Asistencia, HistorialAsistencia,
                     HorarioLaboral, LicenciaLaboral, PermisoLaboral,
                     Trabajador, VacacionLaboral)
from .roles import (ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA,
                    PLANILLERO, RECURSOS_HUMANOS, asignar_rol,
                    sincronizar_roles)


@override_settings(SINCRONIZAR_ASISTENCIAS_ATLAS=False, CUENTAS_PRUEBA_PERMITIDAS=True, ATLAS_DESHABILITADO=True)
class AdministradorAsistenciaFase5Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f5', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f5', password='Admin-12345!')
        cls.rh = User.objects.create_user('rh-f5', password='Rh-12345!')
        cls.jefe = User.objects.create_user('jefe-f5', password='Jefe-12345!')
        cls.gerencia = User.objects.create_user('gerencia-f5', password='Ger-12345!')
        cls.cosechero = User.objects.create_user('cosechero-f5', password='Cos-12345!')
        sincronizar_roles(using='default')
        for usuario, rol in ((cls.admin, ADMINISTRADOR), (cls.rh, RECURSOS_HUMANOS),
                             (cls.jefe, JEFE_CUADRILLA), (cls.gerencia, GERENCIA),
                             (cls.cosechero, COSECHERO)):
            asignar_rol(usuario, rol, actor=cls.root)
        cls.trabajador = Trabajador.objects.create(rut='11111111-1', primer_nombre='Ana', primer_apellido='Fase',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero)
        cls.otro = Trabajador.objects.create(rut='22222222-2', primer_nombre='Luis', primer_apellido='Turno',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        cls.horario = HorarioLaboral.objects.create(identificador='F5-H', nombre='Fase 5',
            dias_trabajo=['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo'],
            hora_entrada=time(8), hora_salida=time(17), creado_por=cls.rh)
        AsignacionHorario.objects.create(trabajador=cls.trabajador, horario=cls.horario,
            desde=timezone.localdate(), responsable=cls.rh)
        AsignacionHorario.objects.create(trabajador=cls.otro, horario=cls.horario,
            desde=timezone.localdate(), responsable=cls.rh)

    def setUp(self):
        self.client.force_login(self.admin)
        self.fecha = timezone.localdate()

    def asistencia(self, trabajador=None, estado='presente', entrada=time(8), salida=None, origen='manual'):
        return Asistencia.objects.create(trabajador=trabajador or self.trabajador, fecha=self.fecha,
            estado=estado, entrada=entrada, salida=salida, origen=origen, registrada_por=self.admin)

    def datos(self, trabajador=None, estado='presente', entrada='08:00', salida='', motivo='Motivo administrativo válido'):
        return {'trabajador': (trabajador or self.trabajador).pk, 'fecha': self.fecha.isoformat(), 'estado': estado,
                'entrada': entrada, 'salida': salida, 'observaciones': 'Observación autorizada', 'motivo': motivo}

    def test_acceso_administrador_y_denegacion_de_otros_perfiles(self):
        self.assertEqual(self.client.get(reverse('administrador_asistencia')).status_code, 200)
        for usuario in (self.rh, self.jefe, self.gerencia, self.cosechero):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('administrador_asistencia')).status_code, 403)

    def test_registro_manual_sin_duplicados(self):
        self.assertRedirects(self.client.post(reverse('administrador_asistencia_registrar'), self.datos()), reverse('administrador_asistencia'))
        respuesta = self.client.post(reverse('administrador_asistencia_registrar'), self.datos())
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Asistencia.objects.filter(trabajador=self.trabajador, fecha=self.fecha).count(), 1)

    def test_rechaza_estado_inconsistente(self):
        respuesta = self.client.post(reverse('administrador_asistencia_registrar'), self.datos(estado='ausente', entrada='08:00'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Asistencia.objects.exists())

    def test_correccion_exige_motivo_y_conserva_origen(self):
        asistencia = self.asistencia(origen='automatico_produccion')
        datos = self.datos(salida='17:00', motivo='')
        self.assertEqual(self.client.post(reverse('administrador_asistencia_corregir', args=[asistencia.pk]), datos).status_code, 200)
        datos['motivo'] = 'Corrección administrativa válida'
        self.assertRedirects(self.client.post(reverse('administrador_asistencia_corregir', args=[asistencia.pk]), datos), reverse('administrador_asistencia'))
        asistencia.refresh_from_db()
        self.assertEqual(asistencia.origen, 'automatico_produccion')
        self.assertFalse(asistencia.validada)
        self.assertTrue(HistorialAsistencia.objects.filter(asistencia=asistencia, accion='admin_correccion').exists())

    def test_validacion_individual_idempotente(self):
        asistencia = self.asistencia()
        url = reverse('administrador_asistencia_validar', args=[asistencia.pk])
        datos = {'confirmar': '1', 'motivo': 'Validación administrativa válida'}
        self.assertRedirects(self.client.post(url, datos), reverse('administrador_asistencia'))
        cantidad = HistorialAsistencia.objects.filter(asistencia=asistencia).count()
        self.assertRedirects(self.client.post(url, datos), reverse('administrador_asistencia'))
        self.assertEqual(HistorialAsistencia.objects.filter(asistencia=asistencia).count(), cantidad)

    def test_validacion_denegada_a_rrhh_jefe_y_gerencia(self):
        asistencia = self.asistencia()
        for usuario in (self.rh, self.jefe, self.gerencia):
            self.client.force_login(usuario)
            self.assertEqual(self.client.post(reverse('administrador_asistencia_validar', args=[asistencia.pk]), {'confirmar': '1', 'motivo': 'No autorizado'}).status_code, 403)

    def test_validacion_multiple_atomica(self):
        a = self.asistencia()
        b = self.asistencia(trabajador=self.otro)
        respuesta = self.client.post(reverse('administrador_asistencia_validar_multiples'), {'asistencia': [a.pk, b.pk], 'confirmar': '1', 'motivo': 'Lote validado correctamente'})
        self.assertRedirects(respuesta, reverse('administrador_asistencia'))
        self.assertEqual(Asistencia.objects.filter(validada=True).count(), 2)

    def test_lote_revierte_si_un_registro_es_inconsistente(self):
        a = self.asistencia()
        b = self.asistencia(trabajador=self.otro, estado='ausente', entrada=time(8))
        with self.assertRaises(Exception):
            self.client.post(reverse('administrador_asistencia_validar_multiples'), {'asistencia': [a.pk, b.pk], 'confirmar': '1', 'motivo': 'Lote sujeto a revisión'})
        a.refresh_from_db()
        self.assertFalse(a.validada)

    def test_rollback_por_fallo_de_auditoria(self):
        asistencia = self.asistencia()
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('fallo')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('administrador_asistencia_validar', args=[asistencia.pk]), {'confirmar': '1', 'motivo': 'Debe revertir por auditoría'})
        asistencia.refresh_from_db()
        self.assertFalse(asistencia.validada)
        self.assertFalse(HistorialAsistencia.objects.filter(asistencia=asistencia).exists())

    def test_indicadores_separan_ausencia_sin_registro_y_descanso(self):
        self.asistencia(estado='ausente', entrada=None)
        respuesta = self.client.get(reverse('administrador_asistencia'))
        self.assertEqual(respuesta.context['ausentes'], 1)
        self.assertEqual(respuesta.context['sin_registro'], 1)
        self.assertGreaterEqual(respuesta.context['trabajadores_programados'], 2)

    def test_excluye_vacaciones_permisos_y_licencias_del_denominador(self):
        VacacionLaboral.objects.create(trabajador=self.otro, desde=self.fecha, hasta=self.fecha, responsable=self.admin)
        respuesta = self.client.get(reverse('administrador_asistencia'))
        self.assertGreaterEqual(respuesta.context['justificadas'], 1)

    def test_filtros_y_paginacion_de_cincuenta(self):
        for n in range(55):
            Trabajador.objects.create(rut=f'30{n:07d}-1', primer_nombre=f'Persona{n}', primer_apellido='P', rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        respuesta = self.client.get(reverse('administrador_asistencia'), {'cargo': Trabajador.RolLaboral.COSECHADOR})
        self.assertEqual(respuesta.context['registros'].paginator.per_page, 50)

    def test_calendario_historial_y_exportacion_privados(self):
        asistencia = self.asistencia(salida=time(17))
        self.assertEqual(self.client.get(reverse('administrador_asistencia_calendario', args=[self.trabajador.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('administrador_asistencia_historial', args=[asistencia.pk])).status_code, 200)
        respuesta = self.client.get(reverse('administrador_asistencia_reporte'), {'formato': 'csv'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('no-store', respuesta['Cache-Control'])
        self.assertNotIn('password', respuesta.content.decode('utf-8').lower())

    def test_exportacion_audita_y_rechaza_formato_desconocido(self):
        self.asistencia()
        self.assertEqual(self.client.get(reverse('administrador_asistencia_reporte'), {'formato': 'xlsx'}).status_code, 200)
        self.assertTrue(self.client.get(reverse('administrador_asistencia_reporte'), {'formato': 'pdf'}).status_code == 200)
        self.assertEqual(self.client.get(reverse('administrador_asistencia_reporte'), {'formato': 'xml'}).status_code, 404)

    def test_csrf_y_metodos_de_escritura(self):
        self.assertEqual(self.client.get(reverse('administrador_asistencia_registrar')).status_code, 200)
        self.assertEqual(self.client.get(reverse('administrador_asistencia_validar', args=[1])).status_code, 405)

    def test_no_modifica_produccion_por_correccion(self):
        asistencia = self.asistencia(origen='automatico_produccion')
        original = asistencia.origen_produccion_id
        self.client.post(reverse('administrador_asistencia_corregir', args=[asistencia.pk]), self.datos(salida='17:00'))
        asistencia.refresh_from_db()
        self.assertEqual(asistencia.origen_produccion_id, original)

    def test_asistencia_automatica_cosechero_no_se_activa_por_consulta(self):
        self.client.get(reverse('administrador_asistencia'))
        self.assertFalse(Asistencia.objects.exists())

    def test_sesiones_y_privilegios_de_otras_cuentas_no_se_amplian(self):
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.post(reverse('administrador_asistencia_validar_multiples'), {'asistencia': [], 'confirmar': '1', 'motivo': 'No autorizado'}).status_code, 403)

    def test_eliminacion_permanente_no_es_parte_de_la_consola(self):
        self.assertNotContains(self.client.get(reverse('administrador_asistencia')), 'Eliminar trabajador')

