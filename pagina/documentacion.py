import hashlib
import mimetypes
import re
from io import BytesIO
from pathlib import PurePath

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from PIL import Image, UnidentifiedImageError

from .acceso import trabajadores_visibles
from .almacenamiento_privado import private_document_storage
from .auditoria import registrar_accion_segura
from .models import (AnexoContrato, CategoriaDocumento, ContratoLaboral,
                     DocumentoTrabajador, HistorialDocumento, RequisitoDocumental,
                     LicenciaLaboral, Trabajador)
from .operaciones import contexto
from .roles import ADMINISTRADOR, RECURSOS_HUMANOS, obtener_rol, puede
from .transacciones import transaction


EXTENSIONES = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png'}
DEFAULT_CATEGORIAS = (
    ('identificacion', 'Identificación', False), ('contratos', 'Contratos', False),
    ('anexos', 'Anexos', False), ('certificados', 'Certificados', False),
    ('capacitaciones', 'Capacitaciones', False), ('seguridad_laboral', 'Seguridad laboral', False),
    ('vacaciones', 'Vacaciones', False), ('permisos', 'Permisos', False), ('licencias', 'Licencias médicas', True),
)


def exigir_documentacion(usuario):
    if obtener_rol(usuario) not in (ADMINISTRADOR, RECURSOS_HUMANOS) or not puede(usuario, 'pagina.gestionar_documentacion'):
        raise PermissionDenied


def categorias_predeterminadas():
    for clave, nombre, medica in DEFAULT_CATEGORIAS:
        CategoriaDocumento.objects.get_or_create(clave=clave, defaults={'nombre': nombre, 'es_medica': medica})
    return CategoriaDocumento.objects.filter(activa=True).order_by('nombre')


def validar_archivo(archivo):
    if archivo is None:
        raise ValidationError('Selecciona un documento.')
    maximo = 5 * 1024 * 1024
    from django.conf import settings
    maximo = getattr(settings, 'DOCUMENTACION_MAX_BYTES', maximo)
    nombre = PurePath(archivo.name or '').name
    extension = PurePath(nombre).suffix.lower()
    if not nombre or nombre != (archivo.name or '') or extension not in EXTENSIONES or re.search(r'[^A-Za-z0-9._ -]', nombre):
        raise ValidationError('El nombre o tipo de archivo no está permitido.')
    if archivo.size <= 0 or archivo.size > maximo:
        raise ValidationError('El archivo está vacío o supera el tamaño máximo permitido.')
    contenido = archivo.read()
    archivo.seek(0)
    tipo = EXTENSIONES[extension]
    declarado = (getattr(archivo, 'content_type', '') or '').lower()
    if declarado and declarado != tipo:
        raise ValidationError('El tipo MIME declarado no coincide con la extensión.')
    if extension == '.pdf' and not contenido.startswith(b'%PDF-'):
        raise ValidationError('El contenido no corresponde a un PDF válido.')
    if extension == '.pdf' and contenido.startswith(b'%PDF-'):
        try:
            from pypdf import PdfReader
            PdfReader(BytesIO(contenido), strict=True)
        except Exception:
            raise ValidationError('El PDF no tiene una estructura interna vÃ¡lida.') from None
    if extension in {'.jpg', '.jpeg', '.png'}:
        try:
            imagen = Image.open(archivo)
            imagen.verify()
        except (UnidentifiedImageError, OSError):
            raise ValidationError('La imagen está corrupta o no es válida.') from None
        finally:
            archivo.seek(0)
    return hashlib.sha256(contenido).hexdigest(), tipo, nombre


