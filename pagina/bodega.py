"""Recepciones básicas de bodega, sin permisos de administración para operarios."""
import uuid

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import DatabaseError, IntegrityError
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from pymongo.errors import PyMongoError

from .acceso import puede_gestionar_bodega
from .models import RecepcionBodega
from .operaciones import contexto
from .transacciones import transaction
from .recepciones import exigir_integridad_inventario


class RecepcionBodegaForm(forms.ModelForm):
    solicitud = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)

    class Meta:
        model = RecepcionBodega
        fields = ('producto', 'ubicacion', 'kilos', 'cajas', 'observaciones')
        widgets = {'observaciones': forms.Textarea(attrs={'rows': 3}),
                   'kilos': forms.NumberInput(attrs={'min': '0.01', 'step': '0.01'})}


@transaction.atomic
def guardar_recepcion(usuario, datos):
    exigir_integridad_inventario()
    if not puede_gestionar_bodega(usuario):
        raise PermissionDenied
    valores = {campo: datos[campo] for campo in RecepcionBodegaForm.Meta.fields}
    recepcion, nueva = RecepcionBodega.objects.get_or_create(
        pk=datos['solicitud'], defaults={**valores, 'responsable': usuario},
    )
    if not nueva and (recepcion.responsable_id != usuario.pk or any(getattr(recepcion, campo) != valor for campo, valor in valores.items())):
        raise forms.ValidationError('La solicitud ya corresponde a otra recepción.')
    if nueva:
        from .auditoria import registrar_accion_segura
        nuevos = {**valores, 'kilos': format(valores['kilos'], 'f')}
        registrar_accion_segura(usuario, 'registrar_entrada', 'bodega', recepcion, nuevos=nuevos)
    return recepcion


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def panel(request):
    if not puede_gestionar_bodega(request.user):
        raise PermissionDenied
    formulario = RecepcionBodegaForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and formulario.is_valid():
        try:
            guardar_recepcion(request.user, formulario.cleaned_data)
        except forms.ValidationError as error:
            formulario.add_error(None, error)
        except (DatabaseError, IntegrityError, PyMongoError):
            formulario.add_error(None, 'No se pudo confirmar el registro. Reenvía este formulario para comprobarlo sin duplicarlo.')
        else:
            messages.success(request, 'Recepción de bodega guardada correctamente.')
            return redirect('bodega')
    recepciones = RecepcionBodega.objects.select_related('responsable').all()
    datos = contexto(request.user)
    datos.update(formulario=formulario, pagina=Paginator(recepciones, 40).get_page(request.GET.get('page')),
                 totales=recepciones.aggregate(kilos=Sum('kilos'), cajas=Sum('cajas')))
    return render(request, 'pagina/bodega.html', datos)
