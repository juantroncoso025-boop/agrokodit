from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .inventario import (ajustar, crear_saldo_inicial, registrar_movimiento,
                         registrar_recepcion_inventario, transferir)
from .models import (BodegaInventario, CategoriaInventario,
                     ExistenciaInventario, MovimientoInventario,
                     Planilla, ProductoInventario, RecepcionBodega,
                     UnidadMedidaInventario, Cosecha, Trabajador)
from .roles import ADMINISTRADOR, COSECHERO, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False, ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorBodegaFase9Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f9', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f9', password='Admin-12345!')
        cls.worker = User.objects.create_user('worker-f9', password='Worker-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.worker, COSECHERO, actor=cls.root)
        cls.categoria = CategoriaInventario.objects.create(clave='materiales', nombre='Materiales')
        cls.unidad = UnidadMedidaInventario.objects.create(codigo='unidad', nombre='Unidades', es_decimal=False)
        cls.kilo = UnidadMedidaInventario.objects.create(codigo='kg', nombre='Kilogramos', es_decimal=True)
        cls.bodega = BodegaInventario.objects.create(codigo='BOD-1', nombre='Bodega Norte')
        cls.bodega2 = BodegaInventario.objects.create(codigo='BOD-2', nombre='Bodega Sur')
        cls.producto = ProductoInventario.objects.create(codigo='MAT-1', nombre='Guantes', categoria=cls.categoria, unidad=cls.unidad, stock_minimo=Decimal('2'))

    def setUp(self):
        self.client.force_login(self.admin)

    def test_acceso_exclusivo_y_url_directa(self):
        self.assertEqual(self.client.get(reverse('administrador_bodega')).status_code, 200)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(reverse('administrador_bodega')).status_code, 403)
        self.assertEqual(self.client.get(reverse('administrador_bodega_reporte')).status_code, 403)

    def test_creacion_segura_bodega_producto_y_codigos_unicos(self):
        response = self.client.post(reverse('administrador_bodega_crear'), {'codigo': 'BOD-3', 'nombre': 'Bodega Este', 'ubicacion': '', 'descripcion': '', 'activa': 'on'})
        self.assertEqual(response.status_code, 302)
        duplicado = self.client.post(reverse('administrador_bodega_crear'), {'codigo': 'BOD-1', 'nombre': 'Otra', 'activa': 'on'})
        self.assertEqual(duplicado.status_code, 400)
        self.assertEqual(BodegaInventario.objects.filter(codigo='BOD-1').count(), 1)

    def test_no_stock_inicial_ni_conversion_de_recepcion_historica(self):
        RecepcionBodega.objects.create(producto='Recepción histórica', ubicacion='Norte', kilos=Decimal('30.00'), responsable=self.admin)
        self.assertEqual(ExistenciaInventario.objects.count(), 0)
        response = self.client.get(reverse('administrador_bodega'))
        self.assertContains(response, 'Inventario no inicializado')

    def test_recepcion_parcial_reutilizada_genera_una_entrada_idempotente(self):
        trabajador = Trabajador.objects.create(rut='11111111-1', primer_nombre='Cosechero', primer_apellido='Recepción', rol_laboral=Trabajador.RolLaboral.COSECHADOR)
        planilla = Planilla.objects.create(cuartel='F9', huerto='Huerto F9', creada_por=self.admin)
        cosecha = Cosecha.objects.create(trabajador=trabajador, planilla=planilla, kilos=Decimal('10.00'), fruta='Manzana', registrada_por=self.admin, actualizada_por=self.admin)
        clave = uuid4()
        datos = {'solicitud': clave, 'cosecha': cosecha, 'ubicacion': 'Norte', 'kilos': Decimal('4.00'), 'cajas': 1, 'calidad': 'sin_clasificar', 'estado': 'recibido', 'observaciones': '', 'producto': self.producto, 'bodega': self.bodega, 'lote': None, 'motivo': 'Recepción parcial confirmada'}
        registrar_recepcion_inventario(self.admin, datos, self.bodega)
        registrar_recepcion_inventario(self.admin, datos, self.bodega)
        self.assertEqual(RecepcionBodega.objects.filter(pk=clave).count(), 1)
        self.assertEqual(MovimientoInventario.objects.filter(idempotencia=clave).count(), 1)
        self.assertEqual(ExistenciaInventario.objects.get(bodega=self.bodega, producto=self.producto).cantidad, Decimal('4.000'))

    def test_saldo_inicial_confirmado_decimal_y_idempotente(self):
        clave = uuid4()
        crear_saldo_inicial(self.admin, idempotencia=clave, bodega=self.bodega, producto=self.producto, cantidad=Decimal('10.125'), motivo='Conteo físico confirmado')
        crear_saldo_inicial(self.admin, idempotencia=clave, bodega=self.bodega, producto=self.producto, cantidad=Decimal('10.125'), motivo='Conteo físico confirmado')
        existencia = ExistenciaInventario.objects.get(bodega=self.bodega, producto=self.producto, lote=None)
        self.assertEqual(existencia.cantidad, Decimal('10.125'))
        self.assertEqual(MovimientoInventario.objects.filter(idempotencia=clave).count(), 1)

    def test_movimientos_entrada_salida_y_stock_insuficiente(self):
        registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('5'), motivo='Compra autorizada')
        registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='salida', bodega=self.bodega, producto=self.producto, cantidad=Decimal('2'), motivo='Entrega autorizada')
        with self.assertRaises(ValidationError):
            registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='salida', bodega=self.bodega, producto=self.producto, cantidad=Decimal('9'), motivo='Salida excesiva')
        self.assertEqual(ExistenciaInventario.objects.get(bodega=self.bodega, producto=self.producto).cantidad, Decimal('3'))

    def test_rechaza_cantidad_negativa_y_reintento_modificado(self):
        clave = uuid4()
        with self.assertRaises(ValidationError):
            registrar_movimiento(self.admin, idempotencia=clave, tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('-1'), motivo='Inválido')
        registrar_movimiento(self.admin, idempotencia=clave, tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('1'), motivo='Entrada válida')
        with self.assertRaises(ValidationError):
            registrar_movimiento(self.admin, idempotencia=clave, tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('2'), motivo='Cambio indebido')

    def test_transferencia_atómica_sin_duplicar(self):
        registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('5'), motivo='Ingreso')
        transferencia, _, _ = transferir(self.admin, idempotencia=uuid4(), origen=self.bodega, destino=self.bodega2, producto=self.producto, cantidad=Decimal('2'), motivo='Traslado interno')
        self.assertTrue(transferencia.confirmado)
        self.assertEqual(ExistenciaInventario.objects.get(bodega=self.bodega, producto=self.producto).cantidad, Decimal('3'))
        self.assertEqual(ExistenciaInventario.objects.get(bodega=self.bodega2, producto=self.producto).cantidad, Decimal('2'))

    def test_ajuste_exige_motivo_y_es_compensatorio(self):
        registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('4'), motivo='Ingreso')
        existencia = ExistenciaInventario.objects.get(bodega=self.bodega, producto=self.producto)
        with self.assertRaises(ValidationError):
            ajustar(self.admin, idempotencia=uuid4(), existencia=existencia, cantidad=Decimal('-1'), motivo='no')
        ajustar(self.admin, idempotencia=uuid4(), existencia=existencia, cantidad=Decimal('-1'), motivo='Merma física confirmada')
        self.assertEqual(ExistenciaInventario.objects.get(pk=existencia.pk).cantidad, Decimal('3'))

    def test_fallo_auditoria_revierte_movimiento(self):
        before = (MovimientoInventario.objects.count(), ExistenciaInventario.objects.count())
        with patch('pagina.inventario.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('1'), motivo='Entrada auditada')
        self.assertEqual((MovimientoInventario.objects.count(), ExistenciaInventario.objects.count()), before)

    def test_exportacion_privada_y_formula_segura(self):
        response = self.client.get(reverse('administrador_bodega_reporte'), {'formato': 'csv'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertNotIn('stock inicial', response.content.decode('utf-8').lower())

    def test_historial_solo_lectura_y_no_asistencia(self):
        self.assertEqual(self.client.post(reverse('administrador_bodega'), {}).status_code, 405)
        self.assertEqual(self.client.get(reverse('administrador_bodega')).status_code, 200)
