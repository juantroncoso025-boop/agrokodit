import os
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings_atlas'
import django
django.setup()
from django.contrib.auth.models import User
from django.test import RequestFactory
from pagina.precios import gestionar
from pagina.models import PrecioFruta
from pagina.roles import ADMINISTRADOR, obtener_rol
administrador = next((u for u in User.objects.filter(is_active=True) if obtener_rol(u) == ADMINISTRADOR), None)
assert administrador is not None, 'No hay administrador activo'
request = RequestFactory().get('/frutas/precios/')
request.user = administrador
response = gestionar(request)
assert response.status_code == 200
assert b'Guardar precio' in response.content
print('Atlas: pagina de precios responde 200; catalogo accesible; sin modificar precios.')
print('Precios configurados:', PrecioFruta.objects.count())
