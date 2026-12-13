from datetime import time
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .auditoria import registrar_accion_segura
from .models import (AsignacionHorario, Asistencia, Cosecha, EntregaCapacho, Huerto, Cuadrilla,
                     HorarioLaboral, Planilla, Trabajador, VariedadManzana)
from .roles import ADMINISTRADOR, COSECHERO, GERENCIA, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
                   SINCRONIZAR_ASISTENCIAS_ATLAS=False, ALLOWED_HOSTS=['testserver'])
class GerenciaEtapa5Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-gerencia', password='Root-12345!')
        cls.gerencia = User.objects.create_user('gerencia-etapa5', password='Gerencia-12345!')
        cls.cosechero = User.objects.create_user('cosechero-etapa5', password='Cosechero-12345!')
        sincronizar_roles()
        asignar_rol(cls.gerencia, GERENCIA, actor=cls.root)
        asignar_rol(cls.cosechero, COSECHERO, actor=cls.root)
        cls.huerto = Huerto.objects.create(codigo='G5-H', nombre='Huerto Gerencia 5')
        cls.cuadrilla = Cuadrilla.objects.create(codigo='G5-C', nombre='Cuadrilla Gerencia 5', huerto=cls.huerto)
        cls.worker = Trabajador.objects.create(
            rut='12345678-5', primer_nombre='Ana', primer_apellido='Gerencia',
            rol_laboral=Trabajador.RolLaboral.COSECHADOR, usuario=cls.cosechero,
            huerto=cls.huerto, huerto_asignado=cls.huerto.nombre, cuadrilla=cls.cuadrilla,
        )
        cls.horario = HorarioLaboral.objects.create(
            identificador='G5-HORARIO', nombre='Jornada G5',
            dias_trabajo=['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo'],
            hora_entrada=time(8), hora_salida=time(16), creado_por=cls.root,
        )
        AsignacionHorario.objects.create(trabajador=cls.worker, horario=cls.horario,
                                         desde=timezone.localdate(), responsable=cls.root)
        cls.planillero = User.objects.create_user('planillero-gerencia', password='Plan-12345!')
        cls.planilla = Planilla.objects.create(fecha=timezone.localdate(), cuartel='Cuartel G5', huerto=cls.huerto.nombre, creada_por=cls.planillero)
        cls.planilla.trabajadores.add(cls.worker)
        cls.variedad = VariedadManzana.objects.create(nombre='Gala Gerencia 5', creada_por=cls.root)

    def setUp(self):
        self.client.force_login(self.gerencia)

    def _crear_produccion(self):
        cosecha = Cosecha.objects.create(
            trabajador=self.worker, planilla=self.planilla, kilos=Decimal('12.50'), bins=2,
            fruta='Manzana', variedad=self.variedad, registrada_por=self.planillero,
            actualizada_por=self.planillero, valor_produccion=Decimal('25000'),
        )
        EntregaCapacho.objects.create(trabajador=self.worker, planilla=self.planilla, cosecha=cosecha, cantidad=4, registrada_por=self.planillero)
        Asistencia.objects.create(trabajador=self.worker, fecha=self.planilla.fecha, estado='presente', entrada=time(8), salida=time(16), registrada_por=self.planillero)
        return cosecha

    def test_acceso_exclusivo_usuario_inactivo_y_url_directa(self):
        self.assertEqual(self.client.get(reverse('panel_gerencia')).status_code, 200)
        self.assertEqual(self.client.get(reverse('gerencia_reportes'), {'reporte': 'resumen'}).status_code, 200)
        self.client.force_login(self.cosechero)
        self.assertEqual(self.client.get(reverse('panel_gerencia')).status_code, 403)
        self.cosechero.is_active = False
        self.cosechero.save(update_fields=['is_active'])
        self.assertIn(self.client.get(reverse('gerencia_reportes')).status_code, (302, 403))

    def test_indicadores_reales_separan_unidades_y_decimal(self):
        self._crear_produccion()
        response = self.client.get(reverse('panel_gerencia'), {'periodo': 'personalizado', 'desde': str(self.planilla.fecha), 'hasta': str(self.planilla.fecha), 'huerto': self.huerto.pk})
        self.assertEqual(response.context['kilos'], Decimal('12.50'))
        self.assertEqual(response.context['bins'], 2)
        self.assertEqual(response.context['capachos'], 4)
        self.assertEqual(response.context['presentes'], 1)
        self.assertEqual(response.context['porcentaje_asistencia'], Decimal('100.00'))
        self.assertNotContains(response, 'Registrar')

    def test_filtro_invalido_no_consulta_y_no_hay_escrituras(self):
        antes = (Cosecha.objects.count(), Asistencia.objects.count(), EntregaCapacho.objects.count())
        self.assertEqual(self.client.get(reverse('panel_gerencia'), {'huerto': 'no-es-un-id'}).status_code, 404)
        self.client.get(reverse('panel_gerencia'))
        self.assertEqual(antes, (Cosecha.objects.count(), Asistencia.objects.count(), EntregaCapacho.objects.count()))

    def test_reportes_paginados_y_exportaciones_auditadas(self):
        self._crear_produccion()
        for formato in ('csv', 'xlsx', 'pdf'):
            response = self.client.get(reverse('gerencia_reportes'), {'reporte': 'produccion', 'formato': formato})
            self.assertEqual(response.status_code, 200)
            self.assertIn('no-store', response['Cache-Control'])
        self.assertTrue(self.client.get(reverse('gerencia_reportes'), {'reporte': 'produccion'}).context['filas'].paginator.count)

    def test_diez_modulos_de_consulta_tienen_ruta_y_mismo_filtro(self):
        nombres = ('resumen', 'trabajadores', 'asistencia', 'produccion', 'cosechas', 'estructura', 'planillas', 'inventario', 'precios', 'tareas', 'incidencias')
        for nombre in nombres:
            response = self.client.get(reverse('gerencia_reportes'), {'reporte': nombre, 'periodo': 'mes'})
            self.assertEqual(response.status_code, 200, nombre)
            self.assertEqual(response.context['datos']['desde'].day, 1)

    def test_fallo_de_auditoria_bloquea_entrega_y_no_habilita_escritura(self):
        with patch('pagina.gerencia.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                self.client.get(reverse('gerencia_reportes'), {'reporte': 'resumen', 'formato': 'csv'})
        self.assertEqual(self.client.post(reverse('panel_gerencia')).status_code, 405)

    def test_privacidad_y_grupos_multiples_no_elevan_privilegios(self):
        self.assertNotContains(self.client.get(reverse('panel_gerencia')), 'Remuneración')
        self.gerencia.groups.add(Group.objects.get(name=COSECHERO))
        self.assertEqual(self.client.get(reverse('panel_gerencia')).status_code, 403)

    def test_rutas_legacy_no_permiten_bypass_del_panel(self):
        self.assertRedirects(self.client.get(reverse('lista_modulo', args=['trabajadores'])), reverse('gerencia_reportes') + '?reporte=trabajadores')
        self.assertRedirects(self.client.get(reverse('reporte', args=['produccion'])), reverse('gerencia_reportes') + '?reporte=produccion')
        self.assertEqual(self.client.get(reverse('ganancias')).status_code, 403)

