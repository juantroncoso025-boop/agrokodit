import os
import re
from datetime import date

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .acceso import trabajadores_visibles
from .auditoria import registrar_accion_segura
from .models import AnexoContrato, ContratoLaboral, HistorialContrato, Huerto, Trabajador
from .operaciones import contexto
from .roles import ADMINISTRADOR, RECURSOS_HUMANOS, obtener_rol, puede
from .transacciones import transaction


def exigir_contratos(usuario):
    if obtener_rol(usuario) not in (ADMINISTRADOR, RECURSOS_HUMANOS) or not puede(usuario, 'pagina.gestionar_contratos'):
        raise PermissionDenied


def _documento_valido(archivo):
    if not archivo:
        return
    maximo = getattr(settings, 'CONTRATOS_DOCUMENTO_MAX_BYTES', 5 * 1024 * 1024)
    if archivo.size > maximo:
        raise ValidationError('El PDF supera el tamaño máximo permitido.')
    nombre = os.path.basename(archivo.name)
    if nombre != archivo.name or not re.fullmatch(r'[\w .()\-]+\.pdf', nombre, re.IGNORECASE):
        raise ValidationError('El nombre del documento no es válido.')
    if archivo.content_type not in ('application/pdf', 'application/octet-stream'):
        raise ValidationError('El documento debe ser un PDF.')
    posicion = archivo.tell() if hasattr(archivo, 'tell') else 0
    encabezado = archivo.read(5)
    if hasattr(archivo, 'seek'):
        archivo.seek(posicion)
    if encabezado != b'%PDF-':
        raise ValidationError('El contenido no corresponde a un PDF válido.')


class ContratoForm(forms.ModelForm):
    motivo = forms.CharField(required=False, max_length=500, label='Motivo', widget=forms.Textarea(attrs={'rows': 2}))

    class Meta:
        model = ContratoLaboral
        fields = ('identificador', 'trabajador', 'tipo', 'cargo_contractual', 'fecha_inicio', 'fecha_termino', 'obra_faena', 'remuneracion', 'moneda', 'horas_semanales', 'distribucion_jornada', 'lugar_trabajo', 'huerto', 'estado', 'observaciones', 'documento')
        widgets = {'fecha_inicio': forms.DateInput(attrs={'type': 'date'}), 'fecha_termino': forms.DateInput(attrs={'type': 'date'}), 'observaciones': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).filter(Q(activo=True) | Q(pk=self.instance.trabajador_id)).order_by('primer_apellido', 'primer_nombre')
        self.fields['huerto'].queryset = Huerto.objects.filter(activo=True).order_by('nombre')
        if not self.instance.responsable_id:
            self.instance.responsable = actor

    def clean_documento(self):
        archivo = self.cleaned_data.get('documento')
        _documento_valido(archivo)
        return archivo

    def clean_motivo(self):
        motivo = self.cleaned_data.get('motivo', '').strip()
        if not self.instance._state.adding and len(motivo) < 5:
            raise ValidationError('La corrección requiere un motivo de al menos 5 caracteres.')
        return motivo

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        for campo in self.Meta.fields:
            if campo != 'documento' and campo in datos:
                setattr(self.instance, campo, datos[campo])
        self.instance.full_clean()
        return datos


class AnexoForm(forms.ModelForm):
    class Meta:
        model = AnexoContrato
        fields = ('tipo_modificacion', 'fecha_vigencia', 'motivo', 'informacion_modificada', 'documento')
        widgets = {'fecha_vigencia': forms.DateInput(attrs={'type': 'date'}), 'motivo': forms.Textarea(attrs={'rows': 2}), 'informacion_modificada': forms.Textarea(attrs={'rows': 4})}

    def clean_documento(self):
        archivo = self.cleaned_data.get('documento')
        _documento_valido(archivo)
        return archivo

    def clean(self):
        datos = super().clean()
        if datos.get('motivo') and len(datos['motivo'].strip()) < 5:
            self.add_error('motivo', 'Indica un motivo de al menos 5 caracteres.')
        return datos


class FiltroContratoForm(forms.Form):
    buscar = forms.CharField(required=False, max_length=120, label='RUT, nombre o apellido')
    tipo = forms.ChoiceField(required=False, choices=[('', 'Todos los tipos'), *ContratoLaboral.Tipo.choices])
    estado = forms.ChoiceField(required=False, choices=[('', 'Toda vigencia'), *ContratoLaboral.Estado.choices])
    cargo = forms.CharField(required=False, max_length=120, label='Cargo contractual')
    huerto = forms.ModelChoiceField(required=False, queryset=Huerto.objects.none())
    inicio_desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    termino_hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    proximos = forms.BooleanField(required=False, label='Próximos vencimientos')

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['huerto'].queryset = Huerto.objects.order_by('nombre')


def base(request):
    datos = contexto(request.user)
    datos['url_panel_rrhh_contratos'] = reverse('rrhh_contratos_panel')
    return datos


def estado_actual(contrato):
    return contrato.estado_vigencia()