class DocumentoForm(forms.ModelForm):
    motivo = forms.CharField(required=False, max_length=500, widget=forms.Textarea(attrs={'rows': 2}))

    class Meta:
        model = DocumentoTrabajador
        fields = ('trabajador', 'categoria', 'nombre', 'archivo', 'fecha_emision', 'fecha_vencimiento', 'contrato', 'anexo', 'licencia', 'observaciones')
        widgets = {campo: forms.DateInput(attrs={'type': 'date'}) for campo in ('fecha_emision', 'fecha_vencimiento')}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trabajador'].queryset = trabajadores_visibles(actor).order_by('primer_apellido', 'primer_nombre')
        self.fields['categoria'].queryset = categorias_predeterminadas()
        self.fields['contrato'].queryset = ContratoLaboral.objects.filter(trabajador__in=self.fields['trabajador'].queryset).order_by('-fecha_inicio')
        self.fields['anexo'].queryset = AnexoContrato.objects.filter(contrato__trabajador__in=self.fields['trabajador'].queryset).order_by('-fecha_vigencia')
        self.fields['licencia'].queryset = LicenciaLaboral.objects.filter(trabajador__in=self.fields['trabajador'].queryset).order_by('-desde')

    def clean(self):
        datos = super().clean()
        if self.errors:
            return datos
        archivo = datos.get('archivo')
        if archivo:
            datos['hash_archivo'], datos['mime_type'], datos['nombre_seguro'] = validar_archivo(archivo)
            trabajador = datos['trabajador']
            categoria = datos['categoria']
            if DocumentoTrabajador.objects.filter(trabajador=trabajador, categoria=categoria, hash_archivo=datos['hash_archivo']).exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError('Ya existe un documento idéntico para este trabajador y categoría.')
        if datos.get('fecha_vencimiento') and datos.get('fecha_emision') and datos['fecha_vencimiento'] < datos['fecha_emision']:
            raise forms.ValidationError('El vencimiento no puede ser anterior a la emisión.')
        if datos.get('licencia') and not datos['categoria'].es_medica:
            raise forms.ValidationError('Una licencia administrativa debe usar una categoría médica.')
        return datos


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = CategoriaDocumento
        fields = ('clave', 'nombre', 'es_medica', 'activa')


class RequisitoForm(forms.ModelForm):
    class Meta:
        model = RequisitoDocumental
        fields = ('categoria', 'rol_laboral', 'obligatorio', 'activo')

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['categoria'].queryset = categorias_predeterminadas()


def _base(request):
    datos = contexto(request.user)
    datos['url_panel_rrhh_documentacion'] = reverse('rrhh_documentacion_panel')
    return datos


def _historial_auditado(documento, usuario, accion, motivo='', anterior=None):
    historial = HistorialDocumento.objects.create(
        documento=documento, responsable=usuario, accion=accion, motivo=motivo,
        cambios={'antes': anterior or {}, 'despues': {'categoria': documento.categoria.clave, 'estado': documento.estado_vigencia(), 'version': str(documento.pk)}},
    )
    registrar_accion_segura(usuario, accion, 'documentacion', documento, anteriores={'categoria': documento.categoria.clave}, nuevos={'categoria': documento.categoria.clave, 'documento_id': str(documento.pk), 'estado': documento.estado_vigencia()})
    return historial


