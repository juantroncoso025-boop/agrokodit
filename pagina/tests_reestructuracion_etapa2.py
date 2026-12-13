from django.contrib.auth.models import Group, Permission, User
from django.test import TestCase, override_settings
from django.urls import reverse

from .roles import (
    ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA, PLANILLERO,
    RECURSOS_HUMANOS, PERFILES_DEFINITIVOS, ROLES_ANTIGUOS, obtener_rol,
    panel_de_rol, puede, sincronizar_roles,
)


@override_settings(
    DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
    SINCRONIZAR_ASISTENCIAS_ATLAS=False, ALLOWED_HOSTS=['testserver'],
)
class ReestructuracionEtapa2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()

    def usuario_con_rol(self, rol, *, activo=True):
        usuario = User.objects.create_user(f'{rol.lower().replace(" ", "-")}-{User.objects.count()}', password='Clave_segura_123')
        usuario.is_active = activo
        usuario.save(update_fields=['is_active'])
        usuario.groups.add(Group.objects.get(name=rol))
        return usuario

    def test_registro_central_contiene_seis_perfiles_y_compatibilidad_explicita(self):
        self.assertEqual(
            PERFILES_DEFINITIVOS,
            (COSECHERO, PLANILLERO, RECURSOS_HUMANOS, JEFE_CUADRILLA, ADMINISTRADOR, GERENCIA),
        )
        self.assertEqual(len(PERFILES_DEFINITIVOS), 6)
        self.assertEqual(len(ROLES_ANTIGUOS), 7)
        for rol in (*PERFILES_DEFINITIVOS, *ROLES_ANTIGUOS):
            self.assertTrue(Group.objects.filter(name=rol).exists())

    def test_panel_centralizado_y_rutas_directas(self):
        gerente = self.usuario_con_rol(GERENCIA)
        self.assertEqual(panel_de_rol(GERENCIA), 'panel_gerencia')
        self.client.force_login(gerente)
        respuesta = self.client.get(reverse('panel'))
        self.assertRedirects(respuesta, reverse('panel_gerencia'))
        self.assertEqual(self.client.get(reverse('panel_gerencia')).status_code, 200)
        self.assertEqual(self.client.get(reverse('panel_administrador')).status_code, 403)

    def test_menus_y_permisos_de_gerencia_son_solo_consulta(self):
        gerente = self.usuario_con_rol(GERENCIA)
        self.assertTrue(puede(gerente, 'pagina.view_trabajador'))
        self.assertTrue(puede(gerente, 'pagina.reporte_produccion'))
        self.assertFalse(puede(gerente, 'pagina.add_cosecha'))
        self.assertFalse(puede(gerente, 'pagina.change_cosecha'))
        self.assertFalse(puede(gerente, 'pagina.delete_cosecha'))
        self.client.force_login(gerente)
        panel = self.client.get(reverse('panel_gerencia'))
        self.assertContains(panel, 'Reportes')
        self.assertNotContains(panel, 'Registrar')

    def test_restricciones_de_los_cuatro_perfiles_se_conservan(self):
        cosechero = self.usuario_con_rol(COSECHERO)
        rrhh = self.usuario_con_rol(RECURSOS_HUMANOS)
        jefe = self.usuario_con_rol(JEFE_CUADRILLA)
        planillera = self.usuario_con_rol(PLANILLERO)
        self.assertFalse(puede(cosechero, 'pagina.add_cosecha'))
        self.assertFalse(puede(cosechero, 'pagina.registrar_capacho_qr'))
        self.assertFalse(puede(rrhh, 'pagina.validar_asistencia'))
        self.assertFalse(puede(jefe, 'pagina.change_cosecha'))
        self.assertTrue(puede(planillera, 'pagina.registrar_capacho_qr'))

    def test_grupos_multiples_y_permiso_directo_incompatible_no_elevan_privilegios(self):
        gerente = self.usuario_con_rol(GERENCIA)
        cosechero = Group.objects.get(name=COSECHERO)
        gerente.groups.add(cosechero)
        self.assertEqual(obtener_rol(gerente), 'Sin rol')
        self.assertFalse(puede(gerente, 'pagina.view_trabajador'))
        gerente.groups.remove(cosechero)
        permiso = Permission.objects.get(content_type__app_label='pagina', codename='add_cosecha')
        gerente.user_permissions.add(permiso)
        self.assertEqual(obtener_rol(gerente), GERENCIA)
        self.assertFalse(puede(gerente, 'pagina.add_cosecha'))

    def test_cuenta_inactiva_y_cambio_de_rol_no_conservan_acceso(self):
        gerente = self.usuario_con_rol(GERENCIA)
        self.client.force_login(gerente)
        self.assertEqual(self.client.get(reverse('panel_gerencia')).status_code, 200)
        gerente.groups.remove(Group.objects.get(name=GERENCIA))
        gerente.groups.add(Group.objects.get(name=COSECHERO))
        gerente.refresh_from_db()
        self.assertEqual(self.client.get(reverse('panel_gerencia')).status_code, 403)
        self.assertEqual(self.client.get(reverse('panel')).url, reverse('panel_cosechero'))
        gerente.is_active = False
        gerente.save(update_fields=['is_active'])
        self.assertEqual(self.client.get(reverse('panel')).status_code, 302)

    def test_rutas_protegidas_y_servicios_protegidos_conservan_sus_nombres(self):
        gerente = self.usuario_con_rol(GERENCIA)
        self.client.force_login(gerente)
        self.assertEqual(self.client.get(reverse('resumen_planillera')).status_code, 403)
        self.assertEqual(reverse('sincronizar_offline'), '/api/offline/sincronizar/')
        self.assertEqual(reverse('imagen_qr_trabajador', args=[1]), '/trabajadores/1/qr.svg')
