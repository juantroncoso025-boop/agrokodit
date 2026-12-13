"""Servicios atómicos de inventario para Administración.

Los saldos son proyecciones confirmadas de movimientos append-only. No se crean
existencias a partir de recepciones históricas y ninguna función modifica el
saldo directamente.
"""
from datetime import timedelta
from decimal import Decimal
import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.utils import timezone

from .auditoria import registrar_accion_segura
from .models import (AjusteInventario, BodegaInventario, DespachoInventario,
                     DetalleDespachoInventario, ExistenciaInventario,
                     MovimientoInventario, PrestamoHerramientaInventario,
                     RecepcionBodega, TransferenciaInventario)
from .recepciones import exigir_integridad_inventario, guardar_producto
from .roles import ADMINISTRADOR, obtener_rol, puede
from .transacciones import obtener_bloqueado, transaction


def exigir_administrador(usuario):
    if obtener_rol(usuario) != ADMINISTRADOR or not puede(usuario, 'pagina.gestionar_bodega'):
        raise PermissionDenied


def _cantidad(valor):
    try:
        cantidad = Decimal(str(valor))
    except Exception as error:
        raise ValidationError('La cantidad no es válida.') from error
    if cantidad <= 0:
        raise ValidationError('La cantidad debe ser mayor que cero.')
    return cantidad


def _validar_catalogo(bodega, producto, lote=None, *, salida=False):
    if not bodega.activa or not producto.activo:
        raise ValidationError('La bodega y el producto deben estar activos.')
    if lote is not None and lote.producto_id != producto.pk:
        raise ValidationError('El lote no corresponde al producto.')
    if producto.controla_lote and lote is None:
        raise ValidationError('Este producto requiere un lote.')
    if salida and lote is not None and lote.vencimiento and lote.vencimiento < timezone.localdate():
        raise ValidationError('No se permiten salidas ordinarias de lotes vencidos.')


@transaction.atomic
def registrar_movimiento(usuario, *, idempotencia, tipo, bodega, producto, cantidad,
                         motivo, referencia='', lote=None, recepcion=None):
    exigir_integridad_inventario()
    exigir_administrador(usuario)
    cantidad = _cantidad(cantidad)
    if tipo not in (MovimientoInventario.ENTRADA, MovimientoInventario.SALIDA):
        raise ValidationError('Tipo de movimiento no válido.')
    _validar_catalogo(bodega, producto, lote, salida=tipo == MovimientoInventario.SALIDA)
    anterior = MovimientoInventario.objects.filter(idempotencia=idempotencia).first()
    if anterior:
        esperado = (anterior.tipo, anterior.bodega_id, anterior.producto_id, anterior.lote_id, anterior.cantidad, anterior.motivo, anterior.referencia)
        recibido = (tipo, bodega.pk, producto.pk, getattr(lote, 'pk', None), cantidad, motivo, referencia)
        if esperado != recibido:
            raise ValidationError('El identificador ya corresponde a otro movimiento.')
        return anterior
    existencia, _ = ExistenciaInventario.objects.get_or_create(
        bodega=bodega, producto=producto, lote=lote,
        defaults={'cantidad': Decimal('0'), 'inicializado': False},
    )
    existencia = obtener_bloqueado(ExistenciaInventario.objects.all(), pk=existencia.pk)
    saldo_anterior = existencia.cantidad
    saldo_posterior = saldo_anterior + cantidad if tipo == MovimientoInventario.ENTRADA else saldo_anterior - cantidad
    if saldo_posterior < 0:
        raise ValidationError('No hay stock confirmado suficiente.')
    movimiento = MovimientoInventario.objects.create(
        idempotencia=idempotencia, tipo=tipo, bodega=bodega, producto=producto,
        lote=lote, cantidad=cantidad, saldo_anterior=saldo_anterior,
        saldo_posterior=saldo_posterior, responsable=usuario, motivo=motivo,
        referencia=referencia, recepcion=recepcion,
    )
    existencia.cantidad = saldo_posterior
    existencia.inicializado = True
    existencia.save(update_fields=('cantidad', 'inicializado', 'actualizado_en'))
    registrar_accion_segura(usuario, 'movimiento_inventario', 'bodega', movimiento,
                            nuevos={'tipo': tipo, 'cantidad': str(cantidad), 'saldo_anterior': str(saldo_anterior),
                                    'saldo_posterior': str(saldo_posterior), 'referencia': referencia})
    return movimiento


