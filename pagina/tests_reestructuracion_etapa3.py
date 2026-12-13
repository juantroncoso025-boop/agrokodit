import json
import uuid
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .acceso import registros_visibles, trabajadores_visibles
from .capachos import guardar_produccion
from .models import Asistencia, AuditoriaAccion, Cuadrilla, Cosecha, Huerto, IncidenciaLaboral, Planilla, TareaLaboral, Trabajador
from .qr_asistencia import codigo_trabajador
from .roles import (
    ADMINISTRADOR, COSECHERO, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS,
    asignar_rol, puede, sincronizar_roles,
)


@override_settings(
    DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
    SINCRONIZAR_ASISTENCIAS_ATLAS=False, ALLOWED_HOSTS=['testserver'],
)
class ReestructuracionEtapa3Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin-etapa3', password='Clave_7429')
        cls.cosechero = User.objects.create_user('12345678-5', password='Clave_7429')
        cls.planillero = User.objects.create_user('planillero-etapa3', password='Clave_7429')
        cls.rh = User.objects.create_user('rh-etapa3', password='Clave_7429')
        cls.jefe = User.objects.create_user('jefe-etapa3', password='Clave_7429')
        for usuario, rol in (
            (cls.cosechero, COSECHERO), (cls.planillero, PLANILLERO),
            (cls.rh, RECURSOS_HUMANOS), (cls.jefe, JEFE_CUADRILLA),
        ):
            asignar_rol(usuario, rol, actor=cls.admin)
        cls.huerto = Huerto.objects.create(codigo='NORTE-E3', nombre='Huerto Norte')
        cls.otro_huerto = Huerto.objects.create(codigo='SUR-E3', nombre='Huerto Sur')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='C-NORTE-E3', nombre='Cuadrilla Norte', huerto=cls.huerto, responsable=cls.jefe)
        cls.ajena = Cuadrilla.objects.create(codigo='C-SUR-E3', nombre='Cuadrilla Sur', huerto=cls.otro_huerto, responsable=cls.admin)
        cls.planillera_ficha = Trabajador.objects.create(
            rut='planillero-etapa3', primer_nombre='Ana', primer_apellido='Planillera',
            usuario=cls.planillero, rol_laboral=Trabajador.RolLaboral.PLANILLERO,
            huerto_asignado=cls.huerto.nombre,
        )
        cls.trabajador = Trabajador.objects.create(
            rut=cls.cosechero.username, primer_nombre='Juan', primer_apellido='Cosechero',
            usuario=cls.cosechero, rol_laboral=Trabajador.RolLaboral.COSECHADOR,
            huerto_asignado=cls.huerto.nombre, planillera=cls.planillero, cuadrilla=cls.cuadrilla,
        )
        cls.ajeno = Trabajador.objects.create(
            rut='22222222-2', primer_nombre='Luis', primer_apellido='Ajeno',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR,
            huerto_asignado=cls.otro_huerto.nombre, cuadrilla=cls.ajena,
        )
        sincronizar_roles()

    def setUp(self):
        self.planilla = Planilla.objects.create(
            fecha=timezone.localdate(), huerto=self.huerto.nombre,
            cuartel='Norte', creada_por=self.planillero,
        )
        self.planilla.trabajadores.add(self.trabajador)

    def test_cosechero_es_solo_consulta_personal_y_no_autoregistra(self):
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('asistencia_personal')).status_code, 200)
        self.assertEqual(self.client.get(reverse('historial_cosechas')).status_code, 200)
        self.assertEqual(self.client.get(reverse('escanear_capachos')).status_code, 403)
        self.assertFalse(puede(self.cosechero, 'pagina.add_asistencia'))
        self.assertFalse(puede(self.cosechero, 'pagina.registrar_capacho_qr'))
        self.assertNotIn(self.ajeno.rut, self.client.get(reverse('historial_cosechas')).content.decode())

    def test_planillera_solo_consulta_y_registra_su_padron_autorizado(self):
        visibles = trabajadores_visibles(self.planillero)
        self.assertIn(self.trabajador, visibles)
        self.assertNotIn(self.ajeno, visibles)
        Asistencia.objects.create(trabajador=self.trabajador, registrada_por=self.rh)
        self.assertIn(self.trabajador.pk, registros_visibles(self.planillero, Asistencia).values_list('trabajador', flat=True))
        self.assertTrue(puede(self.planillero, 'pagina.registrar_capacho_qr'))
        self.assertFalse(puede(self.planillero, 'pagina.validar_asistencia'))
        self.assertFalse(puede(self.planillero, 'pagina.gestionar_bodega'))
        self.assertFalse(puede(self.planillero, 'pagina.gestionar_tareas_laborales'))

    def test_rrhh_conserva_modulos_sin_validacion_produccion_ni_auditoria_global(self):
        self.assertTrue(puede(self.rh, 'pagina.gestionar_asignaciones'))
        self.assertTrue(puede(self.rh, 'pagina.gestionar_contratos'))
        self.assertTrue(puede(self.rh, 'pagina.gestionar_jornadas'))
        self.assertTrue(puede(self.rh, 'pagina.gestionar_documentacion'))
        for permiso in ('pagina.validar_asistencia', 'pagina.add_cosecha', 'pagina.gestionar_bodega', 'pagina.view_auditoriaaccion'):
            self.assertFalse(puede(self.rh, permiso), permiso)

    def test_jefe_consulta_y_gestiona_solo_su_cuadrilla(self):
        self.assertIn(self.trabajador, trabajadores_visibles(self.jefe))
        self.assertNotIn(self.ajeno, trabajadores_visibles(self.jefe))
        self.assertTrue(puede(self.jefe, 'pagina.gestionar_tareas_laborales'))
        self.assertTrue(puede(self.jefe, 'pagina.gestionar_incidencias_laborales'))
        self.assertFalse(puede(self.jefe, 'pagina.change_cosecha'))
        self.assertFalse(puede(self.jefe, 'pagina.validar_asistencia'))
        self.client.force_login(self.jefe)
        self.assertEqual(self.client.get(reverse('jefe_mi_cuadrilla')).status_code, 200)
        self.assertEqual(self.client.get(reverse('registrar_cosecha_planillero')).status_code, 403)

    def test_asistencia_automatica_ocurre_solo_despues_de_produccion_confirmada(self):
        self.assertFalse(Asistencia.objects.exists())
        guardar_produccion(
            self.planillero, self.trabajador, capachos=1, kilos=0, bins=0,
            registrada_en=timezone.now(), planilla=self.planilla, origen='lista',
        )
        asistencia = Asistencia.objects.get(trabajador=self.trabajador)
        self.assertEqual(asistencia.estado, 'presente')
        self.assertEqual(asistencia.origen, 'automatico_produccion')
        self.assertFalse(Asistencia.objects.filter(trabajador=self.planillera_ficha).exists())

    def test_inicio_sesion_identificacion_qr_y_apertura_planilla_no_marcan(self):
        self.client.login(username=self.planillero.username, password='Clave_7429')
        self.client.post(reverse('iniciar_jornada_planillero'))
        self.assertFalse(Asistencia.objects.exists())
        respuesta = self.client.post(reverse('identificar_capachos'), {'codigo': codigo_trabajador(self.trabajador)}, content_type='application/json')
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Asistencia.objects.exists())

    def test_jefe_tareas_incidencias_y_produccion_no_permiten_escritura_prohibida(self):
        self.client.force_login(self.jefe)
        for nombre in ('jefe_tareas', 'jefe_incidencias', 'jefe_reportes', 'jefe_historial'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)
        self.assertEqual(self.client.get(reverse('crear_modulo', args=['cosechas'])).status_code, 403)
        asistencia = Asistencia.objects.create(trabajador=self.trabajador, registrada_por=self.rh)
        self.assertEqual(self.client.get(reverse('validar_asistencia', args=[asistencia.pk])).status_code, 403)

    def test_rutas_antiguas_no_evaden_el_alcance_del_perfil(self):
        self.client.force_login(self.cosechero)
        for nombre in ('panel_planillero', 'panel_recursos_humanos', 'panel_jefe', 'panel_administrador'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 403)
        self.client.force_login(self.planillero)
        self.assertIn(self.client.get(reverse('panel_cosechero')).status_code, (302, 403))

    def test_grupos_permisos_directos_y_cargos_no_elevan_acceso(self):
        self.planillero.groups.add(Group.objects.get(name=COSECHERO))
        self.client.force_login(self.planillero)
        self.assertEqual(self.client.get(reverse('panel_planillero')).status_code, 403)
        self.planillero.groups.remove(Group.objects.get(name=COSECHERO))
        permiso = Permission.objects.get(content_type__app_label='pagina', codename='change_trabajador')
        self.planillero.user_permissions.add(permiso)
        self.assertFalse(puede(self.planillero, 'pagina.change_trabajador'))
        self.trabajador.rol_laboral = Trabajador.RolLaboral.ENCARGADO_PRODUCCION
        self.trabajador.save(update_fields=['rol_laboral'])
        self.assertFalse(puede(self.cosechero, 'pagina.add_cosecha'))

    def test_offline_idempotente_y_fallo_de_auditoria_revierte_flujo(self):
        self.client.force_login(self.planillero)
        solicitud = str(uuid.uuid4())
        datos = {'trabajador': self.trabajador.pk, 'planilla': self.planilla.pk, 'cantidad': '1', 'kilos': '0', 'bins': '0', 'registrada_en': timezone.now().isoformat()}
        cuerpo = {'id': solicitud, 'modulo': 'capachos', 'datos': datos}
        primera = self.client.post(reverse('sincronizar_offline'), json.dumps(cuerpo), content_type='application/json')
        segunda = self.client.post(reverse('sincronizar_offline'), json.dumps(cuerpo), content_type='application/json')
        self.assertEqual(primera.status_code, 201, primera.content)
        self.assertEqual(segunda.status_code, 200)
        self.assertEqual(Cosecha.objects.count(), 0)
        with patch('pagina.auditoria.registrar_accion', side_effect=RuntimeError('fallo')):
            with self.assertRaises(RuntimeError):
                guardar_produccion(self.planillero, self.trabajador, capachos=1, kilos=0, bins=0,
                                   registrada_en=timezone.now(), planilla=self.planilla, origen='lista')
        self.assertEqual(Asistencia.objects.count(), 2)
