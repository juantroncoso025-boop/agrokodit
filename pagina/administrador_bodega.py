"""Panel y formularios administrativos de Bodega e inventario."""
import csv
import uuid
from decimal import Decimal
from io import StringIO

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import F, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .auditoria import registrar_accion_segura
from .exportaciones import exportar_tabla
from .inventario import (ajustar, alertas_inventario, cancelar_despacho,
                         confirmar_despacho, crear_prestamo_herramienta,
                         exigir_administrador, devolver_herramienta,
                         registrar_movimiento, registrar_recepcion_inventario,
                         transferir)
from .models import (BodegaInventario, CategoriaInventario, ExistenciaInventario,
                     Cosecha, DespachoInventario, DetalleDespachoInventario,
                     AjusteInventario, LoteInventario, MovimientoInventario,
                     PrestamoHerramientaInventario, ProductoInventario,
                     RecepcionBodega, Trabajador, TransferenciaInventario,
                     UnidadMedidaInventario)
from .roles import ADMINISTRADOR
from .transacciones import transaction


class BodegaForm(forms.ModelForm):
    class Meta:
        model = BodegaInventario
        fields = ('codigo', 'nombre', 'ubicacion', 'descripcion', 'activa')


class ProductoForm(forms.ModelForm):
    class Meta:
        model = ProductoInventario
        fields = ('codigo', 'nombre', 'categoria', 'descripcion', 'unidad', 'stock_minimo', 'controla_lote', 'activo', 'variedad')


class MovimientoForm(forms.Form):
    idempotencia = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)
    tipo = forms.ChoiceField(choices=MovimientoInventario.TIPOS)
    bodega = forms.ModelChoiceField(queryset=BodegaInventario.objects.filter(activa=True))
    producto = forms.ModelChoiceField(queryset=ProductoInventario.objects.filter(activo=True))
    lote = forms.ModelChoiceField(queryset=LoteInventario.objects.none(), required=False)
    cantidad = forms.DecimalField(min_value=Decimal('0.001'), max_digits=16, decimal_places=3)
    motivo = forms.CharField(min_length=5, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))
    referencia = forms.CharField(required=False, max_length=160)
    confirmar = forms.BooleanField(required=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['lote'].queryset = LoteInventario.objects.select_related('producto')


class RecepcionInventarioForm(forms.Form):
    idempotencia = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)
    cosecha = forms.ModelChoiceField(queryset=Cosecha.objects.none())
    producto = forms.ModelChoiceField(queryset=ProductoInventario.objects.filter(activo=True))
    bodega = forms.ModelChoiceField(queryset=BodegaInventario.objects.filter(activa=True))
    lote = forms.ModelChoiceField(queryset=LoteInventario.objects.none(), required=False)
    ubicacion = forms.CharField(max_length=120)
    kilos = forms.DecimalField(min_value=Decimal('0.01'), max_digits=10, decimal_places=2)
    cajas = forms.IntegerField(min_value=0, required=False, initial=0)
    calidad = forms.ChoiceField(choices=RecepcionBodega._meta.get_field('calidad').choices)
    estado = forms.ChoiceField(choices=RecepcionBodega._meta.get_field('estado').choices)
    observaciones = forms.CharField(required=False, max_length=2000)
    motivo = forms.CharField(min_length=5, max_length=500)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cosecha'].queryset = Cosecha.objects.select_related('trabajador', 'planilla').filter(kilos__gt=0, planilla__cerrada=False)
        self.fields['lote'].queryset = LoteInventario.objects.select_related('producto')


class DespachoForm(forms.ModelForm):
    class Meta:
        model = DespachoInventario
        fields = ('bodega', 'destino', 'motivo', 'observaciones')

    bodega = forms.ModelChoiceField(queryset=BodegaInventario.objects.filter(activa=True))


