import os, sys, json, hashlib
from pathlib import Path
raiz = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(raiz))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.db import connection
from bson import json_util
assert connection.vendor == 'mongodb' and connection.settings_dict['NAME'] == 'agrokodit'
bd = connection.database
colecciones = sorted(bd.list_collection_names())
resumen = {'base': 'agrokodit', 'colecciones': colecciones, 'registros': {}}
for nombre in ('auth_user', 'auth_group', 'pagina_trabajador', 'asistencias', 'pagina_planilla', 'pagina_cosecha', 'pagina_preciofruta'):
    docs = list(bd[nombre].find({}))
    resumen['registros'][nombre] = {str(d['_id']): hashlib.sha256(json_util.dumps(d, sort_keys=True).encode()).hexdigest() for d in docs}
    print(nombre, ':', len(docs), 'registros; campos:', sorted({k for d in docs for k in d if k not in ('password',)}))
(raiz/'pruebas/precios_variedades_antes.json').write_text(json.dumps(resumen, indent=2), encoding='utf-8')
print('Base oficial revisada. Solo lectura; huellas guardadas para comparar.')