@login_required
@require_GET
@never_cache
def panel(request):
    exigir_documentacion(request.user)
    categorias = categorias_predeterminadas()
    qs = DocumentoTrabajador.objects.select_related('trabajador', 'categoria', 'responsable').filter(trabajador__in=trabajadores_visibles(request.user))
    buscar = (request.GET.get('buscar') or '').strip()
    if buscar:
        qs = qs.filter(Q(trabajador__rut__icontains=buscar) | Q(trabajador__primer_nombre__icontains=buscar) | Q(trabajador__primer_apellido__icontains=buscar))
    if request.GET.get('categoria'):
        qs = qs.filter(categoria_id=request.GET['categoria'])
    if request.GET.get('estado'):
        qs = [doc for doc in qs if doc.estado_vigencia() == request.GET['estado']]
    if request.GET.get('huerto'):
        qs = qs.filter(trabajador__huerto__nombre__icontains=request.GET['huerto'])
    if request.GET.get('cuadrilla'):
        qs = qs.filter(trabajador__cuadrilla__nombre__icontains=request.GET['cuadrilla'])
    documentos = list(qs)
    estados = {estado: sum(doc.estado_vigencia() == estado for doc in documentos) for estado in ('pendiente', 'vigente', 'proximo', 'vencido', 'archivado')}
    datos = _base(request)
    datos.update(documentos=documentos, categorias=categorias, estados=estados, requisitos=RequisitoDocumental.objects.select_related('categoria').filter(activo=True), trabajadores=trabajadores_visibles(request.user), contratos=ContratoLaboral.objects.exclude(documento='').select_related('trabajador'), anexos=AnexoContrato.objects.exclude(documento='').select_related('contrato__trabajador'))
    return render(request, 'pagina/recursos_humanos_documentacion.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def registrar(request):
    exigir_documentacion(request.user)
    form = DocumentoForm(request.POST or None, request.FILES or None, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        archivo_guardado = None
        try:
            with transaction.atomic():
                documento = form.save(commit=False)
                documento.hash_archivo = form.cleaned_data['hash_archivo']
                documento.mime_type = form.cleaned_data['mime_type']
                documento.tamano = form.cleaned_data['archivo'].size
                documento.nombre = form.cleaned_data.get('nombre') or form.cleaned_data['nombre_seguro']
                documento.responsable = request.user
                documento.version_anterior_id = getattr(request, '_documento_version_anterior', None) or request.POST.get('version_anterior') or None
                documento.save()
                archivo_guardado = documento.archivo.name
                _historial_auditado(documento, request.user, 'crear_documento', form.cleaned_data.get('motivo', ''))
        except Exception:
            if archivo_guardado:
                private_document_storage.delete(archivo_guardado)
            raise
        return redirect('rrhh_documentacion_panel')
    datos = _base(request)
    datos.update(form=form, titulo='Registrar documento laboral')
    return render(request, 'pagina/recursos_humanos_documento_form.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def nueva_version(request, pk):
    exigir_documentacion(request.user)
    anterior = get_object_or_404(DocumentoTrabajador.objects.select_related('trabajador', 'categoria'), pk=pk)
    form = DocumentoForm(request.POST or None, request.FILES or None, actor=request.user, initial={'trabajador': anterior.trabajador_id, 'categoria': anterior.categoria_id, 'nombre': anterior.nombre})
    if request.method == 'POST' and form.is_valid():
        form.instance.version_anterior = anterior
        form.instance.trabajador = anterior.trabajador
        form.instance.categoria = anterior.categoria
        form.instance.archivado = False
        request.POST._mutable = True
        form.data = form.data.copy()
        form.data['trabajador'] = str(anterior.trabajador_id)
        form.data['categoria'] = str(anterior.categoria_id)
        request._documento_version_anterior = anterior.pk
        return registrar(request)
    datos = _base(request)
    datos.update(form=form, titulo='Registrar nueva versión documental', anterior=anterior)
    return render(request, 'pagina/recursos_humanos_documento_form.html', datos)


@login_required
@require_POST
@never_cache
def archivar(request, pk):
    exigir_documentacion(request.user)
    documento = get_object_or_404(DocumentoTrabajador.objects.select_related('categoria'), pk=pk)
    motivo = (request.POST.get('motivo') or '').strip()
    if len(motivo) < 5:
        raise ValidationError('El motivo para archivar es obligatorio.')
    with transaction.atomic():
        documento.archivado = True
        documento.save(update_fields=['archivado'])
        _historial_auditado(documento, request.user, 'archivar_documento', motivo)
    return redirect('rrhh_documentacion_panel')


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def categoria(request):
    exigir_documentacion(request.user)
    form = CategoriaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            objeto = form.save()
            registrar_accion_segura(request.user, 'crear_categoria_documental', 'documentacion', objeto, nuevos={'categoria': objeto.clave})
        return redirect('rrhh_documentacion_panel')
    datos = _base(request)
    datos.update(form=form, titulo='Categoría documental personalizada')
    return render(request, 'pagina/recursos_humanos_documento_form.html', datos)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def requisito(request):
    exigir_documentacion(request.user)
    form = RequisitoForm(request.POST or None, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            objeto = form.save()
            registrar_accion_segura(request.user, 'configurar_requisito_documental', 'documentacion', objeto, nuevos={'categoria': objeto.categoria.clave, 'rol_laboral': objeto.rol_laboral})
        return redirect('rrhh_documentacion_panel')
    datos = _base(request)
    datos.update(form=form, titulo='Configurar requisito documental')
    return render(request, 'pagina/recursos_humanos_documento_form.html', datos)


@login_required
@require_GET
@never_cache
def descargar(request, pk):
    exigir_documentacion(request.user)
    documento = get_object_or_404(DocumentoTrabajador.objects.select_related('categoria'), pk=pk)
    if documento.archivado:
        raise Http404
    registrar_accion_segura(request.user, 'descargar_documento', 'documentacion', documento, nuevos={'documento_id': str(documento.pk), 'categoria': documento.categoria.clave})
    respuesta = FileResponse(documento.archivo.open('rb'), content_type=documento.mime_type)
    respuesta['Content-Disposition'] = f'attachment; filename="{PurePath(documento.nombre).name}"'
    respuesta['Cache-Control'] = 'no-store, private'
    return respuesta