def _aplicar_filtros(qs, form):
    if not form.is_valid():
        return qs.none()
    d = form.cleaned_data
    texto = (d.get('buscar') or '').strip()
    if texto:
        qs = qs.filter(Q(trabajador__rut__icontains=texto) | Q(trabajador__primer_nombre__icontains=texto) | Q(trabajador__primer_apellido__icontains=texto) | Q(trabajador__segundo_apellido__icontains=texto))
    if d.get('tipo'):
        qs = qs.filter(tipo=d['tipo'])
    if d.get('estado'):
        qs = [c for c in qs if estado_actual(c) == d['estado']]
    if d.get('cargo'):
        qs = qs.filter(cargo_contractual__icontains=d['cargo'].strip()) if hasattr(qs, 'filter') else [c for c in qs if d['cargo'].lower() in c.cargo_contractual.lower()]
    if d.get('huerto'):
        qs = qs.filter(huerto=d['huerto']) if hasattr(qs, 'filter') else [c for c in qs if c.huerto_id == d['huerto'].pk]
    if d.get('inicio_desde'):
        qs = qs.filter(fecha_inicio__gte=d['inicio_desde']) if hasattr(qs, 'filter') else [c for c in qs if c.fecha_inicio >= d['inicio_desde']]
    if d.get('termino_hasta'):
        qs = qs.filter(fecha_termino__lte=d['termino_hasta']) if hasattr(qs, 'filter') else [c for c in qs if c.fecha_termino and c.fecha_termino <= d['termino_hasta']]
    if d.get('proximos'):
        qs = [c for c in qs if estado_actual(c) == ContratoLaboral.Estado.PROXIMO]
    return qs


def contrato_valores(objeto):
    return {
        'identificador': objeto.identificador, 'trabajador_id': str(objeto.trabajador_id), 'tipo': objeto.tipo,
        'cargo_contractual': objeto.cargo_contractual, 'fecha_inicio': str(objeto.fecha_inicio),
        'fecha_termino': str(objeto.fecha_termino or ''), 'obra_faena': objeto.obra_faena,
        'remuneracion': str(objeto.remuneracion), 'moneda': objeto.moneda, 'horas_semanales': str(objeto.horas_semanales),
        'distribucion_jornada': objeto.distribucion_jornada, 'lugar_trabajo': objeto.lugar_trabajo,
        'huerto_id': str(objeto.huerto_id or ''), 'estado': objeto.estado, 'observaciones': objeto.observaciones,
        'documento': bool(objeto.documento),
    }


def auditar_contrato(objeto, usuario, accion, anterior=None, motivo='', anexo=None):
    historial = HistorialContrato.objects.create(contrato=objeto, anexo=anexo, responsable=usuario, accion=accion, motivo=motivo, cambios={'antes': anterior or {}, 'despues': contrato_valores(objeto)})
    # La auditoría global recibe solo metadatos, nunca remuneraciones ni contenido documental.
    registrar_accion_segura(usuario, accion, 'contratos', objeto, anteriores={'identificador': objeto.identificador, 'estado': (anterior or {}).get('estado', '')}, nuevos={'identificador': objeto.identificador, 'estado': objeto.estado, 'tiene_documento': bool(objeto.documento)})
    return historial


def _superpuesto(trabajador, inicio, termino, excluir=None):
    qs = ContratoLaboral.objects.filter(trabajador=trabajador).exclude(pk=excluir) if excluir else ContratoLaboral.objects.filter(trabajador=trabajador)
    for contrato in qs:
        final = contrato.fecha_termino or date.max
        nuevo_final = termino or date.max
        if inicio <= final and contrato.fecha_inicio <= nuevo_final:
            return contrato
    return None


def _limpiar_archivo(objeto, nombre):
    if nombre and getattr(objeto, 'documento', None):
        try:
            objeto.documento.storage.delete(nombre)
        except OSError:
            pass