class DetalleDespachoForm(forms.ModelForm):
    class Meta:
        model = DetalleDespachoInventario
        fields = ('producto', 'lote', 'cantidad')

    producto = forms.ModelChoiceField(queryset=ProductoInventario.objects.filter(activo=True))
    lote = forms.ModelChoiceField(queryset=LoteInventario.objects.select_related('producto'), required=False)


class PrestamoForm(forms.Form):
    herramienta = forms.ModelChoiceField(queryset=ProductoInventario.objects.filter(activo=True))
    bodega = forms.ModelChoiceField(queryset=BodegaInventario.objects.filter(activa=True))
    trabajador = forms.ModelChoiceField(queryset=Trabajador.objects.filter(activo=True))
    cantidad = forms.DecimalField(min_value=Decimal('0.001'), max_digits=16, decimal_places=3)
    fecha_prevista_devolucion = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    estado_fisico = forms.CharField(max_length=40, initial='bueno')
    motivo = forms.CharField(min_length=5, max_length=500)
    observaciones = forms.CharField(required=False, max_length=2000)


class DevolucionForm(forms.Form):
    prestamo = forms.ModelChoiceField(queryset=PrestamoHerramientaInventario.objects.filter(estado__in=('prestado', 'devuelto_parcialmente')))
    cantidad = forms.DecimalField(min_value=Decimal('0.001'), max_digits=16, decimal_places=3)
    motivo = forms.CharField(min_length=5, max_length=500)


class TransferenciaForm(forms.Form):
    origen = forms.ModelChoiceField(queryset=BodegaInventario.objects.filter(activa=True))
    destino = forms.ModelChoiceField(queryset=BodegaInventario.objects.filter(activa=True))
    producto = forms.ModelChoiceField(queryset=ProductoInventario.objects.filter(activo=True))
    lote = forms.ModelChoiceField(queryset=LoteInventario.objects.select_related('producto'), required=False)
    cantidad = forms.DecimalField(min_value=Decimal('0.001'), max_digits=16, decimal_places=3)
    motivo = forms.CharField(min_length=5, max_length=500)

    def clean(self):
        datos = super().clean()
        if datos.get('origen') == datos.get('destino'):
            raise forms.ValidationError('El origen y destino deben ser distintos.')
        return datos


class AjusteForm(forms.Form):
    existencia = forms.ModelChoiceField(queryset=ExistenciaInventario.objects.select_related('bodega', 'producto', 'lote'))
    cantidad = forms.DecimalField(max_digits=16, decimal_places=3)
    tipo = forms.ChoiceField(choices=AjusteInventario.TIPOS)
    motivo = forms.CharField(min_length=5, max_length=500)
    referencia = forms.CharField(required=False, max_length=160)


def _contexto(**extra):
    datos = {'rol': ADMINISTRADOR, 'url_panel': reverse('panel_administrador')}
    datos.update(extra)
    return datos


@never_cache
@require_GET
def panel(request):
    exigir_administrador(request.user)
    qs = ExistenciaInventario.objects.select_related('bodega', 'producto', 'producto__categoria', 'producto__unidad', 'lote').order_by('producto__nombre', 'bodega__nombre', 'lote__codigo')
    texto = request.GET.get('buscar', '').strip()
    bodega = request.GET.get('bodega', '').strip()
    if texto:
        qs = qs.filter(Q(producto__nombre__icontains=texto) | Q(producto__codigo__icontains=texto))
    if bodega:
        qs = qs.filter(bodega_id=bodega) if bodega.isdigit() else qs.none()
    movimientos = MovimientoInventario.objects.select_related('producto', 'bodega', 'responsable').order_by('-creado_en')
    recepciones = RecepcionBodega.objects.select_related('responsable', 'bodega').order_by('-fecha')
    return render(request, 'pagina/administrador_bodega.html', _contexto(
        existencias=Paginator(qs, 50).get_page(request.GET.get('page')),
        bodegas=BodegaInventario.objects.filter(activa=True),
        productos_activos=ProductoInventario.objects.filter(activo=True).count(),
        bodegas_activas=BodegaInventario.objects.filter(activa=True).count(),
        entradas=movimientos.filter(tipo=MovimientoInventario.ENTRADA).count(),
        salidas=movimientos.filter(tipo=MovimientoInventario.SALIDA).count(),
        stock_bajo=qs.filter(cantidad__lte=F('producto__stock_minimo'), cantidad__gt=0).count(),
        recepciones=Paginator(recepciones, 50).get_page(request.GET.get('recepciones_page')),
        movimientos=Paginator(movimientos, 50).get_page(request.GET.get('movimientos_page')),
        formulario_movimiento=MovimientoForm(),
        formulario_bodega=BodegaForm(), formulario_producto=ProductoForm(),
    ))


