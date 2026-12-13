from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import AuditoriaAccion, Cosecha, Cuadrilla, Planilla, Trabajador
from .roles import (ADMINISTRADOR, ENCARGADO_PRODUCCION, JEFE_CUADRILLA,
                    OPERARIO_AGRICOLA, asignar_rol, sincronizar_roles)


class RolesAccesoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()
        cls.admin = User.objects.create_user('admin-rol')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=User.objects.create_superuser('root-rol'))
        cls.produccion = User.objects.create_user('produccion-rol')
        cls.jefe = User.objects.create_user('jefe-rol')
        cls.operario = User.objects.create_user('operario-rol')
        asignar_rol(cls.produccion, ENCARGADO_PRODUCCION, actor=cls.admin)
        asignar_rol(cls.jefe, JEFE_CUADRILLA, actor=cls.admin)
        asignar_rol(cls.operario, OPERARIO_AGRICOLA, actor=cls.admin)
        cls.worker = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Ana', primer_apellido='Pérez',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=None,
            supervisor=cls.jefe, huerto_asignado='Huerto Norte',
        )
        cls.operario_ficha = Trabajador.objects.create(
            rut='98765432-1', primer_nombre='Luis', primer_apellido='Rojas',
            rol_laboral=Trabajador.RolLaboral.OPERARIO_AGRICOLA, usuario=cls.operario,
            huerto_asignado='Huerto Sur',
        )

    def test_roles_nuevos_tienen_panel_y_restriccion_de_registro(self):
        self.client.force_login(self.produccion)
        self.assertEqual(self.client.get(reverse('panel')).status_code, 302)
        self.assertEqual(self.client.get(reverse('panel_gestion')).status_code, 200)
        self.assertEqual(self.client.get(reverse('registrar_cosecha_planillero')).status_code, 403)

    def test_jefe_y_operario_reciben_alcance_asignado(self):
        self.client.force_login(self.jefe)
        url = reverse('lista_modulo', args=['trabajadores'])
        self.assertNotContains(self.client.get(url), self.worker.nombre_completo)
        self.worker.cuadrilla = Cuadrilla.objects.create(codigo='N', nombre='Norte', responsable=self.jefe)
        self.worker.save(update_fields=['cuadrilla'])
        self.assertContains(self.client.get(url), self.worker.nombre_completo)
        self.client.force_login(self.operario)
        self.assertEqual(self.client.get(reverse('asistencia_personal')).status_code, 200)
        self.assertEqual(list(self.client.get(reverse('lista_modulo', args=['cosechas'])).context['pagina'].object_list), [])

    def test_auditoria_conserva_rol_historico_y_no_escribe_asistencia(self):
        cambios = AuditoriaAccion.objects.filter(accion='asignar_rol')
        self.assertTrue(cambios.filter(usuario=self.admin, rol=ADMINISTRADOR).exists())
        self.assertFalse(AuditoriaAccion.objects.filter(modulo='asistencia').exists())
