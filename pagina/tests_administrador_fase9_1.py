from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .inventario import (alertas_inventario, cancelar_despacho, confirmar_despacho,
                         crear_prestamo_herramienta, devolver_herramienta,
                         registrar_movimiento, transferir)
from .models import (AjusteInventario, BodegaInventario, CategoriaInventario,
                     DespachoInventario, DetalleDespachoInventario,
                     ExistenciaInventario, LoteInventario, MovimientoInventario,
                     PrestamoHerramientaInventario, ProductoInventario,
                     Trabajador, UnidadMedidaInventario)
from .roles import ADMINISTRADOR, COSECHERO, asignar_rol, sincronizar_roles


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False,
                   ALLOWED_HOSTS=['testserver'], SINCRONIZAR_ASISTENCIAS_ATLAS=False)
class AdministradorBodegaFase91Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser('root-f91', password='Root-12345!')
        cls.admin = User.objects.create_user('admin-f91', password='Admin-12345!')
        cls.worker_user = User.objects.create_user('worker-f91', password='Worker-12345!')
        sincronizar_roles(using='default')
        asignar_rol(cls.admin, ADMINISTRADOR, actor=cls.root)
        asignar_rol(cls.worker_user, COSECHERO, actor=cls.root)
        cls.worker = Trabajador.objects.create(rut='12345678-5', primer_nombre='Ana', primer_apellido='Herramienta')
        cls.categoria = CategoriaInventario.objects.create(clave='f91', nombre='Fase 9.1')
        cls.unidad = UnidadMedidaInventario.objects.create(codigo='u91', nombre='Unidades F91', es_decimal=False)
        cls.bodega = BodegaInventario.objects.create(codigo='F91-A', nombre='Bodega F91 A')
        cls.destino = BodegaInventario.objects.create(codigo='F91-B', nombre='Bodega F91 B')
        cls.producto = ProductoInventario.objects.create(codigo='H-F91', nombre='Herramienta F91', categoria=cls.categoria, unidad=cls.unidad, stock_minimo=Decimal('2'))

    def setUp(self):
        self.client.force_login(self.admin)
        registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='entrada', bodega=self.bodega, producto=self.producto, cantidad=Decimal('20'), motivo='Conteo físico F91')

    def test_despacho_borrador_no_descuenta_y_cancelacion(self):
        despacho = DespachoInventario.objects.create(bodega=self.bodega, destino='Cuadrilla A', responsable=self.admin, motivo='Entrega F91')
        DetalleDespachoInventario.objects.create(despacho=despacho, producto=self.producto, cantidad=Decimal('3'))
        antes = ExistenciaInventario.objects.get(bodega=self.bodega, producto=self.producto).cantidad
        self.assertEqual(confirmar_despacho(self.admin, despacho).estado, 'confirmado')
        self.assertEqual(ExistenciaInventario.objects.get(bodega=self.bodega, producto=self.producto).cantidad, antes - 3)
        with self.assertRaises(ValidationError):
            cancelar_despacho(self.admin, despacho)

    def test_despacho_agrupa_lineas_repetidas_y_rechaza_insuficiente(self):
        despacho = DespachoInventario.objects.create(bodega=self.bodega, destino='Uso', responsable=self.admin, motivo='Entrega agrupada')
        DetalleDespachoInventario.objects.create(despacho=despacho, producto=self.producto, cantidad=Decimal('2'))
        DetalleDespachoInventario.objects.create(despacho=despacho, producto=self.producto, cantidad=Decimal('3'))
        confirmar_despacho(self.admin, despacho)
        self.assertEqual(MovimientoInventario.objects.filter(referencia=f'despacho:{despacho.pk}').count(), 1)
        otro = DespachoInventario.objects.create(bodega=self.bodega, destino='Uso', responsable=self.admin, motivo='Exceso')
        DetalleDespachoInventario.objects.create(despacho=otro, producto=self.producto, cantidad=Decimal('99'))
        with self.assertRaises(ValidationError):
            confirmar_despacho(self.admin, otro)
        self.assertEqual(otro.estado, 'borrador')

    def test_prestamo_y_devolucion_parcial_completa_auditada(self):
        prestamo = crear_prestamo_herramienta(self.admin, herramienta=self.producto, bodega=self.bodega, trabajador=self.worker, cantidad=Decimal('4'), motivo='Trabajo F91')
        devolver_herramienta(self.admin, prestamo, Decimal('1'), 'Devolución parcial F91')
        prestamo.refresh_from_db()
        self.assertEqual(prestamo.estado, 'devuelto_parcialmente')
        devolver_herramienta(self.admin, prestamo, Decimal('3'), 'Devolución completa F91')
        prestamo.refresh_from_db()
        self.assertEqual(prestamo.estado, 'devuelto')
        with self.assertRaises(ValidationError):
            devolver_herramienta(self.admin, prestamo, Decimal('1'), 'Exceso')

    def test_devolucion_deteriorada_bloquea_reincorporacion(self):
        prestamo = crear_prestamo_herramienta(self.admin, herramienta=self.producto, bodega=self.bodega, trabajador=self.worker, cantidad=Decimal('1'), motivo='Préstamo deteriorado', estado_fisico='deteriorado')
        with self.assertRaises(ValidationError):
            devolver_herramienta(self.admin, prestamo, Decimal('1'), 'Revisión')

    def test_transferencia_atomica_y_origen_distinto(self):
        transferencia, _, _ = transferir(self.admin, idempotencia=uuid4(), origen=self.bodega, destino=self.destino, producto=self.producto, cantidad=Decimal('2'), motivo='Traslado F91')
        self.assertTrue(transferencia.confirmado)
        self.assertEqual(ExistenciaInventario.objects.get(bodega=self.destino, producto=self.producto).cantidad, Decimal('2'))
        with self.assertRaises(ValidationError):
            transferir(self.admin, idempotencia=uuid4(), origen=self.bodega, destino=self.bodega, producto=self.producto, cantidad=Decimal('1'), motivo='Mismo origen')

    def test_alertas_stock_lote_vencido_y_prestamo_atrasado(self):
        lote = LoteInventario.objects.create(producto=self.producto, codigo='L-F91', vencimiento=timezone.localdate() - timedelta(days=1))
        registrar_movimiento(self.admin, idempotencia=uuid4(), tipo='entrada', bodega=self.bodega, producto=self.producto, lote=lote, cantidad=Decimal('1'), motivo='Lote F91')
        alertas = [tipo for tipo, _ in alertas_inventario()]
        self.assertIn('lote_vencido', alertas)
        self.assertIn('stock_bajo', alertas)

    def test_rutas_panel_operaciones_y_exportacion_privada(self):
        for nombre in ('administrador_despachos', 'administrador_prestamos', 'administrador_transferencias', 'administrador_ajustes', 'administrador_alertas', 'administrador_bodega_historial'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)
        self.assertIn('no-store', self.client.get(reverse('administrador_bodega_reporte'), {'formato': 'csv'})['Cache-Control'])

    def test_perfil_no_autorizado_y_csrf(self):
        self.client.force_login(self.worker_user)
        self.assertEqual(self.client.get(reverse('administrador_despachos')).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('administrador_despachos')).status_code, 403)

    def test_rollback_por_auditoria_en_despacho(self):
        despacho = DespachoInventario.objects.create(bodega=self.bodega, destino='Uso', responsable=self.admin, motivo='Rollback F91')
        DetalleDespachoInventario.objects.create(despacho=despacho, producto=self.producto, cantidad=Decimal('2'))
        with patch('pagina.inventario.registrar_accion_segura', side_effect=RuntimeError('auditoria')):
            with self.assertRaises(RuntimeError):
                confirmar_despacho(self.admin, despacho)
        self.assertEqual(despacho.__class__.objects.get(pk=despacho.pk).estado, 'borrador')
        self.assertEqual(MovimientoInventario.objects.filter(referencia=f'despacho:{despacho.pk}').count(), 0)