@require_POST
def crear_bodega(request):
    exigir_administrador(request.user)
    formulario = BodegaForm(request.POST)
    if formulario.is_valid():
        with transaction.atomic():
            bodega = formulario.save()
            registrar_accion_segura(request.user, 'crear_bodega', 'bodega', bodega, nuevos={'codigo': bodega.codigo, 'nombre': bodega.nombre})
        return redirect('administrador_bodega')
    return render(request, 'pagina/administrador_bodega.html', _contexto(formulario_bodega=formulario), status=400)


@require_POST
def crear_producto(request):
    exigir_administrador(request.user)
    formulario = ProductoForm(request.POST)
    if formulario.is_valid():
        with transaction.atomic():
            producto = formulario.save()
            registrar_accion_segura(request.user, 'crear_producto_inventario', 'bodega', producto, nuevos={'codigo': producto.codigo, 'unidad': producto.unidad.codigo})
        return redirect('administrador_bodega')
    return render(request, 'pagina/administrador_bodega.html', _contexto(formulario_producto=formulario), status=400)


@require_POST
def movimiento(request):
    exigir_administrador(request.user)
    formulario = MovimientoForm(request.POST)
    if formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            with transaction.atomic():
                registrar_movimiento(request.user, idempotencia=datos['idempotencia'], tipo=datos['tipo'], bodega=datos['bodega'], producto=datos['producto'], lote=datos.get('lote'), cantidad=datos['cantidad'], motivo=datos['motivo'], referencia=datos['referencia'])
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_bodega')
    return render(request, 'pagina/administrador_bodega.html', _contexto(formulario_movimiento=formulario), status=400)


@require_POST
def recepcion(request):
    exigir_administrador(request.user)
    formulario = RecepcionInventarioForm(request.POST)
    if formulario.is_valid():
        datos = formulario.cleaned_data
        datos['solicitud'] = datos.pop('idempotencia')
        datos['cajas'] = datos.get('cajas') or 0
        try:
            with transaction.atomic():
                registrar_recepcion_inventario(request.user, datos, datos['bodega'])
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_bodega')
    return render(request, 'pagina/administrador_bodega.html', _contexto(formulario_recepcion=formulario), status=400)


@never_cache
@require_GET
def reporte(request):
    exigir_administrador(request.user)
    filas = list(ExistenciaInventario.objects.select_related('bodega', 'producto', 'producto__categoria', 'producto__unidad', 'lote').order_by('producto__nombre', 'bodega__nombre')[:5001])
    if len(filas) > 5000:
        raise PermissionDenied('El límite de exportación es 5000 registros.')
    columnas = ('Producto', 'Código', 'Categoría', 'Bodega', 'Lote', 'Unidad', 'Stock confirmado', 'Stock mínimo')
    valores = [(f.producto.nombre, f.producto.codigo, f.producto.categoria.nombre, f.bodega.nombre, f.lote.codigo if f.lote else '', f.producto.unidad.nombre, f.cantidad, f.producto.stock_minimo) for f in filas]
    formato = request.GET.get('formato', 'csv')
    if formato in ('pdf', 'xlsx'):
        respuesta = exportar_tabla('Inventario confirmado', columnas, valores, formato, 'inventario_administrador', 'Solo saldos inicializados por movimientos')
    elif formato == 'csv':
        salida = StringIO(newline=''); escritor = csv.writer(salida); escritor.writerow(('Inventario confirmado',)); escritor.writerow(columnas)
        for fila in valores:
            escritor.writerow([("'" + str(v) if str(v).lstrip().startswith(('=', '+', '-', '@')) else v) for v in fila])
        respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = 'attachment; filename="inventario_administrador.csv"'
    else:
        raise Http404('Formato no disponible.')
    with transaction.atomic():
        registrar_accion_segura(request.user, 'exportar_inventario_admin', 'bodega', None, nuevos={'cantidad': len(filas), 'formato': formato})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta


@never_cache
@require_GET
def reporte_operaciones(request):
    exigir_administrador(request.user)
    tipo = request.GET.get('tipo', 'movimientos')
    formato = request.GET.get('formato', 'csv')
    if tipo == 'despachos':
        filas = list(DespachoInventario.objects.select_related('bodega', 'responsable').order_by('-creado_en')[:5001])
        columnas = ('ID', 'Fecha', 'Bodega', 'Destino', 'Estado', 'Responsable', 'Motivo')
        valores = [(str(x.pk), x.creado_en, x.bodega.nombre, x.destino, x.get_estado_display(), x.responsable.username, x.motivo) for x in filas]
    elif tipo == 'prestamos':
        filas = list(PrestamoHerramientaInventario.objects.select_related('herramienta', 'bodega', 'trabajador', 'responsable').order_by('-entregada_en')[:5001])
        columnas = ('Herramienta', 'Bodega', 'Trabajador', 'Cantidad', 'Devuelta', 'Estado', 'Entrega', 'Devolución prevista')
        valores = [(x.herramienta.nombre, x.bodega.nombre if x.bodega else '', x.trabajador.nombre_completo, x.cantidad, x.devuelta, x.get_estado_display(), x.entregada_en, x.fecha_prevista_devolucion) for x in filas]
    elif tipo == 'transferencias':
        filas = list(TransferenciaInventario.objects.select_related('origen', 'destino', 'producto', 'responsable').order_by('-creado_en')[:5001])
        columnas = ('ID', 'Fecha', 'Origen', 'Destino', 'Producto', 'Cantidad', 'Responsable', 'Motivo')
        valores = [(str(x.pk), x.creado_en, x.origen.nombre, x.destino.nombre, x.producto.nombre, x.cantidad, x.responsable.username, x.motivo) for x in filas]
    elif tipo == 'ajustes':
        filas = list(AjusteInventario.objects.select_related('existencia__bodega', 'existencia__producto', 'responsable').order_by('-creado_en')[:5001])
        columnas = ('ID', 'Fecha', 'Bodega', 'Producto', 'Tipo', 'Cantidad', 'Saldo anterior', 'Saldo posterior', 'Responsable', 'Motivo')
        valores = [(str(x.pk), x.creado_en, x.existencia.bodega.nombre, x.existencia.producto.nombre, x.get_tipo_display(), x.cantidad, x.saldo_anterior, x.saldo_posterior, x.responsable.username, x.motivo) for x in filas]
    elif tipo == 'alertas':
        filas = alertas_inventario(dias_vencimiento=request.GET.get('dias', 30))
        columnas = ('Tipo', 'Objeto')
        valores = [(clave, str(objeto)) for clave, objeto in filas]
    else:
        filas = list(MovimientoInventario.objects.select_related('producto', 'bodega', 'lote', 'responsable').order_by('-creado_en')[:5001])
        columnas = ('ID', 'Fecha', 'Tipo', 'Bodega', 'Producto', 'Lote', 'Cantidad', 'Saldo anterior', 'Saldo posterior', 'Responsable', 'Motivo', 'Referencia')
        valores = [(str(x.pk), x.creado_en, x.get_tipo_display(), x.bodega.nombre, x.producto.nombre, x.lote.codigo if x.lote else '', x.cantidad, x.saldo_anterior, x.saldo_posterior, x.responsable.username, x.motivo, x.referencia) for x in filas]
        tipo = 'movimientos'
    if len(valores) > 5000:
        raise PermissionDenied('El límite de exportación es 5000 registros.')
    if formato in ('pdf', 'xlsx'):
        respuesta = exportar_tabla(f'Bodega: {tipo}', columnas, valores, formato, f'bodega_{tipo}', 'Registros autorizados')
    elif formato == 'csv':
        salida = StringIO(newline='')
        escritor = csv.writer(salida)
        escritor.writerow(columnas)
        for fila in valores:
            escritor.writerow([("'" + str(v) if isinstance(v, str) and v.lstrip().startswith(('=', '+', '-', '@')) else v) for v in fila])
        respuesta = HttpResponse('\ufeff' + salida.getvalue(), content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = f'attachment; filename="bodega_{tipo}.csv"'
    else:
        raise Http404('Formato no disponible.')
    with transaction.atomic():
        registrar_accion_segura(request.user, 'exportar_bodega_operacion', 'bodega', None,
                                nuevos={'tipo': tipo, 'formato': formato, 'cantidad': len(valores)})
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta


@never_cache
@require_GET
def despachos(request):
    exigir_administrador(request.user)
    qs = DespachoInventario.objects.select_related('bodega', 'responsable').order_by('-creado_en')
    estado = request.GET.get('estado', '').strip()
    buscar = request.GET.get('buscar', '').strip()
    if estado in dict(DespachoInventario.ESTADOS):
        qs = qs.filter(estado=estado)
    if buscar:
        qs = qs.filter(Q(destino__icontains=buscar) | Q(motivo__icontains=buscar))
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(
        titulo='Despachos', objetos=Paginator(qs, 50).get_page(request.GET.get('page')),
        formulario=DespachoForm(), tipo='despachos'))


