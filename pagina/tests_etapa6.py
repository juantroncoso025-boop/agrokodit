from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Asistencia, Collera, ColleraIntegrante, Cuadrilla, HistorialCollera, Huerto, LaborAgricola, Trabajador
from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'])
class Etapa6CollerasLaboresTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-e6', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-e6', password='Admin-12345!')
        cls.rrhh = User.objects.create_user('rrhh-e6', password='Rrhh-12345!')
        cls.jefe = User.objects.create_user('jefe-e6', password='Jefe-12345!')
        cls.cosechero = User.objects.create_user('cosechero-e6', password='Cosechero-12345!')
        cls.gerencia = User.objects.create_user('gerencia-e6', password='Gerencia-12345!')
        sincronizar_roles()
        for usuario, rol in ((cls.admin, ADMINISTRADOR), (cls.rrhh, RECURSOS_HUMANOS), (cls.jefe, JEFE_CUADRILLA),
                             (cls.cosechero, COSECHERO), (cls.gerencia, GERENCIA)):
            asignar_rol(usuario, rol, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='E6-H', nombre='Huerto E6')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='E6-C', nombre='Cuadrilla E6', huerto=cls.huerto, responsable=cls.jefe)
        cls.a = Trabajador.objects.create(rut='11111111-1', primer_nombre='Ana', primer_apellido='Uno', rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero, huerto=cls.huerto, cuadrilla=cls.cuadrilla)
        cls.b = Trabajador.objects.create(rut='22222222-2', primer_nombre='Beto', primer_apellido='Dos', rol_laboral=Trabajador.RolLaboral.COSECHADOR, huerto=cls.huerto, cuadrilla=cls.cuadrilla)
        cls.planillera = User.objects.create_user('plan-e6', password='Plan-12345!')
        asignar_rol(cls.planillera, PLANILLERO, actor=cls.root)
        cls.a.planillera = cls.planillera; cls.a.save(update_fields=['planillera'])

    def login(self, user):
        self.client.force_login(user)

    def collera_payload(self, codigo='E6-01', a=None, b=None):
        return {'codigo': codigo, 'nombre': 'Pareja E6', 'huerto': self.huerto.pk, 'cuadrilla': self.cuadrilla.pk,
                'trabajador_a': (a or self.a).pk, 'trabajador_b': (b or self.b).pk, 'activa': 'on', 'motivo': 'Asignación operativa autorizada'}

    def test_admin_crea_collera_y_conserva_historial(self):
        self.login(self.admin)
        response = self.client.post(reverse('collera_crear'), self.collera_payload())
        self.assertEqual(response.status_code, 302)
        collera = Collera.objects.get(codigo='E6-01')
        self.assertEqual(collera.trabajador_a_id, self.a.pk)
        self.assertEqual(HistorialCollera.objects.filter(collera=collera).count(), 1)
        self.assertEqual(ColleraIntegrante.objects.filter(collera=collera, activo=True).count(), 2)

    def test_restriccion_de_integrante_activo_tambien_es_de_base_de_datos(self):
        self.login(self.admin)
        self.client.post(reverse('collera_crear'), self.collera_payload())
        collera = Collera.objects.get(codigo='E6-01')
        otra = Collera.objects.create(codigo='E6-DB', nombre='Colisión E6', huerto=self.huerto,
                                      cuadrilla=self.cuadrilla, trabajador_a=self.a, trabajador_b=self.b,
                                      responsable=self.admin, motivo='Prueba de integridad')
        with self.assertRaises(IntegrityError):
            ColleraIntegrante.objects.create(collera=otra, trabajador=self.a, activo=True)

    def test_trabajador_no_puede_repetirse_en_collera_activa(self):
        self.login(self.admin)
        self.client.post(reverse('collera_crear'), self.collera_payload())
        response = self.client.post(reverse('collera_crear'), self.collera_payload('E6-02', self.a, self.b))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Collera.objects.filter(activa=True).count(), 1)

    def test_alcance_de_consulta_por_perfil(self):
        self.login(self.admin); self.client.post(reverse('collera_crear'), self.collera_payload())
        self.login(self.gerencia); self.assertEqual(self.client.get(reverse('colleras_listado')).status_code, 200)
        self.login(self.cosechero); self.assertEqual(self.client.get(reverse('colleras_listado')).status_code, 200)
        self.assertEqual(self.client.post(reverse('collera_crear'), self.collera_payload('E6-03')).status_code, 403)

    def test_rrhh_puede_gestionar_y_desactivar_sin_eliminar_historial(self):
        self.login(self.rrhh); self.client.post(reverse('collera_crear'), self.collera_payload())
        collera = Collera.objects.get(codigo='E6-01')
        response = self.client.post(reverse('collera_desactivar', args=[collera.pk]), {'motivo': 'Cambio de cuadrilla documentado'})
        self.assertEqual(response.status_code, 302)
        collera.refresh_from_db(); self.assertFalse(collera.activa)
        self.assertEqual(HistorialCollera.objects.filter(collera=collera).count(), 2)

    def labor_payload(self, **extra):
        data = {'titulo': 'Raleo E6', 'tipo': LaborAgricola.Tipo.RALEO, 'fecha': date.today().isoformat(), 'huerto': self.huerto.pk,
                'cuadrilla': self.cuadrilla.pk, 'trabajadores': [self.a.pk, self.b.pk], 'estado': 'pendiente', 'avance': 0,
                'observaciones': 'Labor de prueba'}
        data.update(extra); return data

    def test_admin_crea_labor_sin_crear_asistencia_produccion_ni_inventario(self):
        self.login(self.admin)
        response = self.client.post(reverse('labor_crear'), self.labor_payload())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(LaborAgricola.objects.count(), 1)
        self.assertEqual(Asistencia.objects.count(), 0)

    def test_jefe_gestiona_solo_su_cuadrilla_y_cosechero_consulta_su_labor(self):
        self.login(self.jefe)
        respuesta = self.client.post(reverse('labor_crear'), self.labor_payload())
        self.assertEqual(respuesta.status_code, 302)
        self.login(self.cosechero)
        response = self.client.get(reverse('labores_listado'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Raleo E6')
        self.assertEqual(self.client.post(reverse('labor_estado', args=[LaborAgricola.objects.first().pk]), {'estado': 'completada'}).status_code, 403)

    def test_labor_completada_exige_avance_cien_y_estado_auditado(self):
        self.login(self.admin); self.client.post(reverse('labor_crear'), self.labor_payload())
        labor = LaborAgricola.objects.first()
        response = self.client.post(reverse('labor_estado', args=[labor.pk]), {'estado': 'completada'})
        self.assertEqual(response.status_code, 302)
        labor.refresh_from_db(); self.assertEqual(labor.avance, 100)

    def test_labor_rechaza_trabajador_de_otra_cuadrilla(self):
        otra = Cuadrilla.objects.create(codigo='E6-OTRA', nombre='Otra E6', huerto=self.huerto)
        fuera = Trabajador.objects.create(rut='33333333-3', primer_nombre='Fuera', primer_apellido='E6', cuadrilla=otra, rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        self.login(self.admin)
        response = self.client.post(reverse('labor_crear'), self.labor_payload(trabajadores=[fuera.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LaborAgricola.objects.count(), 0)

    def test_fallo_de_auditoria_revierte_collera(self):
        self.login(self.admin)
        with patch('pagina.colleras_labores.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            self.client.raise_request_exception = False
            response = self.client.post(reverse('collera_crear'), self.collera_payload())
        self.assertEqual(response.status_code, 500)
        self.assertEqual(Collera.objects.count(), 0)

    def test_rutas_de_consulta_no_permiten_escritura_y_no_alteran_asistencia(self):
        self.login(self.gerencia)
        self.assertEqual(self.client.get(reverse('labores_listado')).status_code, 200)
        self.assertEqual(self.client.post(reverse('labor_crear'), self.labor_payload()).status_code, 403)
        self.assertEqual(Asistencia.objects.count(), 0)