@transaction.atomic
def registrar_recepcion_inventario(usuario, datos, bodega):
    """Reutiliza guardar_producto y añade solo la entrada efectivamente recibida."""
    exigir_administrador(usuario)
    recepcion = guardar_producto(usuario, datos)
    if recepcion.bodega_id and recepcion.bodega_id != bodega.pk:
        raise ValidationError('La recepción ya está asociada a otra bodega.')
    if not recepcion.bodega_id:
        recepcion.bodega = bodega
        recepcion.save(update_fields=('bodega',))
    movimiento = registrar_movimiento(
        usuario, idempotencia=datos['solicitud'], tipo=MovimientoInventario.ENTRADA,
        bodega=bodega, producto=datos['producto'], lote=datos.get('lote'),
        cantidad=datos['kilos'], motivo=datos['motivo'], referencia=f'recepcion:{recepcion.pk}',
        recepcion=recepcion,
    )
    return recepcion, movimiento


@transaction.atomic
def crear_saldo_inicial(usuario, *, idempotencia, bodega, producto, cantidad, motivo, lote=None):
    exigir_administrador(usuario)
    if not motivo or len(motivo.strip()) < 5:
        raise ValidationError('El motivo del saldo inicial es obligatorio.')
    if MovimientoInventario.objects.filter(idempotencia=idempotencia).exists():
        return registrar_movimiento(usuario, idempotencia=idempotencia, tipo=MovimientoInventario.ENTRADA,
                                    bodega=bodega, producto=producto, lote=lote, cantidad=cantidad,
                                    motivo=f'Saldo inicial confirmado: {motivo}', referencia='saldo_inicial')
    existencia = ExistenciaInventario.objects.filter(bodega=bodega, producto=producto, lote=lote).first()
    if existencia and existencia.inicializado:
        raise ValidationError('La existencia ya fue inicializada.')
    return registrar_movimiento(usuario, idempotencia=idempotencia, tipo=MovimientoInventario.ENTRADA,
                                bodega=bodega, producto=producto, lote=lote, cantidad=cantidad,
                                motivo=f'Saldo inicial confirmado: {motivo}', referencia='saldo_inicial')


@transaction.atomic
def confirmar_despacho(usuario, despacho):
    exigir_administrador(usuario)
    despacho = obtener_bloqueado(DespachoInventario.objects.all(), pk=despacho.pk)
    if despacho.estado != DespachoInventario.BORRADOR:
        return despacho
    detalles = list(despacho.detalles.select_related('producto', 'lote').all())
    if not detalles:
        raise ValidationError('El despacho debe tener al menos una línea.')
    agrupadas = {}
    for detalle in detalles:
        clave = (detalle.producto_id, detalle.lote_id)
        agrupadas[clave] = agrupadas.get(clave, Decimal('0')) + detalle.cantidad
    for indice, ((producto_id, lote_id), cantidad) in enumerate(agrupadas.items()):
        detalle = next(d for d in detalles if d.producto_id == producto_id and d.lote_id == lote_id)
        idempotencia_detalle = uuid.uuid5(uuid.NAMESPACE_URL, f'agrokodit-dispatch:{despacho.pk}:{indice}')
        registrar_movimiento(usuario, idempotencia=idempotencia_detalle, tipo=MovimientoInventario.SALIDA,
                             bodega=despacho.bodega, producto=detalle.producto, lote=detalle.lote,
                             cantidad=cantidad, motivo=despacho.motivo,
                             referencia=f'despacho:{despacho.pk}')
    despacho.estado = DespachoInventario.CONFIRMADO
    despacho.save(update_fields=('estado',))
    registrar_accion_segura(usuario, 'confirmar_despacho', 'bodega', despacho,
                            nuevos={'estado': despacho.estado, 'destino': despacho.destino})
    return despacho


