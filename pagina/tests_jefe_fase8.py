from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Cuadrilla, HistorialAsignacion, Huerto, Trabajador
from .roles import JEFE_CUADRILLA, SUPERVISOR, sincronizar_roles


class JefeFase8Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()
        cls.jefe = User.objects.create_user('jefe-f8', password='Prueba_7429')
        cls.jefe.groups.add(Group.objects.get(name=JEFE_CUADRILLA))
        cls.otro = User.objects.create_user('supervisor-f8', password='Prueba_7429')
        cls.otro.groups.add(Group.objects.get(name=SUPERVISOR))
        cls.huerto = Huerto.objects.create(codigo='F8', nombre='Huerto F8')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F8-A', nombre='Cuadrilla F8', huerto=cls.huerto, responsable=cls.jefe)
        cls.admin = User.objects.create_superuser('admin-f8', password='Prueba_7429')
        cls.trabajador = Trabajador.objects.create(rut='80-5', primer_nombre='Ana', primer_apellido='Fase', cuadrilla=cls.cuadrilla, huerto=cls.huerto)
        HistorialAsignacion.objects.create(trabajador=cls.trabajador, usuario_responsable=cls.admin,
                                           fecha=timezone.now() - timedelta(days=2), asignacion_nueva={'cuadrilla': cls.cuadrilla.pk})

    def setUp(self):
        self.client.force_login(self.jefe)

    def test_acceso_y_denegacion(self):
        self.assertEqual(self.client.get(reverse('jefe_reportes')).status_code, 200)
        self.assertEqual(self.client.get(reverse('jefe_historial')).status_code, 200)
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(reverse('jefe_reportes')).status_code, 403)

    def test_doce_reportes_solo_lectura_y_paginacion(self):
        tipos = ('trabajadores', 'asistencia', 'ausencias', 'retrasos', 'produccion', 'rendimiento', 'tareas',
                 'cumplimiento', 'incidencias', 'resolucion_incidencias', 'resumen_cuadrillas', 'mi_asistencia')
        for tipo in tipos:
            respuesta = self.client.get(reverse('jefe_reportes'), {'tipo': tipo})
            self.assertEqual(respuesta.status_code, 200, tipo)
            self.assertEqual(respuesta.context['pagina'].paginator.per_page, 50)
        for metodo in ('post', 'put', 'patch', 'delete'):
            self.assertEqual(getattr(self.client, metodo)(reverse('jefe_reportes')).status_code, 405)

    def test_identificadores_y_privacidad_exportacion(self):
        self.assertEqual(self.client.get(reverse('jefe_reportes'), {'trabajador': 999999}).status_code, 200)
        for formato in ('csv', 'xlsx', 'pdf'):
            respuesta = self.client.get(reverse('jefe_reportes'), {'tipo': 'produccion', 'formato': formato})
            self.assertEqual(respuesta.status_code, 200)
            self.assertNotIn(b'tarifa', respuesta.content.lower())
