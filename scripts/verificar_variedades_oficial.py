"""Verificación oficial de solo lectura y conservación de datos existentes."""
import hashlib
import json
import os
import sys
from pathlib import Path

raiz = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(raiz))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from bson import json_util
from django.db import connection
from django.contrib.auth.models import User
from django.test import RequestFactory
from pagina.acceso import puede_consultar_precios
from pagina.models import VariedadManzana, PrecioFruta, HistorialPrecioFruta
from pagina.precios import gestionar, consultar
from pagina.roles import ADMINISTRADOR, obtener_rol

assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit'
anterior = json.loads((raiz/'pruebas/precios_variedades_antes.json').read_text(encoding='utf-8'))
resultados = {}
for coleccion, originales in anterior['registros'].items():
    actuales = {str(d['_id']): hashlib.sha256(json_util.dumps(d, sort_keys=True).encode()).hexdigest()
                for d in connection.database[coleccion].find({})}
    resultados[coleccion + '_conservada'] = actuales == originales
    assert actuales == originales, 'Se encontraron cambios en ' + coleccion
esperadas = {'Manzana Gala', 'Manzana Fuji', 'Manzana Granny Smith', 'Manzana Pink Lady', 'Manzana Red Delicious'}
assert set(VariedadManzana.objects.values_list('nombre', flat=True)) == esperadas
assert PrecioFruta.objects.count() == 0
assert HistorialPrecioFruta.objects.count() == 0
resultados.update(base='agrokodit', variedades_sin_precio=5, precios_predeterminados=0)
administrador = next(u for u in User.objects.filter(is_active=True) if obtener_rol(u) == ADMINISTRADOR)
solicitud = RequestFactory().get('/frutas/precios/')
solicitud.user = administrador
respuesta = gestionar(solicitud)
assert respuesta.status_code == 200
assert respuesta.content.count('Precio pendiente de configuración'.encode()) == 5
resultados['pagina_administrador'] = 200
for usuario in User.objects.filter(is_active=True):
    if obtener_rol(usuario) != ADMINISTRADOR and puede_consultar_precios(usuario):
        solicitud.user = usuario
        respuesta = gestionar(solicitud)
        assert respuesta.status_code == 200 and b'Guardar precio' not in respuesta.content
        resultados['consulta_encargado_sin_edicion'] = True
        break
resultados['verificacion_correcta'] = True
(raiz/'pruebas/precios_variedades_oficial.json').write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(resultados, ensure_ascii=False, indent=2))