@transaction.atomic
def cancelar_despacho(usuario, despacho):
    exigir_administrador(usuario)
    despacho = obtener_bloqueado(DespachoInventario.objects.all(), pk=despacho.pk)
    if despacho.estado != DespachoInventario.BORRADOR:
        raise ValidationError('Solo se pueden cancelar despachos en borrador.')
    despacho.estado = DespachoInventario.CANCELADO
    despacho.save(update_fields=('estado',))
    registrar_accion_segura(usuario, 'cancelar_despacho', 'bodega', despacho, nuevos={'estado': despacho.estado})
    return despacho


@transaction.atomic
def crear_prestamo_herramienta(usuario, *, herramienta, bodega, trabajador, cantidad, motivo,
                               fecha_prevista_devolucion=None, estado_fisico='bueno', observaciones=''):
    exigir_administrador(usuario)
    if not herramienta.activo or not bodega.activa:
        raise ValidationError('La herramienta y la bodega deben estar activas.')
    cantidad = _cantidad(cantidad)
    movimiento = registrar_movimiento(usuario, idempotencia=uuid.uuid4(), tipo=MovimientoInventario.SALIDA,
                                      bodega=bodega, producto=herramienta, cantidad=cantidad,
                                      motivo=motivo, referencia='prestamo-herramienta')
    prestamo = PrestamoHerramientaInventario.objects.create(
        herramienta=herramienta, bodega=bodega, trabajador=trabajador, cantidad=cantidad,
        responsable=usuario, motivo=motivo, fecha_prevista_devolucion=fecha_prevista_devolucion,
        estado_fisico=estado_fisico, observaciones=observaciones, movimiento_salida=movimiento,
    )
    registrar_accion_segura(usuario, 'crear_prestamo_herramienta', 'bodega', prestamo,
                            nuevos={'cantidad': str(cantidad), 'trabajador': trabajador.pk})
    return prestamo


@transaction.atomic
def transferir(usuario, *, idempotencia, origen, destino, producto, cantidad, motivo, lote=None):
    exigir_administrador(usuario)
    if origen.pk == destino.pk:
        raise ValidationError('El origen y el destino deben ser distintos.')
    cantidad = _cantidad(cantidad)
    salida = registrar_movimiento(usuario, idempotencia=idempotencia, tipo=MovimientoInventario.SALIDA,
                                  bodega=origen, producto=producto, lote=lote, cantidad=cantidad,
                                  motivo=motivo, referencia=f'transferencia:{idempotencia}')
    entrada_id = uuid.uuid5(uuid.NAMESPACE_URL, f'agrokodit-transfer-entry:{idempotencia}')
    entrada = registrar_movimiento(usuario, idempotencia=entrada_id, tipo=MovimientoInventario.ENTRADA,
                                   bodega=destino, producto=producto, lote=lote, cantidad=cantidad,
                                   motivo=motivo, referencia=f'transferencia:{idempotencia}')
    transferencia, _ = TransferenciaInventario.objects.get_or_create(
        idempotencia=idempotencia,
        defaults={'origen': origen, 'destino': destino, 'producto': producto, 'lote': lote,
                  'cantidad': cantidad, 'responsable': usuario, 'motivo': motivo, 'confirmado': True},
    )
    return transferencia, salida, entrada


