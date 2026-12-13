from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Asistencia, Cosecha, Cuadrilla, EntregaCapacho, HistorialCosecha, Huerto, Planilla, Trabajador, VariedadManzana
from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, JEFE_CUADRILLA, PLANILLERO, RECURSOS_HUMANOS, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorCosechasFase6Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f6', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f6', password='Admin-12345!')
        cls.planillero = User.objects.create_user('planillero-f6', password='Plan-12345!')
        cls.cosechero = User.objects.create_user('cosechero-f6', password='Cos-12345!')
        cls.rh = User.objects.create_user('rh-f6', password='Rh-12345!')
        cls.jefe = User.objects.create_user('jefe-f6', password='Jefe-12345!')
        cls.gerencia = User.objects.create_user('gerencia-f6', password='Ger-12345!')
        sincronizar_roles(using='default')
        for user, role in ((cls.admin, ADMINISTRADOR), (cls.planillero, PLANILLERO), (cls.cosechero, COSECHERO),
                           (cls.rh, RECURSOS_HUMANOS), (cls.jefe, JEFE_CUADRILLA), (cls.gerencia, GERENCIA)):
            asignar_rol(user, role, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='F6-H', nombre='Huerto Fase 6')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='F6-C', nombre='Cuadrilla Fase 6', huerto=cls.huerto, responsable=cls.jefe)
        cls.worker = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Cosecha',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero, huerto=cls.huerto,
            huerto_asignado=cls.huerto.nombre, cuadrilla=cls.cuadrilla, planillera=cls.planillero)
        cls.planilla = Planilla.objects.create(fecha=timezone.localdate(), cuartel='Cuartel F6', huerto=cls.huerto.nombre, creada_por=cls.planillero)
        cls.planilla.trabajadores.add(cls.worker)
        cls.variety = VariedadManzana.objects.create(nombre='Gala F6', creada_por=cls.admin)

    def setUp(self):
        self.client.force_login(self.admin)

    def cosecha(self, **kwargs):
        values = dict(trabajador=self.worker, planilla=self.planilla, cajas=1, bins=2, kilos=Decimal('12.50'),
                      fruta='Manzana', variedad=self.variety, registrada_por=self.planillero, actualizada_por=self.planillero)
        values.update(kwargs)
        return Cosecha.objects.create(**values)

    def post_data(self, **kwargs):
        data = dict(trabajador=self.worker.pk, planilla=self.planilla.pk, predio='Predio F6', huerto=self.huerto.nombre,
                    variedad=self.variety.pk, fruta='Gala F6', cajas='1', bins='2', kilos='12.50', unidad_pago='kilos',
                    observaciones='Registro administrativo', motivo='Motivo administrativo válido', confirmar='on')
        data.update(kwargs)
        return data

    def test_acceso_exclusivo_y_rutas_de_consulta(self):
        self.assertEqual(self.client.get(reverse('administrador_cosechas')).status_code, 200)
        self.assertEqual(self.client.get(reverse('administrador_cosecha_variedades')).status_code, 200)
        for user in (self.planillero, self.cosechero, self.rh, self.jefe, self.gerencia):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('administrador_cosechas')).status_code, 403)

    def test_indicadores_no_mezclan_capachos_con_produccion(self):
        cosecha = self.cosecha()
        EntregaCapacho.objects.create(trabajador=self.worker, planilla=self.planilla, cosecha=cosecha, cantidad=4, registrada_por=self.planillero)
        self.client.force_login(self.admin)
        response = self.client.get(reverse('administrador_cosechas'))
        self.assertEqual(response.context['capachos_total'], 4)
        self.assertEqual(response.context['kilos_total'], Decimal('12.50'))
        self.assertEqual(response.context['bins_total'], 2)

    def test_filtros_y_paginacion_de_cincuenta(self):
        for n in range(55):
            Cosecha.objects.create(trabajador=self.worker, planilla=self.planilla, cajas=1, bins=0, kilos=Decimal('1.25'), fruta=f'Manzana {n}', registrada_por=self.planillero, actualizada_por=self.planillero)
        response = self.client.get(reverse('administrador_cosechas'), {'rut': self.worker.rut, 'huerto': self.huerto.nombre})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['pagina'].paginator.per_page, 50)
        self.assertEqual(len(response.context['pagina'].object_list), 50)

    def test_registro_administrativo_usa_cosecha_y_no_activa_asistencia(self):
        response = self.client.post(reverse('administrador_cosecha_registrar'), self.post_data())
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Cosecha.objects.filter(registrada_por=self.admin, trabajador=self.worker).exists())
        self.assertFalse(Asistencia.objects.filter(trabajador=self.worker, fecha=timezone.localdate()).exists())

    def test_rechaza_trabajador_inactivo_y_cantidad_invalida(self):
        self.worker.activo = False
        self.worker.save(update_fields=['activo'])
        self.assertEqual(self.client.post(reverse('administrador_cosecha_registrar'), self.post_data()).status_code, 200)
        self.worker.activo = True
        self.worker.save(update_fields=['activo'])
        response = self.client.post(reverse('administrador_cosecha_registrar'), self.post_data(kilos='-1'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Cosecha.objects.filter(registrada_por=self.admin).exists())

    def test_planilla_cerrada_no_admite_registro_ni_correccion(self):
        cosecha = self.cosecha()
        self.planilla.cerrada = True
        self.planilla.save(update_fields=['cerrada'])
        self.assertEqual(self.client.post(reverse('administrador_cosecha_registrar'), self.post_data()).status_code, 200)
        self.assertEqual(self.client.post(reverse('administrador_cosecha_corregir', args=[cosecha.pk]), self.post_data(kilos='14.00')).status_code, 403)

    def test_correccion_con_motivo_conserva_precio_historico_y_audita(self):
        cosecha = self.cosecha(precio_kilo_produccion=Decimal('99.90'))
        response = self.client.post(reverse('administrador_cosecha_corregir', args=[cosecha.pk]), self.post_data(kilos='14.75'))
        self.assertEqual(response.status_code, 302)
        cosecha.refresh_from_db()
        self.assertEqual(cosecha.kilos, Decimal('14.75'))
        self.assertEqual(cosecha.precio_kilo_produccion, Decimal('99.90'))
        self.assertTrue(HistorialCosecha.objects.filter(cosecha=cosecha, accion='admin_corregir_cosecha').exists())

    def test_fallo_de_auditoria_revierte_registro(self):
        with patch('pagina.administrador_cosechas.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('administrador_cosecha_registrar'), self.post_data())
        self.assertFalse(Cosecha.objects.filter(registrada_por=self.admin).exists())

    def test_exportacion_privada_y_sin_precios(self):
        self.cosecha()
        response = self.client.get(reverse('administrador_cosecha_reporte'), {'formato': 'csv'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertNotIn('precio', response.content.decode('utf-8').lower())

    def test_capachos_solo_consulta_y_no_hay_eliminacion(self):
        response = self.client.get(reverse('administrador_cosechas'))
        self.assertNotContains(response, 'Registrar capacho')
        self.assertNotContains(response, 'Eliminar')

    def test_no_modifica_qr_offline_o_reglas_automaticas_por_consulta(self):
        self.client.get(reverse('administrador_cosechas'))
        self.assertFalse(Asistencia.objects.exists())
        self.assertEqual(self.client.get(reverse('administrador_cosecha_detalle', args=[self.cosecha().pk])).status_code, 200)
