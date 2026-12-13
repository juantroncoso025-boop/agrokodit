"""Guardado de cosechas y auditoría compartida por formularios, API y QR."""
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone
from django.core.exceptions import ValidationError
from django.db.models import Sum

from .models import HistorialCosecha
from .roles import ADMINISTRADOR, obtener_rol


CAMPOS_AUDITADOS = ('trabajador_id', 'planilla_id', 'predio', 'huerto', 'fruta', 'variedad_id',
                    'cajas', 'bins', 'kilos', 'unidad_pago', 'tarifa', 'precio_kilo_produccion',
                    'valor_produccion', 'version_precio_id', 'observaciones')


def guardar_con_historial(cosecha, usuario, anterior=None, accion='manual_crear'):
    nueva = anterior is None
    # El valor de producción se mantiene separado de la tarifa laboral.
    from .models import PrecioFruta
    es_admin = obtener_rol(usuario) == ADMINISTRADOR
    if not es_admin and not nueva:
        cosecha.tarifa = anterior.tarifa
        if anterior.tarifa is not None:
            cosecha.fruta = anterior.fruta
            cosecha.unidad_pago = anterior.unidad_pago
    if nueva:
        if not es_admin:
            cosecha.tarifa = None
        cosecha.precio_kilo_produccion = None
        cosecha.version_precio = None
        if cosecha.variedad_id:
            cosecha.fruta = cosecha.variedad.nombre
            precio = PrecioFruta.objects.filter(variedad_id=cosecha.variedad_id, unidad_pago='kilos').first()
            if precio is not None:
                from .transacciones import obtener_bloqueado
                precio = obtener_bloqueado(PrecioFruta.objects.all(), pk=precio.pk)
                cosecha.precio_kilo_produccion = precio.precio
                cosecha.version_precio = precio.historial.first()
    else:
        recepciones = anterior.recepciones.all()
        if recepciones.exists():
            if any(getattr(cosecha, campo) != getattr(anterior, campo)
                   for campo in ('trabajador_id', 'planilla_id', 'predio', 'huerto')):
                raise ValidationError('Esta cosecha tiene recepciones. Conserva su trabajador y ubicación para mantener la trazabilidad.')
            recibido = recepciones.aggregate(kilos=Sum('kilos'))['kilos'] or Decimal('0')
            if cosecha.kilos < recibido:
                raise ValidationError(f'Ya se recibieron {recibido} kg. La cosecha no puede quedar por debajo de esa cantidad.')
        # Una corrección de kilos usa el precio original, incluso si estaba pendiente.
        cosecha.variedad_id = anterior.variedad_id
        cosecha.precio_kilo_produccion = anterior.precio_kilo_produccion
        cosecha.version_precio_id = anterior.version_precio_id
        if anterior.variedad_id:
            cosecha.fruta = anterior.fruta
    cosecha.valor_produccion = (
        (Decimal(cosecha.kilos) * cosecha.precio_kilo_produccion).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        if cosecha.precio_kilo_produccion is not None else None
    )
    cosecha.clean()
    cambios = {
        campo: {'antes': str(getattr(anterior, campo, '')), 'despues': str(getattr(cosecha, campo))}
        for campo in CAMPOS_AUDITADOS if nueva or getattr(anterior, campo) != getattr(cosecha, campo)
    }
    if nueva:
        cosecha.registrada_por = usuario
        cosecha.registrada_en = cosecha.registrada_en or timezone.now()
    elif cambios:
        cosecha.estado = 'corregido'
    cosecha.actualizada_por = usuario
    cosecha.save()
    if cambios:
        HistorialCosecha.objects.create(cosecha=cosecha, responsable=usuario, accion=accion, cambios=cambios)
    return cosecha