@transaction.atomic
def ajustar(usuario, *, idempotencia, existencia, cantidad, motivo, referencia=''):
    exigir_administrador(usuario)
    cantidad = Decimal(str(cantidad))
    if not motivo or len(motivo.strip()) < 5 or cantidad == 0:
        raise ValidationError('El ajuste requiere motivo y una cantidad distinta de cero.')
    tipo = MovimientoInventario.ENTRADA if cantidad > 0 else MovimientoInventario.SALIDA
    movimiento = registrar_movimiento(usuario, idempotencia=idempotencia, tipo=tipo,
                                      bodega=existencia.bodega, producto=existencia.producto,
                                      lote=existencia.lote, cantidad=abs(cantidad), motivo=motivo,
                                      referencia=referencia)
    AjusteInventario.objects.create(id=movimiento.id, existencia=existencia, cantidad=cantidad,
                                    saldo_anterior=movimiento.saldo_anterior, saldo_posterior=movimiento.saldo_posterior,
                                    responsable=usuario, motivo=motivo, referencia=referencia, confirmado=True)
    return movimiento


@transaction.atomic
def devolver_herramienta(usuario, prestamo, cantidad, motivo):
    exigir_administrador(usuario)
    cantidad = _cantidad(cantidad)
    pendiente = prestamo.cantidad - prestamo.devuelta
    if cantidad > pendiente:
        raise ValidationError('No puedes devolver más unidades que las prestadas.')
    prestamo = obtener_bloqueado(PrestamoHerramientaInventario.objects.all(), pk=prestamo.pk)
    pendiente = prestamo.cantidad - prestamo.devuelta
    if cantidad > pendiente:
        raise ValidationError('La devolución supera la cantidad pendiente.')
    if prestamo.estado_fisico.lower() in ('deteriorado', 'cuarentena', 'perdido'):
        raise ValidationError('La herramienta requiere revisión administrativa antes de reincorporarse.')
    movimiento = registrar_movimiento(usuario, idempotencia=uuid.uuid4(), tipo=MovimientoInventario.ENTRADA,
                                      bodega=prestamo.bodega, producto=prestamo.herramienta,
                                      cantidad=cantidad, motivo=motivo,
                                      referencia=f'devolucion-prestamo:{prestamo.pk}')
    prestamo.devuelta += cantidad
    prestamo.estado = 'devuelto' if prestamo.devuelta == prestamo.cantidad else 'devuelto_parcialmente'
    prestamo.movimiento_devolucion = movimiento
    if prestamo.devuelta == prestamo.cantidad:
        prestamo.devuelta_en = timezone.now()
    prestamo.save(update_fields=('devuelta', 'devuelta_en', 'estado', 'movimiento_devolucion'))
    registrar_accion_segura(usuario, 'devolver_herramienta', 'bodega', prestamo,
                            nuevos={'cantidad': str(cantidad), 'motivo': motivo})
    return prestamo


def alertas_inventario(*, dias_vencimiento=30):
    hoy = timezone.localdate()
    limite = hoy + timedelta(days=int(dias_vencimiento))
    existencias = ExistenciaInventario.objects.select_related('bodega', 'producto', 'lote').filter(inicializado=True)
    alertas = []
    for existencia in existencias:
        if existencia.cantidad == 0:
            alertas.append(('stock_agotado', existencia))
        elif existencia.cantidad <= existencia.producto.stock_minimo:
            alertas.append(('stock_bajo', existencia))
        if existencia.lote and existencia.lote.vencimiento:
            if existencia.lote.vencimiento < hoy:
                alertas.append(('lote_vencido', existencia))
            elif existencia.lote.vencimiento <= limite:
                alertas.append(('lote_proximo_vencer', existencia))
    for existencia in ExistenciaInventario.objects.select_related('bodega', 'producto').filter(inicializado=False):
        alertas.append(('inventario_no_inicializado', existencia))
    prestamos = PrestamoHerramientaInventario.objects.select_related('herramienta', 'trabajador').filter(estado__in=('prestado', 'devuelto_parcialmente'))
    for prestamo in prestamos:
        alertas.append(('herramienta_pendiente', prestamo))
        if prestamo.fecha_prevista_devolucion and prestamo.fecha_prevista_devolucion < hoy:
            alertas.append(('herramienta_atrasada', prestamo))
    return alertas