@require_POST
def crear_despacho(request):
    exigir_administrador(request.user)
    formulario = DespachoForm(request.POST)
    if formulario.is_valid():
        with transaction.atomic():
            despacho = formulario.save(commit=False)
            despacho.responsable = request.user
            despacho.save()
            registrar_accion_segura(request.user, 'crear_despacho', 'bodega', despacho,
                                    nuevos={'destino': despacho.destino, 'estado': despacho.estado})
        return redirect('administrador_despacho_detalle', despacho.pk)
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Despachos', formulario=formulario, tipo='despachos'), status=400)


@never_cache
@require_GET
def despacho_detalle(request, pk):
    exigir_administrador(request.user)
    despacho = get_object_or_404(DespachoInventario.objects.prefetch_related('detalles__producto', 'detalles__lote'), pk=pk)
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(
        titulo=f'Despacho {despacho.pk}', despacho=despacho, formulario=DetalleDespachoForm(), tipo='despacho_detalle'))


@require_POST
def despacho_detalle_agregar(request, pk):
    exigir_administrador(request.user)
    despacho = get_object_or_404(DespachoInventario, pk=pk)
    if despacho.estado != DespachoInventario.BORRADOR:
        raise PermissionDenied('El despacho confirmado o cancelado es inmutable.')
    formulario = DetalleDespachoForm(request.POST)
    if formulario.is_valid():
        detalle = formulario.save(commit=False)
        detalle.despacho = despacho
        if detalle.lote_id and detalle.lote.producto_id != detalle.producto_id:
            formulario.add_error('lote', 'El lote no corresponde al producto.')
        else:
            detalle.save()
            return redirect('administrador_despacho_detalle', despacho.pk)
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo=f'Despacho {despacho.pk}', despacho=despacho, formulario=formulario, tipo='despacho_detalle'), status=400)


@require_POST
def despacho_confirmar(request, pk):
    exigir_administrador(request.user)
    despacho = get_object_or_404(DespachoInventario, pk=pk)
    confirmar_despacho(request.user, despacho)
    return redirect('administrador_despachos')