@login_required
@require_GET
@never_cache
def panel(request):
    exigir_contratos(request.user)
    form = FiltroContratoForm(request.GET or None, actor=request.user)
    qs = ContratoLaboral.objects.select_related('trabajador', 'huerto', 'responsable').filter(trabajador__in=trabajadores_visibles(request.user))
    contratos = _aplicar_filtros(qs, form) if request.GET else qs
    todos = list(qs)
    activos = trabajadores_visibles(request.user).filter(activo=True)
    proximos = [c for c in todos if estado_actual(c) == ContratoLaboral.Estado.PROXIMO]
    datos = base(request)
    datos.update(form=form, contratos=contratos, indicadores={estado: sum(estado_actual(c) == estado for c in todos) for estado in ContratoLaboral.Estado.values}, sin_contrato=activos.exclude(pk__in=ContratoLaboral.objects.values('trabajador_id')), proximos=proximos)
    return render(request, 'pagina/recursos_humanos_contratos.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar(request, pk=None):
    exigir_contratos(request.user)
    instancia = get_object_or_404(ContratoLaboral.objects.select_related('trabajador'), pk=pk) if pk else None
    anterior = contrato_valores(instancia) if instancia else None
    form = ContratoForm(request.POST or None, request.FILES or None, instance=instancia, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        superpuesto = _superpuesto(form.cleaned_data['trabajador'], form.cleaned_data['fecha_inicio'], form.cleaned_data.get('fecha_termino'), instancia.pk if instancia else None)
        if superpuesto:
            form.add_error(None, 'Existe otro contrato del trabajador con fechas superpuestas. Revisa la situación antes de continuar.')
        elif instancia and instancia.documento and form.cleaned_data.get('documento'):
            form.add_error('documento', 'El documento firmado existente no se reemplaza; registra un anexo.')
        else:
            nombre_archivo = None
            try:
                with transaction.atomic():
                    objeto = form.save(commit=False)
                    objeto.responsable = instancia.responsable if instancia else request.user
                    objeto.actualizado_en = timezone.now()
                    objeto.full_clean()
                    objeto.save()
                    nombre_archivo = objeto.documento.name if objeto.documento else None
                    auditar_contrato(objeto, request.user, 'corregir_contrato' if instancia else 'crear_contrato', anterior, form.cleaned_data.get('motivo', ''))
            except (ValidationError, IntegrityError):
                if nombre_archivo and not instancia:
                    _limpiar_archivo(objeto, nombre_archivo)
                form.add_error(None, 'No se pudo confirmar el contrato. Revisa los datos y el identificador.')
            except Exception:
                if nombre_archivo and not instancia:
                    _limpiar_archivo(objeto, nombre_archivo)
                raise
            else:
                return redirect('rrhh_contratos_panel')
    datos = base(request); datos.update(form=form, titulo='Corregir contrato' if instancia else 'Registrar contrato', contrato=instancia)
    return render(request, 'pagina/recursos_humanos_contrato_form.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def anexo(request, pk):
    exigir_contratos(request.user)
    contrato = get_object_or_404(ContratoLaboral.objects.select_related('trabajador'), pk=pk)
    form = AnexoForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        nombre_archivo = None
        try:
            with transaction.atomic():
                objeto = form.save(commit=False); objeto.contrato = contrato; objeto.responsable = request.user; objeto.save()
                nombre_archivo = objeto.documento.name if objeto.documento else None
                auditar_contrato(contrato, request.user, 'registrar_anexo', motivo=objeto.motivo, anexo=objeto)
        except Exception:
            if nombre_archivo:
                _limpiar_archivo(objeto, nombre_archivo)
            raise
        return redirect('rrhh_contrato_historial', pk=contrato.pk)
    datos = base(request); datos.update(form=form, contrato=contrato, titulo='Registrar anexo')
    return render(request, 'pagina/recursos_humanos_anexo_form.html', datos)


@login_required
@require_POST
@never_cache
def finalizar(request, pk):
    exigir_contratos(request.user)
    contrato = get_object_or_404(ContratoLaboral, pk=pk)
    motivo = (request.POST.get('motivo') or '').strip(); fecha = request.POST.get('fecha_termino')
    if len(motivo) < 5 or not fecha:
        return HttpResponse('La finalización requiere fecha y motivo.', status=400)
    try:
        termino = date.fromisoformat(fecha)
    except ValueError:
        return HttpResponse('La fecha de término no es válida.', status=400)
    anterior = contrato_valores(contrato)
    with transaction.atomic():
        contrato.fecha_termino = termino; contrato.estado = ContratoLaboral.Estado.FINALIZADO; contrato.observaciones = request.POST.get('observaciones', contrato.observaciones); contrato.actualizado_en = timezone.now(); contrato.full_clean(); contrato.save(); auditar_contrato(contrato, request.user, 'finalizar_contrato', anterior, motivo)
    return redirect('rrhh_contratos_panel')


@login_required
@require_GET
@never_cache
def historial(request, pk):
    exigir_contratos(request.user)
    contrato = get_object_or_404(ContratoLaboral.objects.select_related('trabajador'), pk=pk)
    datos = base(request); datos.update(contrato=contrato, movimientos=contrato.historial.select_related('responsable', 'anexo').all(), anexos=contrato.anexos.select_related('responsable').all())
    return render(request, 'pagina/recursos_humanos_contrato_historial.html', datos)


@login_required
@require_GET
@never_cache
def descargar(request, tipo, pk):
    exigir_contratos(request.user)
    if tipo == 'contrato':
        objeto = get_object_or_404(ContratoLaboral, pk=pk); archivo = objeto.documento
    elif tipo == 'anexo':
        objeto = get_object_or_404(AnexoContrato, pk=pk); archivo = objeto.documento
    else:
        raise Http404
    if not archivo:
        raise Http404
    respuesta = FileResponse(archivo.open('rb'), content_type='application/pdf')
    respuesta['Content-Disposition'] = f'attachment; filename="{os.path.basename(archivo.name)}"'
    respuesta['Cache-Control'] = 'no-store'
    return respuesta
