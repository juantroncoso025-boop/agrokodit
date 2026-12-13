"""Precios de producción por kilo: configuración manual y auditoría."""
from decimal import Decimal, ROUND_HALF_UP

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .acceso import puede_consultar_precios
from .identificadores import JsonResponse, de_base, publico
from .dinero import pesos
from .models import HistorialPrecioFruta, PrecioFruta, VariedadManzana
from .operaciones import contexto
from .roles import ADMINISTRADOR, obtener_rol, roles_requeridos
from .transacciones import obtener_bloqueado, transaction

PENDIENTE = 'Precio pendiente de configuración'


class PrecioFrutaForm(forms.ModelForm):
    variedad = forms.ModelChoiceField(label='Variedad de manzana', queryset=VariedadManzana.objects.none(),
                                     empty_label='Selecciona una variedad')

    class Meta:
        model = PrecioFruta
        fields = ('variedad', 'precio')
        labels = {'precio': 'Precio por kilo (CLP)'}
        widgets = {'precio': forms.NumberInput(attrs={'min': '0', 'step': '0.01', 'placeholder': 'Ingresa el precio'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['variedad'].queryset = VariedadManzana.objects.all()
        if self.instance.pk:
            self.fields['variedad'].disabled = True


class VariedadManzanaForm(forms.ModelForm):
    class Meta:
        model = VariedadManzana
        fields = ('nombre',)
        widgets = {'nombre': forms.TextInput(attrs={'placeholder': 'Ej.: Manzana Ambrosia'})}

    def clean_nombre(self):
        nombre = ' '.join(self.cleaned_data['nombre'].split())
        if VariedadManzana.objects.filter(clave=VariedadManzana.normalizar(nombre)).exists():
            raise forms.ValidationError('Esta variedad ya existe.')
        return nombre


@transaction.atomic
def guardar_precio(variedad, valor, usuario):
    if obtener_rol(usuario) != ADMINISTRADOR:
        raise PermissionDenied
    variedad = obtener_bloqueado(VariedadManzana.objects.all(), pk=variedad.pk)
    precio = PrecioFruta.objects.filter(variedad=variedad).first()
    anterior = None
    if precio is not None:
        precio = obtener_bloqueado(PrecioFruta.objects.all(), pk=precio.pk)
        anterior = precio.precio
    else:
        precio = PrecioFruta(variedad=variedad, fruta=variedad.nombre, unidad_pago='kilos')
    precio.precio = valor
    precio.clave = PrecioFruta.normalizar(precio.fruta)
    precio.actualizada_por = usuario
    precio.full_clean()
    precio.save()
    HistorialPrecioFruta.objects.create(precio=precio, fruta=variedad.nombre, precio_anterior=anterior,
                                       precio_nuevo=valor, responsable=usuario,
                                       accion='crear' if anterior is None else 'editar')
    from .auditoria import registrar_accion_segura
    registrar_accion_segura(
        usuario, 'crear_precio' if anterior is None else 'modificar_precio',
        'precios', precio,
        anteriores={'precio': str(anterior) if anterior is not None else ''},
        nuevos={'precio': str(valor), 'variedad': variedad.nombre},
    )
    return precio


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def gestionar(request, pk=None):
    es_admin = obtener_rol(request.user) == ADMINISTRADOR
    if not puede_consultar_precios(request.user) or (not es_admin and (request.method == 'POST' or pk is not None)):
        raise PermissionDenied
    precio = get_object_or_404(PrecioFruta, pk=pk, variedad__isnull=False) if pk is not None else None
    inicial = {}
    if es_admin and request.GET.get('variedad'):
        try:
            inicial['variedad'] = de_base(request.GET['variedad'])
        except (ValueError, TypeError):
            pass
    formulario = PrecioFrutaForm(request.POST if request.method == 'POST' else None,
                                instance=precio, initial=inicial) if es_admin else None
    if request.method == 'POST' and formulario.is_valid():
        try:
            guardar_precio(formulario.cleaned_data['variedad'], formulario.cleaned_data['precio'], request.user)
        except IntegrityError:
            formulario.add_error(None, 'Otro administrador actualizó el precio. Consulta el valor actual e inténtalo de nuevo.')
        else:
            messages.success(request, 'Precio guardado. Se aplicará al valor de producción de las nuevas cosechas.')
            return redirect('precios_frutas')
    precios = {p.variedad_id: p for p in PrecioFruta.objects.filter(variedad__isnull=False).select_related('actualizada_por')}
    filas = [{'variedad': variedad, 'precio': precios.get(variedad.pk)} for variedad in VariedadManzana.objects.all()]
    movimientos = HistorialPrecioFruta.objects.select_related('responsable', 'precio') if es_admin else HistorialPrecioFruta.objects.none()
    filtro_historial = request.GET.get('historial', '') if es_admin else ''
    if filtro_historial:
        try:
            movimientos = movimientos.filter(precio_id=de_base(filtro_historial))
        except (ValueError, TypeError):
            movimientos = movimientos.none()
    datos = contexto(request.user)
    datos.update(formulario=formulario, precio_editado=precio, filas_precios=filas,
                 historial=Paginator(movimientos, 25).get_page(request.GET.get('page')),
                 filtro_historial=filtro_historial,
                 precios_anteriores=PrecioFruta.objects.filter(variedad__isnull=True) if es_admin else [])
    return render(request, 'pagina/precios_frutas.html', datos, status=400 if request.method == 'POST' else 200)


@roles_requeridos(ADMINISTRADOR)
@require_http_methods(['GET', 'POST'])
@never_cache
def agregar_variedad(request):
    formulario = VariedadManzanaForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and formulario.is_valid():
        try:
            with transaction.atomic():
                variedad = formulario.save(commit=False)
                variedad.creada_por = request.user
                variedad.save()
        except IntegrityError:
            formulario.add_error('nombre', 'Esta variedad ya existe.')
        else:
            messages.success(request, 'Variedad agregada sin precio. Configura su precio cuando corresponda.')
            return redirect('precios_frutas')
    datos = contexto(request.user)
    datos.update(formulario=formulario, titulo='Agregar variedad de manzana', volver=reverse('precios_frutas'))
    return render(request, 'pagina/formulario_registro.html', datos,
                  status=400 if request.method == 'POST' else 200)


@login_required
@require_GET
@never_cache
def consultar(request):
    if not puede_consultar_precios(request.user):
        raise PermissionDenied
    if not request.GET.get('variedad'):
        return JsonResponse({'error': 'Selecciona una variedad válida.'}, status=400)
    try:
        variedad = get_object_or_404(VariedadManzana, pk=de_base(request.GET.get('variedad', '')))
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Selecciona una variedad válida.'}, status=400)
    cantidad = forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))
    try:
        kilos = cantidad.clean(request.GET.get('kilos')) if request.GET.get('kilos') else None
    except forms.ValidationError:
        return JsonResponse({'error': 'Ingresa una cantidad de kilos válida.'}, status=400)
    precio = PrecioFruta.objects.filter(variedad=variedad).first()
    valor = (kilos * precio.precio).quantize(Decimal('1'), rounding=ROUND_HALF_UP) if precio is not None and kilos is not None else None
    return JsonResponse({'variedad': publico(variedad.pk), 'nombre': variedad.nombre,
                         'precio_kilo': str(precio.precio) if precio is not None else None,
                         'precio_texto': pesos(precio.precio) if precio is not None else PENDIENTE,
                         'actualizada_en': precio.actualizada_en.isoformat() if precio is not None else None,
                         'valor_produccion': str(valor) if valor is not None else None,
                         'valor_texto': pesos(valor) if valor is not None else (PENDIENTE if precio is None else 'Ingresa los kilos')})