@require_POST
def despacho_cancelar(request, pk):
    exigir_administrador(request.user)
    despacho = get_object_or_404(DespachoInventario, pk=pk)
    cancelar_despacho(request.user, despacho)
    return redirect('administrador_despachos')


@never_cache
@require_GET
def prestamos(request):
    exigir_administrador(request.user)
    qs = PrestamoHerramientaInventario.objects.select_related('herramienta', 'bodega', 'trabajador', 'responsable').order_by('-entregada_en')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(
        titulo='Préstamos y devoluciones', objetos=Paginator(qs, 50).get_page(request.GET.get('page')),
        formulario=PrestamoForm(), formulario_devolucion=DevolucionForm(), tipo='prestamos'))


@require_POST
def crear_prestamo(request):
    exigir_administrador(request.user)
    formulario = PrestamoForm(request.POST)
    if formulario.is_valid():
        try:
            crear_prestamo_herramienta(request.user, **formulario.cleaned_data)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_prestamos')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Préstamos y devoluciones', formulario=formulario, formulario_devolucion=DevolucionForm(), tipo='prestamos'), status=400)


@require_POST
def devolver_prestamo(request):
    exigir_administrador(request.user)
    formulario = DevolucionForm(request.POST)
    if formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            devolver_herramienta(request.user, datos['prestamo'], datos['cantidad'], datos['motivo'])
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_prestamos')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Préstamos y devoluciones', formulario=PrestamoForm(), formulario_devolucion=formulario, tipo='prestamos'), status=400)


@require_POST
def transferencia(request):
    exigir_administrador(request.user)
    formulario = TransferenciaForm(request.POST)
    if formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            transferir(request.user, idempotencia=uuid.uuid4(), **datos)
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_transferencias')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Transferencias', formulario=formulario, tipo='transferencias'), status=400)


@never_cache
@require_GET
def transferencias(request):
    exigir_administrador(request.user)
    qs = TransferenciaInventario.objects.select_related('origen', 'destino', 'producto', 'responsable').order_by('-creado_en')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Transferencias', objetos=Paginator(qs, 50).get_page(request.GET.get('page')), formulario=TransferenciaForm(), tipo='transferencias'))


@require_POST
def ajuste(request):
    exigir_administrador(request.user)
    formulario = AjusteForm(request.POST)
    if formulario.is_valid():
        datos = formulario.cleaned_data
        try:
            ajustar(request.user, idempotencia=uuid.uuid4(), existencia=datos['existencia'], cantidad=datos['cantidad'], motivo=datos['motivo'], referencia=datos['referencia'])
        except ValidationError as error:
            formulario.add_error(None, error)
        else:
            return redirect('administrador_ajustes')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Ajustes', formulario=formulario, tipo='ajustes'), status=400)


@never_cache
@require_GET
def ajustes(request):
    exigir_administrador(request.user)
    qs = AjusteInventario.objects.select_related('existencia__producto', 'existencia__bodega', 'responsable').order_by('-creado_en')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Ajustes', objetos=Paginator(qs, 50).get_page(request.GET.get('page')), formulario=AjusteForm(), tipo='ajustes'))


@never_cache
@require_GET
def alertas(request):
    exigir_administrador(request.user)
    dias = request.GET.get('dias', '30')
    try:
        dias = max(0, min(365, int(dias)))
    except ValueError:
        dias = 30
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Alertas de inventario', alertas=alertas_inventario(dias_vencimiento=dias), dias=dias, tipo='alertas'))


@never_cache
@require_GET
def historial(request):
    exigir_administrador(request.user)
    movimientos = MovimientoInventario.objects.select_related('producto', 'bodega', 'lote', 'responsable').order_by('-creado_en')
    return render(request, 'pagina/administrador_bodega_operacion.html', _contexto(titulo='Historial de movimientos', objetos=Paginator(movimientos, 50).get_page(request.GET.get('page')), tipo='historial'))
