"""Integración de recepción, producción, finanzas, planillas y exportaciones."""
import json
import uuid
from datetime import time, timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from pypdf import PdfReader

from .cosechas import guardar_con_historial
from .finanzas import guardar_movimiento, resumen_financiero
from .models import Asistencia, Cosecha, MovimientoFinanciero, Planilla, RecepcionBodega, Trabajador, VariedadManzana
from .recepciones import guardar_producto
from .roles import ADMINISTRADOR, COSECHERO, ENCARGADO_BODEGA, PLANILLERO, RECURSOS_HUMANOS, SUPERVISOR, asignar_rol


class IntegracionOficialTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='Prueba_7429')
        cls.usuarios = {}
        for indice, rol in enumerate((ADMINISTRADOR, SUPERVISOR, COSECHERO, PLANILLERO, RECURSOS_HUMANOS)):
            u = User.objects.create_user(f'cuenta{indice}')
            asignar_rol(u, rol, actor=cls.admin)
            cls.usuarios[rol] = u
        cls.bodeguero = User.objects.create_user('88888888-8')
        asignar_rol(cls.bodeguero, ENCARGADO_BODEGA, actor=cls.admin)
        Trabajador.objects.create(rut=cls.bodeguero.username, primer_nombre='Encargado', primer_apellido='Bodega',
                                  rol_laboral='encargado_bodega', usuario=cls.bodeguero)
        cls.persona = Trabajador.objects.create(rut='11111111-1', primer_nombre='Ana', primer_apellido='Pérez',
            usuario=cls.usuarios[COSECHERO], supervisor=cls.usuarios[SUPERVISOR], rol_laboral='cosechador')
        cls.ajena = Trabajador.objects.create(rut='12345678-5', primer_nombre='Persona', primer_apellido='Ajena')
        cls.variedad = VariedadManzana.objects.first()
        cls.planilla = Planilla.objects.create(cuartel='Norte', creada_por=cls.admin)
        cls.cosecha = Cosecha.objects.create(trabajador=cls.persona, planilla=cls.planilla, kilos=100,
            variedad=cls.variedad, fruta=cls.variedad.nombre, predio='Fundo', huerto='Manzanos',
            tarifa=20, precio_kilo_produccion=350, valor_produccion=35000,
            registrada_por=cls.admin, actualizada_por=cls.admin)

    def recepcion(self, kilos='40', **cambios):
        return {'solicitud': uuid.uuid4(), 'cosecha': self.cosecha, 'ubicacion': 'Bodega norte',
                'kilos': Decimal(kilos), 'cajas': 0, 'calidad': 'primera', 'estado': 'recibido',
                'observaciones': '', **cambios}

    def movimiento(self, tipo='venta', monto='50000', **cambios):
        return {'solicitud': uuid.uuid4(), 'tipo': tipo, 'fecha': timezone.localdate(),
                'concepto': 'Movimiento controlado', 'monto': Decimal(monto), 'variedad': self.variedad,
                'predio': 'Fundo', 'huerto': 'Manzanos', 'cuartel': 'Norte', 'observaciones': '', **cambios}

    def test_recepcion_parcial_conserva_origen_e_idempotencia(self):
        datos = self.recepcion()
        primera = guardar_producto(self.bodeguero, datos)
        self.assertEqual(guardar_producto(self.bodeguero, datos).pk, primera.pk)
        self.assertEqual(RecepcionBodega.objects.count(), 1)
        self.assertEqual((primera.trabajador, primera.variedad, primera.predio, primera.huerto, primera.cuartel),
                         (self.persona, self.variedad, 'Fundo', 'Manzanos', 'Norte'))
        self.assertEqual(primera.responsable, self.bodeguero)
        self.assertIsNotNone(primera.fecha)
        with self.assertRaises(ValidationError):
            guardar_producto(self.bodeguero, {**datos, 'kilos': Decimal('41')})

    def test_recepcion_limite_exacto_y_exceso_no_duplica_kilos(self):
        guardar_producto(self.admin, self.recepcion('40'))
        with self.assertRaises(ValidationError):
            guardar_producto(self.admin, self.recepcion('61'))
        guardar_producto(self.admin, self.recepcion('60'))
        with self.assertRaises(ValidationError):
            guardar_producto(self.admin, self.recepcion('0.01'))
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('historial_cosechas'))
        self.assertEqual(respuesta.context['total_kilos'], Decimal('100'))
        self.assertEqual(respuesta.context['kilos_recibidos'], Decimal('100'))
        self.assertEqual(respuesta.context['kilos_pendientes'], Decimal('0'))

    def test_recepcion_via_formulario_no_permite_suplantar_responsable(self):
        self.client.force_login(self.bodeguero)
        datos = self.recepcion()
        datos.update(cosecha=str(self.cosecha.pk), trabajador=str(self.ajena.pk), responsable=str(self.admin.pk))
        respuesta = self.client.post(reverse('recepcion_producto'), datos)
        self.assertEqual(respuesta.status_code, 302, respuesta.content)
        r = RecepcionBodega.objects.get()
        self.assertEqual(r.trabajador, self.persona)
        self.assertEqual(r.responsable, self.bodeguero)

    def test_recepcion_exige_permiso_y_csrf(self):
        self.assertEqual(self.client.get(reverse('recepcion_producto')).status_code, 302)
        for rol, u in self.usuarios.items():
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse('recepcion_producto')).status_code, 200 if rol == ADMINISTRADOR else 403)
        with self.assertRaises(PermissionDenied):
            guardar_producto(self.usuarios[COSECHERO], self.recepcion())
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        self.assertEqual(cliente.post(reverse('recepcion_producto'), {}).status_code, 403)

    def test_correccion_cosecha_no_puede_bajar_de_lo_recibido_ni_cambiar_origen(self):
        guardar_producto(self.admin, self.recepcion('80'))
        self.client.force_login(self.admin)
        url = reverse('api_detalle', args=['cosechas', self.cosecha.pk])
        for cambio in ({'kilos': '79'}, {'predio': 'Otro'}, {'huerto': 'Otro'}, {'trabajador': self.ajena.pk}):
            self.assertEqual(self.client.patch(url, json.dumps(cambio), content_type='application/json').status_code, 400)
        self.cosecha.refresh_from_db()
        self.assertEqual(self.cosecha.kilos, Decimal('100'))
        respuesta = self.client.patch(url, json.dumps({'kilos': '90'}), content_type='application/json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.cosecha.refresh_from_db()
        self.assertEqual(self.cosecha.precio_kilo_produccion, Decimal('350'))
        self.assertEqual(self.cosecha.valor_produccion, Decimal('31500'))

    def test_recepciones_antiguas_no_se_atribuyen_ni_borran(self):
        RecepcionBodega.objects.create(producto='Anterior', ubicacion='Bodega', kilos=20, responsable=self.admin)
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('historial_cosechas'))
        self.assertEqual(respuesta.context['kilos_recibidos'], Decimal('0'))
        self.assertEqual(respuesta.context['kilos_pendientes'], Decimal('100'))
        self.assertEqual(RecepcionBodega.objects.count(), 1)

    def test_estadisticas_semanales_mensuales_variedad_ubicacion_y_alcance(self):
        guardar_producto(self.admin, self.recepcion())
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('reporte', args=['produccion']))
        self.assertEqual(respuesta.status_code, 200)
        for grupo in respuesta.context['desgloses']:
            self.assertEqual(sum(f['kilos'] for f in grupo['filas']), Decimal('100'))
            self.assertEqual(sum(f['recibidos'] for f in grupo['filas']), Decimal('40'))
            self.assertEqual(sum(f['pendientes'] for f in grupo['filas']), Decimal('60'))
        self.client.force_login(self.usuarios[COSECHERO])
        self.assertEqual(self.client.get(reverse('historial_cosechas')).context['total_kilos'], Decimal('100'))
        self.assertEqual(self.client.get(reverse('historial_cosechas'), {'huerto': 'Ajeno'}).context['kilos_recibidos'], Decimal('0'))

    def test_ganancia_pendiente_sin_ventas_o_egresos_y_no_usa_estimacion(self):
        resumen = resumen_financiero({})
        self.assertIsNone(resumen['ganancia_neta'])
        self.assertEqual(resumen['valor_estimado'], Decimal('35000'))
        guardar_movimiento(self.admin, self.movimiento())
        self.assertIsNone(resumen_financiero({})['ganancia_neta'])

    def test_ganancia_neta_costos_gastos_y_remuneracion_sin_doble_descuento(self):
        datos = self.movimiento()
        primera = guardar_movimiento(self.admin, datos)
        self.assertEqual(guardar_movimiento(self.admin, datos).pk, primera.pk)
        for tipo, monto in (('costo', '10000'), ('gasto', '5000'), ('remuneracion', '2000')):
            guardar_movimiento(self.admin, self.movimiento(tipo, monto))
        resumen = resumen_financiero({})
        self.assertEqual(resumen['ganancia_neta'], Decimal('33000'))
        self.assertEqual(resumen['pago_laboral_calculado'], Decimal('2000'))
        self.assertEqual(MovimientoFinanciero.objects.count(), 4)
        for grupo in resumen['agrupaciones']:
            self.assertEqual(sum(f['ventas'] for f in grupo['filas']), Decimal('50000'))
            self.assertEqual(sum(f['egresos'] for f in grupo['filas']), Decimal('17000'))
        self.assertIsNone(resumen_financiero({'huerto': 'Otro'})['ganancia_neta'])

    def test_movimiento_positivo_fecha_valida_y_reenvio_con_cambios_rechazado(self):
        for cambios in ({'monto': Decimal('-1')}, {'monto': Decimal('1.5')},
                        {'fecha': timezone.localdate() + timedelta(days=1)}):
            with self.assertRaises(ValidationError):
                guardar_movimiento(self.admin, self.movimiento(**cambios))
        datos = self.movimiento()
        guardar_movimiento(self.admin, datos)
        with self.assertRaises(ValidationError):
            guardar_movimiento(self.admin, {**datos, 'monto': Decimal('40000')})

    def test_finanzas_exclusivas_admin_y_formulario_real(self):
        for rol, u in self.usuarios.items():
            self.client.force_login(u)
            for vista in ('ganancias_empresa', 'registrar_movimiento'):
                self.assertEqual(self.client.get(reverse(vista)).status_code, 200 if rol == ADMINISTRADOR else 403)
        self.client.force_login(self.admin)
        datos = self.movimiento()
        datos['variedad'] = str(self.variedad.pk)
        respuesta = self.client.post(reverse('registrar_movimiento'), datos)
        self.assertEqual(respuesta.status_code, 302, respuesta.content)
        self.assertContains(self.client.get(reverse('ganancias_empresa')), 'Información pendiente')
        self.assertEqual(MovimientoFinanciero.objects.get().responsable, self.admin)

    def test_asociar_trabajador_sin_cosecha_y_consultar_su_asistencia(self):
        Asistencia.objects.create(trabajador=self.ajena, fecha=timezone.localdate(), entrada='08:00', salida='17:00', registrada_por=self.admin)
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse('editar_modulo', args=['planillas', self.planilla.pk]), {
            'fecha': self.planilla.fecha.isoformat(), 'cuartel': 'Norte', 'trabajadores': [str(self.ajena.pk)],
        })
        self.assertEqual(respuesta.status_code, 302, respuesta.content)
        detalle = self.client.get(reverse('detalle_planilla', args=[self.planilla.pk]))
        self.assertEqual([a.trabajador_id for a in detalle.context['asistencias']], [self.ajena.pk])
        self.assertEqual(Cosecha.objects.count(), 1)
        # Un PATCH de otro campo no pierde las asociaciones.
        self.assertEqual(self.client.patch(reverse('api_detalle', args=['planillas', self.planilla.pk]),
            json.dumps({'observaciones': 'Conservar asociaciones'}), content_type='application/json').status_code, 200)
        self.assertTrue(self.planilla.trabajadores.filter(pk=self.ajena.pk).exists())

    def test_reporte_asistencia_filtros_horas_y_ausencias(self):
        Asistencia.objects.create(trabajador=self.persona, entrada='08:30', salida='17:00', registrada_por=self.admin)
        Asistencia.objects.create(trabajador=self.ajena, estado='ausente', registrada_por=self.admin)
        self.client.force_login(self.usuarios[RECURSOS_HUMANOS])
        url = reverse('reporte', args=['asistencia'])
        respuesta = self.client.get(url, {'cuadrilla': str(self.usuarios[SUPERVISOR].pk)})
        self.assertEqual(len(respuesta.context['filas']), 1)
        self.assertEqual(respuesta.context['filas'][0]['objeto'].horas_trabajadas, Decimal('8.50'))
        self.assertEqual(self.client.get(url, {'estado': 'ausente'}).context['filas'][0]['objeto'].trabajador, self.ajena)
        self.assertIsNone(Asistencia(trabajador=self.persona, entrada=time(9), salida=None).horas_trabajadas)
        self.assertIsNone(Asistencia(trabajador=self.persona, entrada=time(17), salida=time(9)).horas_trabajadas)

    def test_exportaciones_autorizadas_excel_tipado_y_pdf_legible(self):
        Asistencia.objects.create(trabajador=self.persona, entrada='08:30', salida='17:00', registrada_por=self.admin)
        Asistencia.objects.create(trabajador=self.ajena, estado='ausente', registrada_por=self.admin)
        self.client.force_login(self.usuarios[RECURSOS_HUMANOS])
        url = reverse('reporte', args=['asistencia'])
        filtros = {'trabajador': str(self.persona.pk)}
        excel = self.client.get(url, {**filtros, 'formato': 'xlsx'})
        self.assertEqual(excel.status_code, 200)
        self.assertIn('no-store', excel['Cache-Control'])
        hoja = load_workbook(BytesIO(excel.content)).active
        self.assertEqual(hoja.max_row, 4)
        self.assertEqual(hoja['C4'].value, self.persona.nombre_completo)
        self.assertEqual(hoja['G4'].value, timedelta(hours=8, minutes=30))
        pdf = self.client.get(url, {**filtros, 'formato': 'pdf'})
        self.assertEqual(pdf.status_code, 200)
        texto = '\n'.join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
        self.assertIn(self.persona.nombre_completo, texto)
        self.assertNotIn(self.ajena.nombre_completo, texto)
        self.assertIn('8:30:00', texto)
        self.client.force_login(self.usuarios[COSECHERO])
        for formato in ('pdf', 'xlsx'):
            self.assertEqual(self.client.get(url, {'formato': formato}).status_code, 403)

    def test_excel_no_ejecuta_texto_de_usuario_como_formula(self):
        from .exportaciones import exportar_tabla
        respuesta = exportar_tabla('Reporte', ('Trabajador',), [('=1+1',)], 'xlsx', 'prueba')
        celda = load_workbook(BytesIO(respuesta.content)).active['A4']
        self.assertEqual(celda.value, '=1+1')
        self.assertEqual(celda.data_type, 's')
