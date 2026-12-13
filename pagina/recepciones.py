"""Recepciones de producto vinculadas a cosechas, con entregas parciales seguras."""
import uuid
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from pymongo.errors import PyMongoError

from .acceso import puede_gestionar_bodega
from .models import Cosecha, RecepcionBodega
from .operaciones import contexto
from .transacciones import obtener_bloqueado, transaction


def exigir_integridad_inventario():
    """Bloquea escrituras si el backend activo no acredita atomicidad segura."""
    if getattr(settings, 'MONGODB_ACTIVO', False) and not getattr(settings, 'INVENTARIO_MONGODB_INTEGRIDAD_ACREDITADA', False):
        raise PermissionDenied('Las escrituras de inventario están bloqueadas: el backend no acredita integridad multidocumento.')


class RecepcionProductoForm(forms.ModelForm):
    solicitud = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)
    cosecha = forms.ModelChoiceField(queryset=Cosecha.objects.none(), label='Cosecha entregada')

    class Meta:
        model = RecepcionBodega
        fields = ('cosecha', 'ubicacion', 'kilos', 'cajas', 'calidad', 'estado', 'observaciones')
        widgets = {'observaciones': forms.Textarea(attrs={'rows': 3}),
                   'kilos': forms.NumberInput(attrs={'min': '0.01', 'step': '0.01'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cosecha'].queryset = Cosecha.objects.select_related('trabajador', 'planilla', 'variedad').filter(kilos__gt=0)
        self.fields['cosecha'].label_from_instance = lambda c: (
            f'{c.planilla.fecha:%d/%m/%Y} · {c.trabajador.nombre_completo} · '
            f'{c.fruta or "Sin variedad"} · {c.predio or "Sin predio"} / {c.huerto or "Sin huerto"} / '
            f'{c.planilla.cuartel} · {c.kilos} kg · #{c.pk}'
        )
        self.fields['cosecha'].help_text = 'El cosechador, variedad, predio, huerto y cuartel se toman de la cosecha seleccionada. Puedes registrar entregas parciales.'


@transaction.atomic
def guardar_producto(usuario, datos):
    exigir_integridad_inventario()
    if not puede_gestionar_bodega(usuario):
        raise PermissionDenied
    campos = RecepcionProductoForm.Meta.fields
    anterior = RecepcionBodega.objects.filter(pk=datos['solicitud']).first()
    if anterior:
        if anterior.responsable_id != usuario.pk or any(getattr(anterior, campo) != datos[campo] for campo in campos):
            raise forms.ValidationError('Esta solicitud ya corresponde a otra recepción. No se registró de nuevo.')
        return anterior
    cosecha = obtener_bloqueado(Cosecha.objects.all(), pk=datos['cosecha'].pk)
    recibidos = cosecha.recepciones.aggregate(kilos=Sum('kilos'))['kilos'] or Decimal('0')
    if datos['kilos'] <= 0 or recibidos + datos['kilos'] > cosecha.kilos:
        raise forms.ValidationError(f'Quedan {cosecha.kilos - recibidos} kg pendientes de esta cosecha. No puedes recibir kilos adicionales.')
    recepcion = RecepcionBodega(
        pk=datos['solicitud'], **{campo: datos[campo] for campo in campos},
        responsable=usuario, producto=cosecha.fruta or 'Producto sin variedad',
        trabajador=cosecha.trabajador, variedad=cosecha.variedad,
        predio=cosecha.predio, huerto=cosecha.huerto, cuartel=cosecha.planilla.cuartel,
    )
    recepcion.full_clean()
    recepcion.save(force_insert=True)
    from .auditoria import registrar_accion_segura
    registrar_accion_segura(usuario, 'registrar_salida', 'bodega', recepcion,
                            nuevos={'cosecha': str(cosecha.pk), 'kilos': str(datos['kilos']), 'cajas': datos['cajas']})
    return recepcion


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def panel(request):
    if not puede_gestionar_bodega(request.user):
        raise PermissionDenied
    formulario = RecepcionProductoForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and formulario.is_valid():
        try:
            guardar_producto(request.user, formulario.cleaned_data)
        except forms.ValidationError as error:
            formulario.add_error(None, error)
        except (DatabaseError, PyMongoError):
            formulario.add_error(None, 'No se pudo confirmar la recepción. Reintenta el mismo formulario para comprobarlo sin duplicar.')
        else:
            messages.success(request, 'Recepción de producto guardada y vinculada a su cosecha.')
            return redirect('recepcion_producto')
    registros = RecepcionBodega.objects.select_related('trabajador', 'variedad', 'responsable').filter(cosecha__isnull=False)
    datos = contexto(request.user)
    datos.update(formulario=formulario, pagina=Paginator(registros, 40).get_page(request.GET.get('page')),
                 total_recibido=registros.aggregate(kilos=Sum('kilos'))['kilos'] or Decimal('0'))
    return render(request, 'pagina/recepcion_producto.html', datos)
