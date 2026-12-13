from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivateDocumentStorage(FileSystemStorage):
    """Almacenamiento sin URL pública; la descarga siempre pasa por una vista autorizada."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('location', settings.CONTRATOS_DOCUMENTOS_ROOT)
        kwargs.setdefault('base_url', None)
        super().__init__(*args, **kwargs)


private_document_storage = PrivateDocumentStorage()
